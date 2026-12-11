"""
B4 sub-bloque (d): vistas de analisis para consumo directo (CERO interpretacion).

Ensambla las salidas de (a)+(b)+(c) en tablas planas listas para graficar. El
analisis es B5 (de Jorge); aqui solo se producen las vistas.

Vistas:
  1. Cascada P&L completa por producto / sucursal / segmento.
     Formato largo: una fila por (dimension, entidad, linea). Incluye TODAS las
     lineas de la cascada, las dos sublineas de riesgo desglosadas
     (riesgo_libro_vigente / recuperaciones_cohorte) y las lineas de conciliacion
     visibles (capacidad_ociosa_frontline, corporativo_no_asignado). El monto de
     cada componente es su delta con signo hacia la utilidad (waterfall directo);
     los subtotales llevan su nivel.
  2. Contribucion por canal con COSTO POR TRANSACCION por canal (metrica reina).
  3. Yield grupal nominal vs efectivo por cohortes de cumplimiento, con el puente
     nominal -> bonificacion -> moratorios -> efectivo. Anclado a v6.1; cohortes
     empiricas desde microdatos B3.

Salida: data/b4.db (tablas b4d_*) + data/b4d_*.csv (planos, sin formato).
No van al vault (regla de datos). El reporte markdown B4d si va al vault.
"""
import io, contextlib, sqlite3
import numpy as np
import pandas as pd
import config as C
import b4a_margen_financiero as A
import b4c_overhead_pnl as Q

with contextlib.redirect_stdout(io.StringIO()):
    import pnl_provisional as P
    import b4b_riesgo_directos as B

DB = C.DB_PATH
OUT_DB = "data/b4.db"
DIMENSIONES = ["producto", "sucursal", "segmento"]

# Orden canonico de la cascada. (linea, rol) donde rol in {componente, subtotal}.
# 'componente' aporta un delta con signo hacia la utilidad; 'subtotal' es un nivel.
CASCADA = [
    ("ingreso_intereses",          "componente"),
    ("comisiones",                 "componente"),
    ("costo_captacion",            "componente"),
    ("ftp",                        "componente"),
    ("margen_financiero",          "subtotal"),
    ("riesgo_libro_vigente",       "componente"),
    ("recuperaciones_cohorte",     "componente"),
    ("riesgo_neto",                "subtotal"),
    ("margen_desp_riesgo",         "subtotal"),
    ("directo_tdabc",              "componente"),
    ("directo_variable",           "componente"),
    ("contribucion",               "subtotal"),
    ("ovh_saldo_cartera",          "componente"),
    ("ovh_num_transacciones",      "componente"),
    ("ovh_num_socios",             "componente"),
    ("ovh_headcount",              "componente"),
    ("ovh_headcount_saldo",        "componente"),
    ("overhead_drivers",           "subtotal"),
    ("no_repartido",               "componente"),
    ("utilidad",                   "subtotal"),
]
ORDEN = {linea: i for i, (linea, _) in enumerate(CASCADA)}
ROL = {linea: rol for linea, rol in CASCADA}


