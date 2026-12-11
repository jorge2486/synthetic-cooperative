"""
P&L agregado provisional v3 - FSP Sintetica (corrida de reconciliacion B2).
Regla anti-circularidad (seccion 0): no se ajusta nada para cuadrar el ROA.
Regla 3: ningun VACIO entra como cero; todos los placeholders son explicitos.
Base de interes: tasa nominal sobre SALDO INSOLUTO.
DISENO v3: coop CAPTADORA. Coloca menos de lo que capta; el excedente de captacion
duerme en tesoreria a 6,4%. El ROA bajo sale de la ESTRUCTURA DEL BALANCE, no de precio.
Cambios v3 (decision Jorge): (1) cartera $700M; (2) plantilla corporativa 70-80 FTE
por funcion; (3) carga real asesor 330 (capacidad ociosa explicita); (4) bonif indiv 2pts.
Todos los montos en MXN.
"""
import math

# ===== PARAMETROS FIJADOS POR JORGE =====
GRUPO_TAM = 12
TASA_GRUPAL_NOMINAL = 0.40
TASA_INDIVIDUAL = 0.24

# Precios de devolucion al socio (CALIBRAR)
BONIF_GRUPAL_PUNTOS = 0.07
PCT_CUMPLIDOS_GRUPAL = 0.88
BONIF_INDIV_PUNTOS = 0.02      # v3: corrige asimetria de precio entre productos (2pts, mercado)
PCT_CUMPLIDOS_INDIV = 0.85
COM_APERTURA_GRUPAL = 0.010
COM_APERTURA_INDIV = 0.005
PCT_EXCEDENTE_DISTRIBUIDO = 0.10

# ===== BALANCE v3 (coop CAPTADORA) =====
# Cartera cae de $950M a ~$700M; el excedente de captacion va a tesoreria.
GRUPAL_LOANS = 18000; TICKET_GRUPAL = 14000; CICLO_GRUPAL_MESES = 4
INDIV_LOANS = 6700;   TICKET_INDIV = 67000;  CICLO_INDIV_MESES = 15
CARTERA_GRUPAL = GRUPAL_LOANS * TICKET_GRUPAL        # $252.0M
CARTERA_INDIVIDUAL = INDIV_LOANS * TICKET_INDIV      # $448.9M
CARTERA_TOTAL = CARTERA_GRUPAL + CARTERA_INDIVIDUAL  # ~$700.9M

# Mezcla de CAPTADORA v4: base amplia de ahorradores pequenos -> vista alta.
# vista 45% / plazo 40% / capital 11% / externo 4% del fondeo total.
FONDEO_TOTAL = 1305e6
VISTA = 0.45*FONDEO_TOTAL;   R_VISTA = 0.020    # 45%; captadora no paga premio por liquidez que no coloca
PLAZO = 0.40*FONDEO_TOTAL;   R_PLAZO = 0.0790   # 40%; CETES+~145pb (v6.1: 8,25 -> 7,90, palanca de carry s2)
CAPITAL = 0.11*FONDEO_TOTAL; R_CAPITAL = 0.030  # 11%
EXTERNO = 0.04*FONDEO_TOTAL; R_EXTERNO = 0.098  # 4%
CAPTACION = VISTA + PLAZO
NO_PRODUCTIVO = 205e6                # activo fijo + disponibilidades (placeholder)
TESORERIA = FONDEO_TOTAL - CARTERA_TOTAL - NO_PRODUCTIVO  # excedente que duerme al 6,4%
ACTIVOS_PRODUCTIVOS = CARTERA_TOTAL + TESORERIA
ACTIVOS_TOTALES = ACTIVOS_PRODUCTIVOS + NO_PRODUCTIVO
FOCOOP_RATE = 0.0015
REND_INVERSIONES = 0.067   # v5: blended por escalonamiento de plazos 91/182d de mesa real

