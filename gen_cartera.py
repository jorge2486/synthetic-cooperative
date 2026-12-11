"""
Generador de cartera (B3 sub-bloque b): dim_grupo, fact_credito, fact_calendario_pagos.

Simulacion panel MENSUAL jul-2022 a jun-2026 (48 meses). Reconcilia el snapshot
vigente de jun-2026 con el contrato v6 (grupal 18.000 / $252,0M; individual 6.700 / $448,9M)
y produce la HISTORIA completa: creditos liquidados y castigados 2022-2026, cadenas de
ciclos con desercion y renovacion, e historia colgada de socios HOY DE BAJA (para no
subestimar mora/castigos 2022-2024).

Reglas: interes nominal sobre saldo insoluto (amortizacion francesa, saldo decreciente).
El P&L en devengo usa fact_saldos_mensuales (sub-bloque c); el calendario es contractual.
Depende de dim_socio, dim_sucursal, dim_empleado (coop.db de sub-bloque a).
"""
import numpy as np
import pandas as pd
import sqlite3
import config as C

BASE = pd.Timestamp("2022-07-01")   # mes 0
N_MESES = 48                          # meses 0..47 (jun-2026 = mes 47)
SNAP = N_MESES - 1                    # mes del snapshot
REF = pd.Timestamp("2026-06-30")      # fecha de corte del snapshot


def _rango_calif(d):
    """Deriva la calificacion (A..E) a partir de los dias de mora (rangos supuestos s6.2)."""
    for nom, lo, hi, _ in C.CALIFICACIONES:
        if lo <= d <= hi:
            return nom
    return "E"


def _mes_a_fecha(m, dia):
    return (BASE + pd.DateOffset(months=int(m)) + pd.Timedelta(days=int(dia)))


def _cargar_dimensiones():
    con = sqlite3.connect(C.DB_PATH)
    soc = pd.read_sql("select * from dim_socio", con)
    emp = pd.read_sql("select * from dim_empleado", con)
    con.close()
    return soc, emp


def _pools_socios(soc, rng):
    """Pools de socios elegibles para credito, con sesgo por cohorte/seg y ventana temporal."""
    soc = soc.copy()
    # alta hacia arriba (ceil) y baja hacia abajo (floor): ventana [alta, baja] conservadora,
    # asi ningun credito se origina antes del alta ni madura despues de la baja por redondeo.
    soc["alta_m"] = np.ceil((pd.to_datetime(soc.fecha_alta) - BASE).dt.days / 30.44).astype(int)
    baja_m = np.floor((pd.to_datetime(soc.fecha_baja) - BASE).dt.days / 30.44)
    soc["baja_m"] = np.where(soc.fecha_baja.isna(), 999, baja_m.fillna(999)).astype(int)

    def pool(mask, wcol):
        d = soc[mask]
        return dict(socio_id=d.socio_id.to_numpy(), sucursal_id=d.sucursal_id.to_numpy(),
                    plaza=d.plaza_tipo.to_numpy(), alta_m=d.alta_m.to_numpy(),
                    baja_m=d.baja_m.to_numpy(), w=d[wcol].to_numpy())

    # Peso grupal: cohorte reciente + seg microempresario/hogar/agricultor
    seg_w_g = soc.seg_actividad.map({"microempresario": 1.0, "hogar": 0.7, "agricultor": 0.8,
                                     "asalariado": 0.3, "profesional": 0.25}).fillna(0.3)
    coh_w = np.where(soc.cohorte_edad == "acreditado_reciente", 1.4, 0.5)
    soc["w_grupal"] = seg_w_g * coh_w
    # Peso individual: microempresario/profesional/asalariado, ambas cohortes
    seg_w_i = soc.seg_actividad.map({"microempresario": 1.0, "profesional": 0.9, "asalariado": 0.7,
                                     "agricultor": 0.5, "hogar": 0.3}).fillna(0.4)
    soc["w_indiv"] = seg_w_i

    activo = soc.estatus == "activo"
    baja = soc.estatus == "baja"
    return {
        "grupal_activo": pool(activo, "w_grupal"),
        "grupal_baja": pool(baja, "w_grupal"),
        "indiv_activo": pool(activo, "w_indiv"),
        "indiv_baja": pool(baja, "w_indiv"),
    }


