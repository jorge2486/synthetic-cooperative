"""
Generador de gestion de cobranza (B3 sub-bloque c, slice 3): fact_gestion_cobranza.
Panel MENSUAL (12m) de gestion sobre creditos en MORA (calificacion B/C/D/E vigentes).
Insumo del costeo TDABC de cobranza (actividad 'gestion_individual_mora' 95 min/loan/mes) y de B5
(quien recibe gestion, intensidad por calificacion, resultado). Se usa el stock de mora del
snapshot como estado estacionario del ano (documentado en s6.1): la mora vive en un stock
rotativo; cada credito en mora recibe gestion mensual segun su calificacion.

Anti doble conteo (B1): la mora GRUPAL se gestiona DENTRO de la sesion quincenal (ya costeada en
la actividad de sesion). Aqui se registra con minutos_gestion=0 (visibilidad B5, sin costo extra).
La mora INDIVIDUAL si genera gestion dedicada (llamada/carta/visita), con minutos que alimentan TDABC.
"""
import numpy as np
import pandas as pd
import sqlite3
import config as C

# calificacion -> (num_gestiones_base, minutos_por_gestion, tipo_gestion)
GEST = {
    "B": (1, 15, "llamada"),
    "C": (2, 25, "llamada+carta"),
    "D": (3, 45, "visita"),
    "E": (4, 60, "visita+prejudicial"),
}


def generate():
    rng = np.random.default_rng(C.SEED_COBRANZA + 1)
    con = sqlite3.connect(C.DB_PATH)
    mora = pd.read_sql(
        "select credito_id, socio_id, producto_id, sucursal_id, calificacion, dias_mora "
        "from fact_credito where estatus='vigente' and calificacion in ('B','C','D','E')", con)
    con.close()

    per = [p.strftime("%Y-%m") for p in pd.period_range(end="2026-06", periods=C.MESES_TRANSACCION, freq="M")]
    cid = mora.credito_id.to_numpy(); sid = mora.socio_id.to_numpy()
    pid = mora.producto_id.to_numpy(); suc = mora.sucursal_id.to_numpy()
    cal = mora.calificacion.to_numpy(); dm = mora.dias_mora.to_numpy()

    filas = []
    for i in range(len(mora)):
        ng0, mpg, tipo = GEST[cal[i]]
        es_grupal = pid[i] == 1
        for p in per:
            ng = ng0 + int(rng.integers(0, 2))
            if es_grupal:
                minutos, tp = 0, "en_sesion"
                res = rng.choice(["pago", "promesa", "sin_contacto"], p=[0.60, 0.25, 0.15])
            else:
                minutos, tp = ng * mpg, tipo
                res = rng.choice(["pago", "promesa", "sin_contacto"], p=[0.45, 0.30, 0.25])
            filas.append(dict(
                periodo=p, credito_id=int(cid[i]), socio_id=int(sid[i]), producto_id=int(pid[i]),
                sucursal_id=int(suc[i]), calificacion=cal[i], dias_mora=int(dm[i]),
                tipo_gestion=tp, num_gestiones=ng, minutos_gestion=int(minutos), resultado=res))
    return dict(fact_gestion_cobranza=pd.DataFrame(filas))


if __name__ == "__main__":
    t = generate()
    f = t["fact_gestion_cobranza"]
    print(f"fact_gestion_cobranza: {len(f):,} filas ({f.periodo.nunique()} meses x {f.credito_id.nunique():,} creditos en mora)")
    ind = f[f.producto_id == 2]
    print(f"  individual en mora: {ind.credito_id.nunique():,} creditos | "
          f"gestion promedio {ind.groupby(['credito_id','periodo']).minutos_gestion.sum().mean():.0f} min/loan/mes (ancla catalogo 95)")
    print(f"  grupal en mora (en sesion, 0 min extra): {f[f.producto_id==1].credito_id.nunique():,} creditos")
    print(f"  resultados individual: {dict((ind.resultado.value_counts(normalize=True)*100).round(0))}")
