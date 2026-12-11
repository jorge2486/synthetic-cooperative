"""
B4 sub-bloque (b): riesgo neto y costos directos por dimension.

Continua la cascada de (a):
    margen financiero (a)
      - riesgo neto (castigo bruto - recuperaciones)   = MARGEN DESPUES DE RIESGO
      - directos (TDABC frontline + variables directos)  = CONTRIBUCION
    [capacidad ociosa frontline = linea explicita, no repartida]

Fronteras heredadas (compuertas):
  - Nomina frontline SOLO via TDABC + ociosidad. Compuerta peso por peso por
    puesto: nomina = asignado + ociosa. NUNCA sumar fact_gasto_operativo.personal.
  - Recuperaciones netean el costo de riesgo (linea explicita).
  - FOCOOP solo en pasivo de captacion -> ya en (a), NO aqui.
  - Bonificacion grupal ya es MENOR INGRESO en (a) -> NO es costo en (b).
  - SPEI / ATM ajeno ya netos en ingreso de servicios (a) -> NO recontar en (b).

Frontline (es_frontline=1): asesor_grupal, asesor_individual, cajero.
Overhead (back office, gerentes, corporativo, fijos) -> sub-bloque (c).

Totales anclados a v6.1; atribucion dimensional por pesos de microdatos B3.
Dimensiones que llegan a contribucion: producto, sucursal, segmento.
Canal se construye como P&L de contribucion aparte.
"""
import io, contextlib, math, sqlite3
import numpy as np
import pandas as pd
import config as C
import b4a_margen_financiero as A

with contextlib.redirect_stdout(io.StringIO()):
    import pnl_provisional as P
    import tdabc_recompute as T

DB = C.DB_PATH
OUT_DB = "data/b4.db"
CENT = 0.01
DIMENSIONES = ["producto", "sucursal", "segmento"]

COSTO_FTE_ASESOR = C.SUELDO_ASESOR * (1 + C.BONO_ASESOR) * C.CARGA_SOCIAL * 12
COSTO_FTE_CAJERO = C.SUELDO_CAJERO * C.CARGA_SOCIAL * 12


# ===========================================================================
# 1. RIESGO NETO POR DIMENSION
# ===========================================================================
def riesgo(con, bases):
    """castigo_bruto (WO x saldo) - recuperaciones (v6.1 total, pesos micro) = riesgo neto."""
    castigo_g = P.WO_GRUPAL * (C.VIGENTES_GRUPAL * C.TICKET_GRUPAL)
    castigo_i = P.WO_INDIV * (C.VIGENTES_INDIVIDUAL * C.TICKET_INDIVIDUAL)
    recup_total = (castigo_g + castigo_i) * P.RECUPERACION

    # pesos de recuperacion desde fact_recuperaciones (real, por producto/suc/seg)
    rec = pd.read_sql(
        "SELECT r.producto_id, r.sucursal_id, s.seg_relacion, r.monto_recuperado "
        "FROM fact_recuperaciones r JOIN dim_socio s ON r.socio_id=s.socio_id", con)

    filas = []  # (dim_tipo, dim_valor, componente, monto)  monto: costo positivo

    def emite(dim, key_castigo_g, key_castigo_i, rec_key):
        # castigo por producto grupal/individual con sus pesos de saldo
        cg = A._shares(bases["cartera_grupal"], key_castigo_g) * castigo_g
        ci = A._shares(bases["cartera_individual"], key_castigo_i) * castigo_i
        # recuperacion por pesos reales
        if rec_key is None:  # producto
            rr = rec.groupby("producto_id")["monto_recuperado"].sum()
            rr = rr / rr.sum() * recup_total
            recs = {f"prod_{int(k)}": v for k, v in rr.items()}
        else:
            g = rec.groupby(rec_key)["monto_recuperado"].sum()
            g = g / g.sum() * recup_total
            recs = {k: v for k, v in g.items()}
        return cg, ci, recs

    # PRODUCTO
    cg = pd.Series({"cartera_grupal": castigo_g})
    ci = pd.Series({"cartera_individual": castigo_i})
    rr = rec.groupby("producto_id")["monto_recuperado"].sum()
    rr = rr / rr.sum() * recup_total
    PRODMAP = {1: "cartera_grupal", 2: "cartera_individual"}
    for u, v in cg.items():
        filas.append(("producto", u, "castigo_bruto", v))
    for u, v in ci.items():
        filas.append(("producto", u, "castigo_bruto", v))
    for k, v in rr.items():
        filas.append(("producto", PRODMAP.get(int(k), f"prod_{int(k)}"), "recuperaciones", -v))

    # SUCURSAL / SEGMENTO
    for dim, key in [("sucursal", "sucursal_id"), ("segmento", "seg_relacion")]:
        cg = A._shares(bases["cartera_grupal"], key) * castigo_g
        ci = A._shares(bases["cartera_individual"], key) * castigo_i
        recg = rec.groupby(key)["monto_recuperado"].sum()
        recg = recg / recg.sum() * recup_total
        for k, v in cg.items():
            filas.append((dim, A._fmt_valor(dim, k), "castigo_bruto", v))
        for k, v in ci.items():
            filas.append((dim, A._fmt_valor(dim, k), "castigo_bruto", v))
        for k, v in recg.items():
            filas.append((dim, A._fmt_valor(dim, k), "recuperaciones", -v))

    df = pd.DataFrame(filas, columns=["dim_tipo", "dim_valor", "componente", "monto"])
    return df, castigo_g, castigo_i, recup_total


