import hashlib
import json
import os
import re
import unicodedata
import requests

try:
    from dobles_builder import armar_dobles_automaticos, enviar_doble_telegram
except ImportError:
    from bot.dobles_builder import armar_dobles_automaticos, enviar_doble_telegram

from pro_intelligence_v4 import (
    APPS_SCRIPT_WEBHOOK, SYNC_API_KEY,
    obtener_contexto_v4, evaluar_candidato_pro,
    aplicar_filtros_futbol_v4
)

try:
    from proyeccion_volumen import proyectar_volumen_partido
except ImportError:
    from bot.proyeccion_volumen import proyectar_volumen_partido

try:
    from strategic_auditor import auditar_con_ia, LIGAS_SIN_OPTA
except ImportError:
    from bot.strategic_auditor import auditar_con_ia, LIGAS_SIN_OPTA

try:
    from auditor_corners import evaluar_mercado_corners
except ImportError:
    try:
        from bot.auditor_corners import evaluar_mercado_corners
    except ImportError:
        evaluar_mercado_corners = None

MODO = os.getenv("MODO", "normal").strip().lower()
IS_DRY_RUN = MODO == "dry_run"

if IS_DRY_RUN:
    print("🧪 [DRY-RUN] Modo simulación activo: no se escribirá en Google Sheets ni se enviarán picks a Telegram.")


class _DryRunResponse:
    status_code = 200
    text = '{"ok": true, "dry_run": true}'

    def json(self):
        return {"ok": True, "dry_run": True}


try:
    from bot.sheets_cache import guardar_cache, leer_cache
except Exception:
    from sheets_cache import guardar_cache, leer_cache
try:
    from bot.risk_guard import calcular_banca, calcular_stake_kelly, puede_abrir_pick
except Exception:
    from risk_guard import calcular_banca, calcular_stake_kelly, puede_abrir_pick


# --- GATEKEEPER PRE-IA + GESTION DE RIESGO (40/60) ---
try:
    from bot.market_rules import validar_pick
except Exception:
    from market_rules import validar_pick

try:
    from bot.clv_tracker import registrar_apertura
except Exception:
    from clv_tracker import registrar_apertura


def evaluar_pick_completo(deporte: str, mercado: str, cuota: float, evento: str = "", edge_pct: float = 5.0, exposicion_actual_cop: float = 10000.0, banca_total: float = 82345.0, roi_liga: float = 0.0) -> dict:
    """
    Aplica filtro duro de mercado (NHL/combinadas/cuotas) + Kelly fraccional + tope diario de exposici?n.
    """
    ok_regla, motivo_regla = validar_pick(deporte, mercado, cuota, evento)
    if not ok_regla:
        return {"aprobado": False, "fase": "market_rules", "motivo": motivo_regla, "stake_cop": 0}

    calc = calcular_stake_kelly(cuota=cuota, edge_pct=edge_pct, banca_total=banca_total, roi_liga=roi_liga)
    if not calc.get("aprobado"):
        return {"aprobado": False, "fase": "kelly", "motivo": calc.get("motivo", "Sin edge"), "stake_cop": 0}

    stake_cop = calc["stake_cop"]
    ok_exp, motivo_exp = puede_abrir_pick(exposicion_actual_cop, stake_cop, banca_total=banca_total)
    if not ok_exp:
        return {"aprobado": False, "fase": "exposicion", "motivo": motivo_exp, "stake_cop": 0}

    try:
        pick_id = f"{deporte}|{evento}|{mercado}".lower().replace(" ", "_")[:120]
        registrar_apertura(pick_id=pick_id, liga=deporte, evento=evento, mercado=mercado, cuota_apertura=cuota)
    except Exception:
        pass

    return {
        "aprobado": True,
        "fase": "ok",
        "motivo": motivo_exp,
        "stake_cop": stake_cop,
        "unidades": calc["unidades"],
        "factor_roi": calc["factor_roi"],
    }
# --- FIN GATEKEEPER ---

