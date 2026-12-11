"""
Deriva dim_socio.seg_relacion DESDE LOS HECHOS (B3 sub-bloque d). Se ejecuta despues de generar
cuentas y creditos: es el momento correcto, cuando el estado de relacion es observable, no supuesto.

Regla de derivacion (relacion ACTIVA vigente, no historica):
  tiene_credito = el socio tiene >=1 credito vigente (fact_credito.estatus='vigente')
  tiene_ahorro  = el socio tiene >=1 cuenta de captacion activa (dim_cuenta.estatus='activa', prod 3/4)
  seg_relacion:
    integral    -> credito Y ahorro
    acreditado  -> solo credito
    ahorrador   -> solo ahorro
    inactivo    -> ninguno vigente/activo (bajas, o churned con solo cuentas inactivas/fantasma)

Actualiza dim_socio en coop.db y en data/dim_socio.csv. No toca ninguna otra tabla.
"""
import os
import sqlite3
import pandas as pd
import config as C


def derive():
    con = sqlite3.connect(C.DB_PATH)
    soc = pd.read_sql("select socio_id from dim_socio", con)
    cred = pd.read_sql("select distinct socio_id from fact_credito where estatus='vigente'", con)
    ahor = pd.read_sql("select distinct socio_id from dim_cuenta where estatus='activa' "
                       "and producto_id in (3,4)", con)

    tiene_credito = set(cred.socio_id)
    tiene_ahorro = set(ahor.socio_id)

    def clasifica(sid):
        c, a = sid in tiene_credito, sid in tiene_ahorro
        if c and a:
            return "integral"
        if c:
            return "acreditado"
        if a:
            return "ahorrador"
        return "inactivo"

    soc["seg_relacion"] = soc.socio_id.map(clasifica)

    # persistir: update en DB (columna existente) + reescribir CSV con la columna poblada
    full = pd.read_sql("select * from dim_socio", con)
    full = full.drop(columns=["seg_relacion"]).merge(soc, on="socio_id", how="left")
    full.to_sql("dim_socio", con, if_exists="replace", index=False)
    con.commit()
    con.close()
    full.to_csv(os.path.join(C.DATA_DIR, "dim_socio.csv"), index=False)
    return soc.seg_relacion.value_counts()


if __name__ == "__main__":
    vc = derive()
    print("seg_relacion derivado y poblado desde los hechos:")
    for k, v in vc.items():
        print(f"  {k:<12} {v:>7,}")
    print(f"  {'TOTAL':<12} {vc.sum():>7,}")
