"""
Orquestador B3 sub-bloque (a): dimensiones + maestro de socios.
Corre cada generador (semilla fija), escribe los CSV en data/ y arma coop.db (SQLite).
Los datos NUNCA salen de data/ hacia el vault ni Drive.
"""
import os
import sqlite3
import config as C
import gen_dim_fecha
import gen_dim_sucursal
import gen_dim_empleado
import gen_dim_socio
import gen_dim_catalogos as cat


def main():
    tablas = {}

    # Catalogos deterministas
    for nombre, fn in cat.TABLAS.items():
        tablas[nombre] = fn()

    # Dimensiones generadas (respetan dependencias)
    tablas["dim_fecha"] = gen_dim_fecha.generate()
    suc = gen_dim_sucursal.generate()
    tablas["dim_sucursal"] = suc
    tablas["dim_empleado"] = gen_dim_empleado.generate(suc)
    tablas["dim_socio"] = gen_dim_socio.generate(suc)

    # Escribe CSV
    for nombre, df in tablas.items():
        df.to_csv(os.path.join(C.DATA_DIR, f"{nombre}.csv"), index=False)

    # Arma SQLite
    con = sqlite3.connect(C.DB_PATH)
    for nombre, df in tablas.items():
        df.to_sql(nombre, con, if_exists="replace", index=False)
    con.commit()
    con.close()

    print("=" * 60)
    print("B3 sub-bloque (a) generado -> data/ (CSV + coop.db)")
    print("=" * 60)
    for nombre, df in tablas.items():
        print(f"  {nombre:<22} {len(df):>7,} filas")
    return tablas


if __name__ == "__main__":
    main()
