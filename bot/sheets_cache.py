"""
Caché local de respaldo para lecturas de Google Sheets / Apps Script.
Evita que el pipeline aborte si Google Sheets sufre ReadTimeout o saturación.
"""
import json
from pathlib import Path
from datetime import datetime, timezone

CACHE_PATH = Path("bot/cache_sheets.json")

def guardar_cache(clave: str, data) -> None:
    try:
        actual = {}
        if CACHE_PATH.exists():
            actual = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        actual[clave] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        CACHE_PATH.write_text(json.dumps(actual, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Cache] No se pudo guardar {clave}: {e}")

def leer_cache(clave: str):
    try:
        if not CACHE_PATH.exists():
            return None
        actual = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return actual.get(clave, {}).get("data")
    except Exception as e:
        print(f"[Cache] No se pudo leer {clave}: {e}")
        return None