class _Muestreador:
    """Entrega socio_id para nuevas cadenas, con probabilidad de venir del pool de baja
    (historia sobre socios churneados) y respetando la ventana [alta, baja]."""
    def __init__(self, pool_activo, pool_baja, pct_baja, rng):
        self.pa, self.pb, self.pct_baja, self.rng = pool_activo, pool_baja, pct_baja, rng
        self._prep(self.pa); self._prep(self.pb)

    def _prep(self, p):
        p["p"] = p["w"] / p["w"].sum()

    def toma(self, n, mes, plazo):
        """Devuelve arrays (socio_id, sucursal_id, plaza, deadline_m, alta_m) para n cadenas nuevas.
        Garantiza la ventana: alta_m <= mes y (si baja) el credito madura antes de la baja
        (baja_m > mes + plazo). Sin elegibles en ventana cae al pool ACTIVO, nunca fuera de ella."""
        de_baja = self.rng.random(n) < self.pct_baja
        out_sid = np.empty(n, dtype=np.int64)
        out_suc = np.empty(n, dtype=np.int64)
        out_plz = np.empty(n, dtype=object)
        out_dl = np.full(n, 999, dtype=np.int64)
        out_al = np.zeros(n, dtype=np.int64)
        for pool, mask, es_baja in [(self.pa, ~de_baja, False), (self.pb, de_baja, True)]:
            k = int(mask.sum())
            if k == 0:
                continue
            # elegibles: ya dados de alta y (si baja) el credito cierra antes de la baja
            elig = (pool["alta_m"] <= mes)
            if es_baja:
                elig &= (pool["baja_m"] > mes + plazo)
            idx_elig = np.where(elig)[0]
            if len(idx_elig) == 0:  # sin elegibles en ventana: cae al pool activo (siempre valido)
                pool = self.pa
                idx_elig = np.where(pool["alta_m"] <= mes)[0]
                if len(idx_elig) == 0:  # salvaguarda ultima (mes muy temprano)
                    idx_elig = np.arange(len(pool["socio_id"]))
            p = pool["p"][idx_elig]; p = p / p.sum()
            sel = self.rng.choice(idx_elig, size=k, p=p)
            out_sid[mask] = pool["socio_id"][sel]
            out_suc[mask] = pool["sucursal_id"][sel]
            out_plz[mask] = pool["plaza"][sel]
            out_dl[mask] = pool["baja_m"][sel]
            out_al[mask] = pool["alta_m"][sel]
        return out_sid, out_suc, out_plz, out_dl, out_al


def _asesores_por_sucursal(emp, puesto):
    d = emp[emp.puesto == puesto]
    m = {}
    for sid, g in d.groupby("sucursal_id"):
        m[int(sid)] = g.empleado_id.to_numpy()
    todos = d.empleado_id.to_numpy()
    return m, todos


