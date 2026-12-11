#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
============================================================================
PICKGENIUS FASE 8 — EXTRACTOR TRIPLE EN LÍNEA (ESPN + LIVESCORE + 365SCORES)
Archivo: actualizar_marcadores.py

Combina 3 endpoints públicos gratuitos en cascada para cero brechas de cobertura:
  1. ESPN Public API (Primario: NBA + Box Scores completos de jugadores, NHL
     con tiempo reglamentario 60m, ATP/WTA y Ligas Mayores de Fútbol).
  2. LiveScore Public API (Respaldo 1: Fútbol, Baloncesto y Tenis por fecha
     UTC-5 — cubre FIBA Américas, Liga MX Femenil, ITF/Challenger y ligas B).
  3. 365Scores Public API (Respaldo 2: Catálogo global en español langId=29
     para Fútbol, Baloncesto, Tenis y Hockey — cubre torneos femeninos,
     divisiones de ascenso, baloncesto regional e ITF/Challenger).

Genera `marcadores.json` en la raíz del repositorio para GitHub Pages,
consumido directamente por `AgenteLiquidador.gs` en Google Apps Script.
============================================================================
"""

import json
import re
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

TZ_COT = timezone(timedelta(hours=-5))

HEADERS_HTTP = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "es-CO,es;q=0.9,en;q=0.8",
}

HEADERS_365 = {
    **HEADERS_HTTP,
    "Origin": "https://www.365scores.com",
    "Referer": "https://www.365scores.com/",
}

ESPN_ENDPOINTS = [
    # Fútbol de alta liquidez y ligas locales
    ("Fútbol", "UEFA Champions League", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard"),
    ("Fútbol", "UEFA Europa League", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.europa/scoreboard"),
    ("Fútbol", "UEFA Conference League", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.europa.conf/scoreboard"),
    ("Fútbol", "Copa Libertadores", "https://site.api.espn.com/apis/site/v2/sports/soccer/conmebol.libertadores/scoreboard"),
    ("Fútbol", "Copa Sudamericana", "https://site.api.espn.com/apis/site/v2/sports/soccer/conmebol.sudamericana/scoreboard"),
    ("Fútbol", "Premier League", "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard"),
    ("Fútbol", "LaLiga", "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/scoreboard"),
    ("Fútbol", "Serie A", "https://site.api.espn.com/apis/site/v2/sports/soccer/ita.1/scoreboard"),
    ("Fútbol", "Bundesliga", "https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard"),
    ("Fútbol", "Ligue 1", "https://site.api.espn.com/apis/site/v2/sports/soccer/fra.1/scoreboard"),
    ("Fútbol", "Liga BetPlay", "https://site.api.espn.com/apis/site/v2/sports/soccer/col.1/scoreboard"),
    ("Fútbol", "Liga MX", "https://site.api.espn.com/apis/site/v2/sports/soccer/mex.1/scoreboard"),
    ("Fútbol", "Liga Profesional Argentina", "https://site.api.espn.com/apis/site/v2/sports/soccer/arg.1/scoreboard"),
    ("Fútbol", "Brasileirão", "https://site.api.espn.com/apis/site/v2/sports/soccer/bra.1/scoreboard"),
    ("Fútbol", "MLS", "https://site.api.espn.com/apis/site/v2/sports/soccer/usa.1/scoreboard"),
    # Baloncesto, Hockey y Tenis
    ("Baloncesto", "NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"),
    ("Hockey", "NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard"),
    ("Tenis", "ATP", "https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard"),
    ("Tenis", "WTA", "https://site.api.espn.com/apis/site/v2/sports/tennis/wta/scoreboard"),
]

LIVESCORE_SPORTS = [
    ("Fútbol", "soccer"),
    ("Baloncesto", "basketball"),
    ("Tenis", "tennis"),
]

SCORES365_SPORTS = [
    ("Fútbol", 1),
    ("Baloncesto", 2),
    ("Tenis", 3),
    ("Hockey", 4),
]

STOPWORDS_EQUIPO = {
    "club", "deportivo", "atletico", "real", "sporting", "inter",
    "fc", "cf", "cd", "ac", "sc", "ca", "cs", "sd", "ud",
    "femenil", "femenino", "women", "ladies", "reserves", "reservas",
    "united", "city", "town", "athletic", "olympique", "racing",
}


def fetch_json(url, timeout=16, headers=None):
    req = urllib.request.Request(url, headers=headers or HEADERS_HTTP)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except Exception as exc:
        print(f"[WARN] Fallo consultando {url}: {exc}")
        return None


def normalizar_clave(texto):
    s = str(texto or "").lower().strip()
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def token_distintivo(nombre):
    k = normalizar_clave(nombre)
    if not k:
        return ""
    palabras = k.split()
    filtradas = [p for p in palabras if p not in STOPWORDS_EQUIPO and len(p) >= 3]
    base = filtradas if filtradas else palabras
    return sorted(base, key=len, reverse=True)[0]


def firma_partido(local, visita):
    w1 = token_distintivo(local)
    w2 = token_distintivo(visita)
    if not w1 or not w2:
        return ""
    return f"{w1}|{w2}"


def formatear_marcador_num(val):
    if val is None:
        return "0"
    try:
        f = float(val)
        if f < 0:
            return "0"
        return str(int(f)) if f.is_integer() else str(f)
    except (ValueError, TypeError):
        s = str(val).strip()
        return s if s else "0"


# ============================================================================
# 1. ENDPOINT PRIMARIO: ESPN PUBLIC API + BOX SCORES NBA
# ============================================================================
def obtener_boxscore_nba_espn(event_id, match_label):
    url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={event_id}"
    data = fetch_json(url, timeout=15)
    if not data:
        return None

    players_blocks = data.get("boxscore", {}).get("players", [])
    if not players_blocks:
        return None

    jugadores_txt = []
    for team_block in players_blocks:
        team_name = team_block.get("team", {}).get("abbreviation", "")
        stats_list = team_block.get("statistics", [])
        if not stats_list:
            continue

        headers = [str(h).upper() for h in stats_list[0].get("names", [])]
        athletes = stats_list[0].get("athletes", [])

        idx_pts = headers.index("PTS") if "PTS" in headers else -1
        idx_reb = headers.index("REB") if "REB" in headers else -1
        idx_ast = headers.index("AST") if "AST" in headers else -1
        idx_3pt = headers.index("3PT") if "3PT" in headers else -1

        for ath in athletes:
            if ath.get("didNotPlay"):
                continue
            nombre = ath.get("athlete", {}).get("displayName", "").strip()
            vals = ath.get("stats", [])
            if not nombre or not vals:
                continue

            try:
                pts = int(vals[idx_pts]) if 0 <= idx_pts < len(vals) else 0
                reb = int(vals[idx_reb]) if 0 <= idx_reb < len(vals) else 0
                ast = int(vals[idx_ast]) if 0 <= idx_ast < len(vals) else 0
                triples = 0
                if 0 <= idx_3pt < len(vals) and "-" in str(vals[idx_3pt]):
                    triples = int(str(vals[idx_3pt]).split("-")[0])
                reb_ast = reb + ast
                jugadores_txt.append(
                    f"{nombre} ({team_name}): {pts} PTS, {reb} REB, {ast} AST, {reb_ast} REB+AST, {triples} 3PM"
                )
            except (ValueError, IndexError):
                continue

    if not jugadores_txt:
        return None

    return f"=== BOX SCORE NBA: {match_label} ===\n" + "\n".join(jugadores_txt)


def recolectar_espn(fechas_ymd):
    partidos_map = {}
    boxscores_nba = []
    boxscores_vistos = set()

    for deporte, liga_default, base_url in ESPN_ENDPOINTS:
        for fecha_ymd in fechas_ymd:
            sep = "&" if "?" in base_url else "?"
            url = f"{base_url}{sep}dates={fecha_ymd}"
            data = fetch_json(url)
            if not data:
                continue

            events = data.get("events", [])
            for ev in events:
                event_id = str(ev.get("id", ""))
                comp_list = ev.get("competitions", [])

                if not comp_list and ev.get("groupings"):
                    for grp in ev.get("groupings", []):
                        comp_list.extend(grp.get("competitions", []))

                for comp in comp_list:
                    competitors = comp.get("competitors", [])
                    if len(competitors) < 2:
                        continue

                    home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
                    away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

                    nombre_home = (
                        home.get("team", {}).get("displayName")
                        or home.get("athlete", {}).get("displayName")
                        or ""
                    ).strip()
                    nombre_away = (
                        away.get("team", {}).get("displayName")
                        or away.get("athlete", {}).get("displayName")
                        or ""
                    ).strip()

                    if not nombre_home or not nombre_away:
                        continue

                    score_home = str(home.get("score", "0")).strip()
                    score_away = str(away.get("score", "0")).strip()

                    status_obj = comp.get("status", ev.get("status", {})).get("type", {})
                    completado = bool(status_obj.get("completed", False))
                    estado_desc = str(status_obj.get("shortDetail", status_obj.get("description", ""))).strip()
                    terminado_str = "SI" if completado else "NO"

                    detalle_extra = ""
                    if deporte == "Hockey" and completado:
                        ls_h = home.get("linescores", [])
                        ls_a = away.get("linescores", [])
                        if len(ls_h) >= 3 and len(ls_a) >= 3:
                            reg_h = sum(int(float(x.get("value", 0))) for x in ls_h[:3])
                            reg_a = sum(int(float(x.get("value", 0))) for x in ls_a[:3])
                            detalle_extra = f" | Tiempo Reg (60m): {reg_h} - {reg_a}"

                    if deporte == "Tenis":
                        ls_h = home.get("linescores", [])
                        ls_a = away.get("linescores", [])
                        if ls_h and ls_a:
                            sets_txt = " ".join(
                                f"{int(float(h.get('value', 0)))}-{int(float(a.get('value', 0)))}"
                                for h, a in zip(ls_h, ls_a)
                            )
                            detalle_extra = f" | Sets: {sets_txt}"

                    linea = (
                        f"[{liga_default}] {nombre_home} vs {nombre_away} | "
                        f"Marcador: {score_home} - {score_away}{detalle_extra} | "
                        f"Terminado: {terminado_str} ({estado_desc}) [ESPN]"
                    )

                    sig = firma_partido(nombre_home, nombre_away) or f"{nombre_home}|{nombre_away}"
                    if sig not in partidos_map or completado:
                        partidos_map[sig] = {
                            "texto": linea,
                            "terminado": completado,
                            "fuente": "ESPN",
                        }

                    if liga_default == "NBA" and completado and event_id and event_id not in boxscores_vistos:
                        boxscores_vistos.add(event_id)
                        match_lbl = f"{nombre_home} ({score_home}) vs {nombre_away} ({score_away})"
                        bs = obtener_boxscore_nba_espn(event_id, match_lbl)
                        if bs:
                            boxscores_nba.append(bs)

    return partidos_map, boxscores_nba


# ============================================================================
# 2. ENDPOINT DE RESPALDO 1: LIVESCORE PUBLIC API (FIBA, FEMENIL, ITF/CHALLENGER)
# ============================================================================
def recolectar_livescore(fechas_ymd, partidos_map):
    agregados = 0
    actualizados = 0

    for deporte_es, sport_slug in LIVESCORE_SPORTS:
        for fecha_ymd in fechas_ymd:
            url = (
                f"https://prod-public-api.livescore.com/v1/api/app/date/"
                f"{sport_slug}/{fecha_ymd}/-5?countryCode=CO&locale=es"
            )
            data = fetch_json(url, timeout=18)
            if not data:
                continue

            stages = data.get("Stages", [])
            for st in stages:
                pais = str(st.get("Cnm", "")).strip()
                torneo = str(st.get("Snm", "")).strip()
                liga_full = f"{pais} - {torneo}" if pais and torneo else (torneo or pais or deporte_es)

                for ev in st.get("Events", []):
                    t1_list = ev.get("T1", [])
                    t2_list = ev.get("T2", [])
                    if not t1_list or not t2_list:
                        continue

                    nombre_home = str(t1_list[0].get("Nm", "")).strip()
                    nombre_away = str(t2_list[0].get("Nm", "")).strip()
                    if not nombre_home or not nombre_away:
                        continue

                    eps = str(ev.get("Eps", "")).strip().upper()
                    completado = eps in {"FT", "AET", "AP", "FINISHED", "FIN", "ENDED", "WO", "RET"}
                    terminado_str = "SI" if completado else "NO"

                    score_home = str(ev.get("Tr1", "0")).strip() or "0"
                    score_away = str(ev.get("Tr2", "0")).strip() or "0"

                    detalle_extra = ""
                    if deporte_es == "Tenis":
                        sets_pares = []
                        for s_idx in range(1, 6):
                            s1 = ev.get(f"Tr1S{s_idx}")
                            s2 = ev.get(f"Tr2S{s_idx}")
                            if s1 is not None and s2 is not None and str(s1) != "" and str(s2) != "":
                                sets_pares.append(f"{s1}-{s2}")
                        if sets_pares:
                            detalle_extra = f" | Sets: {' '.join(sets_pares)}"

                    linea = (
                        f"[{liga_full}] {nombre_home} vs {nombre_away} | "
                        f"Marcador: {score_home} - {score_away}{detalle_extra} | "
                        f"Terminado: {terminado_str} ({eps or 'PROG'}) [LiveScore]"
                    )

                    sig = firma_partido(nombre_home, nombre_away) or f"{nombre_home}|{nombre_away}"
                    if sig not in partidos_map:
                        partidos_map[sig] = {
                            "texto": linea,
                            "terminado": completado,
                            "fuente": "LiveScore",
                        }
                        agregados += 1
                    elif completado and not partidos_map[sig]["terminado"]:
                        partidos_map[sig] = {
                            "texto": linea,
                            "terminado": True,
                            "fuente": "LiveScore",
                        }
                        actualizados += 1

    print(f"[INFO] LiveScore aportó {agregados} partidos nuevos y actualizó {actualizados} cierres.")
    return partidos_map


# ============================================================================
# 3. ENDPOINT DE RESPALDO 2: 365SCORES PUBLIC API (LIGAS MENORES EN ESPAÑOL)
# ============================================================================
def recolectar_365scores(start_dmy, end_dmy, partidos_map):
    agregados = 0
    actualizados = 0

    for deporte_es, sport_id in SCORES365_SPORTS:
        url = (
            f"https://webws.365scores.com/web/games/allscores/"
            f"?appTypeId=5&langId=29&timezoneName=America/Bogota&userCountryId=115"
            f"&sports={sport_id}&startDate={start_dmy}&endDate={end_dmy}"
        )
        data = fetch_json(url, timeout=18, headers=HEADERS_365)
        if not data:
            continue

        paises_map = {
            c.get("id"): str(c.get("name", "")).strip()
            for c in data.get("countries", [])
            if c.get("id") is not None
        }
        comps_map = {}
        for comp in data.get("competitions", []):
            cid = comp.get("id")
            if cid is None:
                continue
            cname = str(comp.get("name", "")).strip()
            pais = paises_map.get(comp.get("countryId"), "")
            comps_map[cid] = f"{pais} - {cname}" if pais and cname and pais.lower() not in cname.lower() else (cname or pais or deporte_es)

        for g in data.get("games", []):
            home_obj = g.get("homeCompetitor") or {}
            away_obj = g.get("awayCompetitor") or {}
            nombre_home = str(home_obj.get("name", "")).strip()
            nombre_away = str(away_obj.get("name", "")).strip()
            if not nombre_home or not nombre_away:
                continue

            status_group = g.get("statusGroup")
            status_text = str(g.get("statusText", "")).strip()
            st_upper = status_text.upper()

            cancelado = (status_group == 4) or any(
                w in st_upper for w in ("CANCEL", "APLAZ", "POSP", "SUSPEND")
            )
            completado = (not cancelado) and (
                status_group == 3
                or st_upper in {
                    "FINALIZADO", "FINAL", "TERMINADO", "FT", "AET",
                    "PENALES", "PEN.", "DESPUÉS DE PRÓRROGA", "DESPUES DE PRORROGA",
                    "RETIRADO", "W.O.", "WO",
                }
            )
            terminado_str = "SI" if completado else "NO"

            score_home = formatear_marcador_num(home_obj.get("score"))
            score_away = formatear_marcador_num(away_obj.get("score"))

            liga_full = (
                str(g.get("competitionDisplayName", "")).strip()
                or comps_map.get(g.get("competitionId"))
                or deporte_es
            )

            # Detalle de sets en Tenis o períodos reglamentarios en Hockey si vienen en stages
            detalle_extra = ""
            stages = g.get("stages") or []
            if deporte_es == "Tenis" and stages:
                sets_pares = []
                for st in stages:
                    st_name = str(st.get("name", "")).lower()
                    if "set" in st_name:
                        sh = st.get("homeCompetitorScore")
                        sa = st.get("awayCompetitorScore")
                        if sh is not None and sa is not None and float(sh) >= 0 and float(sa) >= 0:
                            sets_pares.append(f"{int(float(sh))}-{int(float(sa))}")
                if sets_pares:
                    detalle_extra = f" | Sets: {' '.join(sets_pares)}"
            elif deporte_es == "Hockey" and completado and len(stages) >= 3:
                periodos_reg = [
                    st for st in stages
                    if any(k in str(st.get("name", "")).lower() for k in ("1", "2", "3", "per"))
                ][:3]
                if len(periodos_reg) == 3:
                    try:
                        reg_h = sum(int(float(st.get("homeCompetitorScore", 0))) for st in periodos_reg)
                        reg_a = sum(int(float(st.get("awayCompetitorScore", 0))) for st in periodos_reg)
                        if reg_h >= 0 and reg_a >= 0:
                            detalle_extra = f" | Tiempo Reg (60m): {reg_h} - {reg_a}"
                    except (ValueError, TypeError):
                        pass

            linea = (
                f"[{liga_full}] {nombre_home} vs {nombre_away} | "
                f"Marcador: {score_home} - {score_away}{detalle_extra} | "
                f"Terminado: {terminado_str} ({status_text or 'PROG'}) [365Scores]"
            )

            sig = firma_partido(nombre_home, nombre_away) or f"{nombre_home}|{nombre_away}"
            if sig not in partidos_map:
                partidos_map[sig] = {
                    "texto": linea,
                    "terminado": completado,
                    "fuente": "365Scores",
                }
                agregados += 1
            elif completado and not partidos_map[sig]["terminado"]:
                partidos_map[sig] = {
                    "texto": linea,
                    "terminado": True,
                    "fuente": "365Scores",
                }
                actualizados += 1

    print(f"[INFO] 365Scores aportó {agregados} partidos nuevos y actualizó {actualizados} cierres.")
    return partidos_map


def main():
    ahora_utc = datetime.now(timezone.utc)
    ahora_cot = ahora_utc.astimezone(TZ_COT)

    # Ventana de 48h (ayer y hoy en COT) para cubrir cierres nocturnos y ligas menores
    ayer_cot = ahora_cot - timedelta(days=1)
    fechas_ymd = [ayer_cot.strftime("%Y%m%d"), ahora_cot.strftime("%Y%m%d")]
    start_dmy = ayer_cot.strftime("%d/%m/%Y")
    end_dmy = ahora_cot.strftime("%d/%m/%Y")

    print(f"[INFO] Iniciando recolección triple ESPN + LiveScore + 365Scores ({start_dmy} - {end_dmy} COT)")

    # 1. ESPN
    partidos_map, boxscores_nba = recolectar_espn(fechas_ymd)
    print(f"[INFO] ESPN recolectó {len(partidos_map)} partidos y {len(boxscores_nba)} Box Scores NBA.")

    # 2. LiveScore
    partidos_map = recolectar_livescore(fechas_ymd, partidos_map)

    # 3. 365Scores
    partidos_map = recolectar_365scores(start_dmy, end_dmy, partidos_map)

    lista_partidos = [item["texto"] for item in partidos_map.values()]
    terminados = sum(1 for item in partidos_map.values() if item["terminado"])
    conteo_espn = sum(1 for item in partidos_map.values() if item["fuente"] == "ESPN")
    conteo_ls = sum(1 for item in partidos_map.values() if item["fuente"] == "LiveScore")
    conteo_365 = sum(1 for item in partidos_map.values() if item["fuente"] == "365Scores")

    salida = {
        "actualizado_utc": ahora_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "actualizado_cot": ahora_cot.strftime("%Y-%m-%d %H:%M:%S COT"),
        "fuentes": ["ESPN Public API", "LiveScore Public API", "365Scores Public API"],
        "resumen": {
            "total_partidos": len(lista_partidos),
            "terminados": terminados,
            "en_curso_o_programados": len(lista_partidos) - terminados,
            "por_fuente": {
                "ESPN": conteo_espn,
                "LiveScore": conteo_ls,
                "365Scores": conteo_365,
            },
            "boxscores_nba": len(boxscores_nba),
        },
        "partidos": lista_partidos,
        "boxscores_nba": boxscores_nba,
    }

    with open("marcadores.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)

    print(
        f"[OK] marcadores.json generado: {len(lista_partidos)} partidos "
        f"(ESPN: {conteo_espn}, LiveScore: {conteo_ls}, 365Scores: {conteo_365}, "
        f"Terminados: {terminados}, BoxScores NBA: {len(boxscores_nba)})."
    )


if __name__ == "__main__":
    main()
