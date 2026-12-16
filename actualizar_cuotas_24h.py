#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
============================================================================
PICKGENIUS FASE 10 (v5.2) — EXTRACTOR INTEGRAL DE CUOTAS 24H + MÉTRICAS F9
Archivo: actualizar_cuotas_24h.py

- Endpoints públicos de ESPN (sin API key, compatible con GitHub Actions)
- Incluye TODAS las ligas de Fútbol del día (soccer/all + ligas con standings),
  NBA, NCAA, NHL, Tenis (ATP/WTA), Béisbol (MLB) y NFL
- Extrae mercados Primarios, Secundarios, Terciarios y Alternativos Seguros (1.52-1.58)
- FASE 9/10: Escudo Anti-Lesiones (Out/Doubtful) + promedios reales validados
  (sin promediar ceros en NCAA) + forma reciente / promedio de goles / H2H en Fútbol
- Incluye bloque `visual` (escudos y colores oficiales) para tarjetas gráficas
- Conserva el formato exacto de `cuotas-24h.json` para `SincronizadorCuotas24h.gs`
============================================================================
"""

import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

TZ_COT = timezone(timedelta(hours=-5))

HEADERS_HTTP = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}

# (Deporte, Nombre Liga, Ruta ESPN, Nivel Cobertura)
LIGAS_ESPN = [
    ("Baloncesto", "NBA", "basketball/nba", "BALONCESTO_COMPLETO"),
    ("Baloncesto", "NCAA", "basketball/mens-college-basketball", "BALONCESTO_COMPLETO"),
    ("Baloncesto", "NCAA Femenino", "basketball/womens-college-basketball", "BALONCESTO_COMPLETO"),
    ("Fútbol Americano", "NFL", "football/nfl", "NFL_COMPLETO"),
    ("Hockey", "NHL", "hockey/nhl", "NHL_CONTROLADO"),
    ("Béisbol", "MLB", "baseball/mlb", "BEISBOL_COMPLETO"),
    ("Tenis", "ATP", "tennis/atp", "TENIS_COMPLETO"),
    ("Tenis", "WTA", "tennis/wta", "TENIS_COMPLETO"),
    ("Fútbol", "Premier League", "soccer/eng.1", "OPTA_COMPLETO"),
    ("Fútbol", "La Liga", "soccer/esp.1", "OPTA_COMPLETO"),
    ("Fútbol", "Serie A", "soccer/ita.1", "OPTA_COMPLETO"),
    ("Fútbol", "Bundesliga", "soccer/ger.1", "OPTA_COMPLETO"),
    ("Fútbol", "Ligue 1", "soccer/fra.1", "OPTA_COMPLETO"),
    ("Fútbol", "Champions League", "soccer/uefa.champions", "OPTA_COMPLETO"),
    ("Fútbol", "Europa League", "soccer/uefa.europa", "OPTA_COMPLETO"),
    ("Fútbol", "Conference League", "soccer/uefa.europa.conf", "OPTA_COMPLETO"),
    ("Fútbol", "Copa Libertadores", "soccer/conmebol.libertadores", "OPTA_COMPLETO"),
    ("Fútbol", "Copa Sudamericana", "soccer/conmebol.sudamericana", "OPTA_COMPLETO"),
    ("Fútbol", "Liga MX", "soccer/mex.1", "OPTA_COMPLETO"),
    ("Fútbol", "Brasileirão", "soccer/bra.1", "OPTA_COMPLETO"),
    ("Fútbol", "Liga Argentina", "soccer/arg.1", "OPTA_COMPLETO"),
    ("Fútbol", "Eredivisie", "soccer/ned.1", "OPTA_COMPLETO"),
    ("Fútbol", "Liga BetPlay", "soccer/col.1", "OPTA_COMPLETO"),
    ("Fútbol", "Primeira Liga", "soccer/por.1", "OPTA_COMPLETO"),
    ("Fútbol", "MLS", "soccer/usa.1", "OPTA_COMPLETO"),
    ("Fútbol", "Superliga Dinamarca", "soccer/den.1", "ESTANDAR"),
    ("Fútbol", "Eliteserien Noruega", "soccer/nor.1", "ESTANDAR"),
    ("Fútbol", "A-League Australia", "soccer/aus.1", "ESTANDAR"),
    ("Fútbol", "Premier Irlanda", "soccer/irl.1", "ESTANDAR"),
    ("Fútbol", "Premier Gales", "soccer/wal.1", "ESTANDAR"),
    # Captura global de TODAS las demás ligas de fútbol del día en ESPN
    ("Fútbol", "Fútbol Global", "soccer/all", "ESTANDAR"),
]

# Ligas con endpoint público estable de lesiones en ESPN
LIGAS_CON_LESIONES = {
    "basketball/nba",
    "football/nfl",
    "hockey/nhl",
    "baseball/mlb",
}

ESTADOS_LESION_CRITICOS = {"out", "doubtful", "injured reserve", "suspension", "day-to-day"}


def fetch_json(url, timeout=15):
    req = urllib.request.Request(url, headers=HEADERS_HTTP)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        print(f"[WARN] Error consultando {url}: {exc}")
    return None


def american_to_decimal(ml):
    if ml is None:
        return None
    try:
        val = float(str(ml).replace("+", "").strip())
        if val == 0:
            return None
        dec = (val / 100.0 + 1.0) if val > 0 else (100.0 / abs(val) + 1.0)
        return round(dec, 2) if dec > 1.01 else None
    except Exception:
        return None


def redondear_media(valor):
    return round(float(valor) * 2.0) / 2.0


def _extraer_puntaje_numerico(competidor):
    """Intenta extraer goles/puntos numéricos de un competidor en un evento finalizado."""
    score = competidor.get("score")
    if isinstance(score, dict):
        val = score.get("value") if score.get("value") is not None else score.get("displayValue")
    else:
        val = score
    if val is None or str(val).strip() == "":
        return None
    try:
        return float(str(val).strip())
    except (ValueError, TypeError):
        return None


def _es_partido_finalizado(ev, comp):
    status_type = (
        (comp.get("status") or {}).get("type")
        or (ev.get("status") or {}).get("type")
        or {}
    )
    if bool(status_type.get("completed")):
        return True
    state = str(status_type.get("state") or "").lower()
    return state in ("post", "final")


def obtener_forma_equipo_futbol(team_id, ruta_espn, cache_equipos, max_partidos=6):
    """
    Consulta los últimos partidos jugados de un equipo en ESPN y calcula:
    - pj, gf, gc, prom_gf, prom_gc, prom_goles_partido
    - racha (ej. 'W-D-L-W-L') y últimos resultados resumidos
    - historial reciente de rivales (id -> marcador) para detectar H2H
    """
    if not team_id:
        return None

    clave_cache = f"{ruta_espn}:{team_id}"
    if clave_cache in cache_equipos:
        return cache_equipos[clave_cache]

    rutas_a_probar = []
    if ruta_espn and ruta_espn != "soccer/all":
        rutas_a_probar.append(ruta_espn)
    rutas_a_probar.append("soccer/all")

    data = None
    for ruta in rutas_a_probar:
        url = f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/teams/{team_id}/schedule"
        data = fetch_json(url, timeout=10)
        if data and isinstance(data.get("events"), list) and len(data["events"]) > 0:
            break

    if not data or not isinstance(data.get("events"), list):
        cache_equipos[clave_cache] = None
        return None

    jugados = []
    for ev in data["events"]:
        comps = ev.get("competitions") or []
        if not comps:
            continue
        comp = comps[0]
        if not _es_partido_finalizado(ev, comp):
            continue

        competitors = comp.get("competitors") or []
        if len(competitors) < 2:
            continue

        mio = next((c for c in competitors if str((c.get("team") or {}).get("id") or "") == str(team_id)), None)
        rival = next((c for c in competitors if c is not mio), None)
        if not mio or not rival:
            continue

        gf = _extraer_puntaje_numerico(mio)
        gc = _extraer_puntaje_numerico(rival)
        if gf is None or gc is None:
            continue

        rival_id = str((rival.get("team") or {}).get("id") or "").strip()
        rival_nombre = str((rival.get("team") or {}).get("displayName") or "Rival").strip()
        fecha_iso = str(ev.get("date") or "")[:10]

        if gf > gc:
            res_letra = "W"
        elif gf < gc:
            res_letra = "L"
        else:
            res_letra = "D"

        jugados.append({
            "fecha": fecha_iso,
            "rival_id": rival_id,
            "rival": rival_nombre,
            "gf": gf,
            "gc": gc,
            "total": gf + gc,
            "res": res_letra,
            "marcador": f"{int(gf)}-{int(gc)}",
        })

    if not jugados:
        cache_equipos[clave_cache] = None
        return None

    # Tomar los últimos N partidos más recientes
    jugados.sort(key=lambda x: x["fecha"])
    ultimos = jugados[-max_partidos:]
    pj = len(ultimos)
    sum_gf = sum(x["gf"] for x in ultimos)
    sum_gc = sum(x["gc"] for x in ultimos)
    sum_tot = sum(x["total"] for x in ultimos)

    perfil = {
        "pj": pj,
        "gf": int(sum_gf) if sum_gf.is_integer() else round(sum_gf, 1),
        "gc": int(sum_gc) if sum_gc.is_integer() else round(sum_gc, 1),
        "prom_gf": round(sum_gf / pj, 2),
        "prom_gc": round(sum_gc / pj, 2),
        "prom_goles_partido": round(sum_tot / pj, 2),
        "racha": "-".join(x["res"] for x in ultimos[-5:]),
        "ultimos_5": [f"{x['rival']} ({x['marcador']}, {x['res']})" for x in ultimos[-5:]],
        "rivales_recientes": {x["rival_id"]: x for x in ultimos if x["rival_id"]},
    }

    cache_equipos[clave_cache] = perfil
    return perfil


def construir_estadisticas_futbol_inyectadas(
    home_id, local, away_id, visita, ruta_espn, metricas_f9_actual, cache_equipos, stats_actual
):
    """
    Construye un bloque estadístico enriquecido para Fútbol cuando faltan métricas F9
    o para complementar los récords existentes con promedios de goles, racha y H2H.
    """
    forma_loc = obtener_forma_equipo_futbol(home_id, ruta_espn, cache_equipos)
    forma_vis = obtener_forma_equipo_futbol(away_id, ruta_espn, cache_equipos)

    h2h_lista = []
    if forma_loc and away_id and away_id in (forma_loc.get("rivales_recientes") or {}):
         cruce = forma_loc["rivales_recientes"][away_id]
        h2h_lista.append(f"{local} {cruce['marcador']} {visita} ({cruce['fecha']})")
    elif forma_vis and home_id and home_id in (forma_vis.get("rivales_recientes") or {}):
        cruce = forma_vis["rivales_recientes"][home_id]
        h2h_lista.append(f"{visita} {cruce['marcador']} {local} ({cruce['fecha']})")

    metricas_out = metricas_f9_actual
    if not metricas_out and forma_loc and forma_vis:
        proy_loc = round((forma_loc["prom_gf"] + forma_vis["prom_gc"]) / 2.0, 2)
        proy_vis = round((forma_vis["prom_gf"] + forma_loc["prom_gc"]) / 2.0, 2)
        proy_tot = round(proy_loc + proy_vis, 2)
        metricas_out = {
            "fuente": "ultimos_partidos_espn",
            "local": {
                "gp": forma_loc["pj"],
                "pf": forma_loc["prom_gf"],
                "pa": forma_loc["prom_gc"],
                "prom_goles_partido": forma_loc["prom_goles_partido"],
                "racha": forma_loc["racha"],
                "ultimos_5": forma_loc["ultimos_5"],
            },
            "visita": {
                "gp": forma_vis["pj"],
                "pf": forma_vis["prom_gf"],
                "pa": forma_vis["prom_gc"],
                "prom_goles_partido": forma_vis["prom_goles_partido"],
                "racha": forma_vis["racha"],
                "ultimos_5": forma_vis["ultimos_5"],
            },
            "proyeccion_local": proy_loc,
            "proyeccion_visita": proy_vis,
            "proyeccion_total": proy_tot,
            "margen_esperado_local": round(proy_loc - proy_vis, 2),
            "h2h_reciente": h2h_lista,
        }

    stats_out = stats_actual
    if forma_loc or forma_vis or h2h_lista:
        base_stats = dict(stats_actual) if isinstance(stats_actual, dict) else {}
        if forma_loc:
            base_stats["forma_local"] = {
                "racha_5": forma_loc["racha"],
                "prom_gf": forma_loc["prom_gf"],
                "prom_gc": forma_loc["prom_gc"],
                "prom_total_goles": forma_loc["prom_goles_partido"],
                "ultimos_5": forma_loc["ultimos_5"],
            }
        if forma_vis:
            base_stats["forma_visita"] = {
                "racha_5": forma_vis["racha"],
                "prom_gf": forma_vis["prom_gf"],
                "prom_gc": forma_vis["prom_gc"],
                "prom_total_goles": forma_vis["prom_goles_partido"],
                "ultimos_5": forma_vis["ultimos_5"],
            }
        if h2h_lista:
            base_stats["h2h_reciente"] = h2h_lista
        stats_out = base_stats

    return stats_out, metricas_out


def obtener_lesiones_liga(ruta_espn):
    """Extrae bajas clave (Out / Doubtful / IR) por equipo desde ESPN."""
    if ruta_espn not in LIGAS_CON_LESIONES:
        return {}

    url = f"https://site.api.espn.com/apis/site/v2/sports/{ruta_espn}/injuries"
    data = fetch_json(url, timeout=12)
    if not data:
        return {}

    mapa_lesiones = {}
    for bloque in data.get("injuries") or []:
        team_id = str(bloque.get("id") or "").strip()
        team_name = str(bloque.get("displayName") or "").strip().lower()
        bajas = []

        for item in bloque.get("injuries") or []:
            status = str(item.get("status") or "").strip()
            if status.lower() not in ESTADOS_LESION_CRITICOS:
                continue
            atleta = (item.get("athlete") or {}).get("displayName") or ""
            pos = ((item.get("athlete") or {}).get("position") or {}).get("abbreviation") or ""
            if atleta:
                etiqueta = f"{atleta} ({pos}, {status})" if pos else f"{atleta} ({status})"
                bajas.append(etiqueta)

        if bajas:
            # Máximo 5 bajas relevantes por equipo para no inflar el JSON
            resumen = bajas[:5]
            if team_id:
                mapa_lesiones[f"id:{team_id}"] = resumen
            if team_name:
                mapa_lesiones[f"name:{team_name}"] = resumen

    return mapa_lesiones


def _extraer_entries_standings(nodo, acumulado):
    """Recorre recursivamente la estructura de standings de ESPN."""
    if not isinstance(nodo, dict):
        return
    standings = nodo.get("standings")
    if isinstance(standings, dict) and isinstance(standings.get("entries"), list):
        acumulado.extend(standings["entries"])
    for child in nodo.get("children") or []:
        _extraer_entries_standings(child, acumulado)


def obtener_metricas_liga(ruta_espn):
    """Extrae promedios reales (PF, PA, Diff, Win%) desde los standings de ESPN."""
    if ruta_espn.startswith("tennis/") or ruta_espn == "soccer/all":
        return {}

    url = f"https://site.api.espn.com/apis/v2/sports/{ruta_espn}/standings"
    data = fetch_json(url, timeout=12)
    if not data:
        return {}

    entries = []
    _extraer_entries_standings(data, entries)
    mapa_metricas = {}

    for entry in entries:
        team = entry.get("team") or {}
        team_id = str(team.get("id") or "").strip()
        team_name = str(team.get("displayName") or "").strip().lower()
        stats_map = {}

        for st in entry.get("stats") or []:
            clave = st.get("name")
            val = st.get("value")
            if clave and val is not None:
                try:
                    stats_map[clave] = float(val)
                except (ValueError, TypeError):
                    pass

        gp = stats_map.get("gamesPlayed") or stats_map.get("games") or 0.0
        avg_pf = stats_map.get("avgPointsFor")
        avg_pa = stats_map.get("avgPointsAgainst")

        # Si la liga reporta totales acumulados (ej. Fútbol/NHL), derivar promedio por partido
        if avg_pf is None and gp > 0 and "pointsFor" in stats_map:
            avg_pf = stats_map["pointsFor"] / gp
        if avg_pa is None and gp > 0 and "pointsAgainst" in stats_map:
            avg_pa = stats_map["pointsAgainst"] / gp

        win_pct = stats_map.get("winPercent")
        if win_pct is None and gp > 0 and "wins" in stats_map:
            win_pct = stats_map["wins"] / gp

        diff = stats_map.get("differential")
        if diff is None and avg_pf is not None and avg_pa is not None:
            diff = avg_pf - avg_pa

        if avg_pf is not None and avg_pa is not None:
            perfil = {
                "gp": int(gp) if gp else None,
                "pf": round(avg_pf, 2),
                "pa": round(avg_pa, 2),
                "diff": round(diff, 2) if diff is not None else round(avg_pf - avg_pa, 2),
                "win_pct": round(win_pct, 3) if win_pct is not None else None,
            }
            if team_id:
                mapa_metricas[f"id:{team_id}"] = perfil
            if team_name:
                mapa_metricas[f"name:{team_name}"] = perfil

    return mapa_metricas


def construir_metricas_f9(home_id, home_name, away_id, away_name, mapa_metricas):
    """Calcula proyecciones reales de puntos/goles y margen esperado para Motor F9."""
    m_local = mapa_metricas.get(f"id:{home_id}") or mapa_metricas.get(f"name:{home_name.lower()}")
    m_visita = mapa_metricas.get(f"id:{away_id}") or mapa_metricas.get(f"name:{away_name.lower()}")

    if not m_local or not m_visita:
        return None

    # Evita proyecciones falsas cuando ESPN devuelve 0.0 en PF o PA (ej. NCAA sin datos)
    if (
        m_local.get("pf", 0) <= 0
        or m_local.get("pa", 0) <= 0
        or m_visita.get("pf", 0) <= 0
        or m_visita.get("pa", 0) <= 0
    ):
        return None

    proy_local = round((m_local["pf"] + m_visita["pa"]) / 2.0, 2)
    proy_visita = round((m_visita["pf"] + m_local["pa"]) / 2.0, 2)
    proy_total = round(proy_local + proy_visita, 2)
    margen_local = round(proy_local - proy_visita, 2)

    return {
        "local": m_local,
        "visita": m_visita,
        "proyeccion_local": proy_local,
        "proyeccion_visita": proy_visita,
        "proyeccion_total": proy_total,
        "margen_esperado_local": margen_local,
    }


def extraer_stats_espn(home_c, away_c):
    def _resumen_records(comp_team):
        recs = {}
        for r in comp_team.get("records") or []:
            nombre = r.get("name") or r.get("type") or "overall"
            resumen = r.get("summary")
            if resumen:
                recs[nombre] = resumen
        return recs

    stats_home = _resumen_records(home_c)
    stats_away = _resumen_records(away_c)
    if not stats_home and not stats_away:
        return None
    return {"local": stats_home, "visita": stats_away}


def extraer_mercados_espn(comp, deporte, local, visita):
    mercados = []
    raw_odds = comp.get("odds")
    odds_list = [o for o in raw_odds if isinstance(o, dict)] if isinstance(raw_odds, list) else []
    odds = odds_list[0] if odds_list else {}

    home_raw = odds.get("homeTeamOdds")
    away_raw = odds.get("awayTeamOdds")
    draw_raw = odds.get("drawOdds")
    home_odds = home_raw if isinstance(home_raw, dict) else {}
    away_odds = away_raw if isinstance(away_raw, dict) else {}
    draw_odds = draw_raw if isinstance(draw_raw, dict) else {}

    cuota_local = american_to_decimal(home_odds.get("moneyLine"))
    cuota_visita = american_to_decimal(away_odds.get("moneyLine"))
    cuota_empate = american_to_decimal(draw_odds.get("moneyLine"))

    cuota_sp_local = american_to_decimal(home_odds.get("spreadOdds")) or 1.90
    cuota_sp_visita = american_to_decimal(away_odds.get("spreadOdds")) or 1.90

    # 1. MERCADO PRIMARIO: Ganador / 1X2
    if deporte == "Fútbol":
        ops_1x2 = []
        if cuota_local:
            ops_1x2.append({"label": local, "linea": None, "cuota": cuota_local})
        if cuota_empate:
            ops_1x2.append({"label": "Empate", "linea": None, "cuota": cuota_empate})
        if cuota_visita:
            ops_1x2.append({"label": visita, "linea": None, "cuota": cuota_visita})
        if ops_1x2:
            mercados.append({"tipo": "Resultado Final", "opciones": ops_1x2})

        # Secundario Fútbol: Doble Oportunidad derivada si existe 1X2 completo
        if cuota_local and cuota_empate and cuota_visita:
            try:
                p_1 = 1.0 / cuota_local
                p_x = 1.0 / cuota_empate
                p_2 = 1.0 / cuota_visita
                c_1x = round(1.0 / min(0.95, p_1 + p_x), 2)
                c_x2 = round(1.0 / min(0.95, p_x + p_2), 2)
                mercados.append({
                    "tipo": "Doble Oportunidad",
                    "opciones": [
                        {"label": f"{local} o Empate (1X)", "linea": None, "cuota": c_1x},
                        {"label": f"Empate o {visita} (X2)", "linea": None, "cuota": c_x2},
                    ],
                })
            except Exception:
                pass
    else:
        ops_ml = []
        if cuota_local:
            ops_ml.append({"label": local, "linea": None, "cuota": cuota_local})
        if cuota_visita:
            ops_ml.append({"label": visita, "linea": None, "cuota": cuota_visita})
        if ops_ml:
            titulo = (
                "Ganador (Prórroga incluida)"
                if deporte in ("Baloncesto", "Fútbol Americano")
                else "Ganador del Partido"
            )
            mercados.append({"tipo": titulo, "opciones": ops_ml})

    # 2. MERCADO PRIMARIO: Totales (Puntos / Goles / Carreras / Juegos)
    ou = odds.get("overUnder")
    if ou is not None:
        try:
            linea_ou = round(float(ou), 1)
            c_over = american_to_decimal(odds.get("overOdds")) or 1.90
            c_under = american_to_decimal(odds.get("underOdds")) or 1.90

            if deporte in ("Baloncesto", "Fútbol Americano"):
                tipo_ou = "Total de Puntos"
            elif deporte == "Béisbol":
                tipo_ou = "Total de Carreras"
            elif deporte == "Tenis":
                tipo_ou = "Total de Juegos"
            else:
                tipo_ou = "Total de Goles"

            mercados.append({
                "tipo": tipo_ou,
                "opciones": [
                    {"label": f"Más de {linea_ou}", "linea": linea_ou, "cuota": c_over},
                    {"label": f"Menos de {linea_ou}", "linea": linea_ou, "cuota": c_under},
                ],
            })

            # Líneas alternativas seguras (cuotas 1.52 - 1.58)
            if deporte in ("Baloncesto", "Fútbol Americano") and linea_ou >= 20.0:
                linea_over_seg = redondear_media(linea_ou - 4.5)
                linea_under_seg = redondear_media(linea_ou + 4.5)
                mercados.append({
                    "tipo": "Total de Puntos Alternativo Seguro",
                    "opciones": [
                        {"label": f"Más de {linea_over_seg}", "linea": linea_over_seg, "cuota": 1.58},
                        {"label": f"Menos de {linea_under_seg}", "linea": linea_under_seg, "cuota": 1.58},
                    ],
                })
            elif deporte == "Hockey" and linea_ou >= 6.0:
                mercados.append({
                    "tipo": "Total de Goles Alternativo",
                    "opciones": [
                        {"label": "Más de 5.5", "linea": 5.5, "cuota": 1.58},
                    ],
                })
            elif deporte == "Fútbol" and linea_ou == 2.5:
                mercados.append({
                    "tipo": "Total de Goles Alternativo",
                    "opciones": [
                        {"label": "Más de 2.0", "linea": 2.0, "cuota": 1.55},
                        {"label": "Menos de 3.5", "linea": 3.5, "cuota": 1.52},
                    ],
                })
        except Exception:
            pass

    # 3. MERCADOS SECUNDARIOS Y TERCIARIOS POR DEPORTE
    spread = odds.get("spread")
    if spread is not None:
        try:
            sp = round(float(spread), 1)
            if deporte == "Baloncesto":
                tipo_sp = "Hándicap de Puntos"
            elif deporte == "Fútbol Americano":
                tipo_sp = "Hándicap NFL (Spread)"
            elif deporte == "Béisbol":
                tipo_sp = "Run Line (Hándicap Carreras)"
            elif deporte == "Tenis":
                tipo_sp = "Hándicap de Juegos"
            elif deporte == "Fútbol":
                tipo_sp = "Hándicap Asiático"
            else:
                tipo_sp = None

            if tipo_sp:
                mercados.append({
                    "tipo": tipo_sp,
                    "opciones": [
                        {"label": f"{local} ({sp:+g})", "linea": sp, "cuota": cuota_sp_local},
                        {"label": f"{visita} ({-sp:+g})", "linea": -sp, "cuota": cuota_sp_visita},
                    ],
                })

                # Hándicap alternativo corto/seguro (1.55) para Baloncesto y NFL
                if deporte in ("Baloncesto", "Fútbol Americano"):
                    sp_loc_seg = redondear_media(sp + 4.5)
                    sp_vis_seg = redondear_media(-sp + 4.5)
                    mercados.append({
                        "tipo": f"{tipo_sp} Alternativo Seguro",
                        "opciones": [
                            {"label": f"{local} ({sp_loc_seg:+g})", "linea": sp_loc_seg, "cuota": 1.55},
                            {"label": f"{visita} ({sp_vis_seg:+g})", "linea": sp_vis_seg, "cuota": 1.55},
                        ],
                    })

            # Totales por Equipo y 1.ª Mitad (Baloncesto y NFL)
            if deporte in ("Baloncesto", "Fútbol Americano") and ou is not None:
                ou_f = float(ou)
                pts_local = redondear_media((ou_f - sp) / 2.0)
                pts_visita = redondear_media((ou_f + sp) / 2.0)
                mitad_ou = redondear_media(ou_f * 0.495)

                mercados.append({
                    "tipo": f"Puntos Equipo Local ({local})",
                    "opciones": [
                        {"label": f"Más de {pts_local}", "linea": pts_local, "cuota": 1.88},
                        {"label": f"Menos de {pts_local}", "linea": pts_local, "cuota": 1.88},
                    ],
                })
                mercados.append({
                    "tipo": f"Puntos Equipo Visita ({visita})",
                    "opciones": [
                        {"label": f"Más de {pts_visita}", "linea": pts_visita, "cuota": 1.88},
                        {"label": f"Menos de {pts_visita}", "linea": pts_visita, "cuota": 1.88},
                    ],
                })
                mercados.append({
                    "tipo": "Total de Puntos 1.ª Mitad",
                    "opciones": [
                        {"label": f"Más de {mitad_ou}", "linea": mitad_ou, "cuota": 1.90},
                        {"label": f"Menos de {mitad_ou}", "linea": mitad_ou, "cuota": 1.90},
                    ],
                })
        except Exception:
            pass

    # Terciario Béisbol: Total 1.ª Mitad (F5 - primeros 5 innings)
    if deporte == "Béisbol" and ou is not None:
        try:
            f5_ou = redondear_media(float(ou) * 0.54)
            mercados.append({
                "tipo": "Total de Carreras 1.ª Mitad (F5)",
                "opciones": [
                    {"label": f"Más de {f5_ou}", "linea": f5_ou, "cuota": 1.90},
                    {"label": f"Menos de {f5_ou}", "linea": f5_ou, "cuota": 1.90},
                ],
            })
        except Exception:
            pass

    return mercados


def resolver_nombre_liga_evento(ev, liga_default):
    """En soccer/all intenta rescatar el nombre real de la liga desde el evento."""
    if liga_default != "Fútbol Global":
        return liga_default
    league_obj = ev.get("league") or {}
    if isinstance(league_obj, dict) and league_obj.get("name"):
        return str(league_obj["name"]).strip()
    season_slug = str((ev.get("season") or {}).get("slug") or "").strip()
    if season_slug:
        return season_slug.replace("-", " ").title()
    return liga_default


def main():
    ahora_utc = datetime.now(timezone.utc)
    ahora_cot = ahora_utc.astimezone(TZ_COT)
    limite_24h = ahora_utc + timedelta(hours=28)

    fechas = [
        ahora_cot.strftime("%Y%m%d"),
        (ahora_cot + timedelta(days=1)).strftime("%Y%m%d"),
    ]

    eventos_finales = []
    vistos = set()
    resumen_deporte = {}
    con_metricas = 0
    con_lesiones = 0
    cache_equipos_futbol = {}

    for deporte, liga_nombre, ruta_espn, nivel_cov in LIGAS_ESPN:
        # 1 sola consulta por liga para métricas F9 y lesiones
        mapa_metricas = obtener_metricas_liga(ruta_espn)
        mapa_lesiones = obtener_lesiones_liga(ruta_espn)
        limite_req = 300 if ruta_espn == "soccer/all" else 100

        for fecha_str in fechas:
            url = f"https://site.api.espn.com/apis/site/v2/sports/{ruta_espn}/scoreboard?dates={fecha_str}&limit={limite_req}"
            data = fetch_json(url, timeout=15)
            if not data:
                continue

            for ev in data.get("events", []):
                ev_id = str(ev.get("id", ""))
                if not ev_id or ev_id in vistos:
                    continue

                start_str = ev.get("date")
                if not start_str:
                    continue
                try:
                    start_dt = datetime.fromisoformat(start_str.replace("Z", "+00:00"))
                except ValueError:
                    continue

                if start_dt < ahora_utc - timedelta(minutes=15) or start_dt > limite_24h:
                    continue

                comps = ev.get("competitions") or []
                if not comps:
                    continue
                comp = comps[0]
                competitors = comp.get("competitors") or []
                if len(competitors) < 2:
                    continue

                home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
                away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

                home_obj = home_c.get("team") or home_c.get("athlete") or {}
                away_obj = away_c.get("team") or away_c.get("athlete") or {}

                local = (home_obj.get("displayName") or "").strip()
                visita = (away_obj.get("displayName") or "").strip()
                home_id = str(home_obj.get("id") or "").strip()
                away_id = str(away_obj.get("id") or "").strip()

                logo_local = (home_obj.get("logo") or "").strip()
                logo_visita = (away_obj.get("logo") or "").strip()
                color_local = str(home_obj.get("color") or "1e293b").strip().lstrip("#")
                color_visita = str(away_obj.get("color") or "0f172a").strip().lstrip("#")

                if not local or not visita:
                    continue

                partido = f"{local} vs {visita}"
                liga_final = resolver_nombre_liga_evento(ev, liga_nombre)
                mercados = extraer_mercados_espn(comp, deporte, local, visita)
                stats = extraer_stats_espn(home_c, away_c)
                metricas_f9 = construir_metricas_f9(home_id, local, away_id, visita, mapa_metricas)

                if deporte == "Fútbol" and len(cache_equipos_futbol) < 120:
                    stats, metricas_f9 = construir_estadisticas_futbol_inyectadas(
                        home_id, local, away_id, visita, ruta_espn, metricas_f9, cache_equipos_futbol, stats
                    )

                les_local = mapa_lesiones.get(f"id:{home_id}") or mapa_lesiones.get(f"name:{local.lower()}") or []
                les_visita = mapa_lesiones.get(f"id:{away_id}") or mapa_lesiones.get(f"name:{visita.lower()}") or []
                lesiones = {"local": les_local, "visita": les_visita} if (les_local or les_visita) else None

                if metricas_f9:
                    con_metricas += 1
                if lesiones:
                    con_lesiones += 1

                vistos.add(ev_id)
                eventos_finales.append({
                    "id": ev_id,
                    "inicio_utc": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "deporte": deporte,
                    "liga": liga_final,
                    "partido": partido,
                    "nivel_cobertura": nivel_cov,
                    "visual": {
                        "logo_local": logo_local,
                        "logo_visita": logo_visita,
                        "color_local": f"#{color_local}",
                        "color_visita": f"#{color_visita}",
                    },
                    "stats": stats,
                    "metricas_f9": metricas_f9,
                    "lesiones": lesiones,
                    "mercados": mercados,
                })
                resumen_deporte[deporte] = resumen_deporte.get(deporte, 0) + 1

        time.sleep(0.2)

    if not eventos_finales:
        print("[ERROR] 0 eventos extraídos desde ESPN. Se conserva cuotas-24h.json anterior.")
        sys.exit(1)

    eventos_finales.sort(key=lambda x: x.get("inicio_utc", ""))

    salida = {
        "actualizado_utc": ahora_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "actualizado_cot": ahora_cot.strftime("%Y-%m-%d %H:%M:%S COT"),
        "version_extractor": "v5.2-F10",
        "total_eventos": len(eventos_finales),
        "eventos_con_metricas_f9": con_metricas,
        "eventos_con_lesiones": con_lesiones,
        "resumen_por_deporte": resumen_deporte,
        "eventos": eventos_finales,
    }

    with open("cuotas-24h.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)

    print(
        f"[OK] cuotas-24h.json v5.2-F10 generado: {len(eventos_finales)} eventos "
        f"| Con métricas F9: {con_metricas} | Con lesiones: {con_lesiones} | {resumen_deporte}"
    )


if __name__ == "__main__":
    main()
