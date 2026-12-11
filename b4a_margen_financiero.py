"""
B4 sub-bloque (a): motor FTP y margen financiero por dimension.

Arquitectura (validada con Jorge):
  - TOTALES de cada linea vienen del contrato v6.1 cerrado (pnl_provisional, que
    lee config). Garantiza conciliacion al centavo.
  - ATRIBUCION dimensional viene de pesos normalizados de microdatos validados en
    B3 (fact_credito, dim_cuenta, fact_transaccion, dim_socio). Usar pesos (no
    niveles) evita el gap de tolerancia del 2% -> la suma de cualquier dimension
    iguala v6.1 al centavo.

Cascada B4 (regla 3, margen siempre calculado):
    ingreso financiero + comisiones - FTP = MARGEN FINANCIERO

Pool FTP unico, tasa dual (config, calibrado B4):
    FTP activo  = 8,40% (cargo a cartera y tesoreria)
    FTP pasivo  = 7,90% (credito a captacion)
    El diferencial del pool (resultado ALM) es LINEA DE CONCILIACION EXPLICITA,
    no repartida a ninguna dimension.

Dimensiones del margen financiero: producto, sucursal, segmento.
Canal NO se reparte aqui (el margen financiero no ocurre en canales); la vista
de canal se construye como P&L de contribucion en (b)/(c).
Salida: tablas limpias en data/b4.db + CSV en data/b4a_*.csv.
"""
import io, contextlib, sqlite3
import numpy as np
import pandas as pd
import config as C

# Contrato v6.1 como fuente de TOTALES (lee config; stdout suprimido).
with contextlib.redirect_stdout(io.StringIO()):
    import pnl_provisional as P

DB = "data/coop.db"
OUT_DB = "data/b4.db"
CENT = 0.01

CANAL_ID = {"sucursal": 1, "corresponsal": 2, "app": 3, "atm": 4}

# ---------------------------------------------------------------------------
# 1. MARGEN FINANCIERO POR UNIDAD-PRODUCTO (totales anclados a v6.1 + FTP config)
# ---------------------------------------------------------------------------
def unidades_producto():
    """Una fila por unidad de negocio con la cascada margen financiero desglosada.
    Componentes aditivos: ingreso_intereses + comisiones + costo_captacion + ftp = margen.
    """
    FA, FP = C.FTP_ACTIVO, C.FTP_PASIVO
    cart_g = C.VIGENTES_GRUPAL * C.TICKET_GRUPAL
    cart_i = C.VIGENTES_INDIVIDUAL * C.TICKET_INDIVIDUAL
    tes = C.TESORERIA_TOTAL
    vista, plazo = P.VISTA, P.PLAZO
    capital, externo = P.CAPITAL, P.EXTERNO

    filas = []
    def add(unidad, producto_id, tipo, saldo, ing, com, costo, ftp):
        filas.append(dict(unidad=unidad, producto_id=producto_id, tipo=tipo,
                          saldo=saldo, ingreso_intereses=ing, comisiones=com,
                          costo_captacion=costo, ftp=ftp,
                          margen_financiero=ing + com + costo + ftp))

    # --- Activo: cartera (ingreso efectivo, comision apertura, cargo FTP activo) ---
    add("cartera_grupal", 1, "activo", cart_g,
        P.ing_fin_grupal, P.com_apertura_grupal, 0.0, -cart_g * FA)
    add("cartera_individual", 2, "activo", cart_i,
        P.ing_fin_indiv, P.com_apertura_indiv, 0.0, -cart_i * FA)

    # --- Activo: tesoreria/ALM (rendimiento inversiones, cargo FTP activo) ---
    add("tesoreria", None, "activo_tesoreria", tes,
        P.ing_tesoreria, 0.0, 0.0, -tes * FA)

    # --- Pasivo: captacion (credito FTP pasivo, costo real + FOCOOP, comisiones servicio) ---
    add("ahorro_vista", 3, "pasivo", vista,
        0.0, P.com_transaccionales + P.ingreso_servicios,
        -(vista * C.R_VISTA + vista * C.FOCOOP_RATE), vista * FP)
    add("deposito_plazo", 4, "pasivo", plazo,
        0.0, 0.0,
        -(plazo * C.R_PLAZO + plazo * C.FOCOOP_RATE), plazo * FP)

    # --- Servicio: tarjeta debito (interchange) ---
    add("tarjeta_debito", 5, "servicio", 0.0,
        0.0, P.ingreso_interchange, 0.0, 0.0)

    df = pd.DataFrame(filas)

    # --- ALM residual: linea de conciliacion explicita, NO repartida ---
    # Costo real del fondeo estructural (capital + externo) + resultado neto del
    # pool FTP (cargos a activos - creditos a pasivos). Por construccion cierra a v6.1.
    objetivo = P.ing_operativo_bruto
    alm = objetivo - df["margen_financiero"].sum()
    ftp_pool_neto = FA * (cart_g + cart_i + tes) - FP * (vista + plazo)
    costo_estructural = -(capital * C.R_CAPITAL + externo * C.R_EXTERNO)
    df = pd.concat([df, pd.DataFrame([dict(
        unidad="alm_pool_residual", producto_id=None, tipo="conciliacion",
        saldo=0.0, ingreso_intereses=0.0, comisiones=0.0,
        costo_captacion=costo_estructural, ftp=ftp_pool_neto,
        margen_financiero=alm)])], ignore_index=True)

    # Verificacion interna: descomposicion == residual
    assert abs((costo_estructural + ftp_pool_neto) - alm) < CENT, "ALM no cuadra"
    return df


