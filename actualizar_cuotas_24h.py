#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
============================================================================
PICKGENIUS FASE 8 (v4.1) — EXTRACTOR INTEGRAL DE CUOTAS 24H (FUENTE ESPN)
Archivo: actualizar_cuotas_24h.py

- Usa endpoints públicos de ESPN (sin API key, compatible con GitHub Actions)
- Incluye Fútbol, NBA, NCAA, NHL, Tenis (ATP/WTA), Béisbol (MLB) y NFL
- Extrae mercados Primarios, Secundarios y Terciarios + récords reales (stats)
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
    ("Fútbol", "Liga MX", "soccer/mex.1", "OPTA_COMPLETO"),
    ("Fútbol", "Brasileirão", "soccer/bra.1", "OPTA_COMPLETO"),
    ("Fútbol", "Liga Argentina", "soccer/arg.1", "OPTA_COMPLETO"),
    ("Fútbol", "Eredivisie", "soccer/ned.1", "OPTA_COMPLETO"),
    ("Fútbol", "Liga BetPlay", "soccer/col.1", "OPTA_COMPLETO"),
]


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
    odds_list = comp.get("odds") or []
    odds = odds_list[0] if odds_list else {}

    home_odds = odds.get("homeTeamOdds") or {}
    away_odds = odds.get("awayTeamOdds") or {}
    draw_odds = odds.get("drawOdds") or {}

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

    for deporte, liga_nombre, ruta_espn, nivel_cov in LIGAS_ESPN:
        for fecha_str in fechas:
            url = f"https://site.api.espn.com/apis/site/v2/sports/{ruta_espn}/scoreboard?dates={fecha_str}&limit=100"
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

                local = (home_c.get("team") or home_c.get("athlete") or {}).get("displayName", "").strip()
                visita = (away_c.get("team") or away_c.get("athlete") or {}).get("displayName", "").strip()
                if not local or not visita:
                    continue

                partido = f"{local} vs {visita}"
                mercados = extraer_mercados_espn(comp, deporte, local, visita)
                stats = extraer_stats_espn(home_c, away_c)

                vistos.add(ev_id)
                eventos_finales.append({
                    "id": ev_id,
                    "inicio_utc": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "deporte": deporte,
                    "liga": liga_nombre,
                    "partido": partido,
                    "nivel_cobertura": nivel_cov,
                    "stats": stats,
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
        "total_eventos": len(eventos_finales),
        "resumen_por_deporte": resumen_deporte,
        "eventos": eventos_finales,
    }

    with open("cuotas-24h.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)

    print(f"[OK] cuotas-24h.json generado desde ESPN: {len(eventos_finales)} eventos ({resumen_deporte}).")


if __name__ == "__main__":
    main()