def get_sheets(params, timeout=60, intentos=3):
    clave_cache = str((params or {}).get('action', 'sheets_default'))
    import time
    for i in range(1, intentos + 1):
        try:
            r = requests.get(APPS_SCRIPT_WEBHOOK, params=params, timeout=timeout)
            r.raise_for_status()
            try:
                guardar_cache(clave_cache, r.json())
            except Exception:
                pass
            return r.json()
        except requests.RequestException as e:
            print(f"?? Apps Script lento (intento {i}/{intentos}): {e}")
            if i == intentos:
                respaldo = leer_cache(clave_cache)
                if respaldo is not None:
                    class _CacheResp:
                        def json(self_inner): return respaldo
                        def raise_for_status(self_inner): pass
                        text = str(respaldo)
                        status_code = 200
                    print(f"[Cache] Usando respaldo local para {clave_cache}")
                    return _CacheResp()
                raise
            time.sleep(4)


def post_sheets(json=None, timeout=45, **kwargs):
    if IS_DRY_RUN:
        accion = (json or {}).get("action", "sync")
        fila = (json or {}).get("fila", "-")
        print(f"🧪 [DRY-RUN] Omitido POST a Sheets ({accion} | fila={fila})")
        return _DryRunResponse()
    import time
    for i in range(1, 4):
        try:
            return requests.post(APPS_SCRIPT_WEBHOOK, json=json, timeout=max(timeout, 90), **kwargs)
        except requests.RequestException as e:
            print(f"?? post_sheets lento ({i}/3): {e}")
            if i == 3:
                raise
            time.sleep(5)


def normalizar_partido(texto: str) -> str:
    """Normaliza nombres de partidos para cruzar Sheets ('A vs B') con Betano ('A - B')."""
    if not texto:
        return ""
    s = unicodedata.normalize("NFKD", str(texto))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"\bvs\.?\b|\bv\.?\b| - |–|—", " vs ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def marca_partido(partido: str) -> str:
    """Huella corta del partido: evita que un botón viejo actúe sobre otra fila."""
    return hashlib.md5(str(partido).strip().lower().encode("utf-8")).hexdigest()[:6]


def cargar_mapa_f9(ruta_json: str = "cuotas-24h.json") -> dict:
    """Carga datos de Betano CO (events) y/o métricas F9 legacy (eventos) indexados por partido."""
    posibles_rutas = [ruta_json, os.path.join("..", ruta_json)]
    for ruta in posibles_rutas:
        if os.path.exists(ruta):
            try:
                with open(ruta, "r", encoding="utf-8") as f:
                    data = json.load(f)
                mapa = {}

                # 1. Formato legacy (ESPN / F9 anterior)
                for ev in data.get("eventos", []):
                    partido_raw = str(ev.get("partido", "")).strip()
                    clave = normalizar_partido(partido_raw)
                    if clave:
                        mapa[clave] = {
                            "metricas_f9": ev.get("metricas_f9"),
                            "lesiones": ev.get("lesiones"),
                            "stats": ev.get("stats"),
                            "betano_markets": ev.get("markets", {}),
                            "tier": ev.get("tier"),
                            "market_focus": ev.get("market_focus"),
                        }

                # 2. Formato nuevo de Betano CO (bot/betano_client.py)
                for ev in data.get("events", []):
                    partido_raw = str(ev.get("name", "")).strip()
                    clave = normalizar_partido(partido_raw)
                    if clave:
                        actual = mapa.get(clave, {})
                        actual.update({
                            "betano_id": ev.get("id"),
                            "betano_sport": ev.get("sport"),
                            "betano_league": ev.get("league"),
                            "tier": ev.get("tier", actual.get("tier")),
                            "market_focus": ev.get("market_focus", actual.get("market_focus")),
                            "betano_markets": ev.get("markets", {}),
                            "betano_url": ev.get("url", ""),
                        })
                        mapa[clave] = actual

                return mapa
            except Exception as exc:
                print(f"⚠️ No se pudo leer {ruta}: {exc}")
    return {}


