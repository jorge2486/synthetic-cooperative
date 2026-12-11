"""
B4 sub-bloque (c): overhead por drivers y P&L completo hasta utilidad.

Cierra la cascada de (a)+(b):
    contribucion (b)
      - overhead por drivers (dim_driver)          [reparto defendible]
      - capacidad ociosa frontline                 [linea explicita, no repartida]
      - corporativo no asignado                    [linea explicita, no repartida]
    = UTILIDAD ANTES DE IMPUESTOS

Fronteras heredadas (Jorge):
  - La nomina corporativa (80 FTE) entra AQUI por dim_driver, NUNCA en TDABC.
  - Solo se reparte lo que tiene driver DEFENDIBLE. Lo demas queda en lineas
    explicitas honestas: 'capacidad_ociosa', 'corporativo_no_asignado' (funciones
    sin driver: finanzas, operaciones) y el corporativo tesoreria/ALM.
  - Compuerta final: cada dimension suma al P&L v6.1 al centavo en TODAS las
    lineas de la cascada (contribucion, overhead, utilidad).

Drivers (dim_driver, catalogo aprobado; correccion s12 validada por Jorge):
  saldo_cartera     -> riesgos
  num_transacciones -> TI, plataforma app, ATM fijo   (se consumen por uso)
  num_socios        -> core bancario                  (se licencia por socio; s12 B)
  headcount         -> direccion, RH, matriz, back office, gerentes, fijos suc.
  headcount_saldo   -> cumplimiento, auditoria, juridico
  saldo_tesoreria   -> tesoreria/ALM (no repartido: es la unidad corporativa)
  (sin driver)      -> finanzas, operaciones -> corporativo no asignado

Vista de canal: P&L de CONTRIBUCION aparte (asimetria declarada) = ingresos que
ocurren en el canal - directos de canal (b) - fijos de canal (app, ATM, switch).

Totales anclados a v6.1 (pnl_provisional); atribucion por pesos de microdatos B3.
Salida: data/b4.db (tablas b4c_*) + data/b4c_*.csv (no van al vault).
"""
import io, contextlib, sqlite3
import numpy as np
import pandas as pd
import config as C
import b4a_margen_financiero as A

with contextlib.redirect_stdout(io.StringIO()):
    import pnl_provisional as P
    import b4b_riesgo_directos as B

DB = C.DB_PATH
OUT_DB = "data/b4.db"
CENT = 0.01
DIMENSIONES = ["producto", "sucursal", "segmento"]

# ===========================================================================
# 1. POOLS DE OVERHEAD (montos anclados a v6.1) Y SU DRIVER
# ===========================================================================
def pools_overhead():
    """Lista de (nombre, monto, driver). Driver in {saldo_cartera,
    num_transacciones, headcount, headcount_saldo, tesoreria, no_asignado}."""
    corp = {k: P.costo_anual(n, s) for k, (n, s) in P.corp_funciones.items()}
    op = P.opex_np
    pools = [
        # --- corporativo (80 FTE) por dim_driver ---
        ("riesgos",              corp["riesgos (credito/mercado/liquidez)"], "saldo_cartera"),
        ("tecnologia_ti",        corp["tecnologia (TI)"],                    "num_transacciones"),
        ("direccion",            corp["direccion general + adjuntos"],       "headcount"),
        ("recursos_humanos",     corp["recursos humanos"],                   "headcount"),
        ("cumplimiento_pld",     corp["cumplimiento / PLD"],                 "headcount_saldo"),
        ("auditoria",            corp["auditoria interna"],                  "headcount_saldo"),
        ("juridico",             corp["juridico"],                           "headcount_saldo"),
        ("tesoreria_alm",        corp["tesoreria / ALM"],                    "tesoreria"),
        ("finanzas",             corp["finanzas / contabilidad"],            "no_asignado"),
        ("operaciones",          corp["operaciones / procesos"],             "no_asignado"),
        # --- personal branch overhead ---
        ("back_office",          P.pers["back office"],                      "headcount"),
        ("gerentes",             P.pers["gerentes"],                         "headcount"),
        # --- no-personal overhead (excluye directos de (b): seguro/switch/plasticos/corresponsal) ---
        ("renta_sucursales",     op["renta sucursales"],                     "headcount"),
        ("servicios_sucursal",   op["servicios sucursal (luz/agua/internet)"], "headcount"),
        ("seguridad_sucursal",   op["seguridad sucursal"],                   "headcount"),
        ("depreciacion_sucursal", op["depreciacion sucursal"],              "headcount"),
        ("renta_servicios_matriz", op["renta+servicios matriz"],            "headcount"),
        ("depreciacion_corporativa", op["depreciacion corporativa"],        "headcount"),
        ("core_bancario",        op["core bancario ($150/socio/anio)"],      "num_socios"),
        ("plataforma_app",       op["plataforma app"],                       "num_transacciones"),
        ("atm_fijo",             op["ATM fijo (22 ATM x $18k/mes)"],         "num_transacciones"),
    ]
    return pd.DataFrame(pools, columns=["pool", "monto", "driver"])


