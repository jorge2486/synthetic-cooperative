"""
Generador dim_empleado (B3). 258 FTE activos, contrato v6:
frontline asesores grupal 44 + individual 26; cajeros 63; back office 27;
gerentes 18 (uno por sucursal); corporativo 80 (sucursal_id NULL, centro_costo corporativo).
Depende de dim_sucursal (para repartir el personal de sucursal por plaza).
"""
import numpy as np
import pandas as pd
import config as C
import gen_dim_sucursal


def _reparte(n, pesos, rng):
    """Reparte n unidades enteras entre len(pesos) buckets segun pesos, sumando exacto n."""
    pesos = np.asarray(pesos, dtype=float)
    pesos = pesos / pesos.sum()
    base = np.floor(n * pesos).astype(int)
    resto = n - base.sum()
    if resto > 0:
        # asigna el residuo a los buckets con mayor parte fraccionaria
        frac = n * pesos - np.floor(n * pesos)
        orden = np.argsort(frac)[::-1]
        for k in range(resto):
            base[orden[k % len(base)]] += 1
    return base


def generate(suc=None):
    rng = np.random.default_rng(C.SEED_EMPLEADO)
    if suc is None:
        suc = gen_dim_sucursal.generate()
    sucs = suc.to_dict("records")
    n_suc = len(sucs)

    # Peso de tamanio por plaza para repartir cajeros/back office/asesores
    peso_plaza = {"urbano": 1.6, "semiurbano": 1.0, "rural": 0.7}
    pesos_suc = np.array([peso_plaza[s["plaza_tipo"]] for s in sucs])

    # Asesores grupal se concentran en rural/semi; individual en urbano/semi
    peso_grupal = np.array([{"rural": 1.6, "semiurbano": 1.2, "urbano": 0.6}[s["plaza_tipo"]] for s in sucs])
    peso_indiv = np.array([{"urbano": 1.6, "semiurbano": 1.1, "rural": 0.5}[s["plaza_tipo"]] for s in sucs])

    n_grupal = _reparte(C.N_ASESORES_GRUPAL, peso_grupal, rng)
    n_indiv = _reparte(C.N_ASESORES_INDIVIDUAL, peso_indiv, rng)
    n_cajeros = _reparte(C.N_CAJEROS, pesos_suc, rng)
    n_back = _reparte(C.N_BACK_OFFICE, pesos_suc, rng)

    rows = []
    eid = 1

    def add(n, sucursal_id, centro, puesto, es_frontline, sueldo):
        nonlocal eid
        for _ in range(n):
            # antiguedad laboral: exponencial acotada, ingreso entre fundacion y jun-2026
            anios_ant = min(rng.exponential(4.5), 19)
            fecha_ing = pd.Timestamp("2026-06-30") - pd.Timedelta(days=int(anios_ant * 365))
            fecha_ing = max(fecha_ing, pd.Timestamp(C.FUNDACION_COOP))
            rows.append({
                "empleado_id": eid,
                "sucursal_id": sucursal_id,
                "centro_costo": centro,
                "puesto": puesto,
                "es_frontline": es_frontline,
                "sueldo_mensual": sueldo,
                "factor_carga_social": C.CARGA_SOCIAL,
                "fecha_ingreso": fecha_ing.strftime("%Y-%m-%d"),
                "fecha_baja": None,
                "estatus": "activo",
            })
            eid += 1

    for j, s in enumerate(sucs):
        sid = s["sucursal_id"]
        add(1, sid, "sucursal", "gerente", False, C.SUELDO_GERENTE)
        add(int(n_cajeros[j]), sid, "sucursal", "cajero", True, C.SUELDO_CAJERO)
        add(int(n_back[j]), sid, "sucursal", "back_office", False, C.SUELDO_BACK_OFFICE)
        add(int(n_grupal[j]), sid, "sucursal", "asesor_credito_grupal", True, C.SUELDO_ASESOR)
        add(int(n_indiv[j]), sid, "sucursal", "asesor_credito_individual", True, C.SUELDO_ASESOR)

    # Corporativo: sucursal_id NULL, centro_costo corporativo
    for puesto, _nombre, fte, sueldo in C.CORP_FUNCIONES:
        add(fte, None, "corporativo", puesto, False, sueldo)

    df = pd.DataFrame(rows)
    return df


if __name__ == "__main__":
    import os
    df = generate()
    out = os.path.join(C.DATA_DIR, "dim_empleado.csv")
    df.to_csv(out, index=False)
    print(f"dim_empleado: {len(df)} filas -> {out}")
    print(df.groupby("puesto").size())
    print("Frontline asesores:", df[df.puesto.str.startswith("asesor")].shape[0])
    print("Corporativo:", df[df.centro_costo == "corporativo"].shape[0])
