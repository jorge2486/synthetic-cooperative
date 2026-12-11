"""
Generador de gasto operativo (B3 sub-bloque c, slice 2): fact_gasto_operativo.
Panel MENSUAL de 24 meses (jul-2024 .. jun-2026) por centro_costo / sucursal / concepto.
Dos categorias: PERSONAL (nomina real desde dim_empleado) y NO_PERSONAL (lineas de opex s9).

Reconciliacion (contrato v6, run-rate a jun-2026 anualizado):
  personal      ~$91,1M (nomina de la plantilla vigente; ancla v6 $93,5M)
  no-personal   ~$48,4M (13 lineas s9)
  OPEX total    ~$139,5M (ancla v6 $141,8M)
El panel respeta el alta/baja real de dim_empleado: la plantilla crecio (167 -> 258 FTE en
24m), asi que la suma de los 12 meses previos es menor (historia real, no plantilla plana).
Se reconcilia el RUN-RATE del mes snapshot x 12, que es la base del P&L de B4, no la suma trailing.

REGLA ANTI DOBLE CONTEO (diseno B1): esta es la nomina contable (verdad de gasto). El costeo
TDABC de B4 es una VISTA de asignacion de esta misma nomina + capacidad ociosa; NO se suma
fact_gasto_operativo.personal + TDABC. Los costos de canal (corresponsal/switch) viven en las
lineas no-personal de aqui y en dim_costo_unitario; B4 no los duplica sobre fact_transaccion.
"""
import numpy as np
import pandas as pd
import sqlite3
import config as C

# Lineas de opex NO-PERSONAL (supuestos s9), valor MENSUAL en el snapshot jun-2026.
# 'g' = crecimiento anual hacia atras (0 = fijo; 0.10 = ligado a volumen/balance que crecio 10%).
RENTA = {"urbano": 45000, "semiurbano": 28000, "rural": 13000}
SERVICIOS = {"urbano": 18000, "semiurbano": 12000, "rural": 7000}
SEGURIDAD = {"urbano": 22000, "semiurbano": 15000, "rural": 10000}
DEPREC = {"urbano": 30000, "semiurbano": 20000, "rural": 12000}


def _periodos(n):
    return [p.strftime("%Y-%m") for p in pd.period_range(end="2026-06", periods=n, freq="M")]


def _traj(target, g, m, n):
    return target / (1 + g) ** ((n - 1 - m) / 12.0)


def _personal(emp, per):
    """Nomina mensual real por centro_costo/sucursal, respetando fecha_ingreso/fecha_baja."""
    emp = emp[emp.estatus == "activo"].copy()
    fi = pd.to_datetime(emp.fecha_ingreso)
    fb = pd.to_datetime(emp.fecha_baja)
    ing_ym = (fi.dt.year * 12 + fi.dt.month).to_numpy()
    baja_ym = np.where(fb.isna(), 10**9, (fb.dt.year * 12 + fb.dt.month).to_numpy())
    costo_mes = (emp.sueldo_mensual * emp.factor_carga_social).to_numpy()
    cc = emp.centro_costo.to_numpy()
    sid = emp.sucursal_id.to_numpy()
    filas = []
    for p in per:
        y, mo = int(p[:4]), int(p[5:7])
        ev = y * 12 + mo
        vivo = (ing_ym <= ev) & (baja_ym >= ev)
        df = pd.DataFrame({"centro_costo": cc[vivo], "sucursal_id": sid[vivo], "monto": costo_mes[vivo]})
        agg = df.groupby(["centro_costo", "sucursal_id"], dropna=False).monto.sum().reset_index()
        for _, r in agg.iterrows():
            filas.append(dict(periodo=p, centro_costo=r.centro_costo,
                              sucursal_id=(None if pd.isna(r.sucursal_id) else int(r.sucursal_id)),
                              categoria="personal", concepto="nomina", monto=round(r.monto, 2)))
    return filas


