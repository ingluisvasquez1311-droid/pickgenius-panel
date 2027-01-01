"""
Base de datos interna de auditoría masiva (Paper Trading + Rentabilidad)
y calculadora de stake dinámico por crecimiento de banca (Kelly fraccional).
"""
import json
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("data/auditoria_masiva.jsonl")


def calcular_stake_dinamico(
    banca_cop: float,
    cuota: float,
    prob_estimada: float | None = None,
    fraccion_kelly: float = 0.25,
    pct_unidad_base: float = 0.01,
    min_cop: int = 500,
    max_pct_banca: float = 0.03,
) -> dict:
    """Escala automáticamente el stake según la banca actual y el valor de la cuota."""
    banca = max(float(banca_cop), 0.0)
    unidad_cop = max(int(round(banca * pct_unidad_base)), min_cop)

    if prob_estimada is not None and cuota > 1.0:
        b = cuota - 1.0
        q = 1.0 - prob_estimada
        kelly_full = ((b * prob_estimada) - q) / b
        kelly_frac = max(0.0, kelly_full * fraccion_kelly)
        pct_aplicado = min(kelly_frac, max_pct_banca)
        stake_cop = max(int(round(banca * pct_aplicado)), min_cop) if kelly_full > 0 else 0
    else:
        pct_aplicado = pct_unidad_base
        stake_cop = unidad_cop

    return {
        "banca_cop": int(round(banca)),
        "unidad_1u_cop": unidad_cop,
        "stake_sugerido_cop": stake_cop,
        "pct_banca": round(pct_aplicado * 100, 2),
    }


def registrar_candidatos_masivos(candidatos: list[dict], banca_cop: float, apostados_ids: set | None = None) -> int:
    """Guarda TODOS los candidatos analizados (30-40+) en data/auditoria_masiva.jsonl."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    apostados_ids = apostados_ids or set()
    ts = datetime.now(timezone.utc).isoformat()
    guardados = 0

    with DB_PATH.open("a", encoding="utf-8") as f:
        for c in candidatos:
            cuota = float(c.get("cuota", 0) or 0)
            prob = c.get("prob_estimada")
            sizing = calcular_stake_dinamico(banca_cop, cuota, prob)
            registro = {
                "ts_utc": ts,
                "id_evento": c.get("id") or c.get("partido"),
                "deporte": c.get("deporte", ""),
                "liga": c.get("liga", ""),
                "tier": c.get("tier", "general"),
                "partido": c.get("partido", ""),
                "mercado": c.get("mercado", ""),
                "cuota": cuota,
                "score": c.get("score", 0),
                "apostado_real": (c.get("id") in apostados_ids),
                "stake_simulado_cop": sizing["stake_sugerido_cop"],
                "estado": "PENDIENTE",  # PENDIENTE | GANADO | PERDIDO | NULO
                "pnl_simulado_cop": 0,
            }
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
            guardados += 1
    return guardados


def resumen_rentabilidad_por_deporte() -> dict:
    """Calcula el ROI real de todos los picks liquidados en la BD interna."""
    if not DB_PATH.exists():
        return {}
    resumen = {}
    with DB_PATH.open("r", encoding="utf-8") as f:
        for linea in f:
            if not linea.strip():
                continue
            r = json.loads(linea)
            if r.get("estado") not in ("GANADO", "PERDIDO"):
                continue
            dep = r.get("deporte", "otro")
            st = resumen.setdefault(dep, {"total": 0, "ganados": 0, "apostado": 0, "pnl": 0})
            st["total"] += 1
            st["apostado"] += r.get("stake_simulado_cop", 0)
            st["pnl"] += r.get("pnl_simulado_cop", 0)
            if r["estado"] == "GANADO":
                st["ganados"] += 1
    for dep, st in resumen.items():
        st["winrate_pct"] = round((st["ganados"] / st["total"]) * 100, 1) if st["total"] else 0.0
        st["roi_pct"] = round((st["pnl"] / st["apostado"]) * 100, 2) if st["apostado"] else 0.0
    return resumen


if __name__ == "__main__":
    print("Prueba stake dinámico ($82.345 COP, cuota 1.90, prob 58%):",
          calcular_stake_dinamico(82345, 1.90, 0.58))
