import os
import json
import time
import unicodedata
from datetime import datetime, timezone
from curl_cffi import requests

SPORT_ROOTS = [
    ("futbol", "https://www.betano.co/api/sport/futbol/"),
    ("baloncesto", "https://www.betano.co/api/sport/baloncesto/"),
    ("nhl", "https://www.betano.co/api/sport/hockey-sobre-hielo/"),
    ("nfl", "https://www.betano.co/api/sport/futbol-americano/"),
    ("tenis", "https://www.betano.co/api/sport/tenis/"),
    ("beisbol", "https://www.betano.co/api/sport/beisbol/"),
]

# Límite máximo de ligas a consultar por deporte para mantener el script rápido (~30-45s) y sin bloqueos
MAX_LIGAS_POR_DEPORTE = {
    "futbol": 45,
    "baloncesto": 15,
    "nhl": 10,
    "nfl": 10,
    "tenis": 20,
    "beisbol": 10,
}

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


BETANO_PROXY_URL = os.getenv("BETANO_PROXY_URL", "").strip()
BETANO_PROXIES = {"http": BETANO_PROXY_URL, "https": BETANO_PROXY_URL} if BETANO_PROXY_URL else None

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
    return "secundaria", "goles"


def recolectar_urls_ligas(nodo, encontradas):
    """Recorre recursivamente topLeagues y regionGroups extrayendo URLs válidas de ligas."""
    if isinstance(nodo, list):
        for item in nodo:
            recolectar_urls_ligas(item, encontradas)
    elif isinstance(nodo, dict):
        url = nodo.get("url")
        name = nodo.get("name", "")
        # Las URLs de liga en Betano tienen formato /sport/<deporte>/<pais>/<liga>/<id>/ (mínimo 5 segmentos)
        if isinstance(url, str) and url.startswith("/sport/"):
            partes = [p for p in url.split("/") if p]
            if len(partes) >= 4 and url not in encontradas:
                encontradas[url] = name
        for v in nodo.values():
            if isinstance(v, (dict, list)):
                recolectar_urls_ligas(v, encontradas)


def seleccionar_ligas_activas(data, deporte):
    """Extrae y prioriza las ligas activas del árbol de Betano para un deporte."""
    top_map = {}
    region_map = {}

    recolectar_urls_ligas(data.get("topLeagues", []), top_map)
    recolectar_urls_ligas(data.get("regionGroups", []), region_map)

    prioritarias = []
    vistas = set()

    # 1. Siempre incluir primero las topLeagues
    for url, name in top_map.items():
        if url not in vistas:
            prioritarias.append((url, name))
            vistas.add(url)

    # 2. En fútbol, priorizar ligas primarias y secundarias objetivo (Aruba, Curazao, etc.)
    if deporte == "futbol":
        for url, name in region_map.items():
            if url in vistas:
                continue
            ref = f"{normalizar_texto(name)} {normalizar_texto(url)}"
            if any(kw in ref for kw in LIGAS_PRIMARIAS_KW) or any(kw in ref for kw in LIGAS_SECUNDARIAS_GOLES_KW):
                prioritarias.append((url, name))
                vistas.add(url)

    # 3. Completar con el resto de ligas activas hasta el límite configurado
    for url, name in region_map.items():
        if url not in vistas:
            prioritarias.append((url, name))
            vistas.add(url)

    limite = MAX_LIGAS_POR_DEPORTE.get(deporte, 15)
    return prioritarias[:limite]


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



def enriquecer_mercados_detalle(eventos, max_eventos=50, horas_ventana=36):
    """Consulta el detalle de cada partido próximo para traer remates, córners, tarjetas y props."""
    ahora_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    limite_ms = ahora_ms + (horas_ventana * 3600 * 1000)

    candidatos = [
        ev for ev in eventos
        if ev.get("url")
        and ev.get("start_time")
        and ahora_ms <= ev["start_time"] <= limite_ms
        and (
            (ev.get("sport") == "futbol" and ev.get("tier") == "primaria")
            or ev.get("sport") in ("baloncesto", "nhl")
        )
    ]
    candidatos.sort(key=lambda x: (0 if x.get("sport") == "futbol" else 1, x.get("start_time", 0)))

    enriquecidos = 0
    for ev in candidatos[:max_eventos]:
        api_ev = ev["url"].replace("https://www.betano.co", "https://www.betano.co/api")
        try:
            r = requests.get(api_ev, headers=HEADERS, impersonate="chrome120", timeout=15, proxies=BETANO_PROXIES)
            if r.status_code != 200:
                continue
            d_ev = r.json().get("data", {}).get("event", {})
            mercados = ev.get("markets", {})
            for m in d_ev.get("markets", []):
                m_name = m.get("name", "")
                selecciones = [
                    {"name": s.get("name", ""), "price": s.get("price"), "handicap": s.get("handicap")}
                    for s in m.get("selections", [])
                ]
                if m_name and selecciones:
                    mercados[m_name] = selecciones
            ev["markets"] = mercados
            enriquecidos += 1
            time.sleep(0.2)
        except Exception:
            continue
    print(f"[Betano] Detalle enriquecido en {enriquecidos}/{min(len(candidatos), max_eventos)} eventos próximos.")


def actualizar_cuotas_betano(output_path="cuotas-24h.json"):
    eventos_por_id = {}
    conteo_por_deporte = {}
    conteo_futbol_tier = {"primaria": 0, "secundaria": 0}

    for deporte, root_url in SPORT_ROOTS:
        try:
            r_root = requests.get(root_url, headers=HEADERS, impersonate="chrome120", timeout=20, proxies=BETANO_PROXIES)
            if r_root.status_code != 200:
                print(f"[Betano] HTTP {r_root.status_code} en raíz {root_url}")
                continue

            ligas = seleccionar_ligas_activas(r_root.json().get("data", {}), deporte)
            print(f"[Betano] {deporte.upper()}: {len(ligas)} ligas activas detectadas.")

            for rel_url, liga_nombre in ligas:
                api_url = f"https://www.betano.co/api{rel_url}"
                try:
                    resp = requests.get(api_url, headers=HEADERS, impersonate="chrome120", timeout=15, proxies=BETANO_PROXIES)
                    if resp.status_code != 200:
                        continue
                    encontrados = extraer_eventos_de_bloques(resp.json(), deporte)
                    for ev in encontrados:
                        if ev["id"] not in eventos_por_id:
                            eventos_por_id[ev["id"]] = ev
                            conteo_por_deporte[deporte] = conteo_por_deporte.get(deporte, 0) + 1
                            if deporte == "futbol":
                                conteo_futbol_tier[ev["tier"]] = conteo_futbol_tier.get(ev["tier"], 0) + 1
                    time.sleep(0.25)
                except Exception:
                    continue
        except Exception as e:
            print(f"[Betano] Error en raíz {root_url}: {e}")

    lista_final = list(eventos_por_id.values())
    enriquecer_mercados_detalle(lista_final)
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
