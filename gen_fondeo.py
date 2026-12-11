"""
Generador de fondeo e inversiones (B3 sub-bloque c): fact_fondeo y fact_inversiones.
Panel MENSUAL de 24 meses (jul-2024 .. jun-2026). Reconcilia el snapshot con el
contrato v6: fondeo $1.305M (vista 45 / plazo 40 / capital 11 / externo 4), tesoreria
excedente ~$399,1M al 6,7%. Identidad de balance por mes:
tesoreria(m) = fondeo(m) - cartera(m) - no_productivo.

Trayectoria hacia atras: crecimiento 10% anual (vista/plazo/externo y cartera), capital
social 3% anual (via remanentes, s2). No_productivo constante. Costo/rendimiento mensual
= saldo x tasa / 12 (devengo). Es la base del margen financiero del P&L (c/d).
"""
import numpy as np
import pandas as pd
import config as C

REF = pd.Timestamp("2026-06-30")


def _periodos(n):
    """Fin de mes de los ultimos n meses hasta jun-2026 (indice 0 = mas antiguo)."""
    fin = pd.period_range(end="2026-06", periods=n, freq="M")
    return [p.strftime("%Y-%m") for p in fin]


def _traj(target, growth, m, n):
    """Saldo del mes m (0..n-1) con crecimiento anual 'growth' hacia atras desde el snapshot."""
    return target / (1 + growth) ** ((n - 1 - m) / 12.0)


def generate():
    n = C.MESES_SALDOS
    per = _periodos(n)
    cartera_total = C.VIGENTES_GRUPAL * C.TICKET_GRUPAL + C.VIGENTES_INDIVIDUAL * C.TICKET_INDIVIDUAL

    fuentes = [
        ("vista", C.VISTA_PCT * C.FONDEO_TOTAL, C.R_VISTA, 0.10),
        ("plazo", C.PLAZO_PCT * C.FONDEO_TOTAL, C.R_PLAZO, 0.10),
        ("capital_social", C.CAPITAL_PCT * C.FONDEO_TOTAL, C.R_CAPITAL, 0.03),
        ("externo", C.EXTERNO_PCT * C.FONDEO_TOTAL, C.R_EXTERNO, 0.10),
    ]

    # ---- fact_fondeo ----
    filas = []
    fondeo_mes = np.zeros(n)
    for nom, tgt, tasa, g in fuentes:
        for m in range(n):
            s = _traj(tgt, g, m, n)
            fondeo_mes[m] += s
            filas.append(dict(periodo=per[m], fuente=nom, saldo_promedio=round(s, 2),
                              tasa_anual=tasa, costo_financiero_mes=round(s * tasa / 12, 2)))
    fondeo = pd.DataFrame(filas)

    # ---- fact_inversiones (tesoreria excedente) ----
    # cartera y no_productivo por mes -> tesoreria = fondeo - cartera - no_productivo
    cartera_mes = np.array([_traj(cartera_total, 0.10, m, n) for m in range(n)])
    tes_mes = fondeo_mes - cartera_mes - C.NO_PRODUCTIVO
    # instrumentos laddered; tasas ponderan a ~6,7% blended
    instrumentos = [("cetes_91d", 0.40, 0.065), ("cetes_182d", 0.35, 0.067), ("mesa_dinero", 0.25, 0.070)]
    filas_i = []
    for nom, peso, tasa in instrumentos:
        for m in range(n):
            s = tes_mes[m] * peso
            filas_i.append(dict(periodo=per[m], instrumento=nom, saldo=round(s, 2),
                                tasa_anual=tasa, rendimiento_mes=round(s * tasa / 12, 2)))
    inversiones = pd.DataFrame(filas_i)

    return dict(fact_fondeo=fondeo, fact_inversiones=inversiones)


if __name__ == "__main__":
    t = generate()
    f = t["fact_fondeo"]; inv = t["fact_inversiones"]
    ult = f.periodo.max()
    fu = f[f.periodo == ult]
    print(f"fact_fondeo: {len(f):,} filas ({f.periodo.nunique()} meses x {f.fuente.nunique()} fuentes)")
    print(f"  snapshot {ult}: fondeo total ${fu.saldo_promedio.sum()/1e6:,.1f}M (ancla $1.305M)")
    for _, r in fu.iterrows():
        print(f"    {r.fuente:<16} ${r.saldo_promedio/1e6:7,.1f}M @{r.tasa_anual*100:.2f}%")
    iu = inv[inv.periodo == ult]
    print(f"fact_inversiones: {len(inv):,} filas | snapshot tesoreria ${iu.saldo.sum()/1e6:,.1f}M (ancla $399,1M)")
    print(f"  rendimiento anualizado snapshot: {iu.rendimiento_mes.sum()*12/iu.saldo.sum()*100:.2f}% (ancla 6,7%)")