# ===========================================================================
# 2. BASES DE REPARTO POR DRIVER Y DIMENSION (pesos de microdatos)
# ===========================================================================
def _fmt_series(s, dim):
    s = s.copy()
    s.index = [A._fmt_valor(dim, k) for k in s.index]
    return s


def bases_driver(con, bases, casc):
    """Devuelve dict[(driver, dim)] -> Series de shares (suma 1) por dim_valor.
    Solo drivers repartibles: saldo_cartera, num_transacciones, headcount, headcount_saldo."""
    KEY = {"sucursal": "sucursal_id", "segmento": "seg_relacion"}

    # --- saldo cartera ---
    cart_g = C.VIGENTES_GRUPAL * C.TICKET_GRUPAL
    cart_i = C.VIGENTES_INDIVIDUAL * C.TICKET_INDIVIDUAL
    cart_base = pd.concat([bases["cartera_grupal"], bases["cartera_individual"]], ignore_index=True)

    # --- saldo total (cartera + captacion) para headcount_saldo ---
    tot_base = pd.concat([bases["cartera_grupal"], bases["cartera_individual"],
                          bases["ahorro_vista"], bases["deposito_plazo"]], ignore_index=True)
    vista = P.VISTA; plazo = P.PLAZO

    # --- transacciones (fact_transaccion), mapeo a producto por tipo ---
    txn = pd.read_sql(
        "SELECT t.sucursal_id, t.canal_id, t.tipo_transaccion, t.num_operaciones AS ops, "
        "s.seg_relacion FROM fact_transaccion t JOIN dim_socio s ON t.socio_id=s.socio_id", con)
    PROD_TXN = {"deposito": "ahorro_vista", "retiro": "ahorro_vista", "spei": "ahorro_vista",
                "compra_debito": "tarjeta_debito", "atm_ajeno": "tarjeta_debito"}
    txn["producto"] = txn["tipo_transaccion"].map(PROD_TXN)

    # --- headcount real por sucursal (dim_empleado) ---
    emp = pd.read_sql("SELECT sucursal_id FROM dim_empleado WHERE sucursal_id IS NOT NULL", con)
    hc_suc = emp.groupby("sucursal_id").size().astype(float)
    hc_suc.index = [A._fmt_valor("sucursal", k) for k in hc_suc.index]

    # --- num_socios (presencia por producto; socios por suc/segmento) para core bancario ---
    soc = pd.read_sql("SELECT socio_id, sucursal_id, seg_relacion FROM dim_socio", con)
    def _dcount(q):
        return pd.read_sql(q, con).iloc[0, 0]
    soc_prod = pd.Series({
        "cartera_grupal": _dcount("SELECT COUNT(DISTINCT socio_id) FROM fact_credito WHERE estatus='vigente' AND producto_id=1"),
        "cartera_individual": _dcount("SELECT COUNT(DISTINCT socio_id) FROM fact_credito WHERE estatus='vigente' AND producto_id=2"),
        "ahorro_vista": _dcount("SELECT COUNT(DISTINCT socio_id) FROM dim_cuenta WHERE producto_id=3"),
        "deposito_plazo": _dcount("SELECT COUNT(DISTINCT socio_id) FROM dim_cuenta WHERE producto_id=4"),
        "tarjeta_debito": _dcount("SELECT COUNT(DISTINCT socio_id) FROM fact_transaccion WHERE tipo_transaccion='compra_debito'"),
    }).astype(float)

    out = {}

    def norm(s):
        s = s[s > 0]
        return s / s.sum() if s.sum() > 0 else s

    for dim in DIMENSIONES:
        if dim == "producto":
            out[("saldo_cartera", dim)] = norm(pd.Series({"cartera_grupal": cart_g, "cartera_individual": cart_i}))
            out[("num_transacciones", dim)] = norm(txn.groupby("producto")["ops"].sum())
            out[("num_socios", dim)] = norm(soc_prod)
            # headcount producto = despliegue de labor frontline (directo_tdabc de (b))
            hc = casc["producto"]["directo_tdabc"].copy()
            out[("headcount", dim)] = norm(hc)
            saldo = pd.Series({"cartera_grupal": cart_g, "cartera_individual": cart_i,
                               "ahorro_vista": vista, "deposito_plazo": plazo})
        else:
            key = KEY[dim]
            out[("saldo_cartera", dim)] = norm(_fmt_series(A._shares(cart_base, key), dim))
            out[("num_transacciones", dim)] = norm(_fmt_series(txn.groupby(key)["ops"].sum(), dim))
            out[("num_socios", dim)] = norm(_fmt_series(soc.groupby(key).size().astype(float), dim))
            if dim == "sucursal":
                out[("headcount", dim)] = norm(hc_suc)
            else:
                out[("headcount", dim)] = norm(casc["segmento"]["directo_tdabc"].copy())
            saldo = _fmt_series(A._shares(tot_base, key), dim)
        # headcount_saldo = mezcla 50/50 de shares de headcount y de saldo total
        hc_sh = out[("headcount", dim)]
        sal_sh = norm(saldo)
        idx = sorted(set(hc_sh.index) | set(sal_sh.index))
        blend = 0.5 * hc_sh.reindex(idx).fillna(0.0) + 0.5 * sal_sh.reindex(idx).fillna(0.0)
        out[("headcount_saldo", dim)] = norm(blend)
    return out


