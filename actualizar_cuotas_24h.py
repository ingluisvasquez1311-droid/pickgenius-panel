#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
============================================================================
PICKGENIUS FASE 8 — EXTRACTOR INTEGRAL DE CUOTAS 24H (MULTI-DEPORTE Y OPTA-AWARE)
Archivo: actualizar_cuotas_24h.py

Extrae desde Kambi/BetPlay Colombia (`bpco`) con control anti-429, reintentos
con backoff y protección para no sobrescribir `cuotas-24h.json` en vacío.
============================================================================
"""

import json
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

TZ_COT = timezone(timedelta(hours=-5))

KAMBI_HOSTS = [
    "https://eu-offering-api.kambicdn.com/offering/v2018/bpco",
    "https://eu-offering.kambicdn.org/offering/v2018/bpco",
]
PARAMS_KAMBI = "lang=es_CO&market=CO&client_id=2&channel_id=1&useCombined=true"

HEADERS_HTTP = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "es-CO,es;q=0.9,en;q=0.8",
    "Origin": "https://www.betplay.com.co",
    "Referer": "https://www.betplay.com.co/",
    "Cache-Control": "no-cache",
}

DEPORTES_RUTAS = [
    ("Fútbol", f"/listView/football/all/all/all/matches.json?{PARAMS_KAMBI}"),
    ("Baloncesto", f"/listView/basketball/all/all/all/matches.json?{PARAMS_KAMBI}"),
    ("Hockey", f"/listView/ice_hockey/all/all/all/matches.json?{PARAMS_KAMBI}"),
    ("Tenis", f"/listView/tennis/all/all/all/matches.json?{PARAMS_KAMBI}"),
]

RE_VIRTUAL = re.compile(r"esports|cyber|batalla|battle|virtual|2x4|2x6|simulated", re.I)

# Ligas de fútbol con cobertura estadística Opta / mercados completos (córners, remates, BTTS)
RE_LIGAS_FUTBOL_OPTA = re.compile(
    r"premier|la\s*liga|serie\s*a|bundesliga|ligue\s*1|champions|europa\s*league|"
    r"conference|libertadores|sudamericana|betplay|colombia|liga\s*mx|argentina|"
    r"brasileir|mls|eredivisie|primeira|fa\s*cup|copa\s*del\s*rey|coppa|dfb|efl",
    re.I,
)

# Ligas de baloncesto principales donde extraemos también Puntos por Equipo Individual (Más/Menos)
RE_LIGAS_BASQUET_COMPLETO = re.compile(
    r"nba|fiba|americas|am[eé]ricas|euroleague|euroliga|acb|endesa|ncaa|bsn|lnbp|nbl",
    re.I,
)


def fetch_kambi_json(ruta_relativa, timeout=18, max_reintentos=3):
    """Consulta Kambi con reintentos progresivos ante 429/503 y respaldo de host."""
    for intento in range(max_reintentos):
        host = KAMBI_HOSTS[intento % len(KAMBI_HOSTS)]
        url = f"{host}{ruta_relativa}"
        req = urllib.request.Request(url, headers=HEADERS_HTTP)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503):
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                espera = float(retry_after) if (retry_after and retry_after.isdigit()) else (3.0 * (intento + 1) + random.uniform(1.0, 2.5))
                print(f"[WARN] HTTP {exc.code} en {url}. Reintento {intento + 1}/{max_reintentos} en {espera:.1f}s...")
                time.sleep(min(espera, 15.0))
                continue
            print(f"[WARN] Error HTTP {exc.code} en {url}: {exc}")
            return None
        except Exception as exc:
            print(f"[WARN] Error de red en {url}: {exc}")
            time.sleep(2.0)
    return None


def norm_txt(s):
    t = str(s or "").lower().strip()
    t = unicodedata.normalize("NFD", t)
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def separar_equipos(partido):
    partes = re.split(r"\s+(?:vs\.?|-)\s+", str(partido or "").strip(), maxsplit=1)
    if len(partes) == 2:
        return partes[0].strip(), partes[1].strip()
    return str(partido or "").strip(), ""


def parsear_betoffers(bet_offers, deporte, liga="", partido="", permitir_avanzados=True):
    """Extrae y clasifica mercados relevantes según el deporte y la disponibilidad de la liga."""
    mercados_dict = {}
    local_name, visita_name = separar_equipos(partido)
    local_norm = norm_txt(local_name)
    visita_norm = norm_txt(visita_name)

    for bo in bet_offers or []:
        crit = bo.get("criterion", {})
        label_crit = str(crit.get("label", "")).strip()
        crit_norm = norm_txt(label_crit)
        outcomes = bo.get("outcomes", [])
        if not outcomes:
            continue

        tipo_normalizado = None

        if deporte == "Fútbol":
            if crit_norm in {"resultado final", "tiempo reglamentario", "1x2", "full time"}:
                tipo_normalizado = "Resultado Final"
            elif "total de goles" in crit_norm and "equipo" not in crit_norm and "mitad" not in crit_norm and "corner" not in crit_norm:
                tipo_normalizado = "Total de Goles"
            elif ("ambos equipos" in crit_norm or "ambos marcan" in crit_norm) and "mitad" not in crit_norm and "y " not in crit_norm:
                tipo_normalizado = "Ambos Equipos Marcan"
            elif permitir_avanzados and ("tiros de esquina" in crit_norm or "corner" in crit_norm) and "total" in crit_norm and "equipo" not in crit_norm and "mitad" not in crit_norm:
                tipo_normalizado = "Tiros de Esquina (Córners)"
            elif permitir_avanzados and ("total de tiros" in crit_norm or "total de remates" in crit_norm or "tiros totales" in crit_norm) and "equipo" not in crit_norm and "puerta" not in crit_norm and "arco" not in crit_norm and "mitad" not in crit_norm:
                tipo_normalizado = "Remates Totales"

        elif deporte == "Baloncesto":
            if ("ganador" in crit_norm or "cuotas del partido" in crit_norm or "moneyline" in crit_norm) and "mitad" not in crit_norm and "cuarto" not in crit_norm:
                tipo_normalizado = "Ganador (Prórroga incluida)"
            elif ("handicap" in crit_norm or "diferencia" in crit_norm) and "mitad" not in crit_norm and "cuarto" not in crit_norm:
                tipo_normalizado = "Hándicap de Puntos"
            elif "total de puntos" in crit_norm and "mitad" not in crit_norm and "cuarto" not in crit_norm:
                es_local = ("local" in crit_norm or "casa" in crit_norm or "equipo 1" in crit_norm or
                            (local_norm and len(local_norm) >= 4 and local_norm.split()[0] in crit_norm))
                es_visita = ("visitante" in crit_norm or "visita" in crit_norm or "equipo 2" in crit_norm or
                             (visita_norm and len(visita_norm) >= 4 and visita_norm.split()[0] in crit_norm))
                if es_local and not es_visita:
                    tipo_normalizado = f"Puntos Equipo Local ({local_name or 'Local'})"
                elif es_visita and not es_local:
                    tipo_normalizado = f"Puntos Equipo Visita ({visita_name or 'Visita'})"
                elif "equipo" not in crit_norm:
                    tipo_normalizado = "Total de Puntos"

        elif deporte == "Hockey":
            if ("total de goles" in crit_norm or "total goals" in crit_norm) and "equipo" not in crit_norm and "periodo" not in crit_norm:
                tipo_normalizado = "Total de Goles"
            elif ("ganador" in crit_norm or "cuotas del partido" in crit_norm) and "periodo" not in crit_norm:
                tipo_normalizado = "Ganador del Partido"

        elif deporte == "Tenis":
            if "cuotas del partido" in crit_norm or "ganador" in crit_norm:
                tipo_normalizado = "Ganador del Partido"
            elif "total de juegos" in crit_norm and "set" not in crit_norm:
                tipo_normalizado = "Total de Juegos"

        if not tipo_normalizado:
            continue

        opciones = []
        for out in outcomes:
            odds_raw = out.get("odds")
            if not odds_raw:
                continue
            cuota = round(float(odds_raw) / 1000.0, 2)
            if cuota <= 1.01:
                continue
            lbl = str(out.get("label", "")).strip()
            line_raw = out.get("line")
            linea = round(float(line_raw) / 1000.0, 1) if line_raw is not None else None
            opciones.append({"label": lbl, "linea": linea, "cuota": cuota})

        if not opciones:
            continue

        if tipo_normalizado in mercados_dict:
            dist_actual = min(abs(o["cuota"] - 1.85) for o in mercados_dict[tipo_normalizado]["opciones"])
            dist_nueva = min(abs(o["cuota"] - 1.85) for o in opciones)
            if deporte == "Fútbol" and tipo_normalizado == "Total de Goles" and any(o["linea"] == 2.5 for o in opciones):
                mercados_dict[tipo_normalizado] = {"tipo": tipo_normalizado, "opciones": opciones}
            elif deporte == "Hockey" and tipo_normalizado == "Total de Goles" and any(o["linea"] == 5.5 for o in opciones):
                mercados_dict[tipo_normalizado] = {"tipo": tipo_normalizado, "opciones": opciones}
            elif dist_nueva < dist_actual:
                mercados_dict[tipo_normalizado] = {"tipo": tipo_normalizado, "opciones": opciones}
        else:
            mercados_dict[tipo_normalizado] = {"tipo": tipo_normalizado, "opciones": opciones}

    if deporte == "Fútbol" and permitir_avanzados and "Total de Goles" in mercados_dict and "Ambos Equipos Marcan" in mercados_dict:
        cuota_over25 = next(
            (o["cuota"] for o in mercados_dict["Total de Goles"]["opciones"] if o["linea"] == 2.5 and "mas" in norm_txt(o["label"])),
            None,
        )
        cuota_btts_si = next(
            (o["cuota"] for o in mercados_dict["Ambos Equipos Marcan"]["opciones"] if norm_txt(o["label"]) in {"si", "yes"}),
            None,
        )
        if cuota_over25 and cuota_btts_si and cuota_over25 > 1.15 and cuota_btts_si > 1.15:
            p_over = 0.94 / cuota_over25
            p_btts = 0.94 / cuota_btts_si
            p_union = min(0.86, max(p_over, p_btts, p_over + p_btts - 0.72 * min(p_over, p_btts)))
            cuota_mix_betano = round(0.95 / p_union, 2)
            if 1.38 <= cuota_mix_betano <= 2.15:
                mercados_dict["Ambos Marcan o Más de 2.5 Goles"] = {
                    "tipo": "Ambos Marcan o Más de 2.5 Goles (Betano Ref)",
                    "opciones": [
                        {"label": "Sí (Ambos Marcan o +2.5 Goles)", "linea": 2.5, "cuota": cuota_mix_betano}
                    ],
                }

    orden = [
        "Resultado Final",
        "Total de Goles",
        "Ambos Equipos Marcan",
        "Ambos Marcan o Más de 2.5 Goles",
        "Tiros de Esquina (Córners)",
        "Remates Totales",
        "Ganador (Prórroga incluida)",
        "Hándicap de Puntos",
        "Total de Puntos",
    ]
    resultado = [mercados_dict[k] for k in orden if k in mercados_dict]
    for k, v in mercados_dict.items():
        if k not in orden:
            resultado.append(v)
    return resultado


def enriquecer_evento_detalle(ev_obj):
    """Consulta el endpoint de detalle de Kambi con pausa suave para evitar 429."""
    ev_id = ev_obj.get("id")
    if not ev_id:
        return ev_obj
    time.sleep(random.uniform(0.5, 1.2))
    ruta = f"/betoffer/event/{ev_id}.json?{PARAMS_KAMBI}"
    data = fetch_kambi_json(ruta, timeout=14, max_reintentos=2)
    if data and data.get("betOffers"):
        mercados_completos = parsear_betoffers(
            data["betOffers"],
            ev_obj["deporte"],
            liga=ev_obj.get("liga", ""),
            partido=ev_obj.get("partido", ""),
            permitir_avanzados=True,
        )
        if mercados_completos:
            ev_obj["mercados"] = mercados_completos
    return ev_obj


def main():
    ahora_utc = datetime.now(timezone.utc)
    limite_24h = ahora_utc + timedelta(hours=28)

    eventos_finales = []
    resumen_deporte = {}
    eventos_para_enriquecer = []

    for idx, (deporte, ruta) in enumerate(DEPORTES_RUTAS):
        if idx > 0:
            time.sleep(random.uniform(1.5, 2.8))
        data = fetch_kambi_json(ruta, timeout=20, max_reintentos=3)
        if not data:
            continue

        matches = data.get("events", [])
        conteo_dep = 0

        for item in matches:
            ev = item.get("event", {})
            bet_offers = item.get("betOffers", [])

            start_str = ev.get("start")
            if not start_str:
                continue
            try:
                start_dt = datetime.fromisoformat(start_str.replace("Z", "+00:00"))
            except ValueError:
                continue

            if start_dt < ahora_utc - timedelta(minutes=10) or start_dt > limite_24h:
                continue

            liga = str(ev.get("group", "")).strip()
            partido = str(ev.get("name", "")).strip()
            if not partido or RE_VIRTUAL.search(liga) or RE_VIRTUAL.search(partido):
                continue

            es_futbol_opta = (deporte == "Fútbol" and bool(RE_LIGAS_FUTBOL_OPTA.search(liga)))
            es_basquet_top = (deporte == "Baloncesto" and bool(RE_LIGAS_BASQUET_COMPLETO.search(liga)))

            if es_futbol_opta:
                nivel_cov = "OPTA_COMPLETO"
            elif es_basquet_top:
                nivel_cov = "BALONCESTO_COMPLETO"
            elif deporte == "Hockey":
                nivel_cov = "NHL_CONTROLADO"
            else:
                nivel_cov = "ESTANDAR"

            mercados_base = parsear_betoffers(
                bet_offers,
                deporte,
                liga=liga,
                partido=partido,
                permitir_avanzados=(es_futbol_opta or es_basquet_top),
            )

            ev_record = {
                "id": ev.get("id"),
                "inicio_utc": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "deporte": deporte,
                "liga": liga,
                "partido": partido,
                "nivel_cobertura": nivel_cov,
                "mercados": mercados_base,
            }

            if (es_futbol_opta or es_basquet_top) and len(eventos_para_enriquecer) < 40:
                eventos_para_enriquecer.append(ev_record)
            else:
                eventos_finales.append(ev_record)

            conteo_dep += 1

        if conteo_dep > 0:
            resumen_deporte[deporte] = conteo_dep

    if eventos_para_enriquecer:
        print(f"[INFO] Enriqueciendo {len(eventos_para_enriquecer)} eventos (Fútbol Opta + Básquet Equipos)...")
        with ThreadPoolExecutor(max_workers=2) as pool:
            futuros = [pool.submit(enriquecer_evento_detalle, ev) for ev in eventos_para_enriquecer]
            for fut in as_completed(futuros):
                eventos_finales.append(fut.result())

    if not eventos_finales:
        print("[ERROR] 0 eventos extraídos (posible bloqueo 429 de Kambi). Se conserva cuotas-24h.json anterior sin sobrescribir.")
        sys.exit(1)

    eventos_finales.sort(key=lambda x: x.get("inicio_utc", ""))

    salida = {
        "actualizado_utc": ahora_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "actualizado_cot": ahora_utc.astimezone(TZ_COT).strftime("%Y-%m-%d %H:%M:%S COT"),
        "total_eventos": len(eventos_finales),
        "resumen_por_deporte": resumen_deporte,
        "eventos": eventos_finales,
    }

    with open("cuotas-24h.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)

    con_corners = sum(1 for e in eventos_finales if any("Esquina" in m.get("tipo", "") for m in e.get("mercados", [])))
    con_remates = sum(1 for e in eventos_finales if any("Remates" in m.get("tipo", "") for m in e.get("mercados", [])))
    con_pts_eq = sum(1 for e in eventos_finales if any("Puntos Equipo" in m.get("tipo", "") for m in e.get("mercados", [])))
    print(
        f"[OK] cuotas-24h.json generado: {len(eventos_finales)} eventos "
        f"(Córners: {con_corners}, Remates: {con_remates}, Puntos Equipo Básquet: {con_pts_eq})."
    )


if __name__ == "__main__":
    main()
