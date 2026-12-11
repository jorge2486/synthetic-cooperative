"""
Generador de recuperaciones (B3 sub-bloque c, slice 3): fact_recuperaciones.
Recuperacion de cartera CASTIGADA: cada credito castigado recupera 12% de su saldo castigado
(s6.1, RECUPERACION_CASTIGO), realizado en 1-2 eventos en los meses posteriores al castigo
(la gestion de recuperacion tarda). Neteo del costo de riesgo del P&L.

Reconciliacion v6: recuperacion reconocida en los ultimos 12m ~ 12% del castigo del ano
(castigo 12m $23,8M -> recuperacion ~$2,86M; ancla v6 $3,06M, dentro de tolerancia).
"""
import numpy as np
import pandas as pd
import sqlite3
import config as C


def _ym_to_periodo(ev_ym):
    y, mo = (ev_ym - 1) // 12, (ev_ym - 1) % 12 + 1
    return f"{y:04d}-{mo:02d}"


def generate():
    rng = np.random.default_rng(C.SEED_COBRANZA)
    con = sqlite3.connect(C.DB_PATH)
    cast = pd.read_sql(
        "select credito_id, socio_id, producto_id, sucursal_id, fecha_fin, saldo_insoluto "
        "from fact_credito where estatus='castigado'", con)
    con.close()

    ff = pd.to_datetime(cast.fecha_fin)
    ffym = (ff.dt.year * 12 + ff.dt.month).to_numpy()
    saldo = cast.saldo_insoluto.to_numpy()
    rec_tot = saldo * C.RECUPERACION_CASTIGO
    cid = cast.credito_id.to_numpy(); sid = cast.socio_id.to_numpy()
    pid = cast.producto_id.to_numpy(); suc = cast.sucursal_id.to_numpy()
    max_ym = 2026 * 12 + 6  # jun-2026

    filas = []
    offsets_pool = np.array([1, 2, 3, 4, 6, 9, 12])
    for i in range(len(cast)):
        if rec_tot[i] <= 0:
            continue
        n_ev = int(rng.integers(1, 3))
        offs = np.sort(rng.choice(offsets_pool, size=n_ev, replace=False))
        w = rng.random(n_ev); w = w / w.sum()
        for j, off in enumerate(offs):
            ev_ym = int(ffym[i] + off)
            if ev_ym > max_ym:
                continue
            filas.append(dict(
                credito_id=int(cid[i]), socio_id=int(sid[i]), producto_id=int(pid[i]),
                sucursal_id=int(suc[i]), periodo=_ym_to_periodo(ev_ym),
                dias_desde_castigo=int(off * 30), saldo_castigado=round(saldo[i], 2),
                monto_recuperado=round(rec_tot[i] * w[j], 2)))
    return dict(fact_recuperaciones=pd.DataFrame(filas))


if __name__ == "__main__":
    t = generate()
    f = t["fact_recuperaciones"]
    print(f"fact_recuperaciones: {len(f):,} filas | {f.credito_id.nunique():,} creditos con recuperacion")
    tr12 = f[f.periodo >= "2025-07"].monto_recuperado.sum()
    print(f"  recuperado total (toda la historia): ${f.monto_recuperado.sum()/1e6:,.2f}M")
    print(f"  recuperado reconocido en ultimos 12m: ${tr12/1e6:,.2f}M (ancla v6 $3,06M)")
    print(f"  por producto (12m): "
          f"{dict((f[f.periodo>='2025-07'].groupby('producto_id').monto_recuperado.sum()/1e6).round(2))}")
