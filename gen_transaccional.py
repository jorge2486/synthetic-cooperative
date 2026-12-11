"""
Generador transaccional (B3 sub-bloque c, slice 2): fact_transaccion a nivel SOCIO-MES.
Grano: socio_id x periodo(mes) x canal_id x tipo_transaccion, con num_operaciones y monto_total.
NO es un tape por-transaccion con timestamp; SI es la distribucion por socio, insumo de:
  - TDABC slice 3 (costea gestion por cuenta),
  - B5 (cuentas dormidas, concentracion transaccional, comportamiento por segmento/plaza).

Reconciliacion EXACTA con los agregados del panel (regla 3): el conteo por
(sucursal x canal x tipo x mes) es identico al panel reconciliado antes; el socio-mes solo
REPARTE cada celda entre socios elegibles via multinomial, preservando el total por construccion.
Ingresos v6: SPEI+ATM $1,78M (ancla $1,78M), interchange $3,37M (ancla $3,39M).

Distribucion transaccional (s11.1): fuertemente sesgada. Cada socio activo tiene una propension
lognormal y un canal primario (por plaza); una cola latente (~18%) casi no transacciona. Las
cuentas de vista INACTIVAS y FANTASMA quedan en CERO (no entran al pool): son las dormidas de B5.

Estacionalidad (s11): diciembre sube depositos y compras; la quincena es intra-mes (agregada).
Los COSTOS de canal no viven aqui: se calculan en B4 via dim_costo_unitario (anti doble conteo B1).
"""
import numpy as np
import pandas as pd
import sqlite3
import config as C

# tipo -> (factor diciembre, ticket promedio, comision)
TIPOS = {
    "deposito":      dict(dic=C.SEAS_DICIEMBRE,        ticket=1800.0, com=None),
    "retiro":        dict(dic=1.30,                    ticket=1500.0, com=None),
    "compra_debito": dict(dic=C.SEAS_DICIEMBRE_DEBITO, ticket=C.TICKET_COMPRA_DEBITO, com="interchange"),
    "spei":          dict(dic=1.20,                    ticket=2600.0, com="spei"),
    "atm_ajeno":     dict(dic=1.20,                    ticket=1500.0, com="atm"),
}
CID = {"sucursal": 1, "corresponsal": 2, "app": 3, "atm": 4}
AFF_PRIM, AFF_OTRO = 0.85, 0.05    # afinidad de canal: primario vs resto


def _periodos(n):
    return [p.strftime("%Y-%m") for p in pd.period_range(end="2026-06", periods=n, freq="M")]


def _frac_estacional(mes_cal, dic_factor):
    w = np.where(np.array(mes_cal) == 12, dic_factor, 1.0)
    return w / w.sum()


def _cell_counts(vol, frac):
    """Reparte un volumen anual en enteros por mes (residuo al ultimo), como el panel agregado."""
    nums = np.floor(vol * frac).astype(int)
    nums[-1] += int(round(vol) - nums.sum())
    return nums