# ===== ORIGINACION / COMISIONES / INTERCHANGE =====
orig_grupal_anio = GRUPAL_LOANS * (12 / CICLO_GRUPAL_MESES)
orig_indiv_anio = INDIV_LOANS * (12 / CICLO_INDIV_MESES)
com_apertura_grupal = orig_grupal_anio * TICKET_GRUPAL * COM_APERTURA_GRUPAL
com_apertura_indiv = orig_indiv_anio * TICKET_INDIV * COM_APERTURA_INDIV
SOCIOS = 45000
tarjetas_activas = SOCIOS * 0.55
ingreso_interchange = tarjetas_activas * 15000 * 0.009
com_transaccionales = 8e6

# Comisiones de servicio (captadora) - v6: ingreso genuino antes ausente ($0 implicito).
# Volumenes derivados de la base de debito activa, no inventados aparte. Todo CALIBRAR.
# Politica comercial: esta coop NO cobra por cuenta inactiva ni reposicion de tarjeta
# (coherente con el perfil de devolucion al socio).
spei_ops_anio = tarjetas_activas * 6           # ~0,5 SPEI/mes por socio con debito activa
ingreso_spei = spei_ops_anio * 8               # $8/operacion (app + ventanilla)
atm_ajeno_eventos = tarjetas_activas * 2       # ~2 eventos/anio por socio con debito activa
ingreso_atm_ajeno = atm_ajeno_eventos * 12     # ~$12/evento (intercambio)
ingreso_servicios = ingreso_spei + ingreso_atm_ajeno

# ===== RIESGO =====
WO_GRUPAL = 0.030; WO_INDIV = 0.040; RECUPERACION = 0.12
castigo_bruto = WO_GRUPAL*CARTERA_GRUPAL + WO_INDIV*CARTERA_INDIVIDUAL
costo_riesgo = castigo_bruto * (1 - RECUPERACION)

# ===== TDABC / FTE (carga REAL, con holgura operativa) =====
CARGA_SOCIAL = 1.35; BONO_ASESOR = 0.175; MIN_PROD_FTE = 8448
HOLGURA_FRONTLINE = 1.12   # v4: UNICA regla de dotacion = demanda TDABC x 1,12 (rotacion/vacantes/capacitacion)
grupos = GRUPAL_LOANS / GRUPO_TAM
# v6.1 (slice 3 B3): sustituye el placeholder de 90 min/sesion por el catalogo aprobado
# (dim_actividad) con correccion fisica de ruteo (s7): sesion plaza-ponderada urbano 100 /
# semi 110 / rural 135, ponderada por grupos por plaza (746,8 / 518 / 235,2 de 1.500) = 108,94 min.
# Originacion grupal a mezcla catalogo (80% renov 10min / 20% ciclo1 45min). El efecto real:
# la demanda sube y la dotacion pasa de 44 a 58 (regla unica x1,12). Cajeros SIN cambio.
MIN_SESION_GRUPAL_POND = 108.94
min_sesiones_mes = grupos * 26 * MIN_SESION_GRUPAL_POND / 12
min_renov_mes = (orig_grupal_anio/12) * (0.80*10 + 0.20*45)
grupal_fte_req = (min_sesiones_mes + min_renov_mes) / MIN_PROD_FTE
grupal_asesores = math.ceil(grupal_fte_req * HOLGURA_FRONTLINE)
util_grupal = grupal_fte_req / grupal_asesores
min_ind_mes = orig_indiv_anio*120/12 + INDIV_LOANS*0.085*120 + INDIV_LOANS*10
indiv_fte_req = min_ind_mes / MIN_PROD_FTE
indiv_asesores = math.ceil(indiv_fte_req * HOLGURA_FRONTLINE)
util_indiv = indiv_fte_req / indiv_asesores
# Carga por asesor: ahora METRICA DE SALIDA reportada, no regla de dotacion
carga_grupal_out = GRUPAL_LOANS / grupal_asesores
carga_indiv_out = INDIV_LOANS / indiv_asesores

# Capacidad ociosa frontline (linea explicita; ya incluida en nomina asesores)
COSTO_ASESOR_FTE = 12000*(1+BONO_ASESOR)*CARGA_SOCIAL*12
idle_fte = (grupal_asesores - grupal_fte_req) + (indiv_asesores - indiv_fte_req)
capacidad_ociosa_costo = idle_fte * COSTO_ASESOR_FTE

