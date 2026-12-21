"""
Circuit Breaker de Stop-Loss y Drawdown PickGenius (Betano Colombia - COP)
Protege la Rotación Activa (60% de la banca total).
"""

ROTACION_BASE_DEFAULT = 28151.0  # 60% de $46.918 COP
STOP_LOSS_DIARIO_PCT = -12.0     # Recorta stake a 0.5x
STOP_LOSS_SEMANAL_PCT = -20.0    # Bloquea nuevas entradas 24h

def evaluar_circuit_breaker(pnl_diario_cop: float, pnl_semanal_cop: float, rotacion_cop: float = ROTACION_BASE_DEFAULT) -> dict:
    if rotacion_cop <= 0:
        return {"modo": "BLOQUEADO", "multiplicador_stake": 0.0, "motivo": "Rotación inválida o en cero"}

    dd_diario = (pnl_diario_cop / rotacion_cop) * 100.0
    dd_semanal = (pnl_semanal_cop / rotacion_cop) * 100.0

    if dd_semanal <= STOP_LOSS_SEMANAL_PCT:
        return {
            "modo": "BLOQUEADO",
            "multiplicador_stake": 0.0,
            "dd_diario_pct": round(dd_diario, 2),
            "dd_semanal_pct": round(dd_semanal, 2),
            "motivo": f"Stop-Loss semanal activado ({dd_semanal:.1f}% <= {STOP_LOSS_SEMANAL_PCT}%). Pausa 24h.",
        }
    if dd_diario <= STOP_LOSS_DIARIO_PCT:
        return {
            "modo": "DEFENSA",
            "multiplicador_stake": 0.5,
            "dd_diario_pct": round(dd_diario, 2),
            "dd_semanal_pct": round(dd_semanal, 2),
            "motivo": f"Drawdown diario ({dd_diario:.1f}% <= {STOP_LOSS_DIARIO_PCT}%). Stake recortado a 0.5x.",
        }
    return {
        "modo": "NORMAL",
        "multiplicador_stake": 1.0,
        "dd_diario_pct": round(dd_diario, 2),
        "dd_semanal_pct": round(dd_semanal, 2),
        "motivo": "Riesgo bajo control. Operación normal 1.0x.",
    }

if __name__ == "__main__":
    print("Normal:", evaluar_circuit_breaker(-500, 1200))
    print("Defensa:", evaluar_circuit_breaker(-3600, -3000))
    print("Bloqueado:", evaluar_circuit_breaker(-4000, -6000))