# ---------------------------------------------------------------------------
# 2. PESOS DIMENSIONALES DESDE MICRODATOS
# ---------------------------------------------------------------------------
def _bases_micro(con):
    """Base micro por unidad con llaves [sucursal_id, seg_relacion, canal_id, peso]."""
    socio = pd.read_sql("SELECT socio_id, seg_relacion, canal_preferido FROM dim_socio", con)
    socio["canal_id"] = socio["canal_preferido"].map(CANAL_ID)

    # Cartera vigente (grupal / individual)
    cred = pd.read_sql(
        "SELECT socio_id, producto_id, sucursal_id, saldo_insoluto "
        "FROM fact_credito WHERE estatus='vigente'", con)
    cred = cred.merge(socio[["socio_id", "seg_relacion", "canal_id"]], on="socio_id", how="left")

    # Captacion (vista / plazo)
    cta = pd.read_sql(
        "SELECT socio_id, producto_id, sucursal_id, saldo_actual FROM dim_cuenta", con)
    cta = cta.merge(socio[["socio_id", "seg_relacion", "canal_id"]], on="socio_id", how="left")

    # Transaccional (para tarjeta debito): canal natural
    txn = pd.read_sql(
        "SELECT socio_id, sucursal_id, canal_id, comision_ingreso FROM fact_transaccion", con)
    txn = txn.merge(socio[["socio_id", "seg_relacion"]], on="socio_id", how="left")

    bases = {}
    for pid, nm in [(1, "cartera_grupal"), (2, "cartera_individual")]:
        b = cred[cred.producto_id == pid][["sucursal_id", "seg_relacion", "canal_id", "saldo_insoluto"]].copy()
        b = b.rename(columns={"saldo_insoluto": "peso"})
        bases[nm] = b
    for pid, nm in [(3, "ahorro_vista"), (4, "deposito_plazo")]:
        b = cta[cta.producto_id == pid][["sucursal_id", "seg_relacion", "canal_id", "saldo_actual"]].copy()
        b = b.rename(columns={"saldo_actual": "peso"})
        bases[nm] = b
    # tarjeta debito: peso = comision transaccional (canal natural incl. sentinel -1 POS)
    b = txn[["sucursal_id", "seg_relacion", "canal_id", "comision_ingreso"]].copy()
    b = b.rename(columns={"comision_ingreso": "peso"})
    bases["tarjeta_debito"] = b
    return bases


def _shares(base, dim_col):
    """Participaciones normalizadas de una unidad por la dimension dada.
    VACIO no es cero implicito: filas sin llave van a 'sin_asignar' explicito."""
    b = base.copy()
    b[dim_col] = b[dim_col].where(b[dim_col].notna(), other="sin_asignar")
    g = b.groupby(dim_col)["peso"].sum()
    tot = g.sum()
    if tot <= 0:
        return pd.Series(dtype=float)
    return g / tot


# ---------------------------------------------------------------------------
# 3. ENSAMBLE: tabla larga (dim_tipo, dim_valor, unidad, componente, monto)
# ---------------------------------------------------------------------------
COMPONENTES = ["ingreso_intereses", "comisiones", "costo_captacion", "ftp", "margen_financiero"]
# Unidades no distribuibles: viven en 'corporativo' para sucursal/segmento.
NO_DISTRIBUIBLE = {"tesoreria", "alm_pool_residual"}
# CANAL NO se reparte en margen financiero (correccion de arquitectura, Jorge):
# el margen financiero no ocurre en canales; canal_preferido crea un espejismo
# dimensional. La vista de canal se construye aparte como P&L de contribucion
# (ingresos que si ocurren en el canal - costos directos de canal) en (b)/(c).
DIM_KEY = {"sucursal": "sucursal_id", "segmento": "seg_relacion"}
DIMENSIONES = ["producto", "sucursal", "segmento"]