def _simula(producto, soc, emp, pools, rng):
    """Simulacion panel para un producto. Devuelve lista de dicts-credito emitidos."""
    if producto == "grupal":
        plazo = C.GRUPAL_PLAZO_MESES; vig = C.VIGENTES_GRUPAL; tasa = C.TASA_GRUPAL
        renova = C.GRUPAL_RENOVA; deserta = C.GRUPAL_DESERTA; p_def = C.GRUPAL_DEFAULT_CICLO
        cumplido_pct = C.GRUPAL_CUMPLIDO; t1 = C.GRUPAL_TICKET_CICLO1; crec = C.GRUPAL_TICKET_CREC_CICLO
        cap_ticket = C.GRUPAL_TICKET_CAP; producto_id = 1
        muestre = _Muestreador(pools["grupal_activo"], pools["grupal_baja"], C.PCT_CADENAS_BAJA_GRUPAL, rng)
        asesor_map, asesor_all = _asesores_por_sucursal(emp, "asesor_credito_grupal")
        p_cont = renova  # prob de continuar por ciclo (para distribucion inicial)
    else:
        plazo = C.INDIV_PLAZO_MESES; vig = C.VIGENTES_INDIVIDUAL; tasa = C.TASA_INDIVIDUAL
        renova = C.INDIV_RENOVA; deserta = 1 - C.INDIV_RENOVA; p_def = C.INDIV_DEFAULT_VIDA
        cumplido_pct = C.INDIV_CUMPLIDO; t1 = C.INDIV_TICKET_CICLO1; crec = C.INDIV_TICKET_CREC_CICLO
        cap_ticket = C.INDIV_TICKET_CAP; producto_id = 2
        muestre = _Muestreador(pools["indiv_activo"], pools["indiv_baja"], C.PCT_CADENAS_BAJA_INDIVIDUAL, rng)
        asesor_map, asesor_all = _asesores_por_sucursal(emp, "asesor_credito_individual")
        p_cont = renova

    def target(m):
        return vig / (1 + C.CRECIMIENTO_CARTERA) ** ((SNAP - m) / 12.0)

    def monto_de_ciclo(ciclo):
        return np.minimum(t1 * (1 + crec) ** (ciclo - 1), cap_ticket)

    def asigna_asesor(suc_arr):
        out = np.empty(len(suc_arr), dtype=np.int64)
        for i, s in enumerate(suc_arr):
            arr = asesor_map.get(int(s))
            if arr is None or len(arr) == 0:
                arr = asesor_all
            out[i] = arr[rng.integers(0, len(arr))]
        return out

    # ----- estado activo (arrays paralelos) -----
    grupo_seq = [0]
    chain_seq = [0]

    def nuevos(n, mes, ciclo_arr=None):
        sid, suc, plz, dl, al = muestre.toma(n, mes, plazo)
        ase = asigna_asesor(suc)
        ciclo = np.ones(n, dtype=np.int64) if ciclo_arr is None else ciclo_arr
        monto = np.round(monto_de_ciclo(ciclo) * rng.lognormal(0, 0.18, n), -2)
        cumplido = rng.random(n) < cumplido_pct
        chain_id = np.arange(chain_seq[0] + 1, chain_seq[0] + 1 + n, dtype=np.int64)
        chain_seq[0] += n
        # grupos (solo grupal): agrupa de 12 en 12 por sucursal aprox
        if producto == "grupal":
            grp = np.empty(n, dtype=np.int64)
            for i in range(n):
                if i % C.GRUPO_TAM == 0:
                    grupo_seq[0] += 1
                grp[i] = grupo_seq[0]
        else:
            grp = np.full(n, -1, dtype=np.int64)
        return dict(socio_id=sid, sucursal_id=suc, plaza=plz, asesor_id=ase, ciclo=ciclo,
                    monto=monto, cumplido=cumplido, grupo_id=grp, chain_id=chain_id,
                    orig_m=np.full(n, mes, dtype=np.int64),
                    mat_m=np.full(n, mes + plazo, dtype=np.int64), deadline=dl, alta_m=al)

    # semilla en mes 0: target(0) borrowers con ciclos y fases escalonadas
    n0 = int(round(target(0)))
    ciclo0 = rng.geometric(1 - p_cont, n0)  # ciclo actual (>=1), media 1/(1-p_cont)
    st = nuevos(n0, 0, ciclo_arr=ciclo0)
    # escalona la madurez para no vencer todos juntos; nunca originar antes del alta del socio
    fase = rng.integers(1, plazo + 1, n0)
    orig0 = np.maximum(fase - plazo, st["alta_m"]).astype(np.int64)
    st["orig_m"] = orig0
    st["mat_m"] = (orig0 + plazo).astype(np.int64)

    emitidos = []

    def emit(sub, estatus, fin_m):
        n = len(sub["socio_id"])
        if n == 0:
            return
        emitidos.append(dict(
            socio_id=sub["socio_id"].copy(), sucursal_id=sub["sucursal_id"].copy(),
            grupo_id=sub["grupo_id"].copy(), asesor_id=sub["asesor_id"].copy(),
            chain_id=sub["chain_id"].copy(),
            plaza=sub["plaza"].copy(), ciclo=sub["ciclo"].copy(), monto=sub["monto"].copy(),
            tasa=np.full(n, tasa), cumplido=sub["cumplido"].copy(),
            orig_m=sub["orig_m"].copy(), fin_m=np.full(n, fin_m),
            estatus=np.array([estatus] * n, dtype=object), producto_id=np.full(n, producto_id)))

    def subset(st, mask):
        return {k: v[mask] for k, v in st.items()}

    for m in range(N_MESES):
        mat = st["mat_m"] == m
        if mat.any():
            idx = np.where(mat)[0]
            nmat = len(idx)
            r = rng.random(nmat)
            is_def = r < p_def
            # prepago individual: adelanta liquidacion de una parte (se emite igual como liquidado)
            emit(subset(st, idx[is_def]), "castigado", m)
            emit(subset(st, idx[~is_def]), "liquidado", m)
            # renovacion de los no-castigados
            r2 = rng.random(nmat)
            renov = (~is_def) & (r2 < renova) & ((m + plazo) <= st["deadline"][idx])
            # actualiza en sitio los renovadores
            ren_idx = idx[renov]
            st["ciclo"][ren_idx] += 1
            st["orig_m"][ren_idx] = m
            st["mat_m"][ren_idx] = m + plazo
            st["monto"][ren_idx] = np.round(monto_de_ciclo(st["ciclo"][ren_idx]) *
                                            rng.lognormal(0, 0.18, len(ren_idx)), -2)
            # grupo nuevo en renovacion grupal (mismo grupo_id se mantiene)
            # salen: castigados + desertores (no renov y no castigo)
            sale = np.zeros(len(st["socio_id"]), dtype=bool)
            sale[idx[is_def]] = True
            sale[idx[(~is_def) & ~renov]] = True
            st = subset(st, ~sale)

        # formacion de nuevos para alcanzar la trayectoria
        need = int(round(target(m))) - len(st["socio_id"])
        if need > 0:
            nv = nuevos(need, m)
            st = {k: np.concatenate([st[k], nv[k]]) for k in st}

    # al cierre: lo que sigue activo es VIGENTE
    emit(st, "vigente", SNAP)

    # concatena
    cols = emitidos[0].keys()
    full = {k: np.concatenate([e[k] for e in emitidos]) for k in cols}
    return full


