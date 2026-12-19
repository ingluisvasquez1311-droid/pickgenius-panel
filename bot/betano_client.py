import json
import random
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional
from curl_cffi import requests

COT = timezone(timedelta(hours=-5))

# Rutas principales de ligas Tier-1 y ligas de volumen en Betano Colombia
BETANO_LEAGUES = {
    "premier_league": "https://www.betano.co/api/sport/futbol/inglaterra/premier-league/1/",
    "championship": "https://www.betano.co/api/sport/futbol/inglaterra/championship/2/",
    "laliga": "https://www.betano.co/api/sport/futbol/espana/laliga/5/",
    "bundesliga": "https://www.betano.co/api/sport/futbol/alemania/bundesliga/216/",
    "serie_a": "https://www.betano.co/api/sport/futbol/italia/serie-a/1635/",
    "eredivisie": "https://www.betano.co/api/sport/futbol/paises-bajos/eredivisie/215/",
    "belgica": "https://www.betano.co/api/sport/futbol/belgica/first-division-a/1697/",
    "nba": "https://www.betano.co/api/sport/baloncesto/ee-uu/nba/441g/",
    "nhl": "https://www.betano.co/api/sport/hockey-sobre-hielo/ee-uu/nhl/10114/",
}

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "es-CO,es;q=0.9,en;q=0.8",
    "Referer": "https://www.betano.co/",
    "Origin": "https://www.betano.co",
}


class BetanoClient:
    def __init__(self, timeout: int = 20):
        self.timeout = timeout
        self.session = requests.Session(impersonate="chrome120")
        self.session.headers.update(HEADERS)

    def _get_json(self, url: str) -> Optional[dict]:
        """Petición con jitter natural para evitar rate-limit."""
        time.sleep(random.uniform(1.5, 3.5))
        try:
            resp = self.session.get(url, timeout=self.timeout)
            if resp.status_code == 200:
                return resp.json()
            print(f"[Betano] HTTP {resp.status_code} en {url}")
            return None
        except Exception as e:
            print(f"[Betano] Error consultando {url}: {e}")
            return None

    def fetch_league_events(self, league_key: str) -> List[Dict]:
        url = BETANO_LEAGUES.get(league_key)
        if not url:
            return []

        payload = self._get_json(url)
        if not payload:
            return []

        eventos_limpios = []
        blocks = payload.get("data", {}).get("blocks", [])
        for block in blocks:
            for ev in block.get("events", []):
                start_ts = ev.get("startTime", 0) / 1000
                dt_cot = datetime.fromtimestamp(start_ts, tz=COT).strftime("%Y-%m-%d %H:%M COT")

                mercados = self._extract_markets(ev.get("markets", []))
                eventos_limpios.append({
                    "event_id": ev.get("id"),
                    "liga": league_key,
                    "partido": ev.get("name"),
                    "hora_cot": dt_cot,
                    "url_evento": f"https://www.betano.co{ev.get('url', '')}",
                    "mercados": mercados,
                    "fuente": "BETANO_CO_REAL",
                })
        return eventos_limpios

    def fetch_event_detail(self, event_url_path: str) -> List[Dict]:
        """Consulta mercados secundarios (Córners, Remates, Rebotes) de un evento específico."""
        api_url = f"https://www.betano.co/api{event_url_path}"
        payload = self._get_json(api_url)
        if not payload:
            return []
        event_data = payload.get("data", {}).get("event", {})
        return self._extract_markets(event_data.get("markets", []))

    @staticmethod
    def _extract_markets(raw_markets: List[dict]) -> Dict[str, List[dict]]:
        """Normaliza mercados clave (Córners, Remates, Goles/Puntos) con sus cuotas reales."""
        resultado = {"corners": [], "remates": [], "totales": []}
        for m in raw_markets:
            nombre = (m.get("name") or "").lower()
            if "córner" in nombre or "corner" in nombre or "esquina" in nombre:
                bucket = "corners"
            elif "remate" in nombre or "tiro" in nombre:
                bucket = "remates"
            elif "total" in nombre or "goles" in nombre or "puntos" in nombre:
                bucket = "totales"
            else:
                continue

            for sel in m.get("selections", []):
                resultado[bucket].append({
                    "mercado": m.get("name"),
                    "seleccion": sel.get("name"),
                    "linea": sel.get("handicap"),
                    "cuota_betano": sel.get("price"),
                })
        return resultado


def actualizar_cuotas_betano(ligas: List[str], output_path: str = "cuotas-24h.json") -> dict:
    client = BetanoClient()
    data = {
        "actualizado_cot": datetime.now(COT).strftime("%Y-%m-%d %H:%M COT"),
        "fuente": "BETANO_CO_REAL",
        "eventos": [],
    }
    for liga in ligas:
        eventos = client.fetch_league_events(liga)
        data["eventos"].extend(eventos)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"[Betano] Guardados {len(data['eventos'])} eventos en {output_path}")
    return data


if __name__ == "__main__":
    actualizar_cuotas_betano(["premier_league", "laliga", "bundesliga", "serie_a", "nba", "nhl"])
