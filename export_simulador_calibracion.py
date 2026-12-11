"""
Exportacion de solo lectura: JSON de calibracion del producto GRUPAL para el
simulador web. Toma las salidas EXACTAS del motor B4 en el caso base (v6.1) y los
parametros unitarios que las generan. NO modifica el motor; solo lee.

Salida: data/simulador_calibracion.json (estructura plana, un campo "descripcion"
por bloque). Los montos van en pesos MXN (no millones) para consumo directo.
"""
import io, contextlib, json, sqlite3
import config as C
import b4a_margen_financiero as A

with contextlib.redirect_stdout(io.StringIO()):
    import pnl_provisional as P
    import tdabc_recompute as T
    import b4b_riesgo_directos as B

R2 = lambda x: round(float(x), 2)
R4 = lambda x: round(float(x), 4)


def build():
    con = sqlite3.connect(C.DB_PATH)
    q = lambda s: con.execute(s).fetchone()[0]

    # ---- cartera ----
    cartera_total = C.VIGENTES_GRUPAL * C.TICKET_GRUPAL
    n_creditos_vig = q("SELECT COUNT(*) FROM fact_credito WHERE estatus='vigente' AND producto_id=1")
    n_grupos_distinct = q("SELECT COUNT(DISTINCT grupo_id) FROM fact_credito WHERE estatus='vigente' AND producto_id=1")
    grupos_equiv = C.VIGENTES_GRUPAL / C.GRUPO_TAM  # driver TDABC (creditos/GRUPO_TAM)

    # ---- ingreso financiero (puente v6.1) ----
    ing_nominal = P.CARTERA_GRUPAL * P.TASA_GRUPAL_NOMINAL
    bonif_total = P.CARTERA_GRUPAL * P.BONIF_GRUPAL_PUNTOS                       # si todos cumplieran (-)
    retencion_incump = P.CARTERA_GRUPAL * P.BONIF_GRUPAL_PUNTOS * (1 - P.PCT_CUMPLIDOS_GRUPAL)  # (+)
    ing_efectivo = ing_nominal - bonif_total + retencion_incump                 # = P.ing_fin_grupal

    # ---- FTP y comisiones (de (a)) ----
    ens = A.ensambla(A.unidades_producto(), A._bases_micro(con))
    eg = ens[(ens.dim_tipo == "producto") & (ens.dim_valor == "cartera_grupal")] \
        .set_index("componente")["monto"]
    ftp = float(eg.get("ftp", 0.0))               # con signo (negativo = cargo)
    comisiones = float(eg.get("comisiones", 0.0))

    # ---- riesgo neto (de (b)) ----
    castigo_g = P.WO_GRUPAL * cartera_total
    recup_total = (castigo_g + P.WO_INDIV * (C.VIGENTES_INDIVIDUAL * C.TICKET_INDIVIDUAL)) * P.RECUPERACION
    # recuperacion atribuida al grupal por pesos reales de fact_recuperaciones
    rr = con.execute("SELECT producto_id, SUM(monto_recuperado) FROM fact_recuperaciones GROUP BY producto_id").fetchall()
    tot_rec = sum(v for _, v in rr)
    rec_grupal = recup_total * (dict(rr).get(1, 0.0) / tot_rec)
    riesgo_neto = castigo_g - rec_grupal
    provision_balance = q("SELECT COALESCE(SUM(provision_monto),0) FROM fact_credito WHERE estatus='vigente' AND producto_id=1")

    # ---- seguro (directo variable del grupal) ----
    seguro_g = 0.012 * cartera_total

    # ---- TDABC grupal (exacto del motor) ----
    costo_fte = C.SUELDO_ASESOR * (1 + C.BONO_ASESOR) * C.CARGA_SOCIAL * 12
    costo_min_worked = costo_fte / (C.CAP_MIN_FTE_MES * 12)        # $ por minuto trabajado
    costo_por_min_mes = costo_fte / C.CAP_MIN_FTE_MES              # $/anio por (min/mes) de demanda
    res = T.recompute()["asesor_credito_grupal"]
    dem = res["dem"]; req = res["req"]; dot = res["dot"]; util = res["util"]
    min_ses = res["detalle"]["sesiones"]; min_orig = res["detalle"]["originacion"]
    nomina = dot * costo_fte
    asignado = req * costo_fte
    ociosa = (dot - req) * costo_fte

    # minutos del catalogo (dim_actividad)
    M = dict(con.execute("SELECT nombre_actividad, minutos_estandar FROM dim_actividad").fetchall())

    # sesiones por plaza (replica read-only del driver del motor)
    gpl = con.execute(
        "SELECT s.plaza_tipo, COUNT(*) FROM fact_credito c "
        "JOIN dim_socio so ON c.socio_id=so.socio_id "
        "JOIN dim_sucursal s ON so.sucursal_id=s.sucursal_id "
        "WHERE c.estatus='vigente' AND c.producto_id=1 GROUP BY s.plaza_tipo").fetchall()
    grupos_plaza = {pl: n / C.GRUPO_TAM for pl, n in gpl}
    sesiones_plaza = {}
    for pl in ("urbano", "semiurbano", "rural"):
        g = grupos_plaza.get(pl, 0.0)
        min_pl = g * C.GRUPAL_SESIONES_ANIO / 12 * M[f"sesion_pago_grupal_{pl}"]
        sesiones_plaza[pl] = {
            "grupos_equivalentes": R2(g),
            "minutos_por_sesion": R2(M[f"sesion_pago_grupal_{pl}"]),
            "minutos_mes": R2(min_pl),
            "costo_asignado": R2(min_pl * costo_por_min_mes),
        }
    # originacion c1 / renovacion
    orig_anio = C.VIGENTES_GRUPAL * (12 / C.GRUPAL_PLAZO_MESES)
    min_orig_c1 = (orig_anio / 12) * (1 - C.GRUPAL_RENOVA) * M["originar_grupal_ciclo1"]
    min_orig_ren = (orig_anio / 12) * C.GRUPAL_RENOVA * M["originar_grupal_renovacion"]

    cumplido_emp = q("SELECT AVG(cumplido) FROM fact_credito WHERE producto_id=1")
    con.close()

    # ===================================================================
    doc = {
        "_meta": {
            "descripcion": "Calibracion del producto grupal para el simulador web. Salidas exactas del motor B4 (contrato v6.1) en el caso base, con los parametros unitarios que las generan. Montos en pesos MXN. Solo lectura; generado por export_simulador_calibracion.py.",
            "producto": "credito_grupal",
            "contrato": "v6.1",
            "fecha": "2026-07-10",
            "moneda": "MXN",
        },
        "cartera": {
            "descripcion": "Tamano del libro grupal vigente. saldo_insoluto_promedio_por_credito es la base del devengo (no el monto de originacion). grupos_equivalentes = creditos/GRUPO_TAM es el driver que usa el motor TDABC; grupos_vigentes_distinct es el conteo real de grupo_id.",
            "saldo_insoluto_promedio_por_credito": R2(C.TICKET_GRUPAL),
            "cartera_grupal_total": R2(cartera_total),
            "creditos_vigentes": int(n_creditos_vig),
            "grupos_vigentes_distinct": int(n_grupos_distinct),
            "grupos_equivalentes_driver_tdabc": R2(grupos_equiv),
            "tamano_grupo": int(C.GRUPO_TAM),
        },
        "ingreso_financiero": {
            "descripcion": "Puente nominal -> bonificacion -> retencion a incumplidos -> efectivo. Bonificacion 7pts al socio cumplido; el efectivo es el ingreso que entra al P&L. Puente: nominal - bonificacion_total + retencion_incumplidos = efectivo.",
            "tasa_nominal": R4(P.TASA_GRUPAL_NOMINAL),
            "tasa_efectiva": R4(P.tasa_grupal_efectiva),
            "ingreso_nominal": R2(ing_nominal),
            "bonificacion_total_si_todos_cumplieran": R2(-bonif_total),
            "retencion_a_incumplidos": R2(retencion_incump),
            "ingreso_efectivo": R2(ing_efectivo),
            "bonificacion_puntos": R4(P.BONIF_GRUPAL_PUNTOS),
            "pct_cumplidos_parametro": R4(P.PCT_CUMPLIDOS_GRUPAL),
        },
        "ftp": {
            "descripcion": "Cargo de fondos de transferencia (FTP) al activo grupal. Signo negativo = cargo. tasa_implicita = cargo/cartera.",
            "cargo_ftp": R2(ftp),
            "tasa_implicita": R4(-ftp / cartera_total),
        },
        "comisiones": {
            "descripcion": "Comisiones de apertura del credito grupal (ingreso no financiero).",
            "comisiones_apertura": R2(comisiones),
            "tasa_apertura": R4(C.COM_APERTURA_GRUPAL),
        },
        "riesgo_neto": {
            "descripcion": "Costo de riesgo del libro grupal = castigo bruto - recuperaciones. El P&L es base castigo (write-off), no provision contable. provision_contable_balance se incluye solo como referencia de balance (no entra al P&L de riesgo).",
            "castigo_bruto": R2(castigo_g),
            "recuperaciones": R2(-rec_grupal),
            "riesgo_neto": R2(riesgo_neto),
            "tasa_castigo_write_off": R4(P.WO_GRUPAL),
            "tasa_recuperacion": R4(P.RECUPERACION),
            "provision_contable_balance": R2(provision_balance),
        },
        "seguro": {
            "descripcion": "Seguro de saldo deudor, costo directo variable del credito grupal (prima sobre cartera).",
            "seguro_saldo_deudor": R2(seguro_g),
            "tasa_prima": 0.012,
        },
        "tdabc": {
            "descripcion": "Costo directo frontline del asesor grupal via TDABC. demanda = sesiones de pago (por plaza) + originacion (c1/renovacion), en min/mes. asignado = req_fte * costo_fte (costo cargado a la contribucion); ociosa = (dotado - req) * costo_fte (linea explicita, no repartida). Todo el asignado del asesor grupal es 100% del producto grupal.",
            "demanda_min_mes": R2(dem),
            "req_fte": R4(req),
            "asesores_dotados": int(dot),
            "utilizacion": R4(util),
            "nomina_grupal": R2(nomina),
            "costo_tdabc_asignado": R2(asignado),
            "capacidad_ociosa": R2(ociosa),
            "actividades": {
                "descripcion": "Minutos/mes por actividad y costo asignado (min * costo_por_min_mes).",
                "sesiones_pago_total": {
                    "minutos_mes": R2(min_ses),
                    "costo_asignado": R2(min_ses * costo_por_min_mes),
                    "por_plaza": sesiones_plaza,
                },
                "originacion_total": {
                    "minutos_mes": R2(min_orig),
                    "costo_asignado": R2(min_orig * costo_por_min_mes),
                    "ciclo1": {
                        "pct_mezcla": R4(1 - C.GRUPAL_RENOVA),
                        "minutos_por_credito": R2(M["originar_grupal_ciclo1"]),
                        "minutos_mes": R2(min_orig_c1),
                        "costo_asignado": R2(min_orig_c1 * costo_por_min_mes),
                    },
                    "renovacion": {
                        "pct_mezcla": R4(C.GRUPAL_RENOVA),
                        "minutos_por_credito": R2(M["originar_grupal_renovacion"]),
                        "minutos_mes": R2(min_orig_ren),
                        "costo_asignado": R2(min_orig_ren * costo_por_min_mes),
                    },
                },
            },
        },
        "parametros_unitarios": {
            "descripcion": "Parametros que generan el TDABC y el yield. minutos_* del catalogo dim_actividad. costo_min_trabajado = costo_fte/(capacidad*12). capacidad_practica_min_fte_mes = minutos productivos/mes por FTE (~80% jornada). holgura_dotacion = multiplicador de dimensionamiento (regla unica: ceil(req*holgura)). pct_cumplido_empirico = fraccion real de creditos grupales con cumplido=1.",
            "minutos_sesion_urbano": R2(M["sesion_pago_grupal_urbano"]),
            "minutos_sesion_semiurbano": R2(M["sesion_pago_grupal_semiurbano"]),
            "minutos_sesion_rural": R2(M["sesion_pago_grupal_rural"]),
            "minutos_originacion_ciclo1": R2(M["originar_grupal_ciclo1"]),
            "minutos_originacion_renovacion": R2(M["originar_grupal_renovacion"]),
            "sesiones_por_grupo_anio": int(C.GRUPAL_SESIONES_ANIO),
            "plazo_ciclo_meses": int(C.GRUPAL_PLAZO_MESES),
            "tamano_grupo": int(C.GRUPO_TAM),
            "pct_renovacion": R4(C.GRUPAL_RENOVA),
            "costo_fte_asesor_anual": R2(costo_fte),
            "costo_min_trabajado": R4(costo_min_worked),
            "costo_por_min_mes_anual": R4(costo_por_min_mes),
            "capacidad_practica_min_fte_mes": int(C.CAP_MIN_FTE_MES),
            "holgura_dotacion": 1.12,
            "sueldo_asesor_mensual": R2(C.SUELDO_ASESOR),
            "bono_asesor": R4(C.BONO_ASESOR),
            "carga_social": R4(C.CARGA_SOCIAL),
            "pct_cumplido_empirico": R4(cumplido_emp),
        },
    }
    return doc