def _finaliza(full, soc, rng):
    """Calcula fechas, saldo insoluto, mora, calificacion, provision, comisiones -> DataFrame."""
    n = len(full["socio_id"])
    producto_id = full["producto_id"]
    es_grupal = producto_id == 1
    plazo = np.where(es_grupal, C.GRUPAL_PLAZO_MESES, C.INDIV_PLAZO_MESES)
    n_pagos = np.where(es_grupal, C.GRUPAL_PAGOS, C.INDIV_PAGOS)
    per_anio = np.where(es_grupal, C.GRUPAL_PERIODOS_ANIO, C.INDIV_PERIODOS_ANIO)
    i_per = full["tasa"] / per_anio

    orig_m = full["orig_m"].astype(float)
    fin_m = full["fin_m"].astype(float)
    dia_orig = rng.integers(0, 27, n)
    fecha_orig = [_mes_a_fecha(max(o, 0), d) for o, d in zip(orig_m, dia_orig)]
    # pagos hechos al snapshot (para vigentes) o al fin (liquidado/castigado)
    meses_transc = np.where(full["estatus"] == "vigente", SNAP - orig_m, fin_m - orig_m)
    meses_transc = np.clip(meses_transc, 0, plazo)
    k_pagos = np.round(meses_transc * (n_pagos / plazo)).astype(int)
    k_pagos = np.clip(k_pagos, 0, n_pagos)

    P = full["monto"]
    factor_n = (1 + i_per) ** n_pagos
    factor_k = (1 + i_per) ** k_pagos
    saldo_insoluto = P * (factor_n - factor_k) / (factor_n - 1)

    estatus = full["estatus"]
    saldo = np.where(estatus == "liquidado", 0.0, saldo_insoluto)
    # castigado: se castiga a media vida con saldo residual
    cast = estatus == "castigado"
    saldo = np.where(cast, P * rng.uniform(0.45, 0.8, n), saldo)

    # ---- mora / calificacion en el snapshot (coherente con la edad del credito) ----
    # edad del credito: vigente hasta el corte; cerrado hasta su fin. Ningun credito puede
    # mostrar mas dias de mora que dias de vida.
    fori_ts = pd.to_datetime(pd.Series(fecha_orig)).to_numpy()
    edad_snap = ((REF.to_datetime64() - fori_ts) / np.timedelta64(1, "D"))
    edad_snap = np.clip(edad_snap, 0, None)
    edad_fin = np.maximum((fin_m - orig_m) * 30.44, 1.0)
    # techo de mora para un VIGENTE en E: 180 + rezago operativo de castigo (60-90d).
    # Mas alla de eso el credito ya deberia estar castigado, no vigente (evita fuga).
    rez = rng.integers(C.REZAGO_CASTIGO_MIN, C.REZAGO_CASTIGO_MAX + 1, n)
    techo_e_vig = 180 + rez

    calif = np.array(["A"] * n, dtype=object)
    dias_mora = np.zeros(n, dtype=int)
    # castigados -> E por regla de castigo (write-off); mora coherente con su vida
    calif[cast] = "E"
    dm_cast = np.minimum(rng.integers(150, 271, cast.sum()), edad_fin[cast]).astype(int)
    dias_mora[cast] = dm_cast
    # vigentes no cumplidos -> severidad por plaza, luego cota por edad y por techo de rezago
    vig = estatus == "vigente"
    no_cumpl = vig & (~full["cumplido"])
    plz = full["plaza"]
    peso_mora = {"urbano": [0.55, 0.30, 0.12, 0.03], "semiurbano": [0.45, 0.32, 0.18, 0.05],
                 "rural": [0.35, 0.33, 0.24, 0.08]}  # B, C, D, E
    # la mora arranca con el primer pago vencido: cota superior = edad - un periodo
    periodo_dias = np.where(es_grupal, 14, 30)
    mora_max = np.maximum(edad_snap - periodo_dias, 0)
    idx_nc = np.where(no_cumpl)[0]
    for j in idx_nc:
        w = peso_mora[plz[j]]
        c0 = rng.choice(["B", "C", "D", "E"], p=w)
        dm = {"B": rng.integers(1, 31), "C": rng.integers(31, 91),
              "D": rng.integers(91, 181), "E": rng.integers(181, int(techo_e_vig[j]) + 1)}[c0]
        dm = min(int(dm), int(mora_max[j]))         # no mas mora que (edad - primer periodo)
        if dm > 180:
            dm = min(dm, int(techo_e_vig[j]))       # vigente en E: solo dentro del rezago
        dias_mora[j] = dm
        calif[j] = _rango_calif(dm)                 # calificacion se deriva de la mora
    # vigentes cumplidos -> A (0)
    pct_prov = {"A": 0.005, "B": 0.07, "C": 0.30, "D": 0.60, "E": 1.00}
    provision = np.array([pct_prov[c] for c in calif]) * saldo

    com_rate = np.where(es_grupal, C.COM_APERTURA_GRUPAL, C.COM_APERTURA_INDIVIDUAL)
    comision = P * com_rate

    fin_dia = rng.integers(0, 27, n)
    fecha_fin = []
    for e, fm, fd in zip(estatus, fin_m, fin_dia):
        fecha_fin.append(None if e == "vigente" else _mes_a_fecha(fm, fd).strftime("%Y-%m-%d"))

    df = pd.DataFrame({
        "credito_id": np.arange(1, n + 1),
        "socio_id": full["socio_id"],
        "producto_id": producto_id,
        "grupo_id": np.where(es_grupal, full["grupo_id"], np.nan),
        "chain_id": full["producto_id"] * 100_000_000 + full["chain_id"],
        "sucursal_id": full["sucursal_id"],
        "asesor_id": full["asesor_id"],
        "ciclo": full["ciclo"],
        "fecha_originacion": [f.strftime("%Y-%m-%d") for f in fecha_orig],
        "plazo_meses": plazo,
        "monto_originado": np.round(P, 2),
        "tasa_nominal": full["tasa"],
        "cumplido": full["cumplido"],
        "n_pagos": n_pagos,
        "periodos_anio": per_anio,
        "estatus": estatus,
        "fecha_fin": fecha_fin,
        "saldo_insoluto": np.round(saldo, 2),
        "dias_mora": dias_mora,
        "calificacion": calif,
        "provision_monto": np.round(provision, 2),
        "comision_apertura": np.round(comision, 2),
    })

    # ---- salvaguarda temporal: originacion y cierre dentro de [fecha_alta, fecha_baja] ----
    win = soc[["socio_id", "fecha_alta", "fecha_baja"]]
    df = df.merge(win, on="socio_id", how="left")
    fa = pd.to_datetime(df["fecha_alta"])
    fb = pd.to_datetime(df["fecha_baja"])
    fo = pd.to_datetime(df["fecha_originacion"])
    fo = fo.where(fo >= fa, fa)                       # no antes del alta
    fo = fo.mask(fb.notna() & (fo > fb), fb)          # no despues de la baja
    df["fecha_originacion"] = fo.dt.strftime("%Y-%m-%d")
    ff = pd.to_datetime(df["fecha_fin"])
    ff = ff.mask(ff.notna() & (ff < fo), fo)          # cierre no anterior a la originacion
    ff = ff.mask(ff.notna() & fb.notna() & (ff > fb), fb)  # cierre no posterior a la baja
    df["fecha_fin"] = ff.dt.strftime("%Y-%m-%d")
    df = df.drop(columns=["fecha_alta", "fecha_baja"])
    return df


