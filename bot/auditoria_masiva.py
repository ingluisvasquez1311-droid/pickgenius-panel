import json
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("data/auditoria_masiva.jsonl")

def calcular_stake_dinamico(banca_cop: float, cuota: float, prob_estimada: float | None = None,
                            fraccion_kelly: float = 0.25, pct_unidad_base: float = 0.01,
                            min_cop: int = 500, max_pct_banca: float = 0.03) -> dict:
    banca = max(float(banca_cop), 0.0)
    unidad_cop = max(int(round(banca * pct_unidad_base)), min_cop)
    if prob_estimada is not None and cuota > 1.0:
        b, q = cuota - 1.0, 1.0 - prob_estimada
        kelly_full = ((b * prob_estimada) - q) / b
        pct_aplicado = min(max(0.0, kelly_full * fraccion_kelly), max_pct_banca)
        stake_cop = max(int(round(banca * pct_aplicado)), min_cop) if kelly_full > 0 else 0
    else:
        pct_aplicado, stake_cop = pct_unidad_base, unidad_cop
    return {"banca_cop": int(round(banca)), "unidad_1u_cop": unidad_cop,
            "stake_sugerido_cop": stake_cop, "pct_banca": round(pct_aplicado * 100, 2)}

def registrar_candidatos_masivos(candidatos: list[dict], banca_cop: float, apostados_ids: set | None = None) -> int:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    apostados_ids = apostados_ids or set()
    ts = datetime.now(timezone.utc).isoformat()
    with DB_PATH.open("a", encoding="utf-8") as f:
        for c in candidatos:
            cuota = float(c.get("cuota", 0) or 0)
            sizing = calcular_stake_dinamico(banca_cop, cuota, c.get("prob_estimada"))
            reg = {
                "ts_utc": ts, "id_evento": c.get("id") or c.get("partido"),
                "deporte": c.get("deporte", ""), "liga": c.get("liga", ""),
                "tier": c.get("tier", "general"), "partido": c.get("partido", ""),
                "mercado": c.get("mercado", ""), "cuota": cuota,
                "score": c.get("score", 0), "apostado_real": (c.get("id") in apostados_ids),
                "stake_simulado_cop": sizing["stake_sugerido_cop"],
                "estado": "PENDIENTE", "pnl_simulado_cop": 0,
            }
            f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    return len(candidatos)

if __name__ == "__main__":
    print(calcular_stake_dinamico(82345, 1.90, 0.58))
