"""
Generador dim_sucursal (B3). 18 sucursales (1 matriz + 17) en 3 estados.
Mezcla de plaza reconciliada con opex (6 urbano / 7 semi / 5 rural).
Renta mensual toma los valores de supuestos.md s9 por plaza.
"""
import numpy as np
import pandas as pd
import config as C

RENTA_PLAZA = {"urbano": 45000, "semiurbano": 28000, "rural": 13000}
M2_PLAZA = {"urbano": 320, "semiurbano": 210, "rural": 120}
# Coordenadas aproximadas por estado (centro de cada plaza + jitter)
COORD_ESTADO = {
    "Puebla":   (19.04, -98.20),
    "Oaxaca":   (17.06, -96.72),
    "Veracruz": (19.17, -96.13),
}
MUNICIPIOS = {
    "Puebla":   ["Puebla", "Tehuacan", "Atlixco", "San Martin Texmelucan", "Izucar de Matamoros", "Zacatlan"],
    "Oaxaca":   ["Oaxaca de Juarez", "Tlaxiaco", "Huajuapan de Leon", "Tuxtepec", "Salina Cruz", "Ejutla"],
    "Veracruz": ["Xalapa", "Cordoba", "Orizaba", "Martinez de la Torre", "Coatepec", "Perote"],
}


def generate():
    rng = np.random.default_rng(C.SEED_SUCURSAL)
    plazas = list(C.PLAZAS)  # 6 urb / 7 semi / 5 rural
    rng.shuffle(plazas)
    # Reparte 18 sucursales entre 3 estados (6 c/u)
    estados_asignados = (C.ESTADOS * 6)[:C.N_SUCURSALES]
    rng.shuffle(estados_asignados)

    rows = []
    contador_muni = {e: 0 for e in C.ESTADOS}
    for i in range(C.N_SUCURSALES):
        estado = estados_asignados[i]
        plaza = plazas[i]
        idx_m = contador_muni[estado] % len(MUNICIPIOS[estado])
        municipio = MUNICIPIOS[estado][idx_m]
        contador_muni[estado] += 1
        lat0, lon0 = COORD_ESTADO[estado]
        lat = round(lat0 + rng.normal(0, 0.35), 4)
        lon = round(lon0 + rng.normal(0, 0.35), 4)
        # antiguedad: sucursales mas viejas primero
        anio_ap = int(rng.integers(2006, 2022))
        mes_ap = int(rng.integers(1, 13))
        rows.append({
            "sucursal_id": i + 1,
            "nombre": f"Suc {municipio}",
            "estado": estado,
            "municipio": municipio,
            "plaza_tipo": plaza,
            "fecha_apertura": f"{anio_ap}-{mes_ap:02d}-01",
            "es_matriz": False,
            "m2": M2_PLAZA[plaza] + int(rng.integers(-30, 31)),
            "renta_mensual": RENTA_PLAZA[plaza],
            "lat": lat,
            "lon": lon,
        })
    df = pd.DataFrame(rows)
    # La matriz es una sucursal urbana en el estado con mas presencia (Puebla si aplica)
    urbanas = df[df["plaza_tipo"] == "urbano"].index
    matriz_idx = urbanas[0]
    df.loc[matriz_idx, "es_matriz"] = True
    df.loc[matriz_idx, "nombre"] = f"Matriz {df.loc[matriz_idx, 'municipio']}"
    return df


if __name__ == "__main__":
    import os
    df = generate()
    out = os.path.join(C.DATA_DIR, "dim_sucursal.csv")
    df.to_csv(out, index=False)
    print(f"dim_sucursal: {len(df)} filas -> {out}")
    print(df.groupby(["estado", "plaza_tipo"]).size())