def aplicar_candado_corners(candidato: dict) -> tuple[bool, str]:
    """
    Aplica el filtro de seguridad en mercados de córners:
    - Bloquea córners en ligas secundarias (solo goles).
    - Valida líneas con auditor_corners.py (evita Overs inflados, favorece Unders 12.5/13.5).
    """
    mercado = str(candidato.get("mercado", "")).lower()
    es_corner = any(k in mercado for k in ("córner", "corner", "esquina"))
    if not es_corner:
        return True, ""

    # Bloqueo por jerarquía de Betano (ligas secundarias como Aruba/Curazao -> solo goles)
    if candidato.get("tier") == "secundaria" or candidato.get("market_focus") == "goles":
        return False, "Candado Betano: liga secundaria reservada exclusivamente para mercado de goles."

    if evaluar_mercado_corners is None:
        return True, ""

    try:
        resultado = evaluar_mercado_corners(candidato)
        if isinstance(resultado, dict):
            aprobado = resultado.get("aprobado", True)
            motivo = str(resultado.get("motivo", "")).strip()
            sugerencia = str(resultado.get("sugerencia", "")).strip()
            if sugerencia:
                candidato["nota_corners"] = sugerencia
            elif motivo:
                candidato["nota_corners"] = motivo
            return bool(aprobado), motivo or "Bloqueado por Auditor de Córners (línea inflada o riesgo alto)."
    except Exception as exc:
        print(f"⚠️ Error ejecutando auditor_corners en {candidato.get('partido')}: {exc}")

    return True, ""


def prioridad_mercado_score(candidato: dict) -> int:
    """Ordena candidatos por prioridad táctica antes de consumir el cupo libre diario."""
    liga = str(candidato.get("liga", "")).lower()
    mercado = str(candidato.get("mercado", "")).lower()
    es_sin_opta = any(x in liga for x in LIGAS_SIN_OPTA) or candidato.get("tier") == "secundaria"

    if not es_sin_opta and any(k in mercado for k in ("remate", "tiro")):
        return 100
    if not es_sin_opta and any(k in mercado for k in ("córner", "corner", "esquina")):
        return 90
    if any(k in mercado for k in ("rebote", "asistencia", "pra", "combo")):
        return 90
    if any(k in mercado for k in ("hándicap", "handicap", "spread", "run line")):
        return 85
    if "nhl" in liga or "hockey" in liga:
        return 80
    if any(k in mercado for k in ("puntos", "total de puntos", "carreras", "juegos")):
        return 75
    if es_sin_opta and any(k in mercado for k in ("gol", "ambos", "btts")):
        return 70
    return 50


def extraer_historial_candidato(candidato: dict, payload: dict) -> dict:
    """Cruza liga y mercado del candidato con el rendimiento real de Boletos_Auditados."""
    liga_c = str(candidato.get("liga", "")).strip().lower()
    mercado_c = str(candidato.get("mercado", "")).strip().lower()

    stat_liga = next(
        (l for l in payload.get("leagues", []) if str(l.get("liga", "")).strip().lower() == liga_c),
        {}
    )
    stat_merc = next(
        (m for m in payload.get("markets", []) if str(m.get("mercado", "")).strip().lower() in mercado_c),
        {}
    )
    clv = payload.get("clv", {})

    return {
        "liga_boletos": stat_liga.get("boletos", 0),
        "liga_wr": stat_liga.get("win_rate", 0),
        "liga_roi": stat_liga.get("roi", 0),
        "mercado_boletos": stat_merc.get("boletos", 0),
        "mercado_wr": stat_merc.get("win_rate", 0),
        "mercado_roi": stat_merc.get("roi", 0),
        "clv_promedio": clv.get("promedioPct", 0),
        "clv_beat": clv.get("beatPct", 0),
    }