def _calendario(fc, rng):
    """Calendario contractual (amortizacion francesa, saldo decreciente) para todos los creditos."""
    partes = []
    for es_g, n_pagos, dias_periodo in [(True, C.GRUPAL_PAGOS, 14), (False, C.INDIV_PAGOS, 30)]:
        sub = fc[(fc.producto_id == (1 if es_g else 2))]
        if len(sub) == 0:
            continue
        P = sub.monto_originado.to_numpy()
        i = (sub.tasa_nominal / sub.periodos_anio).to_numpy()
        cid = sub.credito_id.to_numpy()
        forig = pd.to_datetime(sub.fecha_originacion).to_numpy()
        A = P * i / (1 - (1 + i) ** (-n_pagos))
        # matriz saldo por periodo
        saldo = P.copy()
        for k in range(1, n_pagos + 1):
            interes = saldo * i
            capital = A - interes
            saldo_fin = saldo - capital
            venc = forig + (k * dias_periodo) * np.timedelta64(1, "D")
            partes.append(pd.DataFrame({
                "credito_id": cid,
                "num_pago": k,
                "fecha_vencimiento": pd.to_datetime(venc).strftime("%Y-%m-%d"),
                "saldo_inicial": np.round(saldo, 2),
                "cuota": np.round(A, 2),
                "interes": np.round(interes, 2),
                "capital": np.round(capital, 2),
                "saldo_final": np.round(np.maximum(saldo_fin, 0), 2),
            }))
            saldo = saldo_fin
    cal = pd.concat(partes, ignore_index=True)
    cal.insert(0, "calendario_id", np.arange(1, len(cal) + 1))
    return cal