# ===========================================================================
# 1. CASCADA P&L COMPLETA (formato largo, una fila por entidad-linea)
# ===========================================================================
def cascada_completa(con, ens, casc_b, tablas_c):
    """DataFrame largo: dimension, entidad, orden, linea, rol, monto.
    'monto' de componente = delta con signo hacia utilidad; subtotal = nivel."""
    filas = []
    for dim in DIMENSIONES:
        # componentes de margen desde (a): ingreso_intereses/comisiones/costo_captacion/ftp/margen_financiero
        e = ens[ens.dim_tipo == dim].pivot_table(
            index="dim_valor", columns="componente", values="monto", aggfunc="sum").fillna(0.0)
        b = casc_b[dim]         # riesgo/directos/contribucion
        c = tablas_c[dim]       # overhead/no_repartido/utilidad (incluye filas de conciliacion)

        entidades = list(c.index)  # (c) tiene el universo mas amplio de filas
        for ent in entidades:
            def gb(df, col):  # get from df row ent, col
                return float(df.loc[ent, col]) if (ent in df.index and col in df.columns) else 0.0

            # niveles (subtotales)
            margen_fin = gb(b, "margen_financiero")
            riesgo_lv = gb(b, "riesgo_libro_vigente")
            recup_coh = gb(b, "recuperaciones_cohorte")
            riesgo_neto = gb(b, "riesgo_neto")
            margen_dr = gb(b, "margen_desp_riesgo")
            tdabc = gb(b, "directo_tdabc")
            variable = gb(b, "directo_variable")
            contrib = gb(c, "contribucion")
            ovh_total = gb(c, "overhead_drivers")
            no_rep = gb(c, "no_repartido")
            util = gb(c, "utilidad")

            # deltas con signo hacia utilidad
            deltas = {
                "ingreso_intereses":      gb(e, "ingreso_intereses"),
                "comisiones":             gb(e, "comisiones"),
                "costo_captacion":        gb(e, "costo_captacion"),   # ya negativo
                "ftp":                    gb(e, "ftp"),               # ya con signo
                "riesgo_libro_vigente":  -riesgo_lv,                  # costo -> negativo
                "recuperaciones_cohorte": -recup_coh,                 # recup viene negativa -> +
                "directo_tdabc":         -tdabc,
                "directo_variable":      -variable,
                "ovh_saldo_cartera":     -gb(c, "ovh_saldo_cartera"),
                "ovh_num_transacciones": -gb(c, "ovh_num_transacciones"),
                "ovh_num_socios":        -gb(c, "ovh_num_socios"),
                "ovh_headcount":         -gb(c, "ovh_headcount"),
                "ovh_headcount_saldo":   -gb(c, "ovh_headcount_saldo"),
                "no_repartido":          -no_rep,
            }
            niveles = {
                "margen_financiero":  margen_fin,
                "riesgo_neto":       -riesgo_neto,   # nivel mostrado como impacto (negativo)
                "margen_desp_riesgo": margen_dr,
                "contribucion":       contrib,
                "overhead_drivers":  -ovh_total,     # nivel como impacto (negativo)
                "utilidad":           util,
            }
            for linea, rol in CASCADA:
                monto = niveles[linea] if rol == "subtotal" else deltas[linea]
                filas.append([dim, ent, ORDEN[linea], linea, rol, round(monto, 2)])

    df = pd.DataFrame(filas, columns=["dimension", "entidad", "orden", "linea", "rol", "monto"])
    return df.sort_values(["dimension", "entidad", "orden"]).reset_index(drop=True)


# ===========================================================================
# 2. CONTRIBUCION POR CANAL + COSTO POR TRANSACCION (metrica reina)
# ===========================================================================
def canal_costo_txn(con, pools):
    cv = Q.canal_contribucion(con, pools)
    # operaciones por canal (todas las transacciones que ocurren en el canal)
    ops = pd.read_sql("SELECT canal_id, SUM(num_operaciones) ops FROM fact_transaccion "
                      "GROUP BY canal_id", con).set_index("canal_id")["ops"]
    cv["num_transacciones"] = cv["canal_id"].map(lambda c: float(ops.get(int(c), 0.0)))
    cv["costo_total_canal"] = cv["directo_variable"] + cv["fijo_canal"]
    # metricas por transaccion (pesos)
    def per_txn(num, den):
        return np.where(den > 0, num / den, np.nan)
    cv["costo_por_transaccion"]        = per_txn(cv["costo_total_canal"], cv["num_transacciones"])
    cv["ingreso_por_transaccion"]      = per_txn(cv["ingreso_canal"], cv["num_transacciones"])
    cv["contribucion_por_transaccion"] = per_txn(cv["contribucion_canal"], cv["num_transacciones"])
    cols = ["canal", "canal_id", "num_transacciones", "ingreso_canal", "directo_variable",
            "fijo_canal", "costo_total_canal", "contribucion_canal",
            "costo_por_transaccion", "ingreso_por_transaccion", "contribucion_por_transaccion"]
    return cv[cols].sort_values("contribucion_canal", ascending=False).reset_index(drop=True)


