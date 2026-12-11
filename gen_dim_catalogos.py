"""
Generadores de catalogos fijos (B3): dim_producto, dim_canal, dim_calificacion,
dim_actividad (TDABC 2 familias, supuestos s7), dim_driver (s12), dim_costo_unitario (s8).
Son catalogos deterministas (sin aleatoriedad) copiados literalmente de supuestos.md v3.
Una funcion por tabla; se escriben todos como CSV al ejecutar el modulo.
"""
import pandas as pd
import config as C


def dim_producto():
    return pd.DataFrame(C.PRODUCTOS, columns=["producto_id", "tipo", "familia", "nombre"])


def dim_canal():
    return pd.DataFrame(C.DIM_CANAL, columns=["canal_id", "nombre", "tipo", "tiene_costo_fijo"])


def dim_calificacion():
    rows = [{"calificacion": c, "rango_mora_min": lo, "rango_mora_max": hi, "pct_provision": p}
            for c, lo, hi, p in C.CALIFICACIONES]
    return pd.DataFrame(rows)


def dim_actividad():
    # (nombre_actividad, categoria, familia, puesto_asociado, minutos_estandar, unidad, producto_aplica)
    acts = [
        # Familia CAPTACION
        ("apertura_cuenta_vista", "captacion", "captacion", "cajero", 25, "por_cuenta", "ahorro_vista"),
        ("apertura_deposito_plazo", "captacion", "captacion", "cajero", 20, "por_cuenta", "plazo"),
        ("alta_socio_capital", "captacion", "captacion", "back_office", 35, "por_alta", None),
        ("gestion_cuenta_vista", "servicio", "captacion", "back_office", 1.5, "por_cuenta_mes", "ahorro_vista"),
        ("gestion_cuenta_plazo", "servicio", "captacion", "back_office", 3, "por_cuenta_mes", "plazo"),
        ("transaccion_ventanilla_captacion", "transaccion", "captacion", "cajero", 6, "por_transaccion", None),
        ("transaccion_digital_captacion", "transaccion", "captacion", "back_office", 0.3, "por_transaccion", None),
        ("corte_arqueo_caja", "servicio", "captacion", "cajero", 40, "por_cajero_dia", None),
        # Familia CREDITO
        ("originar_grupal_ciclo1", "originacion", "credito", "asesor_credito_grupal", 45, "por_credito", "grupal"),
        ("originar_grupal_renovacion", "originacion", "credito", "asesor_credito_grupal", 10, "por_credito", "grupal"),
        ("originar_individual_nuevo", "originacion", "credito", "asesor_credito_individual", 160, "por_credito", "individual"),
        ("originar_individual_renovacion", "originacion", "credito", "asesor_credito_individual", 75, "por_credito", "individual"),
        ("originar_reestructura", "originacion", "credito", "asesor_credito_individual", 110, "por_credito", "individual"),
        # Sesion grupal: minuto NETO por sesion tras correccion fisica de ruteo (s7). El traslado
        # redondo por salida (urbano 10 / semi 40 / rural 80 min) se prorratea entre 2 sesiones por
        # salida a la misma zona -> traslado/sesion 5/20/40; mas atencion+cobranza en sesion ~90-95.
        # Netos: urbano 100 / semi 110 / rural 135. (Antes 105/130/175 asumian viaje individual.)
        ("sesion_pago_grupal_urbano", "cobranza", "credito", "asesor_credito_grupal", 100, "por_sesion_grupo", "grupal"),
        ("sesion_pago_grupal_semiurbano", "cobranza", "credito", "asesor_credito_grupal", 110, "por_sesion_grupo", "grupal"),
        ("sesion_pago_grupal_rural", "cobranza", "credito", "asesor_credito_grupal", 135, "por_sesion_grupo", "grupal"),
        ("gestion_individual_sano", "cobranza", "credito", "asesor_credito_individual", 8, "por_loan_mes", "individual"),
        ("gestion_individual_mora", "cobranza", "credito", "asesor_credito_individual", 95, "por_loan_mes", "individual"),
        ("transaccion_ventanilla_credito", "transaccion", "credito", "cajero", 6, "por_transaccion", None),
        ("transaccion_digital_credito", "transaccion", "credito", "back_office", 0.3, "por_transaccion", None),
        ("comite_credito", "servicio", "credito", "asesor_credito_individual", 90, "por_asesor_semana", "individual"),
    ]
    cols = ["nombre_actividad", "categoria", "familia", "puesto_asociado",
            "minutos_estandar", "unidad", "producto_aplica"]
    df = pd.DataFrame(acts, columns=cols)
    df.insert(0, "actividad_id", range(1, len(df) + 1))
    return df