def ensambla(uni, bases):
    filas = []

    # --- Vista PRODUCTO: natural, una fila por unidad ---
    for _, r in uni.iterrows():
        for comp in COMPONENTES:
            filas.append(("producto", r["unidad"], r["unidad"], comp, r[comp]))

    # --- Vistas SUCURSAL / SEGMENTO / CANAL: reparto por pesos micro ---
    for dim, key in DIM_KEY.items():
        for _, r in uni.iterrows():
            u = r["unidad"]
            if u in NO_DISTRIBUIBLE:
                # linea de conciliacion / tesoreria: corporativo, no repartida
                for comp in COMPONENTES:
                    filas.append((dim, "corporativo", u, comp, r[comp]))
                continue
            sh = _shares(bases[u], key)
            if sh.empty:
                for comp in COMPONENTES:
                    filas.append((dim, "sin_asignar", u, comp, r[comp]))
                continue
            for val, w in sh.items():
                etiqueta = _fmt_valor(dim, val)
                for comp in COMPONENTES:
                    filas.append((dim, etiqueta, u, comp, r[comp] * w))

    long = pd.DataFrame(filas, columns=["dim_tipo", "dim_valor", "unidad", "componente", "monto"])
    return long


def _fmt_valor(dim, val):
    if val == "sin_asignar":
        return "sin_asignar"
    if dim == "sucursal":
        return f"suc_{int(val):02d}"
    if dim == "canal":
        inv = {v: k for k, v in CANAL_ID.items()}
        return inv.get(int(val), f"canal_{int(val)}") if str(val).lstrip("-").isdigit() else str(val)
    return str(val)


# ---------------------------------------------------------------------------
# 4. CONCILIACION
# ---------------------------------------------------------------------------
def concilia(long, uni):
    objetivo = P.ing_operativo_bruto
    total_prod = uni["margen_financiero"].sum()
    checks = []
    for dim in DIMENSIONES:
        s = long[(long.dim_tipo == dim) & (long.componente == "margen_financiero")]["monto"].sum()
        checks.append((dim, s, s - objetivo, abs(s - objetivo) < CENT))
    rec = pd.DataFrame(checks, columns=["dimension", "margen_financiero", "dif_vs_v61", "cuadra"])
    return rec, objetivo, total_prod


# ---------------------------------------------------------------------------
# 5. MAIN
# ---------------------------------------------------------------------------
def main():
    con = sqlite3.connect(DB)
    uni = unidades_producto()
    bases = _bases_micro(con)
    con.close()

    long = ensambla(uni, bases)
    rec, objetivo, total_prod = concilia(long, uni)

    # Pivotes por dimension (margen y componentes)
    pivotes = {}
    for dim in DIMENSIONES:
        sub = long[long.dim_tipo == dim]
        piv = sub.pivot_table(index="dim_valor", columns="componente",
                              values="monto", aggfunc="sum", fill_value=0.0)
        piv = piv[COMPONENTES]
        piv = piv.sort_values("margen_financiero", ascending=False)
        pivotes[dim] = piv

    # --- Salida: SQLite + CSV ---
    out = sqlite3.connect(OUT_DB)
    uni.to_sql("b4a_unidades_producto", out, if_exists="replace", index=False)
    long.to_sql("b4a_margen_largo", out, if_exists="replace", index=False)
    rec.to_sql("b4a_conciliacion", out, if_exists="replace", index=False)
    out.close()
    uni.to_csv("data/b4a_unidades_producto.csv", index=False)
    long.to_csv("data/b4a_margen_largo.csv", index=False)

    # --- Consola ---
    def M(x): return f"${x/1e6:,.3f}M"
    pd.set_option("display.float_format", lambda x: f"{x/1e6:,.3f}")
    print("=" * 72)
    print("B4 (a) MARGEN FINANCIERO POR DIMENSION  (pool FTP unico, tasa dual)")
    print(f"FTP activo {C.FTP_ACTIVO:.2%} | FTP pasivo {C.FTP_PASIVO:.2%} | WACF {C.WACF:.3%} | margen ALM {C.MARGEN_ALM:.2%}")
    print("=" * 72)
    print("\n--- UNIDADES-PRODUCTO (cascada, millones) ---")
    print(uni.set_index("unidad")[["saldo"] + COMPONENTES].to_string())
    print("\n--- CONCILIACION: suma de cada dimension vs v6.1 ing_operativo_bruto ---")
    print(f"objetivo (v6.1 ing_operativo_bruto) = {M(objetivo)}")
    for _, r in rec.iterrows():
        flag = "OK" if r["cuadra"] else "FALLA"
        print(f"  [{flag}] {r['dimension']:10} margen {M(r['margen_financiero'])}  dif {r['dif_vs_v61']:+.6f}")
    for dim in ["sucursal", "segmento"]:
        print(f"\n--- MARGEN FINANCIERO POR {dim.upper()} (millones) ---")
        print(pivotes[dim].to_string())
    print("\n[nota] canal NO se reparte en margen financiero: se construye como")
    print("       P&L de contribucion en sub-bloques (b)/(c).")

    ok = bool(rec["cuadra"].all())
    print("\n" + ("=" * 72))
    print(f"RESULTADO: {'TODAS LAS DIMENSIONES CUADRAN AL CENTAVO' if ok else 'HAY DIFERENCIAS'}")
    print("=" * 72)
    return uni, long, rec, pivotes


if __name__ == "__main__":
    main()
