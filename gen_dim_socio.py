"""
Generador dim_socio (B3). Maestro de socios de una captadora madura.

Estructura de edad BIMODAL y correlacionada (ajuste pedido por Jorge):
  - cohorte ahorrador_historico: ahorro puro viejo (45-78), alta antiguedad (~2006-2016).
  - cohorte acreditado_reciente: capa grupal/microfinanciera (24-50), entro ultimos ~10 anios.
La pertenencia a cohorte depende de seg_actividad (grupal/microempresario mas joven;
asalariado/agricultor/hogar mas viejo). Edad, antiguedad y cohorte se generan JUNTAS,
con la restriccion fecha_alta posterior a los 18 anios.

Dinamica de altas/bajas (supuestos s14):
  - 45.000 socios ACTIVOS (sostienen las anclas: capital $143,6M, captacion, cartera).
  - Pool adicional de socios de BAJA (churn 10% anual aplicado retroactivamente), con
    fecha_alta y fecha_baja reales; saldo_capital_social = 0 (retiraron su parte social).
  - Altas repartidas en ~20 anios con aceleracion en la decada microfinanciera.

seg_relacion se deja NULL (campo DERIVADO desde hechos en sub-bloques posteriores).
Depende de dim_sucursal.
"""
import numpy as np
import pandas as pd
import config as C
import gen_dim_sucursal

REF = pd.Timestamp("2026-06-30")
SUFIJOS = ["Centro", "Norte", "Sur", "La Loma", "San Jose", "Guadalupe",
           "El Progreso", "Ejido", "Las Flores", "Emiliano Zapata"]


def _pick(rng, opciones, pesos, n):
    p = np.asarray(pesos, dtype=float)
    p = p / p.sum()
    return rng.choice(opciones, size=n, p=p)


def _atributos_base(rng, n, sucs):
    """Atributos independientes de la cohorte: sucursal, plaza, actividad, seg, canal."""
    peso_plaza = {"urbano": 1.8, "semiurbano": 1.0, "rural": 0.65}
    w = np.array([peso_plaza[s["plaza_tipo"]] for s in sucs]); w = w / w.sum()
    suc_ids = np.array([s["sucursal_id"] for s in sucs])
    plaza_por_suc = {s["sucursal_id"]: s["plaza_tipo"] for s in sucs}
    muni_por_suc = {s["sucursal_id"]: s["municipio"] for s in sucs}

    sucursal_id = rng.choice(suc_ids, size=n, p=w)
    plaza = np.array([plaza_por_suc[s] for s in sucursal_id])
    genero = np.where(rng.random(n) < C.PCT_FEMENINO, "F", "M")

    actividad = np.empty(n, dtype=object)
    canal_pref = np.empty(n, dtype=object)
    for pl in ["urbano", "semiurbano", "rural"]:
        mask = plaza == pl
        if mask.sum():
            actividad[mask] = _pick(rng, C.ACTIVIDADES, C.PESOS_ACTIVIDAD[pl], mask.sum())
            canal_pref[mask] = _pick(rng, C.CANALES, C.PESOS_CANAL[pl], mask.sum())
    seg_actividad = np.array([C.SEG_ACTIVIDAD[a] for a in actividad])
    localidad = np.array([f"{muni_por_suc[s]} - {SUFIJOS[rng.integers(0, len(SUFIJOS))]}"
                          for s in sucursal_id], dtype=object)
    return dict(sucursal_id=sucursal_id, plaza=plaza, genero=genero,
                actividad=actividad, seg_actividad=seg_actividad, localidad=localidad,
                canal_pref=canal_pref)


def _edad_antiguedad(rng, seg_actividad):
    """Genera cohorte, edad y antiguedad (anios) correlacionadas. Devuelve (cohorte, edad, antig)."""
    n = len(seg_actividad)
    p_rec = np.array([C.P_RECIENTE_POR_SEG[s] for s in seg_actividad])
    es_reciente = rng.random(n) < p_rec
    cohorte = np.where(es_reciente, "acreditado_reciente", "ahorrador_historico")

    edad = np.empty(n)
    antig = np.empty(n)
    # cohorte reciente
    mr = es_reciente
    edad[mr] = np.clip(rng.normal(C.EDAD_RECIENTE_MU, C.EDAD_RECIENTE_SD, mr.sum()),
                       C.EDAD_RECIENTE_MIN, C.EDAD_RECIENTE_MAX)
    antig[mr] = np.clip(rng.exponential(C.ANTIG_RECIENTE_ESCALA, mr.sum()),
                        C.ANTIG_RECIENTE_MIN, C.ANTIG_RECIENTE_MAX)
    # cohorte historica
    mh = ~es_reciente
    edad[mh] = np.clip(rng.normal(C.EDAD_HISTORICO_MU, C.EDAD_HISTORICO_SD, mh.sum()),
                       C.EDAD_HISTORICO_MIN, C.EDAD_HISTORICO_MAX)
    antig[mh] = np.clip(C.ANTIG_HISTORICO_BASE + rng.exponential(C.ANTIG_HISTORICO_ESCALA, mh.sum()),
                        C.ANTIG_HISTORICO_BASE, C.ANTIG_HISTORICO_MAX)
    # restriccion: se dio de alta como adulto -> antiguedad <= edad - 18
    antig = np.minimum(antig, edad - 18)
    antig = np.maximum(antig, 0.3)
    return cohorte, edad, antig