# ===== PERSONAL =====
def costo_anual(n, base, es_asesor=False):
    m = base*(1+BONO_ASESOR)*CARGA_SOCIAL if es_asesor else base*CARGA_SOCIAL
    return n * m * 12
CAJEROS = round(3.5*18); BACK_OFFICE = round(1.5*18); GERENTES = 18

# Plantilla corporativa v3: 70-80 FTE por funcion (Nivel III CNBV). Cada linea CALIBRAR.
corp_funciones = {
    "direccion general + adjuntos": (4, 90000),
    "cumplimiento / PLD": (10, 35000),
    "auditoria interna": (8, 38000),
    "riesgos (credito/mercado/liquidez)": (8, 42000),
    "juridico": (6, 40000),
    "recursos humanos": (8, 32000),
    "tesoreria / ALM": (6, 45000),
    "tecnologia (TI)": (12, 40000),
    "finanzas / contabilidad": (10, 38000),
    "operaciones / procesos": (8, 34000),
}
corp_fte = sum(n for n,_ in corp_funciones.values())
corp_costo = sum(costo_anual(n, s) for n,s in corp_funciones.values())

pers = {
    "asesores grupal": costo_anual(grupal_asesores, 12000, True),
    "asesores individual": costo_anual(indiv_asesores, 12000, True),
    "cajeros": costo_anual(CAJEROS, 10500),
    "back office": costo_anual(BACK_OFFICE, 11000),
    "gerentes": costo_anual(GERENTES, 32000),
    "corporativo": corp_costo,
}
personal_total = sum(pers.values())

# ===== OPEX NO-PERSONAL (linea por linea, placeholders explicitos) =====
ATMS = 22
opex_np = {
    "renta sucursales": (6*45000 + 7*28000 + 5*13000) * 12,
    "renta+servicios matriz": 350000 * 12,
    "servicios sucursal (luz/agua/internet)": (6*18000 + 7*12000 + 5*7000) * 12,
    "seguridad sucursal": (6*22000 + 7*15000 + 5*10000) * 12,
    "depreciacion sucursal": (6*30000 + 7*20000 + 5*12000) * 12,
    "depreciacion corporativa": 150000 * 12,
    "core bancario ($150/socio/anio)": 150 * SOCIOS,
    "plataforma app": 280000 * 12,
    "ATM fijo (22 ATM x $18k/mes)": ATMS * 18000 * 12,
    "switch debito": tarjetas_activas*40*1.5,
    "plasticos (reposicion 20%)": tarjetas_activas*0.20*40,
    "corresponsal (txn)": 3e6,
    "seguro saldo deudor": 0.012*CARTERA_GRUPAL + 0.006*CARTERA_INDIVIDUAL,
}
otros_opex = sum(opex_np.values())
opex_total = personal_total + otros_opex

# ===== INGRESOS =====
tasa_grupal_efectiva = TASA_GRUPAL_NOMINAL - BONIF_GRUPAL_PUNTOS*PCT_CUMPLIDOS_GRUPAL
tasa_indiv_efectiva = TASA_INDIVIDUAL - BONIF_INDIV_PUNTOS*PCT_CUMPLIDOS_INDIV
ing_fin_grupal_nominal = CARTERA_GRUPAL * TASA_GRUPAL_NOMINAL
bonificacion_grupal = CARTERA_GRUPAL * BONIF_GRUPAL_PUNTOS * PCT_CUMPLIDOS_GRUPAL
ing_fin_grupal = ing_fin_grupal_nominal - bonificacion_grupal
ing_fin_indiv_nominal = CARTERA_INDIVIDUAL * TASA_INDIVIDUAL
bonificacion_indiv = CARTERA_INDIVIDUAL * BONIF_INDIV_PUNTOS * PCT_CUMPLIDOS_INDIV
ing_fin_indiv = ing_fin_indiv_nominal - bonificacion_indiv
ing_fin_cartera = ing_fin_grupal + ing_fin_indiv
ing_tesoreria = TESORERIA * REND_INVERSIONES
# Carry de tesoreria (diseno v5): el excedente se fondea al costo de plazo (8,25%) y rinde 6,7%.
# Disfuncion real de captadora, dejada a proposito en magnitud sobrevivible (~$5M), hallazgo de B5.
costo_fondeo_tesoreria = TESORERIA * R_PLAZO
carry_tesoreria = ing_tesoreria - costo_fondeo_tesoreria
costo_fondos = VISTA*R_VISTA + PLAZO*R_PLAZO + CAPITAL*R_CAPITAL + EXTERNO*R_EXTERNO
focoop = CAPTACION * FOCOOP_RATE
comisiones_interchange = com_apertura_grupal + com_apertura_indiv + com_transaccionales + ingreso_interchange + ingreso_servicios

