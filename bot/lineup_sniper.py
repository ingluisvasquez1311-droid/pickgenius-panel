import os
import re
import unicodedata
import requests
from typing import Dict, List

APPS_SCRIPT_WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

ESPN_LIGAS = [
    ("soccer", "eng.1"), ("soccer", "esp.1"), ("soccer", "ita.1"),
    ("soccer", "ger.1"), ("basketball", "nba"), ("hockey", "nhl"),
]


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9\s]", " ", s).strip()


def obtener_eventos_proximos() -> List[Dict]:
    eventos = []
    for sport, league in ESPN_LIGAS:
        url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard"
        try:
            r = requests.get(url, timeout=15)
            if r.status_code != 200:
                continue
            for ev in r.json().get("events", []):
                if ev.get("status", {}).get("type", {}).get("completed"):
                    continue
                comp = (ev.get("competitions") or [{}])[0]
                equipos = comp.get("competitors") or []
                if len(equipos) != 2:
                    continue
                t1 = equipos[0].get("team", {}).get("displayName", "")
                t2 = equipos[1].get("team", {}).get("displayName", "")
                eventos.append({
                    "id": ev.get("id"),
                    "sport": sport,
                    "league": league,
                    "nombre": _norm(f"{t1} {t2}"),
                    "titulo": f"{t1} vs {t2}",
                })
        except Exception:
            continue
    return eventos


def extraer_bajas_criticas(sport: str, league: str, event_id: str) -> List[str]:
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/summary?event={event_id}"
    bajas = []
    try:
        r = requests.get(url, timeout=15)
        if r.status_code != 200:
            return bajas
        for grp in r.json().get("injuries") or []:
            equipo = grp.get("team", {}).get("displayName", "")
            for inj in grp.get("injuries") or []:
                status = str(inj.get("status", "")).lower()
                if any(k in status for k in ("out", "doubtful", "suspended", "ir")):
                    jug = inj.get("athlete", {}).get("displayName", "")
                    if jug:
                        bajas.append(f"{jug} ({equipo} - {inj.get('status')})")
    except Exception:
        pass
    return bajas


def ejecutar_lineup_sniper():
    if not APPS_SCRIPT_WEBHOOK or not SYNC_API_KEY:
        print("Lineup Sniper: faltan credenciales.")
        return

    resp = requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "dashboard"},
        timeout=25
    ).json()

    pendientes = [
        b for b in resp.get("recientes", [])
        if str(b.get("estado", "")).strip().lower() == "pendiente"
    ]
    if not pendientes:
        print("Lineup Sniper OK: sin boletos abiertos.")
        return

    eventos = obtener_eventos_proximos()
    alertas = []

    for b in pendientes:
        partido_n = _norm(b.get("partido", ""))
        tokens = [t for t in partido_n.split() if len(t) >= 4 and t != "vs"]
        ev_match = next(
            (e for e in eventos if sum(1 for t in tokens if t in e["nombre"]) >= 2),
            None
        )
        if not ev_match:
            continue

        bajas = extraer_bajas_criticas(ev_match["sport"], ev_match["league"], ev_match["id"])
        mercado_n = _norm(b.get("mercado", ""))
        # Alerta prioritaria si un jugador del pick aparece en bajas o si hay >= 5 bajas críticas
        baja_directa = [x for x in bajas if any(tok in _norm(x) for tok in mercado_n.split() if len(tok) >= 5)]
        if baja_directa or len(bajas) >= 5:
            detalle = ", ".join((baja_directa or bajas)[:4])
            alertas.append(
                f"• <b>{b.get('partido')}</b> | <code>{b.get('mercado')}</code>\n"
                f"  🏥 Bajas: <i>{detalle}</i>"
            )

    if alertas and TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        msg = (
            "🚨 <b>LINEUP SNIPER — ALERTA DE BAJAS (EVALUAR CASH OUT)</b>\n\n"
            + "\n".join(alertas)
        )
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"},
            timeout=15
        )
    print(f"Lineup Sniper OK | Pendientes revisados: {len(pendientes)} | Alertas: {len(alertas)}")


if __name__ == "__main__":
    ejecutar_lineup_sniper()