def enviar_tarjeta_decision_telegram(candidato: dict, auditoria: dict, stake_final_cop: int) -> bool:
    """Envía la tarjeta estratégica a Telegram con botones de 1 clic (f9_ok / f9_no)."""
    if IS_DRY_RUN:
        print(
            f"🧪 [DRY-RUN] Omitida tarjeta Telegram: {candidato.get('partido')} | "
            f"{candidato.get('mercado')} | ${stake_final_cop:,} COP"
        )
        return True

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("⚠️ Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID; no se envió tarjeta.")
        return False

    fila = candidato.get("fila", 0)
    riesgo = str(auditoria.get("riesgo_tactico", "MEDIO")).upper()
    badge_riesgo = "🟢" if riesgo == "BAJO" else ("🟡" if riesgo == "MEDIO" else "🔴")
    alt = str(auditoria.get("mercado_alternativo", "Ninguno")).strip()
    linea_alt = f"\n• Sugerencia Alt.: <i>{alt}</i>" if alt and alt.lower() != "ninguno" else ""
    edge_pct = float(candidato.get("edge_pct", 0.0))

    # Etiquetas v4: Prioridad de mercado/liga + Alerta Sharp Money
    motivo_merc = str(candidato.get("motivo_mercado", "")).strip()
    linea_tier = f"\n• 🏷️ Jerarquía: <i>{motivo_merc}</i>" if motivo_merc else ""
    alerta_sharp = str(candidato.get("alerta_sharp", "")).strip()
    linea_sharp = f"\n• <b>{alerta_sharp}</b>" if alerta_sharp else ""
    proy_vol = candidato.get("proyeccion_volumen") or {}
    linea_vol = (
        f"\n• 📊 Betano ({proy_vol['prioridad_betano']}): <i>{proy_vol['sugerencia_betano']}</i>"
        if proy_vol.get("sugerencia_betano") else ""
    )

    nota_corners = str(candidato.get("nota_corners", "")).strip()
    linea_corners = f"\n• 🛡️ Auditor Córners: <i>{nota_corners}</i>" if nota_corners else ""

    # Bloque opcional de lesiones clave (Escudo Anti-Lesiones F9)
    lesiones = candidato.get("lesiones") or {}
    bajas_txt = []
    if lesiones.get("local"):
        bajas_txt.append(f"L: {', '.join(lesiones['local'][:2])}")
    if lesiones.get("visita"):
        bajas_txt.append(f"V: {', '.join(lesiones['visita'][:2])}")
    linea_bajas = f"\n• 🏥 Bajas: <i>{' | '.join(bajas_txt)}</i>" if bajas_txt else ""

    texto = (
        f"🧠 <b>PICKGENIUS PRO F9 — AUDITORÍA ESTRATÉGICA (Fila {fila})</b>\n\n"
        f"• <b>{candidato.get('partido')}</b> ({candidato.get('liga')})\n"
        f"• Mercado: <code>{candidato.get('mercado')}</code>\n"
        f"• Cuota: <code>{candidato.get('cuota')}</code> | Edge: <b>+{edge_pct:.1f}%</b>\n"
        f"• Stake Auditado: <b>${stake_final_cop:,} COP</b> | Riesgo: {badge_riesgo} <b>{riesgo}</b>"
        f"{linea_tier}{linea_sharp}{linea_vol}{linea_corners}{linea_alt}{linea_bajas}\n\n"
        f"📋 <b>Razonamiento IA:</b>\n<i>{auditoria.get('razonamiento', '')}</i>"
    )

    marca = marca_partido(candidato.get("partido"))
    reply_markup = {
        "inline_keyboard": [[
            {"text": f"✅ Registrar (${stake_final_cop:,} COP)", "callback_data": f"f9_ok|{fila}|{stake_final_cop}|{marca}"},
            {"text": "❌ Descartar", "callback_data": f"f9_no|{fila}|0|{marca}"}
        ]]
    }

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": texto,
                "parse_mode": "HTML",
                "reply_markup": reply_markup
            },
            timeout=15
        )
        return resp.status_code == 200
    except requests.RequestException as exc:
        print(f"⚠️ Error enviando tarjeta a Telegram: {exc}")
        return False