def dim_driver():
    drivers = [
        ("direccion", "headcount", "institucion", "Direccion / RH / matriz por headcount"),
        ("rh", "headcount", "institucion", "Recursos humanos por headcount"),
        ("riesgos", "saldo_cartera", "producto", "Riesgos por saldo de cartera"),
        ("ti", "num_transacciones", "canal", "TI / core / app por nº de transacciones"),
        ("cumplimiento", "headcount_saldo", "institucion", "Cumplimiento/PLD por headcount + saldo"),
        ("auditoria", "headcount_saldo", "institucion", "Auditoria por headcount + saldo"),
        ("juridico", "headcount_saldo", "institucion", "Juridico por headcount + saldo"),
        ("tesoreria", "saldo_tesoreria", "institucion", "Tesoreria/ALM por saldo de tesoreria"),
    ]
    return pd.DataFrame(drivers, columns=["concepto_gasto", "driver", "nivel_asignacion", "nota"])


def dim_costo_unitario():
    # (concepto, canal_id, producto_id, valor, unidad, fuente_benchmark)
    costos = [
        ("plataforma_app", 3, None, 280000, "mensual_fijo", "supuestos s8"),
        ("atm_fijo", 4, None, 18000, "mensual_fijo_por_atm", "supuestos s8 (22 ATM)"),
        ("interchange_debito", None, 5, 0.009, "pct_por_compra", "supuestos s8 (0,9% neto)"),
        ("switch_debito", None, 5, 1.50, "por_transaccion", "supuestos s8"),
        ("emision_plastico", None, 5, 40, "por_plastico", "supuestos s8"),
        ("seguro_saldo_deudor_grupal", None, 1, 0.012, "pct_saldo_anual", "supuestos s8"),
        ("seguro_saldo_deudor_individual", None, 2, 0.006, "pct_saldo_anual", "supuestos s8"),
        ("focoop", None, None, 0.0015, "pct_captacion_anual", "supuestos s8 (vista+plazo)"),
        ("core_bancario", None, None, 150, "por_socio_anual", "supuestos s8"),
        ("comision_corresponsal", 2, None, 6, "por_transaccion", "supuestos s8"),
        ("comision_spei", None, None, 8, "por_operacion", "supuestos s8.1"),
        ("comision_atm_ajeno", 4, None, 12, "por_evento", "supuestos s8.1"),
    ]
    cols = ["concepto", "canal_id", "producto_id", "valor", "unidad", "fuente_benchmark"]
    return pd.DataFrame(costos, columns=cols)


TABLAS = {
    "dim_producto": dim_producto,
    "dim_canal": dim_canal,
    "dim_calificacion": dim_calificacion,
    "dim_actividad": dim_actividad,
    "dim_driver": dim_driver,
    "dim_costo_unitario": dim_costo_unitario,
}


if __name__ == "__main__":
    import os
    for nombre, fn in TABLAS.items():
        df = fn()
        out = os.path.join(C.DATA_DIR, f"{nombre}.csv")
        df.to_csv(out, index=False)
        print(f"{nombre}: {len(df)} filas -> {out}")