# ===========================================================================
# 3. REPARTO Y CASCADA HASTA UTILIDAD
# ===========================================================================
def cascada_utilidad(dim, casc, pools, bd):
    """DataFrame por dim_valor: contribucion, overhead_drivers, no_repartido, utilidad."""
    contrib = casc[dim]["contribucion"].copy()

    # overhead distribuido por drivers
    ovh = pd.Series(0.0, index=contrib.index)
    detalle = {}  # driver -> Series
    for driver in ["saldo_cartera", "num_transacciones", "num_socios", "headcount", "headcount_saldo"]:
        monto = pools[pools.driver == driver]["monto"].sum()
        sh = bd[(driver, dim)]
        alloc = (sh * monto).reindex(contrib.index).fillna(0.0)
        detalle[driver] = alloc
        ovh = ovh + alloc

    # lineas no repartidas (explicitas); la ociosa se anexa en main() desde el gate
    tesoreria_ovh = pools[pools.driver == "tesoreria"]["monto"].sum()
    no_asignado = pools[pools.driver == "no_asignado"]["monto"].sum()

    t = pd.DataFrame(index=contrib.index)
    t["contribucion"] = contrib
    for driver, alloc in detalle.items():
        t[f"ovh_{driver}"] = alloc
    t["overhead_drivers"] = ovh
    t["no_repartido"] = 0.0
    t["utilidad"] = t["contribucion"] - t["overhead_drivers"]
    return t, tesoreria_ovh, no_asignado


