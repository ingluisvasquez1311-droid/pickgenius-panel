import os
import re
import unicodedata
import requests
from typing import Dict, List, Optional

APPS_SCRIPT_WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

ESPN_ENDPOINTS = [
    "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/ita.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard",
]


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9\s]", " ", s).strip()


def cargar_finalizados_espn() -> List[Dict]:
    finalizados = []
    for url in ESPN_ENDPOINTS:
        try:
            r = requests.get(url, timeout=15)
            if r.status_code != 200:
                continue
            for ev in r.json().get("events", []):
                st = ev.get("status", {}).get("type", {})
                if not st.get("completed"):
                    continue
                comp = (ev.get("competitions") or [{}])[0]
                equipos = comp.get("competitors") or []
                if len(equipos) != 2:
                    continue
                t1 = equipos[0].get("team", {}).get("displayName", "")
                t2 = equipos[1].get("team", {}).get("displayName", "")
                s1 = int(equipos[0].get("score", 0) or 0)
                s2 = int(equipos[1].get("score", 0) or 0)
                finalizados.append({
                    "nombre": _norm(f"{t1} {t2}"),
                    "total_goles_pts": s1 + s2,
                    "marcador": f"{t1} {s1} - {s2} {t2}",
                })
        except Exception:
            continue
    return finalizados


def evaluar_mercado_basico(mercado: str, total: int) -> Optional[str]:
    m = _norm(mercado)
    match = re.search(r"(mas de|over|menos de|under)\s+(\d+(?:\.\d+)?)", m)
    if not match or not any(k in m for k in ("gol", "punto", "total")):
        return None
    tipo, linea = match.group(1), float(match.group(2))
    if tipo in ("mas de", "over"):
        return "Ganado" if total > linea else "Perdido"
    return "Ganado" if total < linea else "Perdido"


def ejecutar_auto_grader():
    if not APPS_SCRIPT_WEBHOOK or not SYNC_API_KEY:
        print("⚠️ Faltan credenciales de Apps Script.")
        return

    resp = requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "dashboard"},
        timeout=30
    ).json()

    pendientes = [
        b for b in resp.get("recientes", [])
        if str(b.get("estado", "")).strip().lower() == "pendiente"
    ]
    if not pendientes:
        print("Auto-Grader OK: sin boletos pendientes.")
        return

    finalizados = cargar_finalizados_espn()
    liquidados = []
    cupo_liberado = 0

    for b in pendientes:
        partido_n = _norm(b.get("partido", ""))
        tokens = [t for t in partido_n.split() if len(t) >= 4 and t != "vs"]
        ev_match = next(
            (e for e in finalizados if sum(1 for t in tokens if t in e["nombre"]) >= 2),
            None
        )
        if not ev_match:
            continue

        resultado = evaluar_mercado_basico(b.get("mercado", ""), ev_match["total_goles_pts"])
        if not resultado:
            continue

        stake = int(float(b.get("stake", 0) or 0))
        requests.post(APPS_SCRIPT_WEBHOOK, json={
            "source": "github_pickgenius",
            "api_key": SYNC_API_KEY,
            "action": "liquidar_boleto",
            "fila": b.get("fila"),
            "partido": b.get("partido"),
            "estado": resultado,
            "marcador": ev_match["marcador"],
        }, timeout=20)
        liquidados.append(f"• {b.get('partido')} → <b>{resultado}</b> ({ev_match['marcador']})")
        cupo_liberado += stake

    if liquidados and TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        msg = (
            f"🤖 <b>AUTO-GRADER PICKGENIUS</b>\n\n"
            + "\n".join(liquidados)
            + f"\n\n🔓 Cupo liberado estimado: <b>${cupo_liberado:,} COP</b>"
        )
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"},
            timeout=15
        )
    print(f"Auto-Grader OK | Pendientes: {len(pendientes)} | Liquidados: {len(liquidados)}")


if __name__ == "__main__":
    ejecutar_auto_grader()