def calcular_calibracion(historial, margen_default=0.055):
    """Calcula Brier Score global y buckets reales por rango de cuota."""
    validos = [h for h in historial if float(h.get("cuota", 0)) > 1.0]
    n = len(validos)
    if n == 0:
        return {"n": 0, "brier_score": 0.0, "nota": "Sin muestra suficiente", "buckets": []}

    rangos = [
        ("1.50-1.74", 1.50, 1.7499),
        ("1.75-1.85", 1.75, 1.8599),
        ("1.86-1.99", 1.86, 1.9999),
        ("2.00+", 2.00, 99.0),
    ]
    buckets_map = {
        nombre: {"rango": nombre, "n": 0, "sum_p": 0.0, "ganados": 0, "retorno_u": 0.0}
        for nombre, _, _ in rangos
    }

    brier_sum = 0.0
    for h in validos:
        cuota = float(h["cuota"])
        p_est = (1.0 / cuota) / (1.0 + float(margen_default))
        y = int(h.get("resultado", 0))
        brier_sum += (p_est - y) ** 2

        for nombre, lo, hi in rangos:
            if lo <= cuota <= hi:
                b = buckets_map[nombre]
                b["n"] += 1
                b["sum_p"] += p_est
                b["ganados"] += y
                b["retorno_u"] += (cuota - 1.0) if y == 1 else -1.0
                break

    buckets = []
    for nombre, _, _ in rangos:
        b = buckets_map[nombre]
        if b["n"] > 0:
            esp = round((b["sum_p"] / b["n"]) * 100, 1)
            real = round((b["ganados"] / b["n"]) * 100, 1)
            roi_u = round((b["retorno_u"] / b["n"]) * 100, 1)
            buckets.append({
                "rango": nombre,
                "n": b["n"],
                "esperado_pct": esp,
                "real_pct": real,
                "diff_pct": round(real - esp, 1),
                "roi_pct": roi_u
            })

    brier = round(brier_sum / n, 4)
    nota = "Excelente" if brier < 0.20 else ("Aceptable" if brier < 0.25 else "Revisar calibración")
    return {"n": n, "brier_score": brier, "nota": nota, "buckets": buckets}