def main():
    con = sqlite3.connect(DB)
    bases = A._bases_micro(con)

    # Contribucion por dimension (de (b)); gate para capacidad ociosa
    with contextlib.redirect_stdout(io.StringIO()):
        casc_b, gate_df, _ = B.main()
    ociosa_total = gate_df["ociosa"].sum()

    pools = pools_overhead()
    bd = bases_driver(con, bases, casc_b)

    # --- Cascada hasta utilidad por dimension ---
    tablas = {}
    tesoreria_ovh = no_asignado = 0.0
    for dim in DIMENSIONES:
        t, tesoreria_ovh, no_asignado = cascada_utilidad(dim, casc_b, pools, bd)
        # Anexar lineas explicitas no repartidas como filas propias
        extra = pd.DataFrame(index=["capacidad_ociosa_frontline", "corporativo_no_asignado"])
        for col in t.columns:
            extra[col] = 0.0
        extra.loc["capacidad_ociosa_frontline", "no_repartido"] = ociosa_total
        extra.loc["capacidad_ociosa_frontline", "utilidad"] = -ociosa_total
        extra.loc["corporativo_no_asignado", "no_repartido"] = tesoreria_ovh + no_asignado
        extra.loc["corporativo_no_asignado", "utilidad"] = -(tesoreria_ovh + no_asignado)
        t = pd.concat([t, extra])
        tablas[dim] = t.sort_values("utilidad", ascending=False)

    # --- Vista de canal: P&L de contribucion ---
    canal = canal_contribucion(con, pools)
    con.close()

    # --- Conciliacion vs v6.1 ---
    obj_util = P.utilidad_antes_impuestos
    obj_overhead = P.opex_total - (P.pers["asesores grupal"] + P.pers["asesores individual"] + P.pers["cajeros"]) \
        - (P.opex_np["seguro saldo deudor"] + P.opex_np["switch debito"]
           + P.opex_np["plasticos (reposicion 20%)"] + P.opex_np["corresponsal (txn)"])
    rec = []
    for dim in DIMENSIONES:
        t = tablas[dim]
        util = t["utilidad"].sum()
        ovh = t["overhead_drivers"].sum() + t["no_repartido"].sum()
        rec.append((dim, util, ovh, abs(util - obj_util) < CENT,
                    abs(ovh - (obj_overhead + ociosa_total)) < CENT))
    rec = pd.DataFrame(rec, columns=["dimension", "utilidad", "overhead_total", "util_ok", "ovh_ok"])

    # --- Salida ---
    out = sqlite3.connect(OUT_DB)
    for dim in DIMENSIONES:
        tablas[dim].reset_index().rename(columns={"index": "dim_valor"}) \
            .to_sql(f"b4c_pnl_{dim}", out, if_exists="replace", index=False)
    pools.to_sql("b4c_pools_overhead", out, if_exists="replace", index=False)
    canal.to_sql("b4c_canal_contribucion", out, if_exists="replace", index=False)
    rec.to_sql("b4c_conciliacion", out, if_exists="replace", index=False)
    out.close()
    for dim in DIMENSIONES:
        tablas[dim].to_csv(f"data/b4c_pnl_{dim}.csv")
    canal.to_csv("data/b4c_canal_contribucion.csv", index=False)

    # --- Consola ---
    def M(x): return f"${x/1e6:,.3f}M"
    pd.set_option("display.float_format", lambda x: f"{x/1e6:,.3f}")
    print("=" * 82)
    print("B4 (c) OVERHEAD POR DRIVERS Y P&L COMPLETO HASTA UTILIDAD")
    print("=" * 82)

    print("\n--- POOLS DE OVERHEAD POR DRIVER (millones) ---")
    resumen = pools.groupby("driver")["monto"].sum().sort_values(ascending=False)
    for d, v in resumen.items():
        print(f"  {d:20} {M(v)}")
    print(f"  {'TOTAL overhead':20} {M(pools['monto'].sum())}")
    print(f"  (+ capacidad ociosa frontline no repartida {M(ociosa_total)})")

    print("\n--- CONCILIACION vs v6.1 ---")
    print(f"  utilidad objetivo {M(obj_util)} | overhead+ociosa objetivo {M(obj_overhead + ociosa_total)}")
    for _, r in rec.iterrows():
        f1 = "OK" if r["util_ok"] else "FALLA"; f2 = "OK" if r["ovh_ok"] else "FALLA"
        print(f"  [{f1}/{f2}] {r['dimension']:10} utilidad {M(r['utilidad'])}  overhead {M(r['overhead_total'])}")

    for dim in DIMENSIONES:
        cols = ["contribucion", "ovh_saldo_cartera", "ovh_num_transacciones", "ovh_num_socios",
                "ovh_headcount", "ovh_headcount_saldo", "overhead_drivers", "no_repartido", "utilidad"]
        print(f"\n--- P&L HASTA UTILIDAD POR {dim.upper()} (millones) ---")
        print(tablas[dim][cols].to_string())

    print("\n--- VISTA DE CANAL: P&L DE CONTRIBUCION (millones, asimetria declarada) ---")
    print(canal.to_string(index=False))

    ok = bool(rec["util_ok"].all() and rec["ovh_ok"].all())
    print("\n" + "=" * 82)
    print(f"RESULTADO: {'DIMENSIONES CUADRAN A UTILIDAD v6.1 AL CENTAVO' if ok else 'REVISAR'}")
    print("=" * 82)
    return tablas, canal, rec


