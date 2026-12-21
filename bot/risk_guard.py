"""
Módulo de Gestión de Riesgo PickGenius (Banca 40/60 - Betano Colombia COP)
"""

BANCA_TOTAL_DEFAULT = 46918.0
PCT_BOVEDA = 0.40
PCT_ROTACION = 0.60
MAX_EXPOSICION_PCT_ROTACION = 0.45  # Máximo 45% de la rotación activa en juego
STAKE_MIN_COP = 500
STAKE_MAX_COP = 4000

def calcular_banca(banca_total: float = BANCA_TOTAL_DEFAULT) -> dict:
    boveda = round(banca_total * PCT_BOVEDA)
    rotacion = round(banca_total * PCT_ROTACION)
    tope_exposicion = round(rotacion * MAX_EXPOSICION_PCT_ROTACION)
    unidad_base = round(rotacion * 0.035)  # ~1u conservadora (~3.5% de rotación)
    return {
        "banca_total": round(banca_total),
        "boveda_40": boveda,
        "rotacion_60": rotacion,
        "tope_exposicion_cop": tope_exposicion,
        "unidad_base_cop": max(STAKE_MIN_COP, unidad_base),
    }

def calcular_stake_kelly(cuota: float, edge_pct: float, banca_total: float = BANCA_TOTAL_DEFAULT, roi_liga: float = 0.0) -> dict:
    """
    Kelly fraccional (1/4 Kelly) ajustado por ROI histórico de la liga.
    edge_pct: ejemplo 6.5 para 6.5% de edge.
    """
    cfg = calcular_banca(banca_total)
    if cuota <= 1.01 or edge_pct <= 0:
        return {"aprobado": False, "stake_cop": 0, "unidades": 0.0, "motivo": "Sin valor matemático"}

    p_impl = 1.0 / cuota
    p_real = min(0.95, p_impl * (1.0 + (edge_pct / 100.0)))
    b = cuota - 1.0
    kelly_full = ((b * p_real) - (1.0 - p_real)) / b
    kelly_frac = max(0.0, kelly_full * 0.25)

    # Ajuste por drawdown / ROI real de la liga en Boletos_Auditados
    factor_roi = 1.0
    if roi_liga < -10.0:
        factor_roi = 0.5  # Recorte automático al 50% en ligas en drawdown
    elif roi_liga > 8.0:
        factor_roi = 1.15

    stake = cfg["rotacion_60"] * kelly_frac * factor_roi
    stake = max(STAKE_MIN_COP, min(STAKE_MAX_COP, round(stake / 100.0) * 100))
    unidades = round(stake / cfg["unidad_base_cop"], 2) if cfg["unidad_base_cop"] > 0 else 0.5

    return {
        "aprobado": True,
        "stake_cop": int(stake),
        "unidades": min(1.0, unidades),
        "factor_roi": factor_roi,
        "banca_rotacion": cfg["rotacion_60"],
    }

def puede_abrir_pick(exposicion_actual_cop: float, nuevo_stake_cop: float, banca_total: float = BANCA_TOTAL_DEFAULT) -> tuple:
    cfg = calcular_banca(banca_total)
    proyectada = exposicion_actual_cop + nuevo_stake_cop
    if proyectada > cfg["tope_exposicion_cop"]:
        return (
            False,
            f"Tope diario alcanzado: ${int(proyectada):,} COP > ${cfg['tope_exposicion_cop']:,} COP (45% de rotación)",
        )
    return (True, f"OK exposición proyectada: ${int(proyectada):,} / ${cfg['tope_exposicion_cop']:,} COP")

if __name__ == "__main__":
    print("Estado banca:", calcular_banca())
    print("Ejemplo pick (cuota 1.80, edge 6%):", calcular_stake_kelly(1.80, 6.0))