# ===========================================================================
# 3. YIELD GRUPAL: NOMINAL VS EFECTIVO POR COHORTES DE CUMPLIMIENTO
# ===========================================================================
def yield_grupal(con):
    cartera = P.CARTERA_GRUPAL
    tn = P.TASA_GRUPAL_NOMINAL          # 0.40
    bonif_pts = P.BONIF_GRUPAL_PUNTOS   # 0.07
    pct_cump = P.PCT_CUMPLIDOS_GRUPAL   # 0.88

    # --- Puente de portafolio (anclado a v6.1) ---
    ing_nominal = cartera * tn
    bonif_full = cartera * bonif_pts                      # si todos cumplieran (-7pts)
    penal_retenida = cartera * bonif_pts * (1 - pct_cump) # bonif NO otorgada al no cumplido (+)
    ing_efectivo = ing_nominal - bonif_full + penal_retenida
    puente = pd.DataFrame([
        ["1_nominal",                 tn,                              ing_nominal,   ing_nominal],
        ["2_bonificacion_total",     -bonif_pts,                      -bonif_full,   ing_nominal - bonif_full],
        ["3_moratorios_penalizacion", bonif_pts * (1 - pct_cump),      penal_retenida, ing_efectivo],
        ["4_efectivo",                tn - bonif_pts * pct_cump,        ing_efectivo,  ing_efectivo],
    ], columns=["paso", "tasa_delta", "monto_delta", "nivel_acumulado"])
    puente["tasa_delta"] = puente["tasa_delta"].round(6)

    # --- Cohortes empiricas desde microdatos (fact_credito grupal) ---
    g = pd.read_sql(
        "SELECT cumplido, dias_mora, monto_originado FROM fact_credito WHERE producto_id=1", con)
    def bucket(d):
        if d <= 0:      return "0_al_corriente"
        if d <= 30:     return "1_mora_1_30"
        if d <= 90:     return "2_mora_31_90"
        return "3_mora_90_mas"
    g["cohorte_mora"] = g["dias_mora"].map(bucket)
    g["cumplimiento"] = np.where(g["cumplido"] == 1, "cumplido", "no_cumplido")
    tot_monto = g["monto_originado"].sum()

    filas = []
    for (cump, coh), sub in g.groupby(["cumplimiento", "cohorte_mora"]):
        n = len(sub)
        monto = sub["monto_originado"].sum()
        w = monto / tot_monto
        bonif = bonif_pts if cump == "cumplido" else 0.0  # solo cumplidos reciben bonificacion
        tasa_efectiva = tn - bonif
        filas.append([cump, coh, n, monto, w, tn, bonif, tasa_efectiva])
    cohortes = pd.DataFrame(filas, columns=[
        "cumplimiento", "cohorte_mora", "n_creditos", "monto_originado", "peso_cartera",
        "tasa_nominal", "bonificacion_pts", "tasa_efectiva"])
    cohortes = cohortes.sort_values(["cumplimiento", "cohorte_mora"]).reset_index(drop=True)

    # yield efectivo ponderado empirico (para contraste con el anclado 33.84%)
    yield_emp = float((cohortes["peso_cartera"] * cohortes["tasa_efectiva"]).sum())
    w_cump_emp = float(g["cumplido"].mean())
    resumen = pd.DataFrame([
        ["yield_nominal",             tn],
        ["yield_efectivo_v61",        P.tasa_grupal_efectiva],
        ["yield_efectivo_empirico",   yield_emp],
        ["pct_cumplido_param_v61",    pct_cump],
        ["pct_cumplido_empirico",     w_cump_emp],
    ], columns=["metrica", "valor"])
    return puente, cohortes, resumen


