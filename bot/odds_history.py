import json
import os
import time
from pathlib import Path

CUOTAS_PATH = Path("cuotas-24h.json")
HISTORY_PATH = Path("data/odds_history.json")
RETENTION_SECONDS = 7 * 24 * 3600  # 7 días


def calcular_clv(cuota_tomada: float, cuota_cierre: float) -> float:
    """Calcula el Closing Line Value (%) respecto a la cuota de cierre."""
    if cuota_tomada <= 1.0 or cuota_cierre <= 1.0:
        return 0.0
    return round(((cuota_tomada / cuota_cierre) - 1.0) * 100.0, 2)


def _extraer_eventos(data) -> list[dict]:
    if isinstance(data, list):
        return [e for e in data if isinstance(e, dict)]
    if isinstance(data, dict):
        for key in ("eventos", "events", "partidos", "matches", "data"):
            if isinstance(data.get(key), list):
                return [e for e in data[key] if isinstance(e, dict)]
        eventos = []
        for v in data.values():
            if isinstance(v, list):
                eventos.extend(e for e in v if isinstance(e, dict))
        return eventos
    return []


def _extraer_cuotas_numericas(ev: dict) -> dict[str, float]:
    cuotas = {}
    for k in ("home", "draw", "away", "1", "X", "2", "local", "empate", "visitante", "over", "under"):
        val = ev.get(k)
        if isinstance(val, (int, float)) and val > 1.0:
            cuotas[str(k)] = round(float(val), 3)

    for subkey in ("cuotas", "odds", "mercados", "markets"):
        sub = ev.get(subkey)
        if isinstance(sub, dict):
            for k, val in sub.items():
                if isinstance(val, (int, float)) and val > 1.0:
                    cuotas[str(k)] = round(float(val), 3)
    return cuotas


def actualizar_historial(
    cuotas_path: Path = CUOTAS_PATH,
    history_path: Path = HISTORY_PATH,
    now_ts: int | None = None,
) -> dict:
    now = int(now_ts if now_ts is not None else time.time())
    if not cuotas_path.exists():
        print(f"[OddsHistory] No existe {cuotas_path}.")
        return {"actualizados": 0, "total": 0}

    with cuotas_path.open("r", encoding="utf-8") as f:
        raw = json.load(f)

    history = {}
    if history_path.exists():
        try:
            with history_path.open("r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            history = {}

    eventos = _extraer_eventos(raw)
    actualizados = 0

    for ev in eventos:
        ev_id = str(
            ev.get("id")
            or ev.get("event_id")
            or ev.get("evento")
            or ev.get("match")
            or f"{ev.get('local', '')}_{ev.get('visitante', '')}"
        ).strip()
        if not ev_id or ev_id == "_":
            continue

        cuotas = _extraer_cuotas_numericas(ev)
        if not cuotas:
            continue

        if ev_id not in history:
            history[ev_id] = {
                "evento": ev.get("evento") or ev.get("match") or ev_id,
                "liga": ev.get("liga") or ev.get("league") or "",
                "primera_vez": now,
                "ultima_vez": now,
                "apertura": cuotas,
                "ultima": cuotas,
                "muestras": 1,
            }
        else:
            entry = history[ev_id]
            entry["ultima_vez"] = now
            entry["ultima"] = cuotas
            entry["muestras"] = int(entry.get("muestras", 1)) + 1
        actualizados += 1

    # Limpieza de eventos antiguos (> 7 días)
    history = {
        k: v for k, v in history.items()
        if (now - int(v.get("ultima_vez", now))) <= RETENTION_SECONDS
    }

    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    print(f"[OddsHistory] Actualizados: {actualizados} | Total en historial: {len(history)}")
    return {"actualizados": actualizados, "total": len(history)}


if __name__ == "__main__":
    actualizar_historial()
