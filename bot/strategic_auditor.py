import os
import json
import urllib.request
import urllib.error

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# Ligas menores sin cobertura Opta (se priorizan Goles, BTTS y Córners si abren)
LIGAS_SIN_OPTA = ("aruba", "curazao", "curacao", "surinam", "nicaragua", "belice", "haiti")

# Torneos con sesgo defensivo comprobado en auditoría
TORNEOS_DEFENSIVOS = ("nba cup", "in-season", "playoffs", "final", "semifinal", "copa")


def pre_auditoria_dura(candidato: dict, historial_propio: dict | None = None) -> tuple[bool, str]:
    """Filtro determinista previo a la IA: protege la banca antes de gastar tokens."""
    liga = str(candidato.get("liga", "")).lower()
    mercado = str(candidato.get("mercado", "")).lower()
    cuota = float(candidato.get("cuota", 0) or 0)
    edge = float(candidato.get("edge_pct", 0) or 0)

    if cuota < 1.75:
        return False, f"Cuota {cuota} por debajo del mínimo operativo (1.75)."
    if edge < 5.0:
        return False, f"Edge insuficiente ({edge:.1f}% < 5.0%)."

    # Regla estricta NHL: solo Total de goles Más de 5.5 o Puntos 1+ (prohibido tiros a portería)
    if "nhl" in liga or "hockey" in liga:
        es_gol_55 = ("5.5" in mercado) and ("más" in mercado or "mas" in mercado or "over" in mercado)
        es_puntos = ("puntos 1+" in mercado) or ("1+ punto" in mercado)
        if not (es_gol_55 or es_puntos):
            return False, "Bloqueo NHL: solo Total de goles Más de 5.5 o Puntos 1+."

    # Regla Premier League Under 2.5
    if any(k in liga for k in ("premier", "inglaterra", "epl")) and ("menos de 2.5" in mercado or "under 2.5" in mercado):
        return False, "Bloqueo Premier League: prohibido Menos de 2.5 goles."

    hist = historial_propio or {}
    if int(hist.get("liga_boletos", 0) or 0) >= 8 and float(hist.get("liga_roi", 0) or 0) <= -20.0:
        return False, f"Stop-Loss autom?tico: liga con {hist.get('liga_boletos')} boletos y ROI {hist.get('liga_roi')}%."
    if int(hist.get("mercado_boletos", 0) or 0) >= 8 and float(hist.get("mercado_roi", 0) or 0) <= -20.0:
        return False, f"Stop-Loss autom?tico: mercado con {hist.get('mercado_boletos')} boletos y ROI {hist.get('mercado_roi')}%."

    return True, "OK"


