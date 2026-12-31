"""
Tracker de Closing Line Value (CLV) PickGenius - Betano Colombia (COP)
Mide la ventaja matemática real comparando cuota de apertura vs cuota de cierre.
"""
import json
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

CLV_PATH = Path("bot/clv_history.json")

def _cargar() -> list:
    if CLV_PATH.exists():
        try:
            return json.loads(CLV_PATH.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []

def _guardar(items: list) -> None:
    CLV_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

def calcular_clv_pct(cuota_apertura: float, cuota_cierre: float) -> float:
    """CLV% = ((cuota_apertura / cuota_cierre) - 1) * 100"""
    if cuota_apertura <= 1.0 or cuota_cierre <= 1.0:
        return 0.0
    return round(((cuota_apertura / cuota_cierre) - 1.0) * 100.0, 2)

def registrar_apertura(pick_id: str, liga: str, evento: str, mercado: str, cuota_apertura: float) -> dict:
    items = _cargar()
    for it in items:
        if it.get("pick_id") == pick_id:
            return it
    nuevo = {
        "pick_id": str(pick_id),
        "liga": str(liga or "Otras"),
        "evento": str(evento),
        "mercado": str(mercado),
        "cuota_apertura": float(cuota_apertura),
        "cuota_cierre": None,
        "clv_pct": None,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    items.append(nuevo)
    _guardar(items)
    return nuevo

def actualizar_cierre(pick_id: str, cuota_cierre: float) -> dict | None:
    items = _cargar()
    for it in items:
        if it.get("pick_id") == str(pick_id):
            it["cuota_cierre"] = float(cuota_cierre)
            it["clv_pct"] = calcular_clv_pct(it["cuota_apertura"], it["cuota_cierre"])
            _guardar(items)
            return it
    return None

def clasificar_mercado(mercado: str) -> str:
    m = str(mercado or "").strip().lower()
    if any(k in m for k in ("tarjeta", "card", "amarilla")):
        return "Tarjetas"
    if any(k in m for k in ("corner", "córner", "esquina")):
        return "Córners"
    if any(k in m for k in ("remate", "tiro", "disparo", "shot")):
        return "Remates"
    if any(k in m for k in ("gol", "goal", "btts", "ambos marcan")):
        return "Goles"
    if any(k in m for k in ("rebote", "rebound")):
        return "Rebotes NBA"
    if any(k in m for k in ("asistencia", "assist")):
        return "Asistencias NBA"
    if any(k in m for k in ("triple", "3pt", "3-pt")):
        return "Triples NBA"
    if any(k in m for k in ("punto", "point", "total", "hándicap", "handicap", "spread")):
        return "Puntos / Totales"
    return "Otros"

def resumen_clv() -> dict:
    items = [it for it in _cargar() if it.get("clv_pct") is not None]
    if not items:
        return {"total": 0, "clv_promedio_pct": 0.0, "por_liga": {}, "por_mercado": {}}
    por_liga = defaultdict(list)
    por_mercado = defaultdict(list)
    for it in items:
        por_liga[it["liga"]].append(it["clv_pct"])
        por_mercado[clasificar_mercado(it.get("mercado", ""))].append(it["clv_pct"])
    return {
        "total": len(items),
        "clv_promedio_pct": round(sum(it["clv_pct"] for it in items) / len(items), 2),
        "por_liga": {k: round(sum(v) / len(v), 2) for k, v in por_liga.items()},
        "por_mercado": {k: round(sum(v) / len(v), 2) for k, v in por_mercado.items()},
    }

if __name__ == "__main__":
    ejemplo = calcular_clv_pct(1.90, 1.76)
    print(f"Prueba CLV (apertura 1.90 vs cierre 1.76): {ejemplo:+.2f}%")
    print("Resumen actual:", resumen_clv())
