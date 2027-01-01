import json
import os
import requests
from typing import Dict, List


def _indexar_cuotas(data: Dict) -> Dict[str, Dict]:
    indice = {}
    for ev in data.get("events", []):
        if ev.get("live") or ev.get("is_live") or str(ev.get("status", "")).lower() in ("live", "inplay", "in_play", "started"):
            continue
        if ev.get("live") or ev.get("is_live") or str(ev.get("status", "")).lower() in ("live", "inplay", "in_play", "started"):
            continue
        nombre = str(ev.get("name", "")).strip()
        liga = str(ev.get("league", "")).strip()
        markets = ev.get("markets") or {}
        if not nombre or not isinstance(markets, dict):
            continue
        for m_nombre, valor in markets.items():
            # Formato Betano CO: lista de selecciones [{"name": ..., "price": ...}]
            if isinstance(valor, list):
                for sel in valor:
                    if not isinstance(sel, dict):
                        continue
                    try:
                        c_val = float(sel.get("price"))
                        s_nom = str(sel.get("name", "")).strip()
                        if c_val > 1.05 and s_nom:
                            etiqueta = f"{m_nombre} ({s_nom})"
                            clave = f"{nombre}||{etiqueta}"
                            indice[clave] = {"partido": nombre, "liga": liga, "mercado": etiqueta, "cuota": c_val}
                    except (TypeError, ValueError):
                        continue
            else:
                # Formato plano legacy
                try:
                    c_val = float(valor)
                    if c_val > 1.05:
                        clave = f"{nombre}||{m_nombre}"
                        indice[clave] = {"partido": nombre, "liga": liga, "mercado": m_nombre, "cuota": c_val}
                except (TypeError, ValueError):
                    continue
    return indice


def detectar_caidas_sharp(
    ruta_actual: str = "cuotas-24h.json",
    ruta_previa: str = "cuotas-prev.json",
    umbral_caida_pct: float = 5.0
) -> List[Dict]:
    """Compara cuotas-24h.json contra cuotas-prev.json y detecta caídas bruscas (Sharp Money)."""
    if not os.path.exists(ruta_actual):
        return []

    with open(ruta_actual, "r", encoding="utf-8") as f:
        data_actual = json.load(f)

    actual = _indexar_cuotas(data_actual)
    alertas = []

    if os.path.exists(ruta_previa):
        try:
            with open(ruta_previa, "r", encoding="utf-8") as f:
                previo = _indexar_cuotas(json.load(f))

            for clave, info_act in actual.items():
                if clave in previo:
                    c_prev = previo[clave]["cuota"]
                    c_act = info_act["cuota"]
                    caida_pct = ((c_prev - c_act) / c_prev) * 100.0
                    if umbral_caida_pct <= caida_pct <= 35.0 and c_act >= 1.25:
                        alertas.append({
                            "partido": info_act["partido"],
                            "liga": info_act["liga"],
                            "mercado": info_act["mercado"],
                            "cuota_previa": round(c_prev, 2),
                            "cuota_actual": round(c_act, 2),
                            "caida_pct": round(caida_pct, 1),
                        })
        except Exception as exc:
            print(f"⚠️ Error leyendo {ruta_previa}: {exc}")

    # Actualizar snapshot previo para la próxima corrida
    with open(ruta_previa, "w", encoding="utf-8") as f:
        json.dump(data_actual, f, ensure_ascii=False)

    alertas.sort(key=lambda x: x["caida_pct"], reverse=True)
    return alertas[:5]


def enviar_alertas_sharp_telegram(alertas: List[Dict]) -> int:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id or not alertas:
        return 0

    lineas = ["⚡ <b>ALERTA SHARP MONEY — CAÍDA DE CUOTAS BETANO CO</b>\n"]
    for a in alertas:
        lineas.append(
            f"• <b>{a['partido']}</b> ({a['liga']})\n"
            f"  <code>{a['mercado']}</code>: {a['cuota_previa']} ➡️ <b>{a['cuota_actual']}</b> (-{a['caida_pct']}%)"
        )

    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": "\n".join(lineas), "parse_mode": "HTML"},
            timeout=15
        )
        return len(alertas) if resp.status_code == 200 else 0
    except requests.RequestException:
        return 0
