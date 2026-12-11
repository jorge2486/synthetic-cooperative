"""
Config compartida de los generadores B3 - FSP Sintetica.
Semilla fija por tabla (reproducibilidad). Los datos (CSV/SQLite) viven SOLO en
coop-sintetica/data/; NUNCA se copian al vault ni a Drive.
Todos los parametros anclados vienen de supuestos.md v3 y del contrato v6
(pnl_provisional.py). Ningun numero magico sin origen.
"""
import os

# ===== RUTAS =====
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "coop.db")
os.makedirs(DATA_DIR, exist_ok=True)

# ===== SEMILLAS POR TABLA (una por generador, reproducible standalone) =====
SEED_FECHA = 20260709
SEED_SUCURSAL = 20260710
SEED_EMPLEADO = 20260711
SEED_SOCIO = 20260712
SEED_CARTERA = 20260713

# ===== HORIZONTE TEMPORAL =====
# Originaciones 4 anios atras; saldos/fondeo/gasto/inversiones 24 meses;
# transaccional 12 meses. dim_fecha cubre el span maximo.
FECHA_INICIO = "2022-07-01"
FECHA_FIN = "2026-06-30"
FUNDACION_COOP = "2006-01-01"   # ~20 anios de antiguedad institucional

# ===== ESTRUCTURA (supuestos.md s1) =====
SOCIOS = 45000
N_SUCURSALES = 18               # 1 matriz + 17; mezcla plaza 6 urbano / 7 semi / 5 rural
CAPITAL_SOCIAL_TOTAL = 143.6e6  # 11% del fondeo (s2); ancla del agregado de capital social

# Estados (3) y su mezcla de plazas. Perfil captador del centro-sur de Mexico.
ESTADOS = ["Puebla", "Oaxaca", "Veracruz"]

# ===== MEZCLA DE PLAZA POR SUCURSAL (reconcilia con opex s9: 6 urb / 7 semi / 5 rural) =====
PLAZAS = ["urbano"] * 6 + ["semiurbano"] * 7 + ["rural"] * 5

# ===== HEADCOUNT (contrato v6 / supuestos s10) =====
# ATENCION (confirmado con Jorge): la dotacion de asesores NO queda congelada por herencia de v6.
# Estos valores son el punto de partida; en B3-b/c se RECALCULA la demanda TDABC con el catalogo
# nuevo (dim_actividad, 2 familias) sobre la cartera y drivers reales generados, y se REGENERA
# dim_empleado si la demanda cambia. La utilizacion resultante se valida vs banda v6 (85-90%).
# Grupal redimensionado tras recalculo TDABC (slice 3): catalogo aprobado con correccion de ruteo
# (sesion 100/110/135) -> demanda 50,97 FTE x 1,12 (regla unica) = ceil 58. Util 87,9% (banda 85-90),
# carga efectiva 353 acred/asesor (banda 330-380). Antes 44 (placeholder 90 min de v6). Cajeros SIN cambio.
N_ASESORES_GRUPAL = 58
N_ASESORES_INDIVIDUAL = 26
N_CAJEROS = 63
N_BACK_OFFICE = 27
N_GERENTES = 18
# Corporativo por funcion (congelado de v6). (puesto, fte, sueldo_mensual)
CORP_FUNCIONES = [
    ("direccion", "direccion general + adjuntos", 4, 90000),
    ("cumplimiento", "cumplimiento / PLD", 10, 35000),
    ("auditoria", "auditoria interna", 8, 38000),
    ("riesgos", "riesgos (credito/mercado/liquidez)", 8, 42000),
    ("juridico", "juridico", 6, 40000),
    ("rh", "recursos humanos", 8, 32000),
    ("tesoreria", "tesoreria / ALM", 6, 45000),
    ("ti", "tecnologia (TI)", 12, 40000),
    ("finanzas", "finanzas / contabilidad", 10, 38000),
    ("operaciones", "operaciones / procesos", 8, 34000),
]
N_CORPORATIVO = sum(f for _, _, f, _ in CORP_FUNCIONES)  # 80

# Sueldos frontline/sucursal (s9)
SUELDO_ASESOR = 12000
SUELDO_CAJERO = 10500
SUELDO_BACK_OFFICE = 11000
SUELDO_GERENTE = 32000
BONO_ASESOR = 0.175
CARGA_SOCIAL = 1.35

# ===== SEGMENTACION DE SOCIOS =====
# genero: base amplia con sesgo femenino (metodologia grupal). Fuente: perfil coop inclusiva.
PCT_FEMENINO = 0.58