# ===========================================================================
# 4. VISTA DE CANAL (P&L de contribucion)
# ===========================================================================
def canal_contribucion(con, pools):
    """Ingresos que ocurren en el canal - directos de canal (b) - fijos de canal (c)."""
    INV = {1: "sucursal", 2: "corresponsal", 3: "app", 4: "atm", -1: "compra_debito_pos"}

    # Ingresos por canal
    interchange = P.ingreso_interchange       # tarjeta debito: canales de uso (-1,3,4)
    servicios = P.ingreso_servicios           # SPEI + ATM ajeno
    com_txn = P.com_transaccionales           # comisiones transaccionales

    tx = pd.read_sql("SELECT canal_id, tipo_transaccion, SUM(num_operaciones) ops, "
                     "SUM(comision_ingreso) com FROM fact_transaccion GROUP BY canal_id, tipo_transaccion", con)

    # interchange por canales de compra debito (-1 POS, 3 app, 4 atm) por ops de compra
    deb = tx[tx.tipo_transaccion == "compra_debito"].groupby("canal_id")["ops"].sum()
    deb_w = deb / deb.sum()
    # servicios: SPEI (canal 1,3) + ATM ajeno (canal 4) por ops reales
    serv = tx[tx.tipo_transaccion.isin(["spei", "atm_ajeno"])].groupby("canal_id")["ops"].sum()
    serv_w = serv / serv.sum()
    # comisiones transaccionales: por ops totales del canal
    tot_ops = tx.groupby("canal_id")["ops"].sum()
    com_w = tot_ops / tot_ops.sum()

    canales = sorted(set(deb_w.index) | set(serv_w.index) | set(com_w.index))
    filas = []
    for cid in canales:
        nombre = INV.get(int(cid), f"canal_{int(cid)}")
        ing = (interchange * deb_w.get(cid, 0.0) + servicios * serv_w.get(cid, 0.0)
               + com_txn * com_w.get(cid, 0.0))
        filas.append([nombre, int(cid), ing])
    cv = pd.DataFrame(filas, columns=["canal", "canal_id", "ingreso_canal"])

    # Costos directos de canal (b): switch+plasticos por canal debito; corresponsal
    switch = P.opex_np["switch debito"]; plasticos = P.opex_np["plasticos (reposicion 20%)"]
    corresponsal = P.opex_np["corresponsal (txn)"]
    cv["directo_variable"] = 0.0
    for cid, w in deb_w.items():
        cv.loc[cv.canal_id == int(cid), "directo_variable"] += (switch + plasticos) * w
    cv.loc[cv.canal == "corresponsal", "directo_variable"] += corresponsal

    # Fijos de canal (c): plataforma app -> app; ATM fijo -> atm
    cv["fijo_canal"] = 0.0
    cv.loc[cv.canal == "app", "fijo_canal"] += P.opex_np["plataforma app"]
    cv.loc[cv.canal == "atm", "fijo_canal"] += P.opex_np["ATM fijo (22 ATM x $18k/mes)"]

    cv["contribucion_canal"] = cv["ingreso_canal"] - cv["directo_variable"] - cv["fijo_canal"]
    return cv.sort_values("contribucion_canal", ascending=False)


if __name__ == "__main__":
    main()
