"""
Generador de captacion (B3 sub-bloque c): dim_cuenta (ahorro vista + deposito a plazo).
Reconcilia el saldo agregado con el contrato v6 (regla 3, sin cero implicito):
vista $587,25M (45% del fondeo) y plazo $522,0M (40%).

Diseno de captadora popular real (s13):
 - Vista: una cuenta por socio ACTIVO; 30% inactivas (~$150). Ademas CUENTAS FANTASMA:
   35% de las bajas de los ultimos 3 anios conservan la vista abierta con saldo residual
   $50-300 (dormidas; consumen gestion TDABC y core; universo de cuentas dormidas de B5).
   Las activas se reescalan para que el agregado total (activas+inactivas+fantasma) clave $587,25M.
 - Plazo: captacion CONCENTRADA. Solo ~7,5% de socios activos (~3.400 depositos), distribucion
   fuertemente sesgada (mediana ~$38K, cola $300K-800K). La cola vive en la cohorte
   ahorrador_historico (factor 1,7); los recientes con plazo llevan tickets menores (factor 0,55).
   El decil superior concentra ~la mitad del saldo (insumo de concentracion para B5).
   Terminos 3/6/12 meses con renovacion ~90% (plazo_dias, fecha_vencimiento poblados para slice 2).

Depende de dim_socio (sub-bloque a): socios activos (vista+plazo) y bajas (fantasma).
"""
import numpy as np
import pandas as pd
import sqlite3
import config as C

REF = pd.Timestamp("2026-06-30")


def _load_socios():
    con = sqlite3.connect(C.DB_PATH)
    act = pd.read_sql(
        "select socio_id, sucursal_id, fecha_alta, seg_actividad, cohorte_edad "
        "from dim_socio where estatus='activo'", con)
    baja = pd.read_sql(
        "select socio_id, sucursal_id, fecha_alta, fecha_baja "
        "from dim_socio where estatus='baja'", con)
    con.close()
    return act, baja


def _rescale_cap(x, target, cap, rng=None):
    """Reescala x para que sume 'target' respetando el techo 'cap' (regla 3 + cola acotada).
    Itera multiplica-y-recorta; para evitar un pico artificial de cuentas identicas en el
    techo, los mayores ahorradores se dispersan en [0,88*cap, cap] (jitter) y el remanente
    se distribuye entre las cuentas no topadas para clavar el agregado exacto."""
    x = x.astype(float).copy()
    for _ in range(200):
        s = x.sum()
        if s <= 0:
            break
        x *= target / s
        over = x > cap
        if not over.any():
            break
        x = np.minimum(x, cap)
    # ajuste fino exacto sobre las cuentas por debajo del techo
    for _ in range(50):
        deficit = target - x.sum()
        free = x < cap - 1e-6
        base = x[free].sum()
        if abs(deficit) < 1.0 or base <= 0:
            break
        x[free] += deficit * x[free] / base
        x = np.minimum(x, cap)
    # dispersa el pico en el techo (mayores ahorradores no tienen saldos identicos) y absorbe
    # el pequeno remanente SOLO en cuentas de saldo bajo, para no recrear el pico ni exceder cap
    if rng is not None:
        at_cap = x >= cap - 1e-6
        if at_cap.any():
            x[at_cap] = cap * rng.uniform(0.88, 1.0, int(at_cap.sum()))
        deficit = target - x.sum()
        low = x < 0.80 * cap
        base = x[low].sum()
        if base > 0:
            x[low] += deficit * x[low] / base
    return x


