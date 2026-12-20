import os
import re
import unicodedata
import requests
from typing import Dict, List, Optional

APPS_SCRIPT_WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

ESPN_LIGAS = [
    ("soccer", "eng.1"), ("soccer", "esp.1"), ("soccer", "ita.1"),
    ("soccer", "ger.1"), ("soccer", "fra.1"), ("soccer", "bra.1"),
    ("soccer", "arg.1"), ("basketball", "nba"), ("hockey", "nhl"),
]


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9\s]", " ", s).strip()


def cargar_finalizados_espn() -> List[Dict]:
    finalizados = []
    for sport, league in ESPN_LIGAS:
        url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard"
        try:
            r = requests.get(url, timeout=15)
            if r.status_code != 200:
                continue
            for ev in r.json().get("events", []):
                if not ev.get("status", {}).get("type", {}).get("completed"):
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
                    "id": ev.get("id"),
                    "sport": sport,
                    "league": league,
                    "nombre": _norm(f"{t1} {t2}"),
                    "total_goles_pts": s1 + s2,
                    "marcador": f"{t1} {s1} - {s2} {t2}",
                })
        except Exception:
            continue
    return finalizados


def obtener_boxscore_espn(sport: str, league: str, event_id: str) -> Dict:
    """Extrae remates, córners y stats de jugadores (NBA/NHL) desde el summary oficial de ESPN."""
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/summary?event={event_id}"
    stats = {"remates_total": 0, "corners_total": 0, "jugadores": {}}
    try:
        r = requests.get(url, timeout=15)
        if r.status_code != 200:
            return stats
        box = r.json().get("boxscore") or {}

        # 1. Estadísticas por equipo (Fútbol: Remates y Córners)
        for team_entry in box.get("teams") or []:
            for st in team_entry.get("statistics") or []:
                name = str(st.get("name", "")).lower()
                val_raw = str(st.get("displayValue", "0")).split(" ")[0]
                try:
                    val = float(val_raw)
                except ValueError:
                    continue
                if name in ("totalshots", "shots"):
                    stats["remates_total"] += int(val)
                elif name in ("woncorners", "corners"):
                    stats["corners_total"] += int(val)

        # 2. Estadísticas por jugador (NBA: Rebotes/Asistencias | NHL: Goles/Asistencias)
        for grp in box.get("players") or []:
            for cat in grp.get("statistics") or []:
                labels = [str(x).upper() for x in (cat.get("labels") or [])]
                for ath in cat.get("athletes") or []:
                    nombre_j = _norm(ath.get("athlete", {}).get("displayName", ""))
                    vals = ath.get("stats") or []
                    if not nombre_j or len(vals) != len(labels):
                        continue
                    row = dict(zip(labels, vals))
                    def _num(k):
                        try:
                            return float(str(row.get(k, "0")).split("-")[0])
                        except ValueError:
                            return 0.0
                    reb = _num("REB")
                    ast = _num("AST") + _num("A")
                    gol = _num("G")
                    pts_nhl = _num("PTS") if sport == "hockey" else 0.0
                    stats["jugadores"][nombre_j] = {
                        "reb": reb,
                        "ast": ast,
                        "ra": reb + ast,
                        "nhl_pts": max(pts_nhl, gol + ast),
                    }
    except Exception:
        pass
    return stats


def evaluar_mercado_v2(mercado: str, ev: Dict, box: Dict) -> Optional[str]:
    m = _norm(mercado)

    # A. NHL Puntos 1+ de jugador
    if ev["sport"] == "hockey" and any(k in m for k in ("punto", "1+", "1 ")):
        for j_nom, j_st in box["jugadores"].items():
            apellido = j_nom.split()[-1] if j_nom.split() else ""
            if apellido and len(apellido) >= 4 and apellido in m:
                return "Ganado" if j_st["nhl_pts"] >= 1 else "Perdido"

    match = re.search(r"(mas de|over|menos de|under)\s+(\d+(?:\.\d+)?)", m)
    if not match:
        return None
    tipo, linea = match.group(1), float(match.group(2))
    es_over = tipo in ("mas de", "over")

    # B. NBA Rebotes o Rebotes + Asistencias de jugador
    if ev["sport"] == "basketball" and ("rebote" in m or "r a" in m or "ra" in m):
        for j_nom, j_st in box["jugadores"].items():
            apellido = j_nom.split()[-1] if j_nom.split() else ""
            if apellido and len(apellido) >= 4 and apellido in m:
                val = j_st["ra"] if ("asistencia" in m or "r a" in m or "ra" in m) else j_st["reb"]
                return ("Ganado" if val > linea else "Perdido") if es_over else ("Ganado" if val < linea else "Perdido")

    # C. Fútbol Remates Totales o Córners Totales
    if ev["sport"] == "soccer":
        if any(k in m for k in ("remate", "tiro")) and box["remates_total"] > 0:
            val = box["remates_total"]
            return ("Ganado" if val > linea else "Perdido") if es_over else ("Ganado" if val < linea else "Perdido")
        if any(k in m for k in ("corner", "esquina")) and box["corners_total"] > 0:
            val = box["corners_total"]
            return ("Ganado" if val > linea else "Perdido") if es_over else ("Ganado" if val < linea else "Perdido")

    # D. Totales de goles / puntos del partido
    if any(k in m for k in ("gol", "punto", "total")):
        val = ev["total_goles_pts"]
        return ("Ganado" if val > linea else "Perdido") if es_over else ("Ganado" if val < linea else "Perdido")

    return None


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
        print("Auto-Grader v2 OK: sin boletos pendientes.")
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

        box = obtener_boxscore_espn(ev_match["sport"], ev_match["league"], ev_match["id"])
        resultado = evaluar_mercado_v2(b.get("mercado", ""), ev_match, box)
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
            f"🤖 <b>AUTO-GRADER v2 (BOXSCORE)</b>\n\n"
            + "\n".join(liquidados)
            + f"\n\n🔓 Cupo liberado: <b>${cupo_liberado:,} COP</b>"
        )
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"},
            timeout=15
        )
    print(f"Auto-Grader v2 OK | Pendientes: {len(pendientes)} | Liquidados: {len(liquidados)}")


if __name__ == "__main__":
    ejecutar_auto_grader()
