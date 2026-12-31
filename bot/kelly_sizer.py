import math


def calcular_stake_kelly(
    cuota: float,
    prob_estimada: float,
    bankroll_cop: float,
    fraccion_kelly: float = 0.25,
    max_pct_bankroll: float = 0.03,
    min_stake_cop: int = 500,
) -> dict:
    """
    Calcula el stake óptimo en COP usando Kelly fraccional con tope de riesgo.
    prob_estimada debe estar entre 0 y 1 (ej. 0.58 para 58%).
    """
    if cuota <= 1.01 or not (0.0 < prob_estimada < 1.0) or bankroll_cop <= 0:
        return {"stake_cop": 0, "pct_bankroll": 0.0, "ev_pct": 0.0, "valido": False}

    b = cuota - 1.0
    p = prob_estimada
    q = 1.0 - p
    ev = (p * cuota) - 1.0

    if ev <= 0:
        return {
            "stake_cop": 0,
            "pct_bankroll": 0.0,
            "ev_pct": round(ev * 100.0, 2),
            "valido": False,
        }

    kelly_full = (b * p - q) / b
    pct_sugerido = min(max(kelly_full * fraccion_kelly, 0.0), max_pct_bankroll)
    stake_bruto = bankroll_cop * pct_sugerido

    # Redondeo a múltiplos de $100 COP
    stake_cop = int(math.floor(stake_bruto / 100.0) * 100)

    if stake_cop < min_stake_cop:
        # Si hay EV+ claro pero el cálculo queda apenas debajo del piso,
        # solo aplicamos el piso si no supera el tope máximo de riesgo.
        if (min_stake_cop / bankroll_cop) <= max_pct_bankroll:
            stake_cop = min_stake_cop
        else:
            stake_cop = 0

    return {
        "stake_cop": stake_cop,
        "pct_bankroll": round((stake_cop / bankroll_cop) * 100.0, 2) if stake_cop > 0 else 0.0,
        "ev_pct": round(ev * 100.0, 2),
        "valido": stake_cop >= min_stake_cop,
    }