# ===========================================================================
# MAIN
# ===========================================================================
def main():
    con = sqlite3.connect(DB)
    bases = A._bases_micro(con)
    ens = A.ensambla(A.unidades_producto(), bases)

    with contextlib.redirect_stdout(io.StringIO()):
        casc_b, gate_df, _ = B.main()
        tablas_c, _, _ = Q.main()
    pools = Q.pools_overhead()

    casc = cascada_completa(con, ens, casc_b, tablas_c)
    canal = canal_costo_txn(con, pools)
    puente, cohortes, resumen = yield_grupal(con)
    con.close()

    # --- Salida a b4.db + CSV planos ---
    out = sqlite3.connect(OUT_DB)
    casc.to_sql("b4d_cascada_completa", out, if_exists="replace", index=False)
    canal.to_sql("b4d_canal_costo_txn", out, if_exists="replace", index=False)
    puente.to_sql("b4d_yield_grupal_puente", out, if_exists="replace", index=False)
    cohortes.to_sql("b4d_yield_grupal_cohortes", out, if_exists="replace", index=False)
    resumen.to_sql("b4d_yield_grupal_resumen", out, if_exists="replace", index=False)
    out.close()
    casc.to_csv("data/b4d_cascada_completa.csv", index=False)
    for dim in DIMENSIONES:
        casc[casc.dimension == dim].to_csv(f"data/b4d_cascada_{dim}.csv", index=False)
    canal.to_csv("data/b4d_canal_costo_txn.csv", index=False)
    puente.to_csv("data/b4d_yield_grupal_puente.csv", index=False)
    cohortes.to_csv("data/b4d_yield_grupal_cohortes.csv", index=False)
    resumen.to_csv("data/b4d_yield_grupal_resumen.csv", index=False)

    # --- Consola: verificacion de que la cascada reconstruye la utilidad ---
    pd.reset_option("display.float_format")  # Q.main() deja un formato global /1e6
    def M(x): return f"${x/1e6:,.3f}M"
    print("=" * 82)
    print("B4 (d) VISTAS DE ANALISIS (cero interpretacion)")
    print("=" * 82)

    print("\n--- 1. CASCADA COMPLETA: verificacion suma de componentes = subtotal ---")
    for dim in DIMENSIONES:
        sub = casc[casc.dimension == dim]
        comp = sub[sub.rol == "componente"].groupby("entidad")["monto"].sum()
        util = sub[(sub.rol == "subtotal") & (sub.linea == "utilidad")].set_index("entidad")["monto"]
        # suma de deltas de todos los componentes debe igualar la utilidad de cada entidad
        difs = (comp - util.reindex(comp.index).fillna(0.0)).abs()
        util_total = util.sum()
        print(f"  {dim:10} entidades {len(util):2}  utilidad total {M(util_total)}  "
              f"max|comp-util| {difs.max():.4f}  {'OK' if difs.max() < 0.02 else 'REVISAR'}")

    print("\n--- 2. CANAL: contribucion y costo por transaccion ---")
    show = canal.copy()
    for c in ["ingreso_canal", "directo_variable", "fijo_canal", "costo_total_canal", "contribucion_canal"]:
        show[c] = (show[c] / 1e6).round(3)
    for c in ["costo_por_transaccion", "ingreso_por_transaccion", "contribucion_por_transaccion"]:
        show[c] = show[c].round(3)
    show["num_transacciones"] = show["num_transacciones"].astype(int)
    print(show.to_string(index=False))

    print("\n--- 3. YIELD GRUPAL: puente nominal -> bonificacion -> moratorios -> efectivo ---")
    pv = puente.copy()
    pv["tasa_delta"] = (pv["tasa_delta"] * 100).round(2).astype(str) + "%"
    pv["monto_delta"] = (pv["monto_delta"] / 1e6).round(3)
    pv["nivel_acumulado"] = (pv["nivel_acumulado"] / 1e6).round(3)
    print(pv.to_string(index=False))
    print("\n  Cohortes de cumplimiento (empiricas, microdatos):")
    co = cohortes.copy()
    co["monto_originado"] = (co["monto_originado"] / 1e6).round(2)
    co["peso_cartera"] = (co["peso_cartera"] * 100).round(2)
    co["tasa_efectiva"] = (co["tasa_efectiva"] * 100).round(2)
    co["tasa_nominal"] = (co["tasa_nominal"] * 100).round(0)
    co["bonificacion_pts"] = (co["bonificacion_pts"] * 100).round(0)
    print(co.to_string(index=False))
    print("\n  Resumen yield:")
    rs = resumen.copy(); rs["valor"] = (rs["valor"] * 100).round(2).astype(str) + "%"
    print(rs.to_string(index=False))

    print("\n" + "=" * 82)
    print("B4 (d) VISTAS GENERADAS: data/b4d_*.csv + tablas b4d_* en b4.db")
    print("=" * 82)
    return casc, canal, puente, cohortes, resumen


if __name__ == "__main__":
    main()