margen_financiero = ing_fin_cartera + ing_tesoreria - costo_fondos - focoop
ing_operativo_bruto = margen_financiero + comisiones_interchange
margen_desp_riesgo = ing_operativo_bruto - costo_riesgo
utilidad_antes_impuestos = margen_desp_riesgo - opex_total
distribucion_excedentes = max(utilidad_antes_impuestos, 0) * PCT_EXCEDENTE_DISTRIBUIDO
utilidad_retenida = utilidad_antes_impuestos - distribucion_excedentes

# ===== METRICAS =====
roa_antes = utilidad_antes_impuestos / ACTIVOS_TOTALES
roa_despues = utilidad_retenida / ACTIVOS_TOTALES
eficiencia = opex_total / ing_operativo_bruto
costo_riesgo_pct = costo_riesgo / CARTERA_TOTAL
nim = margen_financiero / ACTIVOS_PRODUCTIVOS
ingreso_total_bruto = ing_fin_cartera + ing_tesoreria + comisiones_interchange
peso_tesoreria = ing_tesoreria / ingreso_total_bruto

def M(x): return f"${x/1e6:,.1f}M"

print("="*68)
print("P&L PROVISIONAL v6 - FSP Sintetica (coop CAPTADORA, sin ajuste)")
print("="*68)

print("\n--- BALANCE (mezcla captadora: vista 45 / plazo 40 / capital 11 / externo 4) ---")
print(f"Cartera total {M(CARTERA_TOTAL)} (grupal {M(CARTERA_GRUPAL)} / individual {M(CARTERA_INDIVIDUAL)})")
print(f"Tesoreria (excedente) {M(TESORERIA)} al {REND_INVERSIONES*100:.1f}%")
print(f"Vista {M(VISTA)} @{R_VISTA*100:.1f}% | Plazo {M(PLAZO)} @{R_PLAZO*100:.2f}% | Capital {M(CAPITAL)} | Externo {M(EXTERNO)}")
print(f"Captacion {M(CAPTACION)} | Fondeo total {M(FONDEO_TOTAL)}")
print(f"Activos productivos {M(ACTIVOS_PRODUCTIVOS)} | Activos totales {M(ACTIVOS_TOTALES)}")
penetracion = (GRUPAL_LOANS + INDIV_LOANS) / SOCIOS
print(f"Prestatarios {GRUPAL_LOANS+INDIV_LOANS:,} / {SOCIOS:,} socios -> penetracion {penetracion*100:.0f}%")

print("\n--- CARGA DE ASESORES (regla unica: demanda TDABC x 1,12) ---")
print(f"Grupos ({GRUPAL_LOANS}/12): {grupos:,.0f}")
print(f"Grupal: req {grupal_fte_req:.1f} FTE / dotados {grupal_asesores} -> util {util_grupal*100:.1f}% -> carga {carga_grupal_out:.0f} acreditados/asesor")
print(f"Individual: req {indiv_fte_req:.1f} FTE / dotados {indiv_asesores} -> util {util_indiv*100:.1f}% -> carga {carga_indiv_out:.0f} acreditados/asesor")
print(f"Capacidad ociosa frontline: {idle_fte:.1f} FTE = {M(capacidad_ociosa_costo)} (linea explicita, ya en nomina)")