def main():
    doc = build()
    path = "data/simulador_calibracion.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    print(f"Escrito {path}")
    # verificacion de identidades clave
    ing = doc["ingreso_financiero"]
    puente = ing["ingreso_nominal"] + ing["bonificacion_total_si_todos_cumplieran"] + ing["retencion_a_incumplidos"]
    print(f"  puente ingreso: {puente:,.2f} vs efectivo {ing['ingreso_efectivo']:,.2f}  "
          f"{'OK' if abs(puente - ing['ingreso_efectivo']) < 0.01 else 'REVISAR'}")
    t = doc["tdabc"]
    suma = t["nomina_grupal"]
    print(f"  nomina {t['nomina_grupal']:,.2f} = asignado {t['costo_tdabc_asignado']:,.2f} + "
          f"ociosa {t['capacidad_ociosa']:,.2f}  "
          f"{'OK' if abs(t['costo_tdabc_asignado'] + t['capacidad_ociosa'] - suma) < 1 else 'REVISAR'}")
    act = t["actividades"]
    suma_act = act["sesiones_pago_total"]["costo_asignado"] + act["originacion_total"]["costo_asignado"]
    print(f"  costo por actividad {suma_act:,.2f} vs asignado {t['costo_tdabc_asignado']:,.2f}  "
          f"{'OK' if abs(suma_act - t['costo_tdabc_asignado']) < 1 else 'REVISAR'}")


if __name__ == "__main__":
    main()