def generate(suc=None):
    rng = np.random.default_rng(C.SEED_SOCIO)
    if suc is None:
        suc = gen_dim_sucursal.generate()
    sucs = suc.to_dict("records")

    # ---------- (1) SOCIOS ACTIVOS: 45.000 ----------
    n = C.SOCIOS
    base = _atributos_base(rng, n, sucs)
    cohorte, edad, antig = _edad_antiguedad(rng, base["seg_actividad"])

    fecha_nacimiento = [(REF - pd.Timedelta(days=int(a * 365.25 + rng.integers(0, 365)))).strftime("%Y-%m-%d")
                        for a in edad]
    # fecha_alta = antiguedad hacia atras desde REF, acotada a la fundacion de la coop: un socio
    # no puede ingresar antes de que exista la cooperativa. Mismo piso que la rama de bajas
    # (la cola de ANTIG_HISTORICO_MAX=20 desde 2026 alcanzaba 2005; se recorta a 2006-01-01).
    _fund = pd.Timestamp(C.FUNDACION_COOP)
    fecha_alta = [max(REF - pd.Timedelta(days=int(t * 365.25 + rng.integers(0, 365))), _fund).strftime("%Y-%m-%d")
                  for t in antig]

    # capital social: lognormal reescalada al agregado $143,6M (solo activos)
    cap_raw = rng.lognormal(mean=0.0, sigma=C.CAP_SOCIAL_SIGMA, size=n)
    cap = np.round(cap_raw * (C.CAPITAL_SOCIAL_TOTAL / cap_raw.sum()), 2)

    activos = pd.DataFrame({
        "socio_id": np.arange(1, n + 1),
        "sucursal_id": base["sucursal_id"],
        "fecha_alta": fecha_alta,
        "fecha_baja": None,
        "estatus": "activo",
        "genero": base["genero"],
        "fecha_nacimiento": fecha_nacimiento,
        "actividad_economica": base["actividad"],
        "plaza_tipo": base["plaza"],
        "localidad": base["localidad"],
        "canal_preferido": base["canal_pref"],
        "saldo_capital_social": cap,
        "seg_actividad": base["seg_actividad"],
        "seg_relacion": None,
        "cohorte_edad": cohorte,   # auxiliar de generacion (no es seg_relacion)
    })

    # ---------- (2) POOL DE BAJAS: churn 10% anual retroactivo ----------
    n_churned, baja_anios = _dimensiona_churn(rng)
    base_c = _atributos_base(rng, n_churned, sucs)
    # los que se van son mas propensos a ser cohorte reciente (churn grupal alto):
    # forzamos un sesgo subiendo P(reciente) via seg, ya capturado por seg_actividad.
    cohorte_c, edad_c, antig_c = _edad_antiguedad(rng, base_c["seg_actividad"])

    # baja: distribuida por anio segun la dinamica de stock; alta = baja - tenure
    baja_ts = pd.to_datetime([f"{y}-01-01" for y in baja_anios]) + pd.to_timedelta(
        rng.integers(0, 365, n_churned), unit="D")
    baja_ts = baja_ts.where(baja_ts <= REF, REF)  # ninguna baja despues del corte jun-2026
    # tenure hasta la baja: geometrica (media 1/churn=10a) acotada por edad y por la vida de la coop
    tenure = np.minimum(rng.geometric(C.CHURN_ANUAL, n_churned), C.ANIO_CORTE - C.ANIO_FUNDACION)
    tenure = np.minimum(tenure, np.maximum(edad_c - 18, 1)).astype(int)
    alta_ts = baja_ts - pd.to_timedelta((tenure * 365.25).astype(int), unit="D")
    alta_ts = alta_ts.where(alta_ts >= pd.Timestamp(f"{C.ANIO_FUNDACION}-01-01"),
                            pd.Timestamp(f"{C.ANIO_FUNDACION}-01-01"))
    # edad de nacimiento consistente con edad a la fecha de baja
    nac_c = [(bt - pd.Timedelta(days=int(a * 365.25 + rng.integers(0, 365)))).strftime("%Y-%m-%d")
             for a, bt in zip(edad_c, baja_ts)]

    bajas = pd.DataFrame({
        "socio_id": np.arange(n + 1, n + 1 + n_churned),
        "sucursal_id": base_c["sucursal_id"],
        "fecha_alta": [t.strftime("%Y-%m-%d") for t in alta_ts],
        "fecha_baja": [t.strftime("%Y-%m-%d") for t in baja_ts],
        "estatus": "baja",
        "genero": base_c["genero"],
        "fecha_nacimiento": nac_c,
        "actividad_economica": base_c["actividad"],
        "plaza_tipo": base_c["plaza"],
        "localidad": base_c["localidad"],
        "canal_preferido": base_c["canal_pref"],
        "saldo_capital_social": 0.0,   # retiraron su parte social
        "seg_actividad": base_c["seg_actividad"],
        "seg_relacion": None,
        "cohorte_edad": cohorte_c,
    })

    df = pd.concat([activos, bajas], ignore_index=True)
    return df