print("\n--- YIELD NOMINAL vs EFECTIVO ---")
print(f"Grupal   nominal {TASA_GRUPAL_NOMINAL*100:.1f}% ({M(ing_fin_grupal_nominal)}) - bonif {BONIF_GRUPAL_PUNTOS*100:.0f}pts x {PCT_CUMPLIDOS_GRUPAL*100:.0f}% = -{M(bonificacion_grupal)} -> efectivo {tasa_grupal_efectiva*100:.2f}% ({M(ing_fin_grupal)})")
print(f"Individual nominal {TASA_INDIVIDUAL*100:.1f}% ({M(ing_fin_indiv_nominal)}) - bonif {BONIF_INDIV_PUNTOS*100:.0f}pts x {PCT_CUMPLIDOS_INDIV*100:.0f}% = -{M(bonificacion_indiv)} -> efectivo {tasa_indiv_efectiva*100:.2f}% ({M(ing_fin_indiv)})")

print("\n--- PERSONAL (incluye corporativo por funcion) ---")
for k,v in pers.items():
    print(f"  {k:<26} {M(v)}")
print(f"  {'TOTAL personal':<26} {M(personal_total)}")
print(f"  Corporativo: {corp_fte} FTE por funcion:")
for k,(n,s) in corp_funciones.items():
    print(f"     {k:<38} {n:>2} FTE @ ${s:,}/mes  {M(costo_anual(n,s))}")

print("\n--- OPEX NO-PERSONAL (linea por linea) ---")
for k,v in opex_np.items():
    print(f"  {k:<42} {M(v)}")
print(f"  {'TOTAL opex no-personal':<42} {M(otros_opex)}")
print(f"  {'OPEX TOTAL (personal + no-personal)':<42} {M(opex_total)}")

print("\n--- WATERFALL (anual) ---")
print(f"Ingreso financiero cartera (efectivo)   {M(ing_fin_cartera)}")
print(f"  grupal {M(ing_fin_grupal)} | individual {M(ing_fin_indiv)}")
print(f"Ingreso tesoreria                       {M(ing_tesoreria)}")
print(f"  [memo] carry tesoreria (rinde {REND_INVERSIONES*100:.1f}% / se fondea {R_PLAZO*100:.2f}%) {M(carry_tesoreria)}")
print(f"(-) Costo de fondos                     {M(-costo_fondos)}")
print(f"(-) FOCOOP                              {M(-focoop)}")
print(f"(+) Comisiones + interchange            {M(comisiones_interchange)}")
print(f"  [memo] servicios (SPEI {M(ingreso_spei)} + ATM ajeno {M(ingreso_atm_ajeno)}) {M(ingreso_servicios)}")
print(f"= MARGEN FINANCIERO                     {M(margen_financiero)}")
print(f"= INGRESO OPERATIVO BRUTO               {M(ing_operativo_bruto)}")
print(f"(-) Costo de riesgo                     {M(-costo_riesgo)}")
print(f"(-) Gasto operativo                     {M(-opex_total)}")
print(f"= UTILIDAD ANTES DE IMPUESTOS           {M(utilidad_antes_impuestos)}")
print(f"(-) Distribucion de excedentes ({PCT_EXCEDENTE_DISTRIBUIDO*100:.0f}%)    {M(-distribucion_excedentes)}")
print(f"= UTILIDAD RETENIDA                     {M(utilidad_retenida)}")

print("\n--- METRICAS vs SECCION 0 ---")
print(f"ROA antes de distribucion   {roa_antes*100:.2f}%   (ancla 0,2-0,9%)")
print(f"ROA despues de distribucion {roa_despues*100:.2f}%")
print(f"Indice de eficiencia        {eficiencia*100:.1f}%   (ancla 80-88%)")
print(f"Costo de riesgo             {costo_riesgo_pct*100:.2f}%   (ancla 2,5-3,5%)")
print(f"NIM                         {nim*100:.2f}%")
print(f"Util. asesores              grupal {util_grupal*100:.1f}% / indiv {util_indiv*100:.1f}%  (ancla 85-90%)")
print(f"Peso tesoreria en ingreso   {peso_tesoreria*100:.1f}% del ingreso total bruto")
print(f"Opex/cartera (salida)       {opex_total/CARTERA_TOTAL*100:.1f}%")