# ===== ESTRUCTURA DE EDAD / ANTIGUEDAD (BIMODAL, correlacionada) =====
# Dos cohortes de una captadora madura:
#  - ahorrador_historico: nucleo de ahorro viejo (45-78), alta antiguedad (~2006-2016).
#  - acreditado_reciente: capa grupal/microfinanciera (24-50), entro en los ultimos ~10 anios.
# La probabilidad de pertenecer a la cohorte reciente depende de seg_actividad
# (grupal/microempresario mas joven; ahorrador puro asalariado/agricultor/hogar mas viejo).
P_RECIENTE_POR_SEG = {
    "microempresario": 0.72,   # comercio/servicios/taller/transporte: nucleo grupal joven
    "profesional": 0.55,
    "hogar": 0.50,
    "asalariado": 0.45,
    "agricultor": 0.42,        # ahorrador puro, mas viejo y antiguo
}
# Edad por cohorte (media objetivo global ~43-44 con la mezcla de seg de arriba)
EDAD_RECIENTE_MU, EDAD_RECIENTE_SD, EDAD_RECIENTE_MIN, EDAD_RECIENTE_MAX = 35, 6, 24, 50
EDAD_HISTORICO_MU, EDAD_HISTORICO_SD, EDAD_HISTORICO_MIN, EDAD_HISTORICO_MAX = 56, 7, 45, 78
# Antiguedad como socio por cohorte (anios). Reciente: decada microfinanciera. Historico: fundacion.
ANTIG_RECIENTE_ESCALA, ANTIG_RECIENTE_MIN, ANTIG_RECIENTE_MAX = 3.5, 0.3, 10.0
ANTIG_HISTORICO_BASE, ANTIG_HISTORICO_ESCALA, ANTIG_HISTORICO_MAX = 8.0, 4.5, 20.0

# ===== DINAMICA DE ALTAS / BAJAS (supuestos s14) =====
CHURN_ANUAL = 0.10                 # 10% anual (s14), aplicado retroactivamente
ALTAS_ACEL = 0.15                  # aceleracion de altas en la decada microfinanciera (exp)
ANIO_FUNDACION = 2006
ANIO_CORTE = 2026                  # datos a jun-2026

# Actividad economica -> ponderacion por plaza (rural mas agricola, urbano mas servicios/comercio).
ACTIVIDADES = [
    "comercio_menor", "servicios", "agricultura", "manufactura_taller",
    "transporte", "empleado_asalariado", "hogar", "profesional_independiente",
]
# pesos por plaza (mismo orden que ACTIVIDADES)
PESOS_ACTIVIDAD = {
    "urbano":      [0.24, 0.22, 0.03, 0.08, 0.06, 0.22, 0.08, 0.07],
    "semiurbano":  [0.26, 0.16, 0.14, 0.09, 0.07, 0.15, 0.09, 0.04],
    "rural":       [0.22, 0.10, 0.34, 0.06, 0.06, 0.09, 0.11, 0.02],
}
# Mapeo actividad -> seg_actividad (segmento comercial de salida)
SEG_ACTIVIDAD = {
    "comercio_menor": "microempresario",
    "servicios": "microempresario",
    "manufactura_taller": "microempresario",
    "transporte": "microempresario",
    "profesional_independiente": "profesional",
    "empleado_asalariado": "asalariado",
    "agricultura": "agricultor",
    "hogar": "hogar",
}

# Canal preferido (app infrautilizada -> peso bajo). Sesgo por plaza.
CANALES = ["sucursal", "corresponsal", "app", "atm"]
PESOS_CANAL = {
    "urbano":      [0.50, 0.18, 0.14, 0.18],
    "semiurbano":  [0.58, 0.22, 0.08, 0.12],
    "rural":       [0.64, 0.26, 0.04, 0.06],
}

# Capital social por socio: lognormal reconciliada al agregado $143,6M.
# media objetivo = CAPITAL_SOCIAL_TOTAL / SOCIOS ~ $3.191
CAP_SOCIAL_SIGMA = 0.8   # dispersion moderada; se reescala para clavar el agregado

# ===== CARTERA / CREDITO (B3 sub-bloque b) =====
# Snapshot de reconciliacion (jun-2026): contrato v6 / supuestos s1.
VIGENTES_GRUPAL = 18000        # creditos grupales vigentes hoy
VIGENTES_INDIVIDUAL = 6700     # creditos individuales vigentes hoy
TICKET_GRUPAL = 14000          # monto promedio grupal (ancla $252,0M)
TICKET_INDIVIDUAL = 67000      # monto promedio individual (ancla $448,9M)
GRUPO_TAM = 12
CRECIMIENTO_CARTERA = 0.10     # 10% anual (s14), trayectoria hacia atras desde el snapshot

