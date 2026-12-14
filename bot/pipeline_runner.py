import os
import requests
from pro_intelligence_v4 import (
    APPS_SCRIPT_WEBHOOK, SYNC_API_KEY,
    obtener_contexto_v4, evaluar_candidato_pro
)

try:
    from strategic_auditor import auditar_con_ia
except ImportError:
    from bot.strategic_auditor import auditar_con_ia


def enviar_tarjeta_decision_telegram(candidato: dict, auditoria: dict, stake_final_cop: int) -> bool:
    """Envía la tarjeta estratégica a Telegram con botones de 1 clic (f9_ok / f9_no)."""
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

    texto = (
        f"🧠 <b>PICKGENIUS PRO F9 — AUDITORÍA ESTRATÉGICA (Fila {fila})</b>\n\n"
        f"• <b>{candidato.get('partido')}</b> ({candidato.get('liga')})\n"
        f"• Mercado: <code>{candidato.get('mercado')}</code>\n"
        f"• Cuota: <code>{candidato.get('cuota')}</code> | Edge: <b>+{edge_pct:.1f}%</b>\n"
        f"• Stake Auditado: <b>${stake_final_cop:,} COP</b> | Riesgo: {badge_riesgo} <b>{riesgo}</b>{linea_alt}\n\n"
        f"📋 <b>Razonamiento IA:</b>\n<i>{auditoria.get('razonamiento', '')}</i>"
    )

    reply_markup = {
        "inline_keyboard": [[
            {"text": f"✅ Registrar (${stake_final_cop:,} COP)", "callback_data": f"f9_ok|{fila}|{stake_final_cop}"},
            {"text": "❌ Descartar", "callback_data": f"f9_no|{fila}|0"}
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
    """Calcula el Brier Score del historial liquidado (Ganado=1, Perdido=0)."""
    validos = [h for h in historial if float(h.get("cuota", 0)) > 1.0]
    n = len(validos)
    if n == 0:
        return {"n": 0, "brier_score": 0.0, "nota": "Sin muestra suficiente", "buckets": []}

    brier_sum = 0.0
    for h in validos:
        p_est = (1.0 / float(h["cuota"])) / (1.0 + float(margen_default))
        y = int(h.get("resultado", 0))
        brier_sum += (p_est - y) ** 2

    brier = round(brier_sum / n, 4)
    nota = "Excelente" if brier < 0.20 else ("Aceptable" if brier < 0.25 else "Revisar calibración")
    return {"n": n, "brier_score": brier, "nota": nota, "buckets": []}


def ejecutar_pipeline_pro():
    reglas, payload = obtener_contexto_v4()

    # 1. Leer candidatos pendientes desde Propuestas_24h
    cand_resp = requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "candidatos"},
        timeout=25
    ).json()

    candidatos = cand_resp.get("candidatos", [])
    enviados_tg = 0

    for c in candidatos:
        res = evaluar_candidato_pro(c, reglas, payload)

        if res.get("aprobado"):
            # Extraer Edge en porcentaje de forma segura (soporta 0.065 o 6.5)
            raw_edge = float(res.get("edge_pct", res.get("edge", 0.0)) or 0.0)
            edge_pct = round(raw_edge * 100, 2) if 0 < raw_edge < 1 else round(raw_edge, 2)

            c["edge_pct"] = edge_pct
            c["stake_cop"] = int(res.get("stake_cop", 0))

            contexto_banca = {
                "unidad1u": payload.get("banca", {}).get("unidad1u", 0),
                "cupoLibre": payload.get("exposicion", {}).get("cupoLibre", 0),
            }

            # Capa 2: Auditoría Estratégica con Gemini
            auditoria = auditar_con_ia(c, contexto_banca)
            veredicto = str(auditoria.get("veredicto", "RECHAZAR")).upper()
            razonamiento = str(auditoria.get("razonamiento", "")).strip()

            if veredicto == "RECHAZAR":
                estado_cand = "Rechazado_IA"
                motivo = f"IA ({auditoria.get('riesgo_tactico', 'ALTO')}): {razonamiento}"
            else:
                factor = float(auditoria.get("factor_stake", 1.0))
                stake_final = int(round(c["stake_cop"] * factor))

                if stake_final <= 0 or stake_final > contexto_banca["cupoLibre"]:
                    estado_cand = "Rechazado_IA"
                    motivo = f"Stake ajustado inválido (${stake_final:,} COP) o supera cupo libre."
                else:
                    enviado = enviar_tarjeta_decision_telegram(c, auditoria, stake_final)
                    if enviado:
                        enviados_tg += 1
                        estado_cand = "Aprobado_IA"
                        motivo = f"Listo (${stake_final:,} COP) | {razonamiento}"
                        # Reservar cupo en memoria para no sobre-exponer en la misma corrida
                        payload["exposicion"]["cupoLibre"] = max(
                            0, payload["exposicion"]["cupoLibre"] - stake_final
                        )
                    else:
                        estado_cand = "Error_TG"
                        motivo = "Aprobado por IA, pero falló el envío de tarjeta a Telegram."
        else:
            estado_cand, motivo = "Rechazado", res.get("motivo", "No supera filtro cuantitativo")

        requests.post(APPS_SCRIPT_WEBHOOK, json={
            "source": "github_pickgenius",
            "api_key": SYNC_API_KEY,
            "action": "marcar_candidato",
            "fila": c["fila"],
            "estado": estado_cand,
            "motivo": motivo
        }, timeout=20)

    # 2. Actualizar Calibracion_Quant (Brier Score)
    hist_resp = requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "historial"},
        timeout=25
    ).json()
    cal = calcular_calibracion(hist_resp.get("historial", []), reglas["margen_casa_default"])
    if cal["n"] > 0:
        requests.post(APPS_SCRIPT_WEBHOOK, json={
            "source": "github_pickgenius",
            "api_key": SYNC_API_KEY,
            "action": "guardar_calibracion",
            "calibracion": cal
        }, timeout=20)

    # 3. Reporte diario opcional
    if os.getenv("ENVIAR_REPORTE_DIARIO") == "true":
        requests.post(APPS_SCRIPT_WEBHOOK, json={
            "source": "github_pickgenius",
            "api_key": SYNC_API_KEY,
            "action": "reporte_diario"
        }, timeout=20)

    print(
        f"Pipeline Pro F9 OK | Candidatos: {len(candidatos)} | "
        f"Tarjetas IA enviadas: {enviados_tg} | Calibración N={cal['n']}"
    )


if __name__ == "__main__":
    ejecutar_pipeline_pro()
