"""
Orquestador B3 sub-bloque (c): captacion, saldos, fondeo, inversiones, transaccional,
gasto operativo, cobranza. Genera las tablas sobre las dimensiones/cartera de (a)+(b),
escribe CSV en data/ y las agrega a coop.db. Los datos NUNCA salen de data/.

Se construye por slices; cada generador reconcilia su parte con el contrato v6.
Slice 1 (foundation): captacion + fondeo + inversiones + saldos mensuales.
"""
import os
import sqlite3
import config as C
import gen_captacion
import gen_fondeo
import gen_saldos
import gen_transaccional
import gen_gasto
import gen_recuperaciones
import gen_cobranza


GENERADORES = [gen_captacion, gen_fondeo, gen_saldos, gen_transaccional, gen_gasto,
               gen_recuperaciones, gen_cobranza]


def main():
    tablas = {}
    for g in GENERADORES:
        tablas.update(g.generate())
    for nombre, df in tablas.items():
        df.to_csv(os.path.join(C.DATA_DIR, f"{nombre}.csv"), index=False)
    con = sqlite3.connect(C.DB_PATH)
    for nombre, df in tablas.items():
        df.to_sql(nombre, con, if_exists="replace", index=False)
    con.commit()
    con.close()
    print("=" * 60)
    print("B3 sub-bloque (c) [foundation + transaccional/gasto + cobranza/recuperaciones]"
          " -> data/ (CSV + coop.db)")
    print("=" * 60)
    for nombre, df in tablas.items():
        print(f"  {nombre:<26} {len(df):>9,} filas")
    return tablas


if __name__ == "__main__":
    main()