# Grupal: ciclo 4 meses, sesion quincenal (8 pagos), tasa 40% nominal.
GRUPAL_PLAZO_MESES = 4
GRUPAL_PAGOS = 8               # quincenal en 4 meses
GRUPAL_PERIODOS_ANIO = 26      # base quincenal
TASA_GRUPAL = 0.40
GRUPAL_RENOVA = 0.80           # renovacion de ciclo (s14)
GRUPAL_DESERTA = 0.20          # desercion entre ciclos (s14, rango 15-25%)
GRUPAL_DEFAULT_CICLO = 0.010   # prob de castigo por ciclo (calibra a ~3% anual de saldo)
GRUPAL_CUMPLIDO = 0.88         # % socios cumplidos (bonificacion puntual)
# El ticket crece por ciclo (escalonamiento tipico de metodologia grupal).
# NOTA DE RECONCILIACION: el $14K/$67K del contrato v6 es la CARTERA DE BALANCE
# (saldo insoluto promedio, base del P&L y del ROA), NO el monto de originacion.
# En un libro que amortiza, la originacion es ~1,6-1,8x el saldo insoluto promedio.
# Por eso el ticket de originacion se escala para que el saldo insoluto vigente
# promedie $14K (grupal) / $67K (individual) y el agregado clave $252M / $448,9M.
GRUPAL_TICKET_CICLO1 = 16800
GRUPAL_TICKET_CREC_CICLO = 0.09   # +9% por ciclo
GRUPAL_TICKET_CAP = 45000

# Individual: ciclo 15 meses, pago mensual (15 pagos), tasa 24% nominal.
INDIV_PLAZO_MESES = 15
INDIV_PAGOS = 15
INDIV_PERIODOS_ANIO = 12
TASA_INDIVIDUAL = 0.24
INDIV_RENOVA = 0.70
INDIV_PREPAGO = 0.12           # % de creditos que prepagan antes del termino (s14)
INDIV_DEFAULT_VIDA = 0.05      # prob de castigo en la vida del credito (calibra a ~4% anual)
INDIV_CUMPLIDO = 0.85
INDIV_TICKET_CICLO1 = 101000
INDIV_TICKET_CREC_CICLO = 0.10
INDIV_TICKET_CAP = 200000

# Comisiones de apertura (s3)
COM_APERTURA_GRUPAL = 0.010
COM_APERTURA_INDIVIDUAL = 0.005

# Parte de la historia de credito que cuelga de socios HOY DE BAJA (evita subestimar
# mora/castigos 2022-2024). Cadenas iniciadas por socios que luego se dieron de baja.
PCT_CADENAS_BAJA_GRUPAL = 0.28
PCT_CADENAS_BAJA_INDIVIDUAL = 0.18

# ===== CALIFICACIONES (dim_calificacion, supuestos s6.2) =====
CALIFICACIONES = [
    ("A", 0, 0, 0.005),
    ("B", 1, 30, 0.07),
    ("C", 31, 90, 0.30),
    ("D", 91, 180, 0.60),
    ("E", 181, 99999, 1.00),
]

# Rezago operativo de castigo (supuestos s6.3): la coop no castiga en automatico al
# cruzar 180 dias de mora; el consejo de administracion procesa la baja contable 60-90
# dias despues del umbral. Por eso la cartera VIGENTE puede tener saldo en E (mora
# 181..180+rezago) sin fuga: son creditos en transito al castigo, aun no aprobados.
# Mas alla de 180+rezago un credito vigente seria fuga (no puede seguir vivo): se castiga.
REZAGO_CASTIGO_MIN = 60
REZAGO_CASTIGO_MAX = 90

