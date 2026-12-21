import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
import urllib.request

JSON_PATH = Path("cuotas-24h.json")

ESPN_ENDPOINTS = [
    "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?limit=200",
    "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/ita.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/fra.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/ned.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/por.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/bel.1/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard",
    "https://site.api.espn.com/apis/site/v2/sports/soccer/col.1/scoreboard",
]

def norm(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text or "").lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9\s]", " ", text).strip()

def fetch_json(url: str) -> dict:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return {}

def build_team_index() -> dict:
    index = {}
    hoy = datetime.now(timezone.utc)
    fechas = [hoy.strftime("%Y%m%d"), (hoy + timedelta(days=1)).strftime("%Y%m%d")]

    for base in ESPN_ENDPOINTS:
        sep = "&" if "?" in base else "?"
        for f in fechas:
            data = fetch_json(f"{base}{sep}dates={f}")
            for ev in data.get("events", []):
                for comp in ev.get("competitions", []):
                    for c in comp.get("competitors", []):
                        team = c.get("team", {})
                        logo = team.get("logo") or ""
                        if not logo and team.get("logos"):
                            logo = team["logos"][0].get("href", "")
                        color = team.get("color") or ""
                        if color and not color.startswith("#"):
                            color = f"#{color}"
                        if not logo:
                            continue
                        info = {"logo": logo, "color": color}
                        for key_field in ("displayName", "shortDisplayName", "name"):
                            k = norm(team.get(key_field, ""))
                            if len(k) >= 3:
                                index[k] = info
    return index

def find_team(name: str, index: dict) -> dict:
    k = norm(name)
    if k in index:
        return index[k]
    tokens = [t for t in k.split() if len(t) >= 4]
    for ik, info in index.items():
        if k and (k in ik or ik in k):
            return info
        if tokens and all(t in ik for t in tokens[:2]):
            return info
    return {"logo": "", "color": ""}


def make_svg_badge(team_name: str, bg: str = "#1e3a8a") -> str:
    """Genera un escudo SVG minimalista con iniciales cuando ESPN no tiene logo."""
    import base64
    words = [w for w in str(team_name).replace("-", " ").split() if w]
    initials = "".join(w[0].upper() for w in words[:2]) or "PG"
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        f'<circle cx="50" cy="50" r="46" fill="{bg}" stroke="#ffffff" stroke-width="4"/>'
        f'<text x="50" y="59" text-anchor="middle" font-family="Arial,sans-serif" '
        f'font-size="36" font-weight="bold" fill="#ffffff">{initials}</text></svg>'
    )
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"

def main():
    if not JSON_PATH.exists():
        print("[Visuals] No existe cuotas-24h.json")
        return
    data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    events = data.get("events", [])
    index = build_team_index()
    enriched = 0

    for ev in events:
        raw_name = str(ev.get("name", "")).split("+", 1)[0].strip()
        parts = re.split(r"\s+(?:vs\.?|-)\s+", raw_name, maxsplit=1)
        if len(parts) != 2:
            continue
        home = find_team(parts[0], index)
        away = find_team(parts[1], index)
        logo_l = home["logo"] or make_svg_badge(parts[0], home["color"] or "#1d4ed8")
        logo_v = away["logo"] or make_svg_badge(parts[1], away["color"] or "#0f172a")
        if logo_l or logo_v:
            ev["visual"] = {
                "logo_local": logo_l,
                "logo_visita": logo_v,
                "color_local": home["color"] or "#1d4ed8",
                "color_visita": away["color"] or "#0f172a",
            }
            enriched += 1

    JSON_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"[Visuals] Escudos/colores cargados en {enriched}/{len(events)} eventos (índice ESPN: {len(index)} equipos)")

if __name__ == "__main__":
    main()
