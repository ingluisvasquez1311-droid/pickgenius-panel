import json
import time
import unicodedata
from datetime import datetime, timezone
from curl_cffi import requests

BETANO_ENDPOINTS = [
    # --- FÚTBOL ABIERTO (Todas las ligas primarias y secundarias activas) ---
    ("futbol", "https://www.betano.co/api/sport/futbol/proximos-partidos/"),
    ("futbol", "https://www.betano.co/api/sport/futbol/partidos-de-hoy/"),
    # Respaldo directo de ligas primarias
    ("futbol", "https://www.betano.co/api/sport/futbol/inglaterra/premier-league/1/"),
    ("futbol", "https://www.betano.co/api/sport/futbol/espana/laliga/5/"),
    ("futbol", "https://www.betano.co/api/sport/futbol/alemania/bundesliga/216/"),
    ("futbol", "https://www.betano.co/api/sport/futbol/italia/serie-a/1635/"),

    # --- BALONCESTO (NBA + NCAA + Europa) ---
    ("baloncesto", "https://www.betano.co/api/sport/baloncesto/proximos-partidos/"),
    ("baloncesto", "https://www.betano.co/api/sport/baloncesto/ee-uu/nba/441g/"),

    # --- HOCKEY SOBRE HIELO (NHL + otras ligas) ---
    ("nhl", "https://www.betano.co/api/sport/hockey-sobre-hielo/proximos-partidos/"),
    ("nhl", "https://www.betano.co/api/sport/hockey-sobre-hielo/ee-uu/nhl/10114/"),

    # --- FÚTBOL AMERICANO (NFL + NCAAF) ---
    ("nfl", "https://www.betano.co/api/sport/futbol-americano/proximos-partidos/"),

    # --- TENIS (ATP, WTA, Challengers) ---
    ("tenis", "https://www.betano.co/api/sport/tenis/proximos-partidos/"),

    # --- BÉISBOL (MLB y ligas invernales) ---
    ("beisbol", "https://www.betano.co/api/sport/beisbol/proximos-partidos/"),
]

# Palabras clave para clasificar ligas de fútbol
LIGAS_PRIMARIAS_KW = [
    "premier league", "laliga", "la liga", "bundesliga", "serie a", "ligue 1",
    "champions league", "europa league", "conference league",
    "brasileirao", "serie a brasil", "liga mx", "mls", "eredivisie",
    "liga profesional", "primera division argentina", "liga betplay",
    "primera a colombia", "primeira liga", "libertadores", "sudamericana",
]

LIGAS_SECUNDARIAS_GOLES_KW = [
    "aruba", "curazao", "curacao", "bonaire", "surinam", "jamaica",
    "trinidad", "haiti", "nicaragua", "el salvador", "guatemala",
    "honduras", "costa rica", "panama", "bolivia", "venezuela",
    "islandia", "islas feroe", "estonia", "letonia", "lituania",
    "gibraltar", "andorra", "san marino", "luxemburgo", "gales",
    "irlanda del norte", "australia", "nueva zelanda", "singapur",
    "hong kong", "filipinas", "camboya", "indonesia", "malasia",
    "oberliga", "regionalliga", "u19", "u20", "u21", "u23", "femenino", "women",
]

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "es-CO,es;q=0.9,en;q=0.8",
    "Referer": "https://www.betano.co/",
    "Origin": "https://www.betano.co",
}


def normalizar_texto(texto):
    if not texto:
        return ""
    texto = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in texto if not unicodedata.combining(c)).lower().strip()


def clasificar_liga_futbol(league_name, url_evento=""):
    ref = f"{normalizar_texto(league_name)} {normalizar_texto(url_evento)}"

    for kw in LIGAS_PRIMARIAS_KW:
        if kw in ref:
            return "primaria", "corners_remates_goles"

    for kw in LIGAS_SECUNDARIAS_GOLES_KW:
        if kw in ref:
            return "secundaria", "goles"

    # Cualquier otra liga abierta de fútbol entra como secundaria enfocada en goles
    return "secundaria", "goles"


def extraer_eventos_de_bloques(data, deporte):
    eventos = []
    bloques = data.get("data", {}).get("blocks", [])
    for bloque in bloques:
        for ev in bloque.get("events", []):
            ev_id = str(ev.get("id", ""))
            if not ev_id:
                continue

            mercados = {}
            for m in ev.get("markets", []):
                m_name = m.get("name", "")
                selecciones = []
                for s in m.get("selections", []):
                    selecciones.append({
                        "name": s.get("name", ""),
                        "price": s.get("price"),
                        "handicap": s.get("handicap"),
                    })
                if m_name and selecciones:
                    mercados[m_name] = selecciones

            league_name = ev.get("leagueName", bloque.get("name", ""))
            ev_url = ev.get("url", "")

            if deporte == "futbol":
                tier, market_focus = clasificar_liga_futbol(league_name, ev_url)
            else:
                tier, market_focus = "general", "estadistico"

            eventos.append({
                "id": ev_id,
                "sport": deporte,
                "tier": tier,
                "market_focus": market_focus,
                "league": league_name,
                "name": ev.get("name", ""),
                "start_time": ev.get("startTime"),
                "url": f"https://www.betano.co{ev_url}",
                "markets": mercados,
            })
    return eventos


def actualizar_cuotas_betano(output_path="cuotas-24h.json"):
    eventos_por_id = {}
    conteo_por_deporte = {}
    conteo_futbol_tier = {"primaria": 0, "secundaria": 0}

    for deporte, url in BETANO_ENDPOINTS:
        try:
            resp = requests.get(
                url,
                headers=HEADERS,
                impersonate="chrome120",
                timeout=20,
            )
            if resp.status_code != 200:
                print(f"[Betano] HTTP {resp.status_code} en {url}")
                continue

            data = resp.json()
            encontrados = extraer_eventos_de_bloques(data, deporte)
            nuevos = 0
            for ev in encontrados:
                if ev["id"] not in eventos_por_id:
                    eventos_por_id[ev["id"]] = ev
                    conteo_por_deporte[deporte] = conteo_por_deporte.get(deporte, 0) + 1
                    if deporte == "futbol":
                        conteo_futbol_tier[ev["tier"]] = conteo_futbol_tier.get(ev["tier"], 0) + 1
                    nuevos += 1

            print(f"[Betano] OK ({deporte}) -> +{nuevos} eventos desde {url}")
            time.sleep(0.8)
        except Exception as e:
            print(f"[Betano] Error en {url}: {e}")

    lista_final = list(eventos_por_id.values())
    payload = {
        "source": "betano_co",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_events": len(lista_final),
        "by_sport": conteo_por_deporte,
        "futbol_tiers": conteo_futbol_tier,
        "events": lista_final,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"[Betano] Guardados {len(lista_final)} eventos en {output_path} | "
        f"Deportes: {conteo_por_deporte} | Futbol: {conteo_futbol_tier}"
    )


if __name__ == "__main__":
    actualizar_cuotas_betano()
