"""
Generador dim_fecha (B3). Calendario diario jul-2022 a jun-2026.
Marca quincenas (dia 15 y fin de mes), fin de mes, fin de semana y estacionalidad.
"""
import pandas as pd
import config as C

MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
            "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def generate():
    fechas = pd.date_range(C.FECHA_INICIO, C.FECHA_FIN, freq="D")
    df = pd.DataFrame({"fecha": fechas})
    df["anio"] = df["fecha"].dt.year
    df["mes"] = df["fecha"].dt.month
    df["dia"] = df["fecha"].dt.day
    df["trimestre"] = df["fecha"].dt.quarter
    df["dia_semana"] = df["fecha"].dt.dayofweek  # 0=lunes
    df["nombre_mes"] = df["mes"].map(lambda m: MESES_ES[m - 1])
    fin_mes = df["fecha"].dt.is_month_end
    df["es_fin_mes"] = fin_mes
    df["es_quincena"] = (df["dia"] == 15) | fin_mes
    df["es_finde"] = df["dia_semana"] >= 5
    df["es_diciembre"] = df["mes"] == 12
    df["fecha"] = df["fecha"].dt.strftime("%Y-%m-%d")
    return df


if __name__ == "__main__":
    import os
    df = generate()
    out = os.path.join(C.DATA_DIR, "dim_fecha.csv")
    df.to_csv(out, index=False)
    print(f"dim_fecha: {len(df):,} filas -> {out}")