def _vista(soc_act, baja, rng):
    """Cuentas de vista: activas (una por socio activo, 30% inactivas) + fantasma (bajas recientes).
    Reescala las activas productivas para clavar el agregado total de vista ($587,25M)."""
    n = len(soc_act)
    inactiva = rng.random(n) < C.PCT_CUENTAS_INACTIVAS
    saldo = np.empty(n)
    n_ina = int(inactiva.sum())
    saldo[inactiva] = np.maximum(rng.normal(C.SALDO_INACTIVA, 40, n_ina), 20)

    # --- cuentas fantasma: fraccion de bajas de los ultimos ANIOS_BAJA_FANTASMA anios ---
    corte = REF - pd.DateOffset(years=C.ANIOS_BAJA_FANTASMA)
    fb = pd.to_datetime(baja.fecha_baja)
    recientes = baja[fb >= corte].copy()
    n_fant = int(round(len(recientes) * C.PCT_BAJAS_CON_CUENTA_FANTASMA))
    idx_f = rng.choice(len(recientes), size=n_fant, replace=False)
    fant = recientes.iloc[idx_f]
    saldo_f = np.round(rng.uniform(C.SALDO_FANTASMA_MIN, C.SALDO_FANTASMA_MAX, n_fant), 2)

    # --- activas productivas: lognormal reescalado para que el TOTAL vista clave el agregado ---
    act = ~inactiva
    bruto = rng.lognormal(C.VISTA_LOGN_MU, C.VISTA_LOGN_SIGMA, int(act.sum()))
    objetivo_act = C.SALDO_VISTA_TOTAL - saldo[inactiva].sum() - saldo_f.sum()
    bruto *= objetivo_act / bruto.sum()
    saldo[act] = bruto
    saldo = np.round(saldo, 2)

    falta = pd.to_datetime(soc_act.fecha_alta)
    dias_ina = rng.integers(190, 900, n)
    dias_act = rng.integers(0, 180, n)
    ult_mov = np.where(inactiva, dias_ina, dias_act)
    fecha_ult = REF - pd.to_timedelta(ult_mov, unit="D")
    # el ultimo movimiento no puede ser anterior a la apertura (= alta del socio): cuentas de
    # socios de alta reciente con ventana inactiva larga caian antes de su propia apertura.
    fecha_ult = pd.DatetimeIndex(np.maximum(fecha_ult.values, falta.values))
    tiene_deb = (~inactiva) & (rng.random(n) < C.PCT_DEBITO_ACTIVA / (1 - C.PCT_CUENTAS_INACTIVAS))

    vista_act = pd.DataFrame({
        "socio_id": soc_act.socio_id.to_numpy(),
        "producto_id": 3,
        "sucursal_id": soc_act.sucursal_id.to_numpy(),
        "fecha_apertura": falta.dt.strftime("%Y-%m-%d").to_numpy(),
        "saldo_actual": saldo,
        "tasa": C.R_VISTA,
        "estatus": np.where(inactiva, "inactiva", "activa"),
        "fecha_ultimo_movimiento": fecha_ult.strftime("%Y-%m-%d"),
        "tiene_debito": tiene_deb,
        "es_fantasma": False,
        "plazo_dias": 0,
        "fecha_vencimiento": "",
        "renueva": False,
    })

    # fantasma: vista abierta, saldo residual, ultimo movimiento = fecha de baja
    fa_f = pd.to_datetime(fant.fecha_alta)
    vista_fant = pd.DataFrame({
        "socio_id": fant.socio_id.to_numpy(),
        "producto_id": 3,
        "sucursal_id": fant.sucursal_id.to_numpy(),
        "fecha_apertura": fa_f.dt.strftime("%Y-%m-%d").to_numpy(),
        "saldo_actual": saldo_f,
        "tasa": C.R_VISTA,
        "estatus": "inactiva",
        # ultimo movimiento = fecha de baja del PROPIO socio fantasma (fant, ya seleccionado por
        # idx_f sobre 'recientes'). Antes se indexaba fb (todas las bajas) con idx_f posicional de
        # 'recientes', desalineando la baja y produciendo ult_mov anterior a la apertura.
        "fecha_ultimo_movimiento": pd.to_datetime(fant.fecha_baja).dt.strftime("%Y-%m-%d").to_numpy(),
        "tiene_debito": False,
        "es_fantasma": True,
        "plazo_dias": 0,
        "fecha_vencimiento": "",
        "renueva": False,
    })
    return pd.concat([vista_act, vista_fant], ignore_index=True)


