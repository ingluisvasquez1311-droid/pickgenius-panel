import os
import requests
from pro_intelligence_v4 import (
    APPS_SCRIPT_WEBHOOK, SYNC_API_KEY,
    obtener_contexto_v4, evaluar_candidato_pro
)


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

    # 1. Leer candidatos pendientes desde la pestaña Candidatos
    cand_resp = requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "candidatos"},
        timeout=25
    ).json()

    candidatos = cand_resp.get("candidatos", [])
    for c in candidatos:
        res = evaluar_candidato_pro(c, reglas, payload)
        if res["aprobado"]:
            reg = requests.post(APPS_SCRIPT_WEBHOOK, json={
                "source": "github_pickgenius",
                "api_key": SYNC_API_KEY,
                "action": "registrar_pick",
                "pick": {
                    "partido": c["partido"],
                    "liga": c["liga"],
                    "mercado": c["mercado"],
                    "cuota": c["cuota"],
                    "stake": res["stake_cop"],
                    "veredicto": res["veredicto"],
                    "casa": "Betano",
                    "origen": "PickGenius Pro F9"
                }
            }, timeout=25).json()
            estado_cand = "Aprobado" if reg.get("ok") else "Rechazado"
            motivo = reg.get("mensaje", "")
            if reg.get("ok"):
                payload["exposicion"]["cupoLibre"] = max(
                    0, payload["exposicion"]["cupoLibre"] - res["stake_cop"]
                )
        else:
            estado_cand, motivo = "Rechazado", res["motivo"]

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

    print(f"Pipeline Pro F9 OK | Candidatos procesados: {len(candidatos)} | Calibración N={cal['n']}")


if __name__ == "__main__":
    ejecutar_pipeline_pro()
      