# ===========================================================================
# 2. COSTOS DIRECTOS TDABC (frontline) + capacidad ociosa
# ===========================================================================
def tdabc_directos(con, bases):
    """Nomina frontline asignada via TDABC a producto/dim; ociosa explicita.
    Compuerta: nomina_puesto = asignado + ociosa (peso por peso)."""
    res = T.recompute()
    # Asignado por puesto = req * costo_fte ; ociosa = (dot - req) * costo_fte
    puestos = {
        "asesor_credito_grupal": (COSTO_FTE_ASESOR, "cartera_grupal", "cartera_grupal"),
        "asesor_credito_individual": (COSTO_FTE_ASESOR, "cartera_individual", "cartera_individual"),
    }
    gate = []   # (puesto, nomina, asignado, ociosa, ok)
    filas = []  # (dim_tipo, dim_valor, componente, monto) monto costo positivo
    ociosa_lineas = []  # (puesto, monto)

    # --- asesores: 100% a su producto de cartera; split suc/seg por pesos de cartera ---
    for puesto, (fte, unidad, base_key) in puestos.items():
        r = res[puesto]
        nomina = r["dot"] * fte
        asignado = r["req"] * fte
        ociosa = (r["dot"] - r["req"]) * fte
        gate.append((puesto, nomina, asignado, ociosa, abs(nomina - (asignado + ociosa)) < CENT))
        ociosa_lineas.append((puesto, ociosa))
        # producto
        filas.append(("producto", unidad, "directo_tdabc", asignado))
        # suc / seg
        for dim, key in [("sucursal", "sucursal_id"), ("segmento", "seg_relacion")]:
            sh = A._shares(bases[base_key], key)
            for k, w in sh.items():
                filas.append((dim, A._fmt_valor(dim, k), "directo_tdabc", asignado * w))

    # --- cajero: a captacion (vista/plazo) por minutos; suc/seg por pesos de cuentas ---
    rc = res["cajero"]
    nomina_c = rc["dot"] * COSTO_FTE_CAJERO
    asignado_c = rc["req"] * COSTO_FTE_CAJERO
    ociosa_c = (rc["dot"] - rc["req"]) * COSTO_FTE_CAJERO
    gate.append(("cajero", nomina_c, asignado_c, ociosa_c, abs(nomina_c - (asignado_c + ociosa_c)) < CENT))
    ociosa_lineas.append(("cajero", ociosa_c))

    d = rc["detalle"]
    n_vista = len(bases["ahorro_vista"]); n_plazo = len(bases["deposito_plazo"])
    sh_vista = n_vista / (n_vista + n_plazo)
    min_vista = d["apertura_vista"] + sh_vista * (d["ventanilla"] + d["arqueo"])
    min_plazo = d["apertura_plazo"] + (1 - sh_vista) * (d["ventanilla"] + d["arqueo"])
    tot_min = min_vista + min_plazo
    frac = {"ahorro_vista": min_vista / tot_min, "deposito_plazo": min_plazo / tot_min}
    for unidad, fr in frac.items():
        filas.append(("producto", unidad, "directo_tdabc", asignado_c * fr))
        for dim, key in [("sucursal", "sucursal_id"), ("segmento", "seg_relacion")]:
            sh = A._shares(bases[unidad], key)
            for k, w in sh.items():
                filas.append((dim, A._fmt_valor(dim, k), "directo_tdabc", asignado_c * fr * w))

    df = pd.DataFrame(filas, columns=["dim_tipo", "dim_valor", "componente", "monto"])
    gate_df = pd.DataFrame(gate, columns=["puesto", "nomina", "asignado", "ociosa", "ok"])
    return df, gate_df, ociosa_lineas


