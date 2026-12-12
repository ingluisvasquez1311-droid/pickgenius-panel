#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
============================================================================
PICKGENIUS FASE 8 — EXTRACTOR INTEGRAL DE CUOTAS 24H (FUENTE ESPN PÚBLICA)
Archivo: actualizar_cuotas_24h.py

Reemplaza a Kambi (bloqueado con 429/No access) usando los endpoints públicos
de ESPN (sin API key, compatibles con GitHub Actions) y conserva el formato
exacto de `cuotas-24h.json` que lee `SincronizadorCuotas24h.gs`.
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
    ("Hockey", "NHL", "hockey/nhl", "NHL_CONTROLADO"),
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
    ("Tenis", "ATP", "tennis/atp", "ESTANDAR"),
    ("Tenis", "WTA", "tennis/wta", "ESTANDAR"),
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

    # 1. Ganador / 1X2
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
    else:
        ops_ml = []
        if cuota_local:
            ops_ml.append({"label": local, "linea": None, "cuota": cuota_local})
        if cuota_visita:
            ops_ml.append({"label": visita, "linea": None, "cuota": cuota_visita})
        if ops_ml:
            titulo = "Ganador (Prórroga incluida)" if deporte == "Baloncesto" else "Ganador del Partido"
            mercados.append({"tipo": titulo, "opciones": ops_ml})

    # 2. Totales (Goles / Puntos)
    ou = odds.get("overUnder")
    if ou is not None:
        try:
            linea_ou = round(float(ou), 1)
            c_over = american_to_decimal(odds.get("overOdds")) or 1.90
            c_under = american_to_decimal(odds.get("underOdds")) or 1.90
            tipo_ou = "Total de Puntos" if deporte == "Baloncesto" else "Total de Goles"
            mercados.append({
                "tipo": tipo_ou,
                "opciones": [
                    {"label": f"Más de {linea_ou}", "linea": linea_ou, "cuota": c_over},
                    {"label": f"Menos de {linea_ou}", "linea": linea_ou, "cuota": c_under},
                ],
            })
        except Exception:
            pass

    # 3. Hándicap y Puntos por Equipo Individual (Baloncesto)
    spread = odds.get("spread")
    if deporte == "Baloncesto" and spread is not None:
        try:
            sp = round(float(spread), 1)
            mercados.append({
                "tipo": "Hándicap de Puntos",
                "opciones": [
                    {"label": f"{local} ({sp:+g})", "linea": sp, "cuota": 1.90},
                    {"label": f"{visita} ({-sp:+g})", "linea": -sp, "cuota": 1.90},
                ],
            })
            if ou is not None:
                ou_f = float(ou)
                # Proyección implícita de puntos por equipo: (OU - spread) / 2 para local
                pts_local = round((ou_f - sp) / 2.0 * 2) / 2.0
                pts_visita = round((ou_f + sp) / 2.0 * 2) / 2.0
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

                vistos.add(ev_id)
                eventos_finales.append({
                    "id": ev_id,
                    "inicio_utc": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "deporte": deporte,
                    "liga": liga_nombre,
                    "partido": partido,
                    "nivel_cobertura": nivel_cov,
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
