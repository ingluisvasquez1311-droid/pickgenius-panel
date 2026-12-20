import hashlib
import os
import requests
from typing import Dict, List, Tuple


def _marca_doble(p1: str, p2: str) -> str:
    raw = f"{p1}|{p2}".strip().lower().encode("utf-8")
    return hashlib.md5(raw).hexdigest()[:6]


def armar_dobles_automaticos(
    candidatos_cuota_baja: List[Dict],
    cuota_min_doble: float = 1.80,
    max_dobles: int = 2
) -> List[Dict]:
    """
    Agrupa candidatos con probabilidad alta pero cuota individual baja (1.30 - 1.54)
    en boletos Dobles (máximo 2 selecciones de partidos distintos).
    """
    elegibles = [
        c for c in candidatos_cuota_baja
        if 1.30 <= float(c.get("cuota", 0)) < 1.55
        and float(c.get("prob_real", 0)) >= 0.68
    ]
    # Ordenar por mayor probabilidad real primero
    elegibles.sort(key=lambda x: float(x.get("prob_real", 0)), reverse=True)

    dobles = []
    usados = set()

    for i in range(len(elegibles)):
        if len(dobles) >= max_dobles:
            break
        c1 = elegibles[i]
        p1 = str(c1.get("partido", "")).strip().lower()
        if p1 in usados:
            continue

        for j in range(i + 1, len(elegibles)):
            c2 = elegibles[j]
            p2 = str(c2.get("partido", "")).strip().lower()
            if p2 in usados or p2 == p1:
                continue

            cuota_comb = round(float(c1["cuota"]) * float(c2["cuota"]), 2)
            prob_comb = float(c1["prob_real"]) * float(c2["prob_real"])
            ev_comb = (prob_comb * cuota_comb) - 1.0

            if cuota_comb >= cuota_min_doble and ev_comb > 0.03:
                dobles.append({
                    "sel1": c1,
                    "sel2": c2,
                    "cuota_combinada": cuota_comb,
                    "prob_combinada_pct": round(prob_comb * 100, 1),
                    "ev_pct": round(ev_comb * 100, 1),
                })
                usados.add(p1)
                usados.add(p2)
                break

    return dobles


def enviar_doble_telegram(doble: Dict, stake_cop: int = 500) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False

    s1, s2 = doble["sel1"], doble["sel2"]
    texto = (
        f"🎯 <b>PICKGENIUS — DOBLE AUTOMÁTICO (2 SELECCIONES)</b>\n\n"
        f"1️⃣ <b>{s1.get('partido')}</b> ({s1.get('liga')})\n"
        f"   • <code>{s1.get('mercado')}</code> @ <b>{s1.get('cuota')}</b>\n"
        f"2️⃣ <b>{s2.get('partido')}</b> ({s2.get('liga')})\n"
        f"   • <code>{s2.get('mercado')}</code> @ <b>{s2.get('cuota')}</b>\n\n"
        f"• Cuota Combinada: <code>{doble['cuota_combinada']}</code>\n"
        f"• Prob. Real: <b>{doble['prob_combinada_pct']}%</b> | EV: <b>+{doble['ev_pct']}%</b>\n"
        f"• Stake Sugerido: <b>${stake_cop:,} COP</b>"
    )

    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": texto, "parse_mode": "HTML"},
            timeout=15
        )
        return resp.status_code == 200
    except requests.RequestException:
        return False
