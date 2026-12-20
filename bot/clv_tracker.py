import json
import os
import re
import unicodedata
import requests

APPS_SCRIPT_WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "").strip()


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9\s]", " ", s).strip()


def ejecutar_clv_tracker(ruta_json: str = "cuotas-24h.json"):
    if not APPS_SCRIPT_WEBHOOK or not SYNC_API_KEY or not os.path.exists(ruta_json):
        print("CLV Tracker: omitido (faltan credenciales o cuotas-24h.json).")
        return

    with open(ruta_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    mapa_cuotas = {}
    for ev in data.get("events", []):
        clave = _norm(ev.get("name", ""))
        if clave and isinstance(ev.get("markets"), dict):
            mapa_cuotas[clave] = ev["markets"]

    resp = requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "dashboard"},
        timeout=30
    ).json()

    actualizados = 0
    for b in resp.get("recientes", []):
        if str(b.get("estado", "")).strip().lower() != "pendiente":
            continue
        cuota_entrada = float(b.get("cuota", 0) or 0)
        if cuota_entrada <= 1.0:
            continue

        partido_n = _norm(b.get("partido", ""))
        merc_n = _norm(b.get("mercado", ""))
        markets = mapa_cuotas.get(partido_n) or {}
        for m_k, m_v in markets.items():
            if _norm(m_k) == merc_n:
                try:
                    cuota_cierre = float(m_v)
                    clv_pct = round(((cuota_entrada / cuota_cierre) - 1.0) * 100.0, 2)
                    requests.post(APPS_SCRIPT_WEBHOOK, json={
                        "source": "github_pickgenius",
                        "api_key": SYNC_API_KEY,
                        "action": "registrar_clv",
                        "fila": b.get("fila"),
                        "cuota_cierre": cuota_cierre,
                        "clv_pct": clv_pct,
                    }, timeout=20)
                    actualizados += 1
                    break
                except (TypeError, ValueError):
                    continue

    print(f"CLV Tracker OK | Cuotas de cierre registradas: {actualizados}")


if __name__ == "__main__":
    ejecutar_clv_tracker()