# ===== TOLERANCIAS DEL VALIDADOR (sub-bloque d, seccion 0) =====
# Regla formal, sin juicio caso por caso: dentro de tolerancia PASA; fuera se REPORTA
# y se DETIENE (no se ajusta). Compuerta de verosimilitud, no funcion objetivo.
TOL_SALDO_PRODUCTO = 0.02     # +/-2% en saldo insoluto por producto vs ancla v6
TOL_RATIO_S0 = 0.005          # +/-0,5pp en ratios seccion 0 (ROA, eficiencia, costo riesgo)
TOL_UTILIZACION = 0.03        # +/-3pp en utilizacion de asesores
# BASE DE COMPARACION (decision Jorge, slice 2): el validador de (d) DEBE declarar la base de
# cada comparacion para no perseguir desviaciones fantasma:
#   - anclas v6 (saldos, opex, ingresos)  -> contra RUN-RATE del mes snapshot (jun-2026) x 12
#   - P&L historico / trayectorias         -> contra suma TRAILING del panel (12/24 meses)
# La brecha personal -2,6% es historia real (plantilla creciente 167->258 FTE): NO se ajusta.

# ===== PRODUCTOS =====
PRODUCTOS = [
    (1, "grupal", "activo", "Credito grupal solidario"),
    (2, "individual", "activo", "Credito individual"),
    (3, "ahorro_vista", "pasivo", "Ahorro a la vista"),
    (4, "plazo", "pasivo", "Deposito a plazo"),
    (5, "tarjeta_debito", "servicio", "Tarjeta de debito"),
]

# ===== CANALES (dim_canal) =====
DIM_CANAL = [
    (1, "sucursal", "fisico", True),
    (2, "corresponsal", "tercero", False),
    (3, "app", "digital", True),
    (4, "atm", "fisico", True),
]

# ============================================================================
# B3 SUB-BLOQUE (c): captacion, saldos, transaccional, fondeo, inversiones, gasto
# ============================================================================
SEED_CAPTACION = 20260714
SEED_TRANSACCION = 20260715
SEED_SALDOS = 20260716
SEED_FONDEO = 20260717
SEED_GASTO = 20260718
SEED_COBRANZA = 20260719

# Horizonte de (c): saldos/fondeo/gasto/inversiones 24 meses; transaccional 12 meses.
MESES_SALDOS = 24              # jul-2024 .. jun-2026
MESES_TRANSACCION = 12         # jul-2025 .. jun-2026

# ----- BALANCE / FONDEO (contrato v6, pnl_provisional) -----
FONDEO_TOTAL = 1305e6
VISTA_PCT, R_VISTA = 0.45, 0.020        # $587,25M @2,0%
PLAZO_PCT, R_PLAZO = 0.40, 0.0790       # $522,0M  @7,90% (CETES+~145pb); v6.1 palanca de carry (s2)
CAPITAL_PCT, R_CAPITAL = 0.11, 0.030    # $143,55M @3,0% (via remanentes, s2)
EXTERNO_PCT, R_EXTERNO = 0.04, 0.098    # $52,2M   @9,8% (TIIE fondeo+300pb)
NO_PRODUCTIVO = 205e6                   # activo fijo + disponibilidades
REND_INVERSIONES = 0.067                # tesoreria excedente (blended 91/182d)
FOCOOP_RATE = 0.0015                    # 0,15% anual sobre captacion (vista+plazo)

# ----- FTP: pool unico, tasa dual (supuestos s5, CALIBRADO B4 con Jorge) -----
# WACF = costo promedio ponderado de fondos (derivado, no incrustado).
WACF = VISTA_PCT*R_VISTA + PLAZO_PCT*R_PLAZO + CAPITAL_PCT*R_CAPITAL + EXTERNO_PCT*R_EXTERNO  # ~4,78%
# Ambas patas ancladas al COSTO MARGINAL de fondos (= plazo bruto), corredor ALM de 50pb.
FTP_MARGINAL = R_PLAZO                  # 7,90%: fondeo marginal de la captadora es mas plazo
MARGEN_ALM = 0.0050                     # 50pb: spread de transferencia que retiene tesoreria/ALM
FTP_PASIVO = FTP_MARGINAL               # 7,90%: credito a captacion (premia franquicia de deposito)
FTP_ACTIVO = FTP_MARGINAL + MARGEN_ALM  # 8,40%: cargo a cartera y tesoreria
# El diferencial del pool (resultado ALM) es linea de conciliacion explicita, no repartida.
SALDO_VISTA_TOTAL = VISTA_PCT * FONDEO_TOTAL        # $587,25M
SALDO_PLAZO_TOTAL = PLAZO_PCT * FONDEO_TOTAL        # $522,0M
TESORERIA_TOTAL = FONDEO_TOTAL - (VIGENTES_GRUPAL*TICKET_GRUPAL
                                  + VIGENTES_INDIVIDUAL*TICKET_INDIVIDUAL) - NO_PRODUCTIVO  # ~$399,1M

