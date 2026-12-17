#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
============================================================================
PICKGENIUS FASE 10 (v5.5) — EXTRACTOR INTEGRAL DE CUOTAS 24H + BETPLAY/KAMBI
Archivo: actualizar_cuotas_24h.py

- Endpoints públicos de ESPN (sin API key, compatible con GitHub Actions)
- FASE 10 (v5.5): Integración no-bloqueante con Kambi/BetPlay Colombia para
  inyectar cuotas REALES de Tiros a Puerta, Córners y Remates en Fútbol
- Respaldo automático con boxscores de ESPN (remates, arco y córners en .5)
- Escudo Anti-Lesiones (Out/Doubtful) + promedios reales validados + H2H
- Incluye bloque `visual` (escudos y colores oficiales) para tarjetas gráficas
============================================================================
"""

import json
import re
import sys
import time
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
    "Accept": "application/json",
}

KAMBI_BASE = "https://eu-offering-api.kambicdn.com/offering/v2018/betplayco"
MAX_CONSULTAS_BOXSCORE = 140
MAX_CONSULTAS_KAMBI = 35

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
    ("Fútbol", "Pro League Bélgica", "soccer/bel.1", "OPTA_COMPLETO"),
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
    ("Fútbol", "Fútbol Global", "soccer/all", "ESTANDAR"),
]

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


def normalizar_nombre_equipo(txt):
    s = unicodedata.normalize("NFD", str(txt or "").lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"\b(fc|sc|fk|cf|cd|ac|as|ss|sv|afc|bk|if|sk|ik|aif|club|deportivo)\b", " ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def obtener_indice_kambi_futbol():
    """Descarga la lista de partidos de fútbol en BetPlay/Kambi para cruzar por equipo."""
    url = f"{KAMBI_BASE}/listView/football.json?lang=es_CO&market=CO&includeParticipants=true"
    data = fetch_json(url, timeout=12)
    if not data or not isinstance(data.get("events"), list):
        return []

    indice = []
    for item in data["events"]:
        ev = item.get("event") or {}
        ev_id = ev.get("id")
        home = normalizar_nombre_equipo(ev.get("homeName"))
        away = normalizar_nombre_equipo(ev.get("awayName"))
        if ev_id and home and away:
            indice.append({"id": ev_id, "home": home, "away": away})
    print(f"[INFO] Kambi/BetPlay fútbol indexado: {len(indice)} eventos")
    return indice


def buscar_evento_kambi(local, visita, indice_kambi):
    if not indice_kambi:
        return None
    loc_n = normalizar_nombre_equipo(local)
    vis_n = normalizar_nombre_equipo(visita)
    if not loc_n or not vis_n:
        return None

    loc_toks = [t for t in loc_n.split() if len(t) >= 4] or [loc_n]
    vis_toks = [t for t in vis_n.split() if len(t) >= 4] or [vis_n]

    for item in indice_kambi:
        kh, ka = item["home"], item["away"]
        match_h = (loc_n in kh or kh in loc_n or any(t in kh for t in loc_toks))
        match_a = (vis_n in ka or ka in vis_n or any(t in ka for t in vis_toks))
        if match_h and match_a:
            return item["id"]
    return None


def extraer_mercados_volumen_kambi(kambi_ev_id, contador_kambi):
    """Extrae líneas REALES de Tiros a Puerta, Córners y Remates desde BetPlay/Kambi."""
    if not kambi_ev_id or contador_kambi["total"] >= MAX_CONSULTAS_KAMBI:
        return []
    contador_kambi["total"] += 1

    url = f"{KAMBI_BASE}/betoffer/event/{kambi_ev_id}.json?lang=es_CO&market=CO"
    data = fetch_json(url, timeout=10)
    if not data or not isinstance(data.get("betOffers"), list):
        return []

    seleccionados = {}  # clave_categoria -> mejor opción cercana a cuota 1.65

    for bo in data["betOffers"]:
        crit = bo.get("criterion") or {}
        label_crit = str(crit.get("label") or "").strip()
        low = normalizar_nombre_equipo(label_crit)

        # Solo totales del partido (no jugador, no 1ª parte si buscamos total)
        if "jugador" in low or "player" in low or "mitad" in low or "parte" in low:
            continue

        categoria = None
        if ("tiros a puerta" in low or "remates a puerta" in low or "shots on target" in low) and "por parte" not in low:
            categoria = "Tiros a Puerta Totales (BetPlay Real)"
        elif ("tiros de esquina" in low or "corners" in low) and "por parte" not in low and "mas" not in low:
            categoria = "Córners Totales (BetPlay Real)"
        elif ("total de tiros" in low or "remates totales" in low or "total shots" in low) and "puerta" not in low and "por parte" not in low:
            categoria = "Remates Totales (BetPlay Real)"

        if not categoria:
            continue

        for out in bo.get("outcomes") or []:
            tipo_out = str(out.get("type") or "")
            lbl_out = str(out.get("label") or "").lower()
            if tipo_out != "OT_OVER" and "mas" not in normalizar_nombre_equipo(lbl_out) and "over" not in lbl_out:
                continue

            odds_raw = out.get("odds")
            line_raw = out.get("line")
            if odds_raw is None or line_raw is None:
                continue
            cuota = round(float(odds_raw) / 1000.0, 2)
            linea = round(float(line_raw) / 1000.0, 1)
            if cuota < 1.40 or cuota > 2.15:
                continue

            # Elegir la línea con cuota más cercana a 1.68 (balance valor/seguridad)
            dist = abs(cuota - 1.68)
            prev = seleccionados.get(categoria)
            if prev is None or dist < prev["dist"]:
                sufijo = "tiros a puerta" if "Puerta" in categoria else ("córners" if "Córners" in categoria else "remates totales")
                seleccionados[categoria] = {
                    "dist": dist,
                    "mercado": {
                        "tipo": categoria,
                        "opciones": [
                            {"label": f"Más de {linea} {sufijo}", "linea": linea, "cuota": cuota}
                        ],
                    },
                }

    return [v["mercado"] for v in seleccionados.values()]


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


def redondear_punto_cinco(valor):
    """Fuerza líneas terminadas en .5 siempre por debajo o igual al valor objetivo."""
    return int(float(valor) - 0.5) + 0.5


def _extraer_puntaje_numerico(competidor):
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


def _to_float_seguro(val):
    if val is None or str(val).strip() == "":
        return None
    try:
        return float(str(val).strip())
    except (ValueError, TypeError):
        return None


def extraer_volumen_partido_espn(ev_id, ruta_espn, cache_resumenes, contador_boxscore):
    if not ev_id:
        return None
    if ev_id in cache_resumenes:
        return cache_resumenes[ev_id]
    if contador_boxscore["total"] >= MAX_CONSULTAS_BOXSCORE:
        return None

    rutas = [ruta_espn] if (ruta_espn and ruta_espn != "soccer/all") else []
    rutas.append("soccer/all")

    data = None
    for ruta in rutas:
        contador_boxscore["total"] += 1
        url = f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/summary?event={ev_id}"
        data = fetch_json(url, timeout=10)
        if data and isinstance((data.get("boxscore") or {}).get("teams"), list):
            break

    teams_box = (data.get("boxscore") or {}).get("teams") if isinstance(data, dict) else None
    if not teams_box or len(teams_box) < 2:
        cache_resumenes[ev_id] = None
        return None

    resultado = {}
    for tb in teams_box:
        tid = str((tb.get("team") or {}).get("id") or "").strip()
        if not tid:
            continue
        st_map = {}
        for st in tb.get("statistics") or []:
            nombre = str(st.get("name") or "").strip()
            val = _to_float_seguro(st.get("displayValue"))
            if nombre and val is not None:
                st_map[nombre] = val

        rem = st_map.get("totalShots")
        arco = st_map.get("shotsOnTarget")
        cor = st_map.get("wonCorners")
        if rem is not None or cor is not None:
            resultado[tid] = {
                "remates": rem if rem is not None else 0.0,
                "remates_arco": arco if arco is not None else 0.0,
                "corners": cor if cor is not None else 0.0,
            }

    cache_resumenes[ev_id] = resultado if len(resultado) == 2 else None
    return cache_resumenes[ev_id]


def obtener_forma_equipo_futbol(
    team_id,
    ruta_espn,
    cache_equipos,
    cache_resumenes,
    contador_boxscore,
    incluir_volumen=False,
    max_partidos=6,
):
    if not team_id:
        return None

    clave_cache = f"{ruta_espn}:{team_id}:{'V' if incluir_volumen else 'B'}"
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
        ev_id = str(ev.get("id") or "").strip()

        res_letra = "W" if gf > gc else ("L" if gf < gc else "D")

        jugados.append({
            "ev_id": ev_id,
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
        "volumen": None,
    }

    if incluir_volumen:
        muestras = []
        for partido_j in ultimos[-3:]:
            box = extraer_volumen_partido_espn(
                partido_j["ev_id"], ruta_espn, cache_resumenes, contador_boxscore
            )
            if not box or str(team_id) not in box:
                continue
            mio_v = box[str(team_id)]
            riv_v = next((v for k, v in box.items() if k != str(team_id)), None)
            if not riv_v:
                continue
            muestras.append((mio_v, riv_v))

        if len(muestras) >= 2:
            n = float(len(muestras))
            rem_f = sum(m[0]["remates"] for m in muestras) / n
            rem_c = sum(m[1]["remates"] for m in muestras) / n
            arco_f = sum(m[0]["remates_arco"] for m in muestras) / n
            arco_c = sum(m[1]["remates_arco"] for m in muestras) / n
            cor_f = sum(m[0]["corners"] for m in muestras) / n
            cor_c = sum(m[1]["corners"] for m in muestras) / n
            perfil["volumen"] = {
                "muestra_pj": int(n),
                "remates_favor": round(rem_f, 1),
                "remates_contra": round(rem_c, 1),
                "remates_partido": round(rem_f + rem_c, 1),
                "arco_favor": round(arco_f, 1),
                "arco_contra": round(arco_c, 1),
                "arco_partido": round(arco_f + arco_c, 1),
                "corners_favor": round(cor_f, 1),
                "corners_contra": round(cor_c, 1),
                "corners_partido": round(cor_f + cor_c, 1),
            }

    cache_equipos[clave_cache] = perfil
    return perfil


def construir_mercados_volumen_futbol(local, visita, forma_loc, forma_vis):
    v_loc = (forma_loc or {}).get("volumen")
    v_vis = (forma_vis or {}).get("volumen")
    if not v_loc or not v_vis:
        return [], None

    proy_rem_loc = round((v_loc["remates_favor"] + v_vis["remates_contra"]) / 2.0, 1)
    proy_rem_vis = round((v_vis["remates_favor"] + v_loc["remates_contra"]) / 2.0, 1)
    proy_rem_tot = round(proy_rem_loc + proy_rem_vis, 1)

    proy_arco_loc = round((v_loc["arco_favor"] + v_vis["arco_contra"]) / 2.0, 1)
    proy_arco_vis = round((v_vis["arco_favor"] + v_loc["arco_contra"]) / 2.0, 1)
    proy_arco_tot = round(proy_arco_loc + proy_arco_vis, 1)

    proy_cor_loc = round((v_loc["corners_favor"] + v_vis["corners_contra"]) / 2.0, 1)
    proy_cor_vis = round((v_vis["corners_favor"] + v_loc["corners_contra"]) / 2.0, 1)
    proy_cor_tot = round(proy_cor_loc + proy_cor_vis, 1)

    resumen_vol = {
        "proyeccion_remates_local": proy_rem_loc,
        "proyeccion_remates_visita": proy_rem_vis,
        "proyeccion_remates_total": proy_rem_tot,
        "proyeccion_arco_local": proy_arco_loc,
        "proyeccion_arco_visita": proy_arco_vis,
        "proyeccion_arco_total": proy_arco_tot,
        "proyeccion_corners_local": proy_cor_loc,
        "proyeccion_corners_visita": proy_cor_vis,
        "proyeccion_corners_total": proy_cor_tot,
    }

    mercados_vol = []

    if proy_rem_tot >= 18.0:
        linea_rem = max(16.5, redondear_punto_cinco(proy_rem_tot - 2.0))
        mercados_vol.append({
            "tipo": "Remates Totales (Volumen Real)",
            "opciones": [
                {"label": f"Más de {linea_rem} remates totales", "linea": linea_rem, "cuota": 1.65},
            ],
        })

    if proy_rem_loc >= 12.5 and proy_rem_loc >= proy_rem_vis:
        linea_eq = max(10.5, redondear_punto_cinco(proy_rem_loc - 1.5))
        mercados_vol.append({
            "tipo": f"Remates Equipo ({local})",
            "opciones": [
                {"label": f"{local} Más de {linea_eq} remates", "linea": linea_eq, "cuota": 1.68},
            ],
        })
    elif proy_rem_vis >= 12.5:
        linea_eq = max(10.5, redondear_punto_cinco(proy_rem_vis - 1.5))
        mercados_vol.append({
            "tipo": f"Remates Equipo ({visita})",
            "opciones": [
                {"label": f"{visita} Más de {linea_eq} remates", "linea": linea_eq, "cuota": 1.68},
            ],
        })

    if proy_cor_tot >= 8.5:
        linea_cor = max(7.5, redondear_punto_cinco(proy_cor_tot - 1.0))
        mercados_vol.append({
            "tipo": "Córners Totales (Volumen Real)",
            "opciones": [
                {"label": f"Más de {linea_cor} córners", "linea": linea_cor, "cuota": 1.65},
            ],
        })

    if proy_arco_tot >= 7.5:
        linea_arco = max(6.5, redondear_punto_cinco(proy_arco_tot - 1.0))
        mercados_vol.append({
            "tipo": "Tiros a Puerta Totales (Volumen Real)",
            "opciones": [
                {"label": f"Más de {linea_arco} tiros a puerta", "linea": linea_arco, "cuota": 1.65},
            ],
        })

    return mercados_vol, resumen_vol


def construir_estadisticas_futbol_inyectadas(
    home_id,
    local,
    away_id,
    visita,
    ruta_espn,
    metricas_f9_actual,
    cache_equipos,
    cache_resumenes,
    contador_boxscore,
    stats_actual,
    incluir_volumen=False,
):
    forma_loc = obtener_forma_equipo_futbol(
        home_id, ruta_espn, cache_equipos, cache_resumenes, contador_boxscore, incluir_volumen=incluir_volumen
    )
    forma_vis = obtener_forma_equipo_futbol(
        away_id, ruta_espn, cache_equipos, cache_resumenes, contador_boxscore, incluir_volumen=incluir_volumen
    )

    h2h_lista = []
    if forma_loc and away_id and away_id in (forma_loc.get("rivales_recientes") or {}):
        cruce = forma_loc["rivales_recientes"][away_id]
        h2h_lista.append(f"{local} {cruce['marcador']} {visita} ({cruce['fecha']})")
    elif forma_vis and home_id and home_id in (forma_vis.get("rivales_recientes") or {}):
        cruce = forma_vis["rivales_recientes"][home_id]
        h2h_lista.append(f"{visita} {cruce['marcador']} {local} ({cruce['fecha']})")

    mercados_vol, resumen_vol = construir_mercados_volumen_futbol(local, visita, forma_loc, forma_vis)

    metricas_out = dict(metricas_f9_actual) if isinstance(metricas_f9_actual, dict) else None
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

    if metricas_out and resumen_vol:
        metricas_out["volumen_futbol"] = resumen_vol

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
            if forma_loc.get("volumen"):
                base_stats["forma_local"]["volumen"] = forma_loc["volumen"]
        if forma_vis:
            base_stats["forma_visita"] = {
                "racha_5": forma_vis["racha"],
                "prom_gf": forma_vis["prom_gf"],
                "prom_gc": forma_vis["prom_gc"],
                "prom_total_goles": forma_vis["prom_goles_partido"],
                "ultimos_5": forma_vis["ultimos_5"],
            }
            if forma_vis.get("volumen"):
                base_stats["forma_visita"]["volumen"] = forma_vis["volumen"]
        if h2h_lista:
            base_stats["h2h_reciente"] = h2h_lista
        stats_out = base_stats

    return stats_out, metricas_out, mercados_vol


def obtener_lesiones_liga(ruta_espn):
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
            resumen = bajas[:5]
            if team_id:
                mapa_lesiones[f"id:{team_id}"] = resumen
            if team_name:
                mapa_lesiones[f"name:{team_name}"] = resumen

    return mapa_lesiones


def _extraer_entries_standings(nodo, acumulado):
    if not isinstance(nodo, dict):
        return
    standings = nodo.get("standings")
    if isinstance(standings, dict) and isinstance(standings.get("entries"), list):
        acumulado.extend(standings["entries"])
    for child in nodo.get("children") or []:
        _extraer_entries_standings(child, acumulado)


def obtener_metricas_liga(ruta_espn):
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
    m_local = mapa_metricas.get(f"id:{home_id}") or mapa_metricas.get(f"name:{home_name.lower()}")
    m_visita = mapa_metricas.get(f"id:{away_id}") or mapa_metricas.get(f"name:{away_name.lower()}")

    if not m_local or not m_visita:
        return None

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
                    ],
                })
        except Exception:
            pass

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

    indice_kambi = obtener_indice_kambi_futbol()
    contador_kambi = {"total": 0}
    con_kambi = 0

    eventos_finales = []
    vistos = set()
    resumen_deporte = {}
    con_metricas = 0
    con_lesiones = 0
    con_volumen = 0
    cache_equipos_futbol = {}
    cache_resumenes_futbol = {}
    contador_boxscore = {"total": 0}

    for deporte, liga_nombre, ruta_espn, nivel_cov in LIGAS_ESPN:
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
                    es_opta = nivel_cov == "OPTA_COMPLETO"
                    stats, metricas_f9, mercados_vol = construir_estadisticas_futbol_inyectadas(
                        home_id,
                        local,
                        away_id,
                        visita,
                        ruta_espn,
                        metricas_f9,
                        cache_equipos_futbol,
                        cache_resumenes_futbol,
                        contador_boxscore,
                        stats,
                        incluir_volumen=es_opta,
                    )

                    # Intentar cuotas REALES de volumen desde Kambi/BetPlay
                    mercados_kambi = []
                    if es_opta and indice_kambi:
                        k_id = buscar_evento_kambi(local, visita, indice_kambi)
                        if k_id:
                            mercados_kambi = extraer_mercados_volumen_kambi(k_id, contador_kambi)
                            if mercados_kambi:
                                con_kambi += 1

                    if mercados_kambi or mercados_vol:
                        mercados = mercados_kambi + mercados_vol + mercados
                        con_volumen += 1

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
        "version_extractor": "v5.5-F10",
        "total_eventos": len(eventos_finales),
        "eventos_con_metricas_f9": con_metricas,
        "eventos_con_volumen_futbol": con_volumen,
        "eventos_con_cuotas_betplay": con_kambi,
        "eventos_con_lesiones": con_lesiones,
        "resumen_por_deporte": resumen_deporte,
        "eventos": eventos_finales,
    }

    with open("cuotas-24h.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)

    print(
        f"[OK] cuotas-24h.json v5.5-F10 generado: {len(eventos_finales)} eventos "
        f"| Con métricas F9: {con_metricas} | Con volumen: {con_volumen} "
        f"| Cuotas reales BetPlay: {con_kambi} | Boxscores: {contador_boxscore['total']} | {resumen_deporte}"
    )


if __name__ == "__main__":
    main()
