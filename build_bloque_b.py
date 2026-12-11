"""
Orquestador B3 sub-bloque (b): cartera + calendarios de pago.
Genera dim_grupo, fact_credito, fact_calendario_pagos (semilla fija) sobre las
dimensiones de (a), escribe CSV en data/ y las agrega a coop.db.
Los datos NUNCA salen de data/ hacia el vault ni Drive.
"""
import os
import sqlite3
import config as C
import gen_cartera


def main():
    tablas = gen_cartera.generate()
    for nombre, df in tablas.items():
        df.to_csv(os.path.join(C.DATA_DIR, f"{nombre}.csv"), index=False)
    con = sqlite3.connect(C.DB_PATH)
    for nombre, df in tablas.items():
        df.to_sql(nombre, con, if_exists="replace", index=False)
    con.commit()
    con.close()
    print("=" * 60)
    print("B3 sub-bloque (b) generado -> data/ (CSV + coop.db)")
    print("=" * 60)
    for nombre, df in tablas.items():
        print(f"  {nombre:<24} {len(df):>9,} filas")
    return tablas


if __name__ == "__main__":
    main()