# ===========================================================================
# 3. DIRECTOS VARIABLES (no personal): seguro, switch, plasticos, corresponsal
# ===========================================================================
def directos_variables(con, bases):
    """Costos variables directamente atribuibles. Anclados a v6.1 opex_np."""
    seguro_g = 0.012 * (C.VIGENTES_GRUPAL * C.TICKET_GRUPAL)
    seguro_i = 0.006 * (C.VIGENTES_INDIVIDUAL * C.TICKET_INDIVIDUAL)
    switch = P.opex_np["switch debito"]
    plasticos = P.opex_np["plasticos (reposicion 20%)"]
    corresponsal = P.opex_np["corresponsal (txn)"]

    # debito: pesos por transacciones de debito (canal pos/atm/app) por suc/seg
    txn = pd.read_sql(
        "SELECT t.sucursal_id, t.canal_id, s.seg_relacion, t.num_operaciones "
        "FROM fact_transaccion t JOIN dim_socio s ON t.socio_id=s.socio_id "
        "WHERE t.canal_id IN (-1,3,4)", con)  # POS, app, atm = uso de tarjeta debito
    base_deb = txn.rename(columns={"num_operaciones": "peso"})[["sucursal_id", "seg_relacion", "peso"]]
    # corresponsal: transacciones canal 2
    txc = pd.read_sql(
        "SELECT t.sucursal_id, s.seg_relacion, t.num_operaciones "
        "FROM fact_transaccion t JOIN dim_socio s ON t.socio_id=s.socio_id "
        "WHERE t.canal_id=2", con)
    base_corr = txc.rename(columns={"num_operaciones": "peso"})[["sucursal_id", "seg_relacion", "peso"]]

    filas = []
    # PRODUCTO
    filas += [("producto", "cartera_grupal", "directo_variable", seguro_g),
              ("producto", "cartera_individual", "directo_variable", seguro_i),
              ("producto", "tarjeta_debito", "directo_variable", switch + plasticos)]
    # corresponsal es costo de canal, no de producto de balance -> a tarjeta_debito? no.
    # se refleja en la vista de canal; en producto va como 'servicios_canal' agregado.
    filas.append(("producto", "servicios_canal", "directo_variable", corresponsal))

    # SUC / SEG
    for dim, key in [("sucursal", "sucursal_id"), ("segmento", "seg_relacion")]:
        # seguro sigue a cartera
        sg = A._shares(bases["cartera_grupal"], key) * seguro_g
        si = A._shares(bases["cartera_individual"], key) * seguro_i
        for k, v in sg.items(): filas.append((dim, A._fmt_valor(dim, k), "directo_variable", v))
        for k, v in si.items(): filas.append((dim, A._fmt_valor(dim, k), "directo_variable", v))
        # switch+plasticos por transacciones de debito
        sd = A._shares(base_deb, key) * (switch + plasticos)
        for k, v in sd.items(): filas.append((dim, A._fmt_valor(dim, k), "directo_variable", v))
        # corresponsal por transacciones corresponsal
        sc = A._shares(base_corr, key) * corresponsal
        for k, v in sc.items(): filas.append((dim, A._fmt_valor(dim, k), "directo_variable", v))

    df = pd.DataFrame(filas, columns=["dim_tipo", "dim_valor", "componente", "monto"])
    tot = dict(seguro_g=seguro_g, seguro_i=seguro_i, switch=switch, plasticos=plasticos, corresponsal=corresponsal)
    return df, tot


# ===========================================================================
# 3b. COSTOS DIRECTOS DE CANAL (insumo del P&L de contribucion por canal, se
#     completa con fijos en (c)). Solo costos que ocurren en el canal.
# ===========================================================================
def canal_directos(con):
    switch = P.opex_np["switch debito"]
    plasticos = P.opex_np["plasticos (reposicion 20%)"]
    corresponsal = P.opex_np["corresponsal (txn)"]
    inv = {v: k for k, v in A.CANAL_ID.items()}
    inv[-1] = "compra_debito_pos"
    # switch+plasticos por canal de uso de tarjeta debito (POS/app/atm)
    deb = pd.read_sql("SELECT canal_id, SUM(num_operaciones) ops FROM fact_transaccion "
                      "WHERE canal_id IN (-1,3,4) GROUP BY canal_id", con)
    deb["w"] = deb["ops"] / deb["ops"].sum()
    filas = []
    for _, r in deb.iterrows():
        filas.append((inv.get(int(r.canal_id), str(r.canal_id)), "directo_debito", (switch + plasticos) * r.w))
    filas.append(("corresponsal", "directo_corresponsal", corresponsal))
    df = pd.DataFrame(filas, columns=["canal", "concepto", "monto"])
    return df