def _dimensiona_churn(rng):
    """Simulacion forward de stock 2006-2026 con altas aceleradas y churn 10%.
    Devuelve (n_churned_total, array de anios de baja)."""
    anios = np.arange(C.ANIO_FUNDACION, C.ANIO_CORTE + 1)
    a_curve = np.exp(C.ALTAS_ACEL * (anios - C.ANIO_FUNDACION))
    # calibra escala para que el stock activo final sea ~45.000
    escala = 1.0
    for _ in range(60):
        stock = 0.0
        for ai in a_curve:
            stock = stock * (1 - C.CHURN_ANUAL) + escala * ai
        escala *= C.SOCIOS / stock
    # recorre otra vez guardando altas y bajas por anio
    stock = 0.0
    bajas_por_anio = {}
    for y, ai in zip(anios, a_curve):
        bajas_y = int(round(C.CHURN_ANUAL * stock))
        if bajas_y > 0:
            bajas_por_anio[y] = bajas_y
        stock = stock * (1 - C.CHURN_ANUAL) + escala * ai
    baja_anios = np.concatenate([np.full(k, y) for y, k in bajas_por_anio.items()])
    return len(baja_anios), baja_anios


if __name__ == "__main__":
    import os
    df = generate()
    out = os.path.join(C.DATA_DIR, "dim_socio.csv")
    df.to_csv(out, index=False)
    act = df[df.estatus == "activo"]
    edad_act = (REF - pd.to_datetime(act.fecha_nacimiento)).dt.days / 365.25
    print(f"dim_socio: {len(df):,} filas ({len(act):,} activos + {len(df)-len(act):,} bajas)")
    print("Capital social agregado (activos): ${:,.1f}M (ancla $143,6M)".format(act.saldo_capital_social.sum() / 1e6))
    print("% femenino (activos): {:.1f}%".format((act.genero == 'F').mean() * 100))
    print("Edad media activos: {:.1f} anios".format(edad_act.mean()))
    print("Cohorte activos:\n", act.cohorte_edad.value_counts(normalize=True).round(3).to_string())
    dec = pd.cut(edad_act, bins=[18, 30, 40, 50, 60, 70, 80],
                 labels=["18-29", "30-39", "40-49", "50-59", "60-69", "70+"], right=False)
    print("Distribucion por decenio (activos):\n", dec.value_counts().sort_index().to_string())
    print("Antiguedad media activos: {:.1f} anios".format(
        ((REF - pd.to_datetime(act.fecha_alta)).dt.days / 365.25).mean()))
    print("Correlacion edad-antiguedad (activos): {:.3f}".format(
        np.corrcoef(edad_act, (REF - pd.to_datetime(act.fecha_alta)).dt.days / 365.25)[0, 1]))
    altas_y = pd.to_datetime(df.fecha_alta).dt.year
    print("Altas por quinquenio (todo el maestro):\n",
          pd.cut(altas_y, bins=[2005, 2010, 2015, 2020, 2027],
                 labels=["2006-10", "2011-15", "2016-20", "2021-26"]).value_counts().sort_index().to_string())
    bajas_y = pd.to_datetime(df[df.estatus == "baja"].fecha_baja).dt.year
    print("Bajas por quinquenio:\n",
          pd.cut(bajas_y, bins=[2005, 2010, 2015, 2020, 2027],
                 labels=["2006-10", "2011-15", "2016-20", "2021-26"]).value_counts().sort_index().to_string())
