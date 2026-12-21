"""
Backtester Cuantitativo PickGenius (Betano Colombia - COP)
Calcula Win Rate, ROI, PnL Neto y Max Drawdown sobre boletos históricos.
"""
import json
from pathlib import Path

def simular_estrategia(boletos: list, banca_inicial: float = 46918.0, cuota_min: float = 1.35, cuota_max: float = 3.50) -> dict:
    banca = float(banca_inicial)
    pico = banca
    max_dd_pct = 0.0
    total = ganados = perdidos = 0
    stake_total = 0.0
    pnl_total = 0.0

    for b in boletos:
        if not isinstance(b, dict):
            continue
        cuota = float(b.get("cuota", 0) or 0)
        if cuota < cuota_min or cuota > cuota_max:
            continue
        estado = str(b.get("estado", b.get("resultado", ""))).strip().lower()
        stake = float(b.get("stake", 0) or 0)
        pnl = float(b.get("ganancia_neta", b.get("pnl", 0)) or 0)

        if "ganad" in estado:
            ganados += 1
        elif "perdid" in estado:
            perdidos += 1
        else:
            continue

        total += 1
        stake_total += stake
        pnl_total += pnl
        banca += pnl
        if banca > pico:
            pico = banca
        dd = ((banca - pico) / pico) * 100.0 if pico > 0 else 0.0
        if dd < max_dd_pct:
            max_dd_pct = dd

    win_rate = (ganados / total * 100.0) if total else 0.0
    roi = (pnl_total / stake_total * 100.0) if stake_total else 0.0
    return {
        "total": total,
        "ganados": ganados,
        "perdidos": perdidos,
        "win_rate_pct": round(win_rate, 2),
        "roi_pct": round(roi, 2),
        "pnl_neto_cop": round(pnl_total),
        "banca_final_cop": round(banca),
        "max_drawdown_pct": round(max_dd_pct, 2),
    }

if __name__ == "__main__":
    muestra = [
        {"cuota": 1.80, "stake": 1000, "estado": "ganada", "pnl": 800},
        {"cuota": 1.75, "stake": 1000, "estado": "perdida", "pnl": -1000},
        {"cuota": 1.90, "stake": 1000, "estado": "ganada", "pnl": 900},
        {"cuota": 1.65, "stake": 1000, "estado": "ganada", "pnl": 650},
    ]
    print("Simulación demo:", simular_estrategia(muestra))