def _plazo(soc_act, rng):
    """Depositos a plazo concentrados: 7,5% de socios activos, sesgo cohorte historica, cola acotada.
    Reescala al agregado $522,0M respetando el techo de ticket."""
    es_hist = soc_act.cohorte_edad.to_numpy() == "ahorrador_historico"
    # seleccion: la cohorte historica ahorra a plazo con mayor probabilidad
    w = np.where(es_hist, C.PLAZO_W_HISTORICO, 1.0)
    p = w / w.sum()
    n_plazo = int(round(len(soc_act) * C.PCT_SOCIOS_CON_PLAZO))
    idx = rng.choice(len(soc_act), size=n_plazo, replace=False, p=p)
    sp = soc_act.iloc[idx].copy()
    hist_sel = sp.cohorte_edad.to_numpy() == "ahorrador_historico"

    # ticket base lognormal (mediana ~$38K) x factor de cohorte (cola en historicos)
    bruto = rng.lognormal(C.PLAZO_LOGN_MU, C.PLAZO_LOGN_SIGMA, n_plazo)
    factor = np.where(hist_sel, C.PLAZO_FACTOR_HISTORICO, C.PLAZO_FACTOR_RECIENTE)
    bruto *= factor
    saldo = np.round(_rescale_cap(bruto, C.SALDO_PLAZO_TOTAL, C.PLAZO_TICKET_CAP, rng), 2)

    # terminos 3/6/12 meses; fecha_apertura entre alta y hoy; vencimiento a futuro; renovacion ~90%
    plazo_dias = rng.choice(C.PLAZO_DIAS_OPCIONES, size=n_plazo, p=C.PLAZO_DIAS_PROBS)
    fa_p = pd.to_datetime(sp.fecha_alta).to_numpy()
    span = (REF.to_datetime64() - fa_p) / np.timedelta64(1, "D")
    off = (rng.random(n_plazo) * np.clip(span, 30, None)).astype(int)
    fap = pd.to_datetime(fa_p) + pd.to_timedelta(off, unit="D")
    elapsed = (REF - fap).days.to_numpy()
    n_terms = elapsed // plazo_dias + 1                      # termino vigente (proximo vencimiento > REF)
    fvenc = fap + pd.to_timedelta(n_terms * plazo_dias, unit="D")
    renueva = rng.random(n_plazo) < C.PLAZO_RENUEVA

    return pd.DataFrame({
        "socio_id": sp.socio_id.to_numpy(),
        "producto_id": 4,
        "sucursal_id": sp.sucursal_id.to_numpy(),
        "fecha_apertura": fap.strftime("%Y-%m-%d"),
        "saldo_actual": saldo,
        "tasa": C.R_PLAZO,
        "estatus": "activa",
        "fecha_ultimo_movimiento": fap.strftime("%Y-%m-%d"),
        "tiene_debito": False,
        "es_fantasma": False,
        "plazo_dias": plazo_dias.astype(int),
        "fecha_vencimiento": fvenc.strftime("%Y-%m-%d"),
        "renueva": renueva,
    })


def generate():
    rng = np.random.default_rng(C.SEED_CAPTACION)
    soc_act, baja = _load_socios()
    vista = _vista(soc_act, baja, rng)
    plazo = _plazo(soc_act, rng)
    cuenta = pd.concat([vista, plazo], ignore_index=True)
    cuenta.insert(0, "cuenta_id", np.arange(1, len(cuenta) + 1))
    return dict(dim_cuenta=cuenta)


def _curva_concentracion(saldos):
    s = np.sort(saldos.to_numpy())[::-1]
    tot = s.sum()
    out = {}
    for k in (10, 50, 100):
        out[k] = s[:k].sum() / tot * 100
    # decil superior
    d = int(np.ceil(len(s) * 0.10))
    out["decil"] = s[:d].sum() / tot * 100
    return out


if __name__ == "__main__":
    t = generate()
    c = t["dim_cuenta"]
    v = c[c.producto_id == 3]
    p = c[c.producto_id == 4]
    va = v[~v.es_fantasma]
    vf = v[v.es_fantasma]
    print(f"dim_cuenta: {len(c):,} ({len(v):,} vista / {len(p):,} plazo)")
    print(f"  vista total   ${v.saldo_actual.sum()/1e6:,.1f}M (ancla $587,2M)")
    print(f"    activas/normales {len(va):,} (${va.saldo_actual.sum()/1e6:,.1f}M) | "
          f"inactivas {(va.estatus=='inactiva').mean()*100:.0f}%")
    print(f"    fantasma {len(vf):,} (${vf.saldo_actual.sum()/1e3:,.0f}K, "
          f"saldo prom ${vf.saldo_actual.mean():.0f})")
    print(f"  tarjetas debito activas: {int(v.tiene_debito.sum()):,} "
          f"({v.tiene_debito.mean()*100:.0f}% de vista)")
    print(f"  plazo total   ${p.saldo_actual.sum()/1e6:,.1f}M (ancla $522,0M) | {len(p):,} depositos "
          f"({len(p)/len(va)*100:.1f}% de socios activos)")
    print(f"    mediana ${p.saldo_actual.median():,.0f} | media ${p.saldo_actual.mean():,.0f} | "
          f"max ${p.saldo_actual.max():,.0f}")
    cc = _curva_concentracion(p.saldo_actual)
    print(f"    concentracion: top10 {cc[10]:.1f}% | top50 {cc[50]:.1f}% | top100 {cc[100]:.1f}% | "
          f"decil sup {cc['decil']:.1f}%")
    print(f"    plazo_dias: {dict(p.plazo_dias.value_counts().sort_index())} | "
          f"renueva {p.renueva.mean()*100:.0f}% | venc pobladas {(p.fecha_vencimiento!='').mean()*100:.0f}%")