def _dim_grupo(fc):
    g = fc[fc.producto_id == 1].dropna(subset=["grupo_id"]).copy()
    g["grupo_id"] = g["grupo_id"].astype(int)
    forig = pd.to_datetime(g.fecha_originacion)
    agg = g.groupby("grupo_id").agg(
        sucursal_id=("sucursal_id", "first"),
        asesor_id=("asesor_id", "first"),
        num_integrantes=("socio_id", "nunique"),
        ciclo_actual=("ciclo", "max"),
    ).reset_index()
    fform = forig.groupby(g.grupo_id).min()
    agg["fecha_formacion"] = agg.grupo_id.map(fform).dt.strftime("%Y-%m-%d")
    vig = g[g.estatus == "vigente"].grupo_id.unique()
    agg["estatus"] = np.where(agg.grupo_id.isin(vig), "vigente", "cerrado")
    return agg[["grupo_id", "sucursal_id", "asesor_id", "fecha_formacion",
                "num_integrantes", "ciclo_actual", "estatus"]]


def generate():
    rng = np.random.default_rng(C.SEED_CARTERA)
    soc, emp = _cargar_dimensiones()
    pools = _pools_socios(soc, rng)
    full_g = _simula("grupal", soc, emp, pools, rng)
    full_i = _simula("individual", soc, emp, pools, rng)
    full = {k: np.concatenate([full_g[k], full_i[k]]) for k in full_g}
    fc = _finaliza(full, soc, rng)
    grp = _dim_grupo(fc)
    cal = _calendario(fc, rng)
    return dict(fact_credito=fc, dim_grupo=grp, fact_calendario_pagos=cal)


if __name__ == "__main__":
    import os
    t = generate()
    for nombre, df in t.items():
        df.to_csv(os.path.join(C.DATA_DIR, f"{nombre}.csv"), index=False)
    fc = t["fact_credito"]
    print(f"fact_credito: {len(fc):,} | dim_grupo: {len(t['dim_grupo']):,} | calendario: {len(t['fact_calendario_pagos']):,}")
    vig = fc[fc.estatus == "vigente"]
    for pid, nom, tk in [(1, "grupal", 252.0), (2, "individual", 448.9)]:
        v = vig[vig.producto_id == pid]
        print(f"  vigente {nom}: {len(v):,} creditos | originado ${v.monto_originado.sum()/1e6:,.1f}M "
              f"(ancla ${tk}M) | saldo insoluto ${v.saldo_insoluto.sum()/1e6:,.1f}M")
    print("  estatus:\n", fc.estatus.value_counts().to_string())
