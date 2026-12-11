"""
Recalculo de demanda TDABC frontline (B3 sub-bloque c, slice 3) con DRIVERS REALES de los datos
generados y los minutos del catalogo aprobado (dim_actividad). Compuerta del protocolo:
si la utilizacion cae fuera de la banda 85-90%, se REPORTA y se DETIENE antes de regenerar
plantilla (no se ajusta). El P&L v6 uso un placeholder de 90 min/sesion grupal; el catalogo
aprobado usa 105/130/175 por plaza: este recalculo revela el efecto real.

Capacidad practica: CAP_MIN_FTE_MES min productivos/mes por FTE. Dotacion: dim_empleado (real).
"""
import sqlite3
import pandas as pd
import config as C

CAP = C.CAP_MIN_FTE_MES


def _minutos(con):
    a = pd.read_sql("select nombre_actividad, minutos_estandar from dim_actividad", con)
    return dict(zip(a.nombre_actividad, a.minutos_estandar))


def recompute():
    con = sqlite3.connect(C.DB_PATH)
    M = _minutos(con)
    dot = pd.read_sql("select puesto, count(*) n from dim_empleado where estatus='activo' "
                      "and es_frontline=1 group by puesto", con)
    dot = dict(zip(dot.puesto, dot.n))

    # --- drivers reales ---
    gpl = pd.read_sql("select s.plaza_tipo, count(*) n from fact_credito c "
                      "join dim_socio so on c.socio_id=so.socio_id "
                      "join dim_sucursal s on so.sucursal_id=s.sucursal_id "
                      "where c.estatus='vigente' and c.producto_id=1 group by s.plaza_tipo", con)
    grupos_plaza = {r.plaza_tipo: r.n / C.GRUPO_TAM for _, r in gpl.iterrows()}
    ind_sano = pd.read_sql("select count(*) n from fact_credito where estatus='vigente' "
                           "and producto_id=2 and calificacion='A'", con).n[0]
    ind_mora = pd.read_sql("select count(*) n from fact_credito where estatus='vigente' "
                           "and producto_id=2 and calificacion in ('B','C','D','E')", con).n[0]
    # aperturas ultimos 12m
    ap_v = pd.read_sql("select count(*) n from dim_cuenta where producto_id=3 and fecha_apertura>='2025-07-01'", con).n[0]
    ap_p = pd.read_sql("select count(*) n from dim_cuenta where producto_id=4 and fecha_apertura>='2025-07-01'", con).n[0]
    # transacciones de ventanilla (canal sucursal) al anio
    vent = pd.read_sql("select sum(num_operaciones) n from fact_transaccion where canal_id=1", con).n[0] or 0
    con.close()

    orig_grupal_anio = C.VIGENTES_GRUPAL * (12 / C.GRUPAL_PLAZO_MESES)
    orig_indiv_anio = C.VIGENTES_INDIVIDUAL * (12 / C.INDIV_PLAZO_MESES)

    res = {}

    # ===== ASESOR GRUPAL =====
    min_ses = sum(grupos_plaza.get(pl, 0) * C.GRUPAL_SESIONES_ANIO / 12 * M[f"sesion_pago_grupal_{pl}"]
                  for pl in ("urbano", "semiurbano", "rural"))
    min_orig_g = (orig_grupal_anio / 12) * (0.80 * M["originar_grupal_renovacion"] + 0.20 * M["originar_grupal_ciclo1"])
    dem_g = min_ses + min_orig_g
    req_g = dem_g / CAP
    res["asesor_credito_grupal"] = dict(dem=dem_g, req=req_g, dot=dot["asesor_credito_grupal"],
                                        util=req_g / dot["asesor_credito_grupal"],
                                        detalle=dict(sesiones=min_ses, originacion=min_orig_g))

    # ===== ASESOR INDIVIDUAL =====
    min_sano = ind_sano * M["gestion_individual_sano"]
    min_mora = ind_mora * M["gestion_individual_mora"]
    min_orig_i = (orig_indiv_anio / 12) * (0.30 * M["originar_individual_nuevo"] +
                                           0.65 * M["originar_individual_renovacion"] +
                                           0.05 * M["originar_reestructura"])
    min_comite = dot["asesor_credito_individual"] * M["comite_credito"] * 4.33
    dem_i = min_sano + min_mora + min_orig_i + min_comite
    req_i = dem_i / CAP
    res["asesor_credito_individual"] = dict(dem=dem_i, req=req_i, dot=dot["asesor_credito_individual"],
                                            util=req_i / dot["asesor_credito_individual"],
                                            detalle=dict(sano=min_sano, mora=min_mora,
                                                         originacion=min_orig_i, comite=min_comite))

    # ===== CAJERO =====
    min_apv = (ap_v / 12) * M["apertura_cuenta_vista"]
    min_app = (ap_p / 12) * M["apertura_deposito_plazo"]
    min_arqueo = dot["cajero"] * M["corte_arqueo_caja"] * 26
    min_vent = (vent / 12) * M["transaccion_ventanilla_captacion"]
    dem_c = min_apv + min_app + min_arqueo + min_vent
    req_c = dem_c / CAP
    res["cajero"] = dict(dem=dem_c, req=req_c, dot=dot["cajero"], util=req_c / dot["cajero"],
                         detalle=dict(apertura_vista=min_apv, apertura_plazo=min_app,
                                      arqueo=min_arqueo, ventanilla=min_vent))
    return res


if __name__ == "__main__":
    res = recompute()
    print("=" * 72)
    print("RECALCULO TDABC FRONTLINE (drivers reales + catalogo aprobado dim_actividad)")
    print(f"capacidad {CAP:,} min/FTE/mes | banda util {C.UTIL_BANDA_MIN*100:.0f}-{C.UTIL_BANDA_MAX*100:.0f}%")
    print("=" * 72)
    # Excepcion estructural aceptada (decision Jorge, s10): la dotacion de cajeros responde a
    # cobertura de horario y pisos operativos por sucursal, no a demanda transaccional pura. Su
    # baja utilizacion es capacidad estructural de la red (hallazgo B5), no error de dimensionamiento.
    EXCEPCION_ESTRUCTURAL = {"cajero"}
    fuera = []
    for puesto, r in res.items():
        en_banda = C.UTIL_BANDA_MIN <= r["util"] <= C.UTIL_BANDA_MAX
        if en_banda:
            flag = "OK"
        elif puesto in EXCEPCION_ESTRUCTURAL:
            flag = "FUERA (capacidad estructural, aceptado)"
        else:
            flag = "FUERA DE BANDA"
            fuera.append(puesto)
        print(f"\n{puesto}")
        print(f"  demanda {r['dem']:>10,.0f} min/mes | req {r['req']:>5.1f} FTE | dotado {r['dot']:>3} "
              f"-> util {r['util']*100:>6.1f}%  [{flag}]")
        print(f"  desglose: " + " | ".join(f"{k} {v/1e3:,.1f}k" for k, v in r["detalle"].items()))
    print("\n" + "=" * 72)
    if fuera:
        print(f"PROTOCOLO: utilizacion FUERA DE BANDA (no aceptada) en {fuera}.")
        print("Se REPORTA y se DETIENE. NO se regenera plantilla ni se ajusta (decision de Jorge).")
    else:
        print("CERRADO (v6.1): asesores grupal/individual en banda 85-90% tras redimensionamiento")
        print("grupal (44->58) con catalogo de ruteo corregido. Cajero fuera de banda por diseno")
        print("estructural (cobertura de red), aceptado como hallazgo B5. Sin pendientes TDABC.")