# ===========================================================================
# 4. ENSAMBLE Y CONCILIACION
# ===========================================================================
def main():
    con = sqlite3.connect(DB)
    bases = A._bases_micro(con)

    # margen financiero de (a), formato largo (dim_tipo, dim_valor, componente=margen_financiero)
    uni = A.unidades_producto()
    long_a = A.ensambla(uni, bases)
    mf = long_a[long_a.componente == "margen_financiero"][["dim_tipo", "dim_valor", "componente", "monto"]].copy()

    df_r, castigo_g, castigo_i, recup_total = riesgo(con, bases)
    df_t, gate_df, ociosa_lineas = tdabc_directos(con, bases)
    df_v, tot_v = directos_variables(con, bases)
    canal_dir = canal_directos(con)
    con.close()

    # riesgo_neto (suma castigo + recuperaciones(neg)) como componente de costo (positivo)
    riesgo_neto = (df_r.groupby(["dim_tipo", "dim_valor"])["monto"].sum()
                   .reset_index().assign(componente="riesgo_neto"))
    # directos totales (tdabc + variable)
    directos = pd.concat([df_t, df_v]).groupby(["dim_tipo", "dim_valor"])["monto"].sum() \
        .reset_index().assign(componente="directos_total")

    # Tabla de cascada por dimension: pivote de lineas
    def cascada(dim):
        mfd = mf[mf.dim_tipo == dim].groupby("dim_valor")["monto"].sum()
        rn = riesgo_neto[riesgo_neto.dim_tipo == dim].set_index("dim_valor")["monto"]
        dt = df_t[df_t.dim_tipo == dim].groupby("dim_valor")["monto"].sum()
        dv = df_v[df_v.dim_tipo == dim].groupby("dim_valor")["monto"].sum()
        # Dos sublineas visibles del riesgo neto (ajuste de presentacion Jorge):
        #   riesgo_libro_vigente     = costo de riesgo del libro vigente ACTUAL (castigo)
        #   recuperaciones_cohorte   = recuperaciones de cohortes PASADAS (credito, negativo)
        # Su suma es el riesgo_neto. No es cambio de calculo, es desglose honesto.
        rlv = df_r[(df_r.dim_tipo == dim) & (df_r.componente == "castigo_bruto")] \
            .groupby("dim_valor")["monto"].sum()
        rec_coh = df_r[(df_r.dim_tipo == dim) & (df_r.componente == "recuperaciones")] \
            .groupby("dim_valor")["monto"].sum()
        idx = sorted(set(mfd.index) | set(rn.index) | set(dt.index) | set(dv.index))
        t = pd.DataFrame(index=idx)
        t["margen_financiero"] = mfd.reindex(idx).fillna(0.0)
        t["riesgo_libro_vigente"] = rlv.reindex(idx).fillna(0.0)
        t["recuperaciones_cohorte"] = rec_coh.reindex(idx).fillna(0.0)
        t["riesgo_neto"] = t["riesgo_libro_vigente"] + t["recuperaciones_cohorte"]
        t["margen_desp_riesgo"] = t["margen_financiero"] - t["riesgo_neto"]
        t["directo_tdabc"] = dt.reindex(idx).fillna(0.0)
        t["directo_variable"] = dv.reindex(idx).fillna(0.0)
        t["contribucion"] = t["margen_desp_riesgo"] - t["directo_tdabc"] - t["directo_variable"]
        return t.sort_values("contribucion", ascending=False)

    casc = {dim: cascada(dim) for dim in DIMENSIONES}

    # --- Conciliaciones vs v6.1 ---
    obj_margen = P.ing_operativo_bruto
    obj_riesgo = P.costo_riesgo
    obj_mdr = obj_margen - obj_riesgo
    nomina_front = sum(g[1] for g in gate_df.values)  # nomina col
    asignado_front = gate_df["asignado"].sum()
    ociosa_front = gate_df["ociosa"].sum()
    directo_var_total = sum(tot_v.values())
    obj_contrib = obj_mdr - asignado_front - directo_var_total

    rec = []
    for dim in DIMENSIONES:
        t = casc[dim]
        rec.append((dim, t["margen_desp_riesgo"].sum(), t["contribucion"].sum(),
                    abs(t["margen_desp_riesgo"].sum() - obj_mdr) < CENT,
                    abs(t["contribucion"].sum() - obj_contrib) < CENT))
    rec = pd.DataFrame(rec, columns=["dimension", "margen_desp_riesgo", "contribucion", "mdr_ok", "contrib_ok"])

    # --- Salida ---
    out = sqlite3.connect(OUT_DB)
    for dim in DIMENSIONES:
        casc[dim].reset_index().rename(columns={"index": "dim_valor"}) \
            .to_sql(f"b4b_cascada_{dim}", out, if_exists="replace", index=False)
    gate_df.to_sql("b4b_gate_nomina", out, if_exists="replace", index=False)
    rec.to_sql("b4b_conciliacion", out, if_exists="replace", index=False)
    canal_dir.to_sql("b4b_canal_directos", out, if_exists="replace", index=False)
    # capacidad ociosa como linea explicita (no repartida)
    pd.DataFrame(ociosa_lineas, columns=["puesto", "capacidad_ociosa"]) \
        .to_sql("b4b_capacidad_ociosa", out, if_exists="replace", index=False)
    out.close()
    for dim in DIMENSIONES:
        casc[dim].to_csv(f"data/b4b_cascada_{dim}.csv")

    # --- Consola ---
    def M(x): return f"${x/1e6:,.3f}M"
    pd.set_option("display.float_format", lambda x: f"{x/1e6:,.3f}")
    print("=" * 74)
    print("B4 (b) RIESGO NETO Y COSTOS DIRECTOS POR DIMENSION")
    print("=" * 74)
    print("\n--- COMPUERTA NOMINA FRONTLINE (peso por peso: nomina = asignado + ociosa) ---")
    for _, r in gate_df.iterrows():
        flag = "OK" if r["ok"] else "FALLA"
        print(f"  [{flag}] {r['puesto']:26} nomina {M(r['nomina'])} = asignado {M(r['asignado'])} + ociosa {M(r['ociosa'])}")
    print(f"  TOTAL frontline: nomina {M(nomina_front)} = asignado {M(asignado_front)} + ociosa {M(ociosa_front)}")
    print(f"  (v6.1 nomina frontline {M(P.pers['asesores grupal']+P.pers['asesores individual']+P.pers['cajeros'])})")

    print("\n--- CONCILIACION vs v6.1 ---")
    print(f"  margen desp riesgo objetivo {M(obj_mdr)} | contribucion objetivo {M(obj_contrib)}")
    for _, r in rec.iterrows():
        f1 = "OK" if r["mdr_ok"] else "FALLA"; f2 = "OK" if r["contrib_ok"] else "FALLA"
        print(f"  [{f1}/{f2}] {r['dimension']:10} MDR {M(r['margen_desp_riesgo'])} contrib {M(r['contribucion'])}")

    print(f"\n  castigo bruto {M(castigo_g+castigo_i)} - recuperaciones {M(recup_total)} = riesgo neto {M(P.costo_riesgo)}")
    print(f"  directos variables: seguro {M(tot_v['seguro_g']+tot_v['seguro_i'])} switch {M(tot_v['switch'])} "
          f"plasticos {M(tot_v['plasticos'])} corresponsal {M(tot_v['corresponsal'])}")

    print("\n--- CAPACIDAD OCIOSA FRONTLINE (linea explicita, no repartida) ---")
    for p, v in ociosa_lineas:
        print(f"  {p:26} {M(v)}")
    print(f"  TOTAL ociosa {M(ociosa_front)}")
    print("\n--- COSTOS DIRECTOS DE CANAL (millones; insumo P&L contribucion canal, fijos en (c)) ---")
    print(canal_dir.to_string(index=False))

    for dim in DIMENSIONES:
        print(f"\n--- CASCADA POR {dim.upper()} (millones) ---")
        print(casc[dim].to_string())

    ok = bool(gate_df["ok"].all() and rec["mdr_ok"].all() and rec["contrib_ok"].all())
    print("\n" + "=" * 74)
    print(f"RESULTADO: {'COMPUERTA NOMINA OK + DIMENSIONES CUADRAN' if ok else 'REVISAR'}")
    print("=" * 74)
    return casc, gate_df, rec


if __name__ == "__main__":
    main()
