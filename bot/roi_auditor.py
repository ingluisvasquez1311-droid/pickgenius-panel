import json
from collections import defaultdict
from pathlib import Path

AUDIT_OUT = Path("data/roi_audit.json")

WIN_STATES = {"GANADA", "WIN", "W", "ACERTADA", "GREEN"}
LOSS_STATES = {"PERDIDA", "LOSS", "L", "FALLADA", "RED"}
VOID_STATES = {"VOID", "NULA", "PUSH", "REEMBOLSO", "CANCELADA"}


def _normalizar_estado(estado: str) -> str:
    s = str(estado or "").strip().upper()
    if s in WIN_STATES:
        return "WIN"
    if s in LOSS_STATES:
        return "LOSS"
    if s in VOID_STATES:
        return "VOID"
    return "PENDING"


def calcular_auditoria_roi(historial: list[dict]) -> dict:
    ganadas = perdidas = nulas = 0
    total_apostado = 0.0
    beneficio_neto = 0.0
    suma_cuotas = 0.0

    pico_acumulado = 0.0
    curva = 0.0
    max_drawdown = 0.0

    por_liga = defaultdict(lambda: {"picks": 0, "ganadas": 0, "apostado": 0.0, "profit": 0.0})
    por_mercado = defaultdict(lambda: {"picks": 0, "ganadas": 0, "apostado": 0.0, "profit": 0.0})

    for item in historial:
        if not isinstance(item, dict):
            continue
        estado = _normalizar_estado(item.get("estado") or item.get("resultado") or item.get("status"))
        if estado == "PENDING":
            continue

        stake = float(item.get("stake_cop") or item.get("stake") or 0)
        cuota = float(item.get("cuota") or item.get("odds") or 0)
        if stake <= 0 or cuota <= 1.0:
            continue

        liga = str(item.get("liga") or item.get("league") or "Sin liga").strip()
        mercado = str(item.get("mercado") or item.get("market") or "Simple").strip()

        if estado == "VOID":
            nulas += 1
            continue

        total_apostado += stake
        suma_cuotas += cuota

        if estado == "WIN":
            ganadas += 1
            profit = stake * (cuota - 1.0)
        else:
            perdidas += 1
            profit = -stake

        beneficio_neto += profit
        curva += profit
        if curva > pico_acumulado:
            pico_acumulado = curva
        dd = pico_acumulado - curva
        if dd > max_drawdown:
            max_drawdown = dd

        for bucket, key in ((por_liga, liga), (por_mercado, mercado)):
            bucket[key]["picks"] += 1
            if estado == "WIN":
                bucket[key]["ganadas"] += 1
            bucket[key]["apostado"] += stake
            bucket[key]["profit"] += profit

    liquidados = ganadas + perdidas
    yield_pct = round((beneficio_neto / total_apostado) * 100.0, 2) if total_apostado > 0 else 0.0
    winrate_pct = round((ganadas / liquidados) * 100.0, 2) if liquidados > 0 else 0.0
    cuota_prom = round(suma_cuotas / liquidados, 3) if liquidados > 0 else 0.0

    def _formatear_grupo(grupo: dict) -> dict:
        out = {}
        for k, v in grupo.items():
            ap = v["apostado"]
            out[k] = {
                "picks": v["picks"],
                "winrate_pct": round((v["ganadas"] / v["picks"]) * 100.0, 2) if v["picks"] else 0.0,
                "profit_cop": round(v["profit"], 2),
                "yield_pct": round((v["profit"] / ap) * 100.0, 2) if ap > 0 else 0.0,
            }
        return out

    return {
        "resumen": {
            "liquidados": liquidados,
            "ganadas": ganadas,
            "perdidas": perdidas,
            "nulas": nulas,
            "winrate_pct": winrate_pct,
            "cuota_promedio": cuota_prom,
            "apostado_cop": round(total_apostado, 2),
            "profit_cop": round(beneficio_neto, 2),
            "yield_pct": yield_pct,
            "max_drawdown_cop": round(max_drawdown, 2),
        },
        "por_liga": _formatear_grupo(por_liga),
        "por_mercado": _formatear_grupo(por_mercado),
    }


def guardar_auditoria(historial: list[dict], out_path: Path = AUDIT_OUT) -> dict:
    res = calcular_auditoria_roi(historial)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    return res