def construir_prompt_estrategico(
    candidato: dict,
    contexto_banca: dict,
    historial_propio: dict | None = None
) -> str:
    liga = str(candidato.get("liga", ""))
    liga_low = liga.lower()
    es_sin_opta = any(x in liga_low for x in LIGAS_SIN_OPTA)
    es_torneo_defensivo = any(
        x in liga_low or x in str(candidato.get("partido", "")).lower()
        for x in TORNEOS_DEFENSIVOS
    )

    perfil_liga = (
        "LIGA SIN OPTA (priorizar Goles, Ambos Marcan/BTTS o Córners si abren; evitar props complejos; stake máx 0.25u)."
        if es_sin_opta
        else "LIGA CON COBERTURA ESTADÍSTICA (en fútbol priorizar Remates totales/equipo/jugadores en racha y Córners; en baloncesto priorizar Puntos, Rebotes, Asistencias, Combos PRA y Puntos por equipo)."
    )

    alerta_torneo = (
        "ALERTA DE TORNEO DEFENSIVO (ej. NBA Cup / Eliminatoria): el ritmo suele ser más lento y defensivo que en temporada regular. Penaliza Overs de puntos totales y favorece Unders o props de volumen (rebotes/asistencias)."
        if es_torneo_defensivo
        else "Jornada regular estándar: evaluar motivación por tabla de clasificación, fatiga (back-to-back) y racha reciente."
    )

    hist = historial_propio or {}
    bloque_historial = (
        f"- Rendimiento propio en esta Liga: {hist.get('liga_boletos', 0)} boletos | "
        f"WinRate {hist.get('liga_wr', 0)}% | ROI {hist.get('liga_roi', 0)}%\n"
        f"- Rendimiento propio en este Mercado: {hist.get('mercado_boletos', 0)} boletos | "
        f"WinRate {hist.get('mercado_wr', 0)}% | ROI {hist.get('mercado_roi', 0)}%\n"
        f"- CLV% Promedio Global: {hist.get('clv_promedio', 0)}% (Beat cierre: {hist.get('clv_beat', 0)}%)"
    )

    return f"""
Eres el Auditor Cuantitativo y Estratégico de PickGenius. Tu única misión es PROTEGER LA BANCA EN COP y aprobar únicamente selecciones de ALTO VALOR REAL. Si hay duda, varianza excesiva, historial propio negativo o línea trampa, RECHAZA o reduce factor_stake a 0.5.

REGLAS OPERATIVAS INNEGOCIABLES:
- Moneda: COP (Pesos Colombianos). Banca 40% bóveda / 60% rotación.
- {perfil_liga}
- {alerta_torneo}
- NHL: estrictamente Total de goles Más de 5.5 o Puntos 1+ (prohibido tiros a portería).
- Prioridad Fútbol: los mercados de Remates (totales, equipo, jugador en racha) y Córners prevalecen sobre resultados 1X2.
- Regla de Memoria: si la liga o el mercado tienen >= 5 boletos propios y ROI <= -10%, exige evidencia táctica muy fuerte o reduce factor_stake a 0.5 / RECHAZAR.

HISTORIAL REAL DE PICKGENIUS:
{bloque_historial}

CANDIDATO A AUDITAR:
- Partido: {candidato.get('partido')}
- Liga / Torneo: {liga}
- Mercado: {candidato.get('mercado')}
- Cuota: {candidato.get('cuota')}
- Edge Matemático (NB + Devigging): {candidato.get('edge_pct')}%
- Stake Base Sugerido (COP): {candidato.get('stake_cop')}
- Unidad 1.0u Actual (COP): {contexto_banca.get('unidad1u')}
- Cupo Libre Exposición Hoy (COP): {contexto_banca.get('cupoLibre')}

Responde ÚNICAMENTE con un objeto JSON válido (sin markdown ni texto extra) con esta estructura exacta:
{{
  "veredicto": "APROBAR" | "AJUSTAR_STAKE" | "RECHAZAR",
  "factor_stake": 1.0,
  "riesgo_tactico": "BAJO" | "MEDIO" | "ALTO",
  "mercado_alternativo": "Opcional: ej. Remates equipo / Rebotes / Ninguno",
  "razonamiento": "Máximo 2 frases concretas explicando el valor táctico, torneo/clasificación, historial propio y por qué se aprueba o descarta."
}}
""".strip()


def auditar_con_ia(
    candidato: dict,
    contexto_banca: dict,
    historial_propio: dict | None = None
) -> dict:
    """Ejecuta pre-auditoría dura y luego razonamiento estratégico con Gemini."""
    ok_dura, motivo_dura = pre_auditoria_dura(candidato, historial_propio)
    if not ok_dura:
        return {
            "veredicto": "RECHAZAR",
            "factor_stake": 0.0,
            "riesgo_tactico": "ALTO",
            "mercado_alternativo": "Ninguno",
            "razonamiento": motivo_dura,
        }

    if not GEMINI_API_KEY:
        return {
            "veredicto": "RECHAZAR",
            "factor_stake": 0.0,
            "riesgo_tactico": "ALTO",
            "mercado_alternativo": "Ninguno",
            "razonamiento": "Falta GEMINI_API_KEY en GitHub Secrets; se bloquea por seguridad.",
        }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [{
            "parts": [{"text": construir_prompt_estrategico(candidato, contexto_banca, historial_propio)}]
        }],
        "generationConfig": {
            "temperature": 0.15,
            "responseMimeType": "application/json",
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
            resultado = json.loads(raw_text)

            factor = max(0.0, min(1.0, float(resultado.get("factor_stake", 0.0))))
            hist = historial_propio or {}
            p_l = int(hist.get("liga_boletos", 0) or 0) >= 5 and float(hist.get("liga_roi", 0) or 0) <= -10.0
            p_m = int(hist.get("mercado_boletos", 0) or 0) >= 5 and float(hist.get("mercado_roi", 0) or 0) <= -10.0
            if (p_l or p_m) and factor > 0.5:
                factor = 0.5
                if resultado.get("veredicto") == "APROBAR": resultado["veredicto"] = "AJUSTAR_STAKE"
                resultado["razonamiento"] = str(resultado.get("razonamiento", "")).strip() + " [Candado Memoria: stake 0.5x por ROI <= -10%]"
            resultado["factor_stake"] = factor
            return resultado
    except (urllib.error.URLError, KeyError, json.JSONDecodeError, ValueError) as exc:
        return {
            "veredicto": "RECHAZAR",
            "factor_stake": 0.0,
            "riesgo_tactico": "ALTO",
            "mercado_alternativo": "Ninguno",
            "razonamiento": f"Fallo en auditoría IA ({exc}); se descarta para proteger la banca.",
        }