# ----- LIBRO DE CAPTACION (dim_cuenta, s13) -----
# Vista: ~1 cuenta por socio activo; saldos lognormal; 30% inactivas (~$150).
# Se reescala para clavar el agregado de vista ($587,25M).
VISTA_LOGN_MU, VISTA_LOGN_SIGMA = 7.1, 1.4
PCT_CUENTAS_INACTIVAS = 0.30
SALDO_INACTIVA = 150.0
# Cuentas FANTASMA: fraccion de bajas recientes que no cancelo formalmente y conserva
# cuenta vista con saldo residual. Consumen gestion TDABC y core; universo de cuentas
# dormidas de B5. Cuentan al agregado de vista (se reescalan las activas para clavar).
PCT_BAJAS_CON_CUENTA_FANTASMA = 0.35
ANIOS_BAJA_FANTASMA = 3
SALDO_FANTASMA_MIN, SALDO_FANTASMA_MAX = 50.0, 300.0
# Plazo: captacion CONCENTRADA (captadora popular real). ~7,5% de socios activos,
# distribucion fuertemente sesgada; la cola de tickets grandes vive en la cohorte
# ahorrador_historico. Decil superior concentra ~la mitad del saldo (insumo B5).
PCT_SOCIOS_CON_PLAZO = 0.075            # ~3.400 depositos a plazo
PLAZO_LOGN_MU = 10.545                  # ln(38.000): mediana objetivo ~$38k
PLAZO_LOGN_SIGMA = 1.9                  # cola pesada -> mediana ~$44k, decil sup ~52% (insumo B5)
PLAZO_TICKET_CAP = 850000.0            # ticket maximo (mayor ahorrador ~$800k)
PLAZO_W_HISTORICO = 3.0                 # peso de seleccion: cohorte historica ahorra a plazo
PLAZO_FACTOR_HISTORICO = 1.7            # multiplicador de ticket para historicos (cola)
PLAZO_FACTOR_RECIENTE = 0.55            # reciente con plazo: tickets menores
# Terminos del deposito a plazo: 3/6/12 meses con renovacion ~90%.
PLAZO_DIAS_OPCIONES = [90, 180, 360]
PLAZO_DIAS_PROBS = [0.30, 0.35, 0.35]
PLAZO_RENUEVA = 0.90
# Tarjeta de debito: 55% de cuentas vista (s8).
PCT_DEBITO_ACTIVA = 0.55

# ----- TRANSACCIONAL (s11, s8.1) -----
# Frecuencias anuales por socio activo/ cuenta con debito (derivadas de v6).
TXN_DEPOSITOS_ANIO = 18                 # depositos/ retiros de ahorro por cuenta activa/anio
TXN_RETIROS_ANIO = 14
SPEI_POR_CARD_ANIO = 6                  # v6: 24.750 x 6 = 148.500 ops
ATM_AJENO_POR_CARD_ANIO = 2             # v6: 24.750 x 2 = 49.500 eventos
COMPRAS_DEBITO_POR_CARD_ANIO = 40       # compras POS/anio por tarjeta activa
TICKET_COMPRA_DEBITO = 380.0            # ticket promedio compra debito (interchange 0,9%)
# Estacionalidad (s11): multiplicadores.
SEAS_QUINCENA = 1.35                    # 15 y fin de mes: +35% depositos/retiros
SEAS_DICIEMBRE = 1.50                   # aguinaldo: +50% depositos
SEAS_DICIEMBRE_DEBITO = 1.40            # +40% compras debito
# Precios de servicio (s8.1)
PRECIO_SPEI = 8.0
PRECIO_ATM_AJENO = 12.0
INTERCHANGE_DEBITO = 0.009              # 0,9% neto por compra
COSTO_SWITCH_DEBITO = 1.50

# ----- COBRANZA / RECUPERACIONES (s6.1) -----
RECUPERACION_CASTIGO = 0.12             # 12% del monto castigado se recupera

# ----- TDABC (recalculo de demanda frontline, slice 3) -----
# Capacidad practica de un FTE frontline: 8.448 min productivos/mes (~80% de la jornada, s7/v6).
CAP_MIN_FTE_MES = 8448
# Sesiones grupales al anio por grupo (quincenal) y frecuencias de originacion (s7).
GRUPAL_SESIONES_ANIO = 26
# Banda de utilizacion objetivo (compuerta, no funcion objetivo). Fuera -> reporta y detente.
UTIL_BANDA_MIN, UTIL_BANDA_MAX = 0.85, 0.90