def _no_personal(suc, per, socios, tarjetas):
    n = len(per)
    plaza = dict(zip(suc.sucursal_id, suc.plaza_tipo))
    matriz = int(suc[suc.es_matriz == 1].sucursal_id.iloc[0])
    cg = C.VIGENTES_GRUPAL * C.TICKET_GRUPAL
    ci = C.VIGENTES_INDIVIDUAL * C.TICKET_INDIVIDUAL

    # (concepto, centro_costo, sucursal_id, monto_mensual_snapshot, growth)
    corp = [
        ("depreciacion_corporativa", "corporativo", None, 150000.0, 0.0),
        ("plataforma_app", "corporativo", None, 280000.0, 0.0),
        ("atm_fijo", "corporativo", None, 22 * 18000.0, 0.0),
        ("core_bancario", "corporativo", None, 150.0 * socios / 12, 0.10),
        ("switch_debito", "corporativo", None, tarjetas * 40 * 1.5 / 12, 0.10),
        ("plasticos", "corporativo", None, tarjetas * 0.20 * 40 / 12, 0.10),
        ("corresponsal_txn", "corporativo", None, 3e6 / 12, 0.10),
        ("seguro_saldo_deudor", "corporativo", None, (0.012 * cg + 0.006 * ci) / 12, 0.10),
    ]
    filas = []
    for concepto, cc, sid, base, g in corp:
        for m in range(n):
            filas.append(dict(periodo=per[m], centro_costo=cc, sucursal_id=sid,
                              categoria="no_personal", concepto=concepto,
                              monto=round(_traj(base, g, m, n), 2)))
    # lineas por sucursal (fijas): renta, servicios, seguridad, depreciacion
    for sid in suc.sucursal_id:
        pl = plaza[sid]
        lineas = [("renta", RENTA[pl]), ("servicios", SERVICIOS[pl]),
                  ("seguridad", SEGURIDAD[pl]), ("depreciacion", DEPREC[pl])]
        if int(sid) == matriz:
            lineas.append(("renta_servicios_matriz", 350000.0))
        for concepto, base in lineas:
            for m in range(n):
                filas.append(dict(periodo=per[m], centro_costo="sucursal", sucursal_id=int(sid),
                                  categoria="no_personal", concepto=concepto, monto=round(base, 2)))
    return filas


def generate():
    con = sqlite3.connect(C.DB_PATH)
    emp = pd.read_sql("select centro_costo, sucursal_id, sueldo_mensual, factor_carga_social, "
                      "fecha_ingreso, fecha_baja, estatus from dim_empleado", con)
    suc = pd.read_sql("select sucursal_id, plaza_tipo, es_matriz from dim_sucursal", con)
    socios = pd.read_sql("select count(*) n from dim_socio where estatus='activo'", con).n[0]
    tarjetas = pd.read_sql("select count(*) n from dim_cuenta where producto_id=3 and tiene_debito=1", con).n[0]
    con.close()
    per = _periodos(C.MESES_SALDOS)
    filas = _personal(emp, per) + _no_personal(suc, per, socios, tarjetas)
    return dict(fact_gasto_operativo=pd.DataFrame(filas))


if __name__ == "__main__":
    t = generate()
    f = t["fact_gasto_operativo"]
    ult = f.periodo.max()
    print(f"fact_gasto_operativo: {len(f):,} filas ({f.periodo.nunique()} meses)")
    rr = f[f.periodo == ult].groupby("categoria").monto.sum() * 12
    print(f"  RUN-RATE anualizado a {ult}:")
    print(f"    personal      ${rr.get('personal',0)/1e6:6,.1f}M (ancla v6 $93,5M)")
    print(f"    no_personal   ${rr.get('no_personal',0)/1e6:6,.1f}M (ancla v6 $48,4M)")
    print(f"    OPEX total    ${rr.sum()/1e6:6,.1f}M (ancla v6 $141,8M)")
    tr = f.groupby("periodo").monto.sum() / 1e6
    print(f"  trayectoria panel: {tr.iloc[0]:,.1f}M ({f.periodo.min()}) -> {tr.iloc[-1]:,.1f}M ({ult}) "
          f"[+{(tr.iloc[-1]/tr.iloc[0]-1)*100:.0f}% por crecimiento de plantilla/volumen]")
    print(f"  centro_costo (run-rate): "
          f"{dict((f[f.periodo==ult].groupby('centro_costo').monto.sum()*12/1e6).round(1))}")