def ejecutar_pipeline_pro():
    reglas, payload = obtener_contexto_v4()
    mapa_f9 = cargar_mapa_f9("cuotas-24h.json")

    # 1. Leer candidatos pendientes desde Propuestas_24h
    cand_resp = get_sheets({"key": SYNC_API_KEY, "action": "candidatos"})

    candidatos_raw = cand_resp.get("candidatos", [])

    # Enriquecer con cuotas reales de Betano CO + métricas F9 y lesiones
    for c in candidatos_raw:
        clave_partido = normalizar_partido(c.get("partido", ""))
        extra_f9 = mapa_f9.get(clave_partido) or {}
        if extra_f9.get("metricas_f9"):
            c["metricas_f9"] = extra_f9["metricas_f9"]
        if extra_f9.get("lesiones"):
            c["lesiones"] = extra_f9["lesiones"]
        if extra_f9.get("betano_markets"):
            c["betano_markets"] = extra_f9["betano_markets"]
        if extra_f9.get("tier"):
            c["tier"] = extra_f9["tier"]
        if extra_f9.get("market_focus"):
            c["market_focus"] = extra_f9["market_focus"]

        proy_vol = proyectar_volumen_partido(c)
        if proy_vol:
            c["proyeccion_volumen"] = proy_vol

    # Aplicar filtros unificados v4 (Jerarquía de ligas/mercados + Dominio + Sharp Money)
    candidatos = aplicar_filtros_futbol_v4(candidatos_raw)
    filas_aprobadas_v4 = {c.get("fila") for c in candidatos}

    # Marcar en Sheets los descartados por filtro v4 para no re-procesarlos
    for c in candidatos_raw:
        if c.get("fila") not in filas_aprobadas_v4:
            post_sheets(json={
                "source": "github_pickgenius",
                "api_key": SYNC_API_KEY,
                "action": "marcar_candidato",
                "fila": c["fila"],
                "estado": "Rechazado",
                "motivo": "Filtro v4: descartado por jerarquía de liga/mercado o dominio territorial"
            }, timeout=45)

    candidatos.sort(key=prioridad_mercado_score, reverse=True)
    try:
        try:
            from auditoria_masiva import registrar_candidatos_masivos
        except ImportError:
            from bot.auditoria_masiva import registrar_candidatos_masivos
        banca_ref = float(
            payload.get("bancaActual")
            or payload.get("banca")
            or payload.get("exposicion", {}).get("bancaTotal")
            or payload.get("exposicion", {}).get("cupoLibre")
            or 100000
        )
        n_reg = registrar_candidatos_masivos(candidatos, banca_ref)
        print(f"📊 Auditoría masiva: {n_reg} candidatos guardados en data/auditoria_masiva.jsonl")
    except Exception as exc:
        print(f"⚠️ Error en auditoría masiva: {exc}")
    try:
        try:
            from blindaje_riesgo import filtrar_correlacion, verificar_movimiento_linea
        except ImportError:
            from bot.blindaje_riesgo import filtrar_correlacion, verificar_movimiento_linea
        candidatos, bloq_corr = filtrar_correlacion(candidatos, max_por_partido=2)
        filtrados_linea, bloq_sharp = [], []
        for c in candidatos:
            c_ap = float(c.get("cuota_apertura") or c.get("cuota_inicial") or 0)
            c_act = float(c.get("cuota") or 0)
            ok_l, msg_l = verificar_movimiento_linea(c_ap, c_act, umbral_pct=8.0)
            if ok_l:
                filtrados_linea.append(c)
            else:
                bloq_sharp.append({**c, "motivo_bloqueo": msg_l})
        candidatos = filtrados_linea
        print(f"🛡️ Blindaje riesgo: {len(candidatos)} aprobados | {len(bloq_corr)} bloq. correlación | {len(bloq_sharp)} pausa sharp")
    except Exception as exc:
        print(f"⚠️ Error en blindaje de riesgo: {exc}")

    enviados_tg = 0
    candidatos_cuota_baja = []
    for c in candidatos:
        # Candado previo de Córners (Betano CO + modo Under de seguridad)
        pasa_corners, motivo_corners = aplicar_candado_corners(c)
        if not pasa_corners:
            post_sheets(json={
                "source": "github_pickgenius",
                "api_key": SYNC_API_KEY,
                "action": "marcar_candidato",
                "fila": c["fila"],
                "estado": "Rechazado",
                "motivo": motivo_corners
            }, timeout=45)
            continue

        res = evaluar_candidato_pro(c, reglas, payload)

        if res.get("aprobado"):
            raw_edge = float(res.get("edge_pct", res.get("edge", 0.0)) or 0.0)
            edge_pct = round(raw_edge * 100, 2) if 0 < raw_edge < 1 else round(raw_edge, 2)

            c["edge_pct"] = edge_pct
            c["stake_cop"] = int(res.get("stake_cop", 0))

            contexto_banca = {
                "unidad1u": payload.get("banca", {}).get("unidad1u", 0),
                "cupoLibre": payload.get("exposicion", {}).get("cupoLibre", 0),
            }
            historial_propio = extraer_historial_candidato(c, payload)

            # Capa 2: Auditoría Estratégica con Gemini + Memoria de ROI Histórico
            auditoria = auditar_con_ia(c, contexto_banca, historial_propio)
            veredicto = str(auditoria.get("veredicto", "RECHAZAR")).upper()
            razonamiento = str(auditoria.get("razonamiento", "")).strip()

            if veredicto == "RECHAZAR":
                estado_cand = "Rechazado_IA"
                motivo = f"IA ({auditoria.get('riesgo_tactico', 'ALTO')}): {razonamiento}"
            else:
                PISO_BETANO_COP = 500
                MAX_PICKS_TANDA = 8
                factor = float(auditoria.get("factor_stake", 1.0))
                stake_calc = int(round(c["stake_cop"] * factor))
                cupo_actual = int(contexto_banca["cupoLibre"])

                if enviados_tg >= MAX_PICKS_TANDA:
                    estado_cand = "Pendiente"
                    motivo = f"Tope de tanda alcanzado ({MAX_PICKS_TANDA} picks); queda en cola."
                elif cupo_actual < PISO_BETANO_COP:
                    estado_cand = "Rechazado_IA"
                    motivo = f"Sin cupo suficiente para el piso Betano (${PISO_BETANO_COP:,} COP)."
                else:
                    stake_final = min(max(PISO_BETANO_COP, stake_calc), cupo_actual)
                    enviado = enviar_tarjeta_decision_telegram(c, auditoria, stake_final)
                    if enviado:
                        enviados_tg += 1
                        estado_cand = "Aprobado_IA"
                        motivo = f"Listo (${stake_final:,} COP) | {razonamiento}"
                        payload["exposicion"]["cupoLibre"] = max(
                            0, payload["exposicion"]["cupoLibre"] - stake_final
                        )
                    else:
                        estado_cand = "Error_TG"
                        motivo = "Aprobado por IA, pero falló el envío de tarjeta a Telegram."
        else:
            estado_cand, motivo = "Rechazado", res.get("motivo", "No supera filtro cuantitativo")
            cuota_c = float(c.get("cuota", 0) or 0)
            if 1.30 <= cuota_c < 1.55 and "cuota" in motivo.lower():
                c_doble = dict(c)
                c_doble["prob_real"] = max(0.70, min(0.85, (1.0 / cuota_c) * 1.04))
                candidatos_cuota_baja.append(c_doble)

        post_sheets(json={
            "source": "github_pickgenius",
            "api_key": SYNC_API_KEY,
            "action": "marcar_candidato",
            "fila": c["fila"],
            "estado": estado_cand,
            "motivo": motivo
        }, timeout=45)

    # 1.5 Armador automático de Dobles (máx. 2 selecciones con cuota baja)
    dobles_enviados = 0
    if False:  # Deshabilitado: política estricta de solo boletos simples (EV+ puro)
        for doble in armar_dobles_automaticos(candidatos_cuota_baja, cuota_min_doble=1.80, max_dobles=2):
            if IS_DRY_RUN:
                print(f"🧪 [DRY-RUN] Omitido envío de doble a Telegram: {doble}")
                dobles_enviados += 1
            elif enviar_doble_telegram(doble, stake_cop=500):
                dobles_enviados += 1
        print(f"Dobles automáticos enviados a Telegram: {dobles_enviados}")

    # 2. Actualizar Calibracion_Quant (Brier Score + Buckets por rango de cuota)
    hist_resp = get_sheets({"key": SYNC_API_KEY, "action": "historial"})
    cal = calcular_calibracion(hist_resp.get("historial", []), reglas["margen_casa_default"])
    if cal["n"] > 0:
        post_sheets(json={
            "source": "github_pickgenius",
            "api_key": SYNC_API_KEY,
            "action": "guardar_calibracion",
            "calibracion": cal
        }, timeout=45)

    # 3. Reporte diario opcional
    if os.getenv("ENVIAR_REPORTE_DIARIO") == "true":
        post_sheets(json={
            "source": "github_pickgenius",
            "api_key": SYNC_API_KEY,
            "action": "reporte_diario"
        }, timeout=45)

    prefijo = "🧪 [DRY-RUN] " if IS_DRY_RUN else ""
    print(
        f"{prefijo}Pipeline Pro F9 OK | Candidatos raw: {len(candidatos_raw)} | "
        f"Post-Filtro v4: {len(candidatos)} | Eventos Betano/F9 cargados: {len(mapa_f9)} | "
        f"Tarjetas IA enviadas: {enviados_tg} | Calibración N={cal['n']} | Buckets={len(cal['buckets'])}"
    )


if __name__ == "__main__":
    ejecutar_pipeline_pro()
