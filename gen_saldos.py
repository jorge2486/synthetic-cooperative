"""
Generador de saldos mensuales de cartera (B3 sub-bloque c): fact_saldos_mensuales.
Reconstruye, mes a mes (24 meses), el SALDO INSOLUTO de la cartera desde el loan tape
(fact_credito), por producto. Es la base en DEVENGO del margen financiero (regla:
interes nominal sobre saldo insoluto decreciente). El snapshot jun-2026 debe reconciliar
con el contrato v6 (grupal $252,0M / individual $448,9M).

Cada credito aporta su saldo insoluto en cada mes en que esta vivo (originado y no cerrado).
El fondeo/tesoreria mensual vive en fact_fondeo/fact_inversiones; aqui solo el activo cartera.
"""
import numpy as np
import pandas as pd
import sqlite3
import config as C


def _periodos_fin(n):
    per = pd.period_range(end="2026-06", periods=n, freq="M")
    return per, [p.strftime("%Y-%m") for p in per]


def generate():
    con = sqlite3.connect(C.DB_PATH)
    fc = pd.read_sql(
        "select producto_id, fecha_originacion, fecha_fin, estatus, monto_originado, "
        "tasa_nominal, n_pagos, periodos_anio, saldo_insoluto, provision_monto from fact_credito", con)
    con.close()

    n = C.MESES_SALDOS
    per_p, per_s = _periodos_fin(n)

    orig = pd.to_datetime(fc.fecha_originacion)
    fin = pd.to_datetime(fc.fecha_fin)
    orig_ym = (orig.dt.year * 12 + orig.dt.month).to_numpy()
    fin_ym = (fin.dt.year * 12 + fin.dt.month).to_numpy()      # NaN para vigentes
    vig = fc.estatus.to_numpy() == "vigente"
    es_g = (fc.producto_id == 1).to_numpy()
    plazo_m = np.where(es_g, C.GRUPAL_PLAZO_MESES, C.INDIV_PLAZO_MESES).astype(float)
    P = fc.monto_originado.to_numpy()
    i = (fc.tasa_nominal / fc.periodos_anio).to_numpy()
    npg = fc.n_pagos.to_numpy().astype(float)
    factor_n = (1 + i) ** npg
    saldo_snap = fc.saldo_insoluto.to_numpy()                  # saldo almacenado (snapshot)
    pid_arr = fc.producto_id.to_numpy()
    # ratio provision/saldo del snapshot por producto (para provision mensual aproximada)
    snap_prov_rate = {}
    for pid in (1, 2):
        s = fc.saldo_insoluto[fc.producto_id == pid].sum()
        pv = fc.provision_monto[fc.producto_id == pid].sum()
        snap_prov_rate[pid] = pv / s if s else 0.0

    filas = []
    for m in range(n):
        ev_ym = per_p[m].year * 12 + per_p[m].month
        activo = (orig_ym <= ev_ym) & (np.isnan(fin_ym) | (fin_ym > ev_ym))
        # amortizacion por meses transcurridos (misma logica de mes que _finaliza)
        mt = np.clip(ev_ym - orig_ym, 0, plazo_m)
        k = np.round(mt * npg / plazo_m)
        factor_k = (1 + i) ** k
        saldo = np.where(factor_n > 1, P * (factor_n - factor_k) / (factor_n - 1), 0.0)
        # el ultimo mes (snapshot) usa el saldo almacenado de los vigentes -> reconcilia exacto
        if m == n - 1:
            saldo = np.where(vig, saldo_snap, saldo)
        saldo = np.where(activo, saldo, 0.0)
        for pid in (1, 2):
            mask = activo & (pid_arr == pid)
            s = saldo[mask].sum()
            filas.append(dict(periodo=per_s[m], producto_id=pid,
                              linea=("cartera_grupal" if pid == 1 else "cartera_individual"),
                              num_creditos=int(mask.sum()),
                              saldo_insoluto=round(s, 2),
                              provision=round(s * snap_prov_rate[pid], 2)))
    return dict(fact_saldos_mensuales=pd.DataFrame(filas))


if __name__ == "__main__":
    t = generate()
    s = t["fact_saldos_mensuales"]
    ult = s.periodo.max()
    print(f"fact_saldos_mensuales: {len(s):,} filas ({s.periodo.nunique()} meses x 2 productos)")
    su = s[s.periodo == ult]
    for _, r in su.iterrows():
        anc = 252.0 if r.producto_id == 1 else 448.9
        print(f"  {ult} {r.linea:<20} {r.num_creditos:>7,} cred | ${r.saldo_insoluto/1e6:7,.1f}M (ancla ${anc}M)")
    print(f"  cartera total snapshot ${su.saldo_insoluto.sum()/1e6:,.1f}M (ancla $700,9M)")
    tot = s.groupby("periodo").saldo_insoluto.sum() / 1e6
    print(f"  trayectoria: {tot.iloc[0]:,.0f}M ({s.periodo.min()}) -> {tot.iloc[-1]:,.0f}M ({ult}) "
          f"= {(tot.iloc[-1]/tot.iloc[0]-1)*100:.0f}% en 24m")