def generate():
    rng = np.random.default_rng(C.SEED_TRANSACCION)
    con = sqlite3.connect(C.DB_PATH)
    cu = pd.read_sql(
        "select socio_id, sucursal_id, estatus, tiene_debito from dim_cuenta where producto_id=3", con)
    suc = pd.read_sql("select sucursal_id, plaza_tipo from dim_sucursal", con)
    n_vista_total = len(cu)
    con.close()

    per = _periodos(C.MESES_TRANSACCION)
    mes_cal = [int(p.split("-")[1]) for p in per]
    plaza = dict(zip(suc.sucursal_id, suc.plaza_tipo))

    # --- pool transaccional: solo cuentas de vista ACTIVAS (inactivas/fantasma = cero) ---
    act = cu[cu.estatus == "activa"].reset_index(drop=True)
    na_tot = len(act)
    # propension por socio: lognormal sesgada + cola latente casi inactiva
    prop = rng.lognormal(0.0, 1.3, na_tot)
    latente = rng.random(na_tot) < 0.18
    prop[latente] *= 0.03
    # canal primario por socio (por plaza)
    primary = np.empty(na_tot, dtype=int)
    plaza_socio = act.sucursal_id.map(plaza).to_numpy()
    for pl in ("urbano", "semiurbano", "rural"):
        m = plaza_socio == pl
        primary[m] = rng.choice([1, 2, 3, 4], size=int(m.sum()), p=C.PESOS_CANAL[pl])

    sid_arr = act.sucursal_id.to_numpy()
    card_mask = act.tiene_debito.to_numpy().astype(bool)
    socio_arr = act.socio_id.to_numpy()

    # acumuladores de columnas (arrays)
    A_soc, A_per, A_suc, A_can, A_tip, A_num, A_mon, A_com = ([] for _ in range(8))

    def _emit(pool_pos, weights, N_by_month, sid, canal_id, tipo, cfg):
        """Reparte cada mes N ops entre 'pool_pos' (indices en act) con 'weights'; emite no-cero."""
        if weights.sum() <= 0:
            return
        probs = weights / weights.sum()
        for m in range(len(per)):
            N = int(N_by_month[m])
            if N <= 0:
                continue
            counts = rng.multinomial(N, probs)
            nz = np.nonzero(counts)[0]
            if nz.size == 0:
                continue
            c = counts[nz]
            pos = pool_pos[nz]
            monto = c * cfg["ticket"] * rng.uniform(0.95, 1.05, nz.size)
            if cfg["com"] == "spei":
                com = c * C.PRECIO_SPEI
            elif cfg["com"] == "atm":
                com = c * C.PRECIO_ATM_AJENO
            elif cfg["com"] == "interchange":
                com = monto * C.INTERCHANGE_DEBITO
            else:
                com = np.zeros(nz.size)
            A_soc.append(socio_arr[pos]); A_per.append(np.full(nz.size, per[m]))
            A_suc.append(np.full(nz.size, sid)); A_tip.append(np.full(nz.size, tipo))
            A_can.append(np.full(nz.size, canal_id if canal_id is not None else -1))
            A_num.append(c); A_mon.append(np.round(monto, 2)); A_com.append(np.round(com, 2))

    for sid in suc.sucursal_id:
        pl = plaza[sid]
        in_suc = np.nonzero(sid_arr == sid)[0]
        card_in = in_suc[card_mask[in_suc]]
        na = in_suc.size
        nc = card_in.size
        pesos = np.array(C.PESOS_CANAL[pl])
        prim_suc = primary[in_suc]
        prim_card = primary[card_in]
        for tipo, cfg in TIPOS.items():
            if tipo == "deposito":
                vol, pool = na * C.TXN_DEPOSITOS_ANIO, in_suc
            elif tipo == "retiro":
                vol, pool = na * C.TXN_RETIROS_ANIO, in_suc
            elif tipo == "compra_debito":
                vol, pool = nc * C.COMPRAS_DEBITO_POR_CARD_ANIO, card_in
            elif tipo == "spei":
                vol, pool = nc * C.SPEI_POR_CARD_ANIO, card_in
            else:
                vol, pool = nc * C.ATM_AJENO_POR_CARD_ANIO, card_in
            if vol <= 0:
                continue
            frac = _frac_estacional(mes_cal, cfg["dic"])
            prop_pool = prop[pool]
            prim_pool = prim_suc if pool is in_suc else prim_card

            # canales del tipo (mismo split del panel), reparto por afinidad de canal
            if tipo in ("deposito", "retiro"):
                canales = [(CID[c], w) for c, w in zip(["sucursal", "corresponsal", "app", "atm"], pesos)]
            elif tipo == "spei":
                canales = [(CID["app"], 0.6), (CID["sucursal"], 0.4)]
            elif tipo == "atm_ajeno":
                canales = [(CID["atm"], 1.0)]
            else:
                canales = [(None, 1.0)]

            for cid, cw in canales:
                vol_c = vol * cw
                if vol_c <= 0:
                    continue
                nums = _cell_counts(vol_c, frac)
                if cid is None:
                    weights = prop_pool
                else:
                    weights = prop_pool * np.where(prim_pool == cid, AFF_PRIM, AFF_OTRO)
                _emit(pool, weights, nums, int(sid), cid, tipo, cfg)

    df = pd.DataFrame({
        "socio_id": np.concatenate(A_soc),
        "periodo": np.concatenate(A_per),
        "sucursal_id": np.concatenate(A_suc).astype(int),
        "canal_id": np.concatenate(A_can).astype(int),   # -1 = POS externo (compra_debito)
        "tipo_transaccion": np.concatenate(A_tip),
        "num_operaciones": np.concatenate(A_num).astype(int),
        "monto_total": np.concatenate(A_mon),
        "comision_ingreso": np.concatenate(A_com),
    })
    df.attrs["n_vista_total"] = n_vista_total
    return dict(fact_transaccion=df)


if __name__ == "__main__":
    t = generate()
    f = t["fact_transaccion"]
    n_vista = f.attrs["n_vista_total"]
    print(f"fact_transaccion (socio-mes): {len(f):,} filas | {f.socio_id.nunique():,} socios transaccionan")
    g = f.groupby("tipo_transaccion").agg(num=("num_operaciones", "sum"),
                                          monto=("monto_total", "sum"), com=("comision_ingreso", "sum"))
    for tipo, r in g.iterrows():
        print(f"  {tipo:<14} {r.num:>12,.0f} ops | ${r.monto/1e6:8,.1f}M | comision ${r.com/1e6:5,.2f}M")
    print(f"  ingreso servicios (SPEI+ATM) ${f[f.tipo_transaccion.isin(['spei','atm_ajeno'])].comision_ingreso.sum()/1e6:,.2f}M (ancla $1,78M)")
    print(f"  interchange debito           ${f[f.tipo_transaccion=='compra_debito'].comision_ingreso.sum()/1e6:,.2f}M (ancla $3,39M)")
    # distribucion ops/socio/mes
    som = f.groupby(["socio_id", "periodo"]).num_operaciones.sum()
    # rellenar socio-mes sin actividad con 0 dentro de los que transaccionan
    print("  --- distribucion ops/socio/mes (socios que transaccionan) ---")
    print(f"    p50 {som.quantile(.5):.0f} | p90 {som.quantile(.9):.0f} | p99 {som.quantile(.99):.0f} | max {som.max():.0f}")
    # ops/socio/anio y % con cero sobre TODO el universo vista
    anual = f.groupby("socio_id").num_operaciones.sum()
    con_cero = n_vista - f.socio_id.nunique()
    print(f"    ops/socio/anio: p50 {anual.quantile(.5):.0f} | p90 {anual.quantile(.9):.0f} | p99 {anual.quantile(.99):.0f}")
    print(f"    socios con CERO operaciones (12m): {con_cero:,} de {n_vista:,} vista ({con_cero/n_vista*100:.0f}%) "
          f"[inactivas + fantasma + latentes]")
    dic = f[f.periodo == "2025-12"].num_operaciones.sum()
    prom = f[f.periodo != "2025-12"].groupby("periodo").num_operaciones.sum().mean()
    print(f"    estacionalidad diciembre: {dic/prom-1:+.0%} vs mes promedio")
