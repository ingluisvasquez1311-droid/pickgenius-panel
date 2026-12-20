import os
import requests

APPS_SCRIPT_WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def ejecutar_optimizador_semanal():
    if not APPS_SCRIPT_WEBHOOK or not SYNC_API_KEY:
        print("ROI Optimizer: faltan credenciales.")
        return

    d = requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "dashboard"},
        timeout=25
    ).json()

    ligas = d.get("leagues", [])
    mercados = d.get("markets", [])

    recortes = []
    prioritarios = []

    for l in ligas:
        n = int(l.get("boletos", 0) or 0)
        roi = float(l.get("roi", 0) or 0)
        if n >= 5 and roi <= -10.0:
            recortes.append(f"• {l.get('liga')}: ROI <b>{roi:+.1f}%</b> ({n} picks) ➡️ Bajar tope a 0.5u")
        elif n >= 5 and roi >= 8.0:
            prioritarios.append(f"• {l.get('liga')}: ROI <b>{roi:+.1f}%</b> ({n} picks) ➡️ Prioridad Alta")

    for m in mercados:
        n = int(m.get("boletos", 0) or 0)
        roi = float(m.get("roi", 0) or 0)
        if n >= 5 and roi <= -10.0:
            recortes.append(f"• Mercado {m.get('mercado')}: ROI <b>{roi:+.1f}%</b> ({n} picks) ➡️ Revisar filtro")
        elif n >= 5 and roi >= 8.0:
            prioritarios.append(f"• Mercado {m.get('mercado')}: ROI <b>{roi:+.1f}%</b> ({n} picks) ➡️ Escalar")

    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        bloques = ["📊 <b>AUTO-AJUSTE SEMANAL POR ROI REAL</b>\n"]
        if prioritarios:
            bloques.append("🟢 <b>Escalar / Prioridad Alta:</b>\n" + "\n".join(prioritarios))
        if recortes:
            bloques.append("🔴 <b>Recortar / Modo Defensivo:</b>\n" + "\n".join(recortes))
        if not prioritarios and not recortes:
            bloques.append("ℹ️ Muestra aún en construcción (< 5 boletos por liga/mercado). Sin cambios de pesos.")

        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": "\n\n".join(bloques), "parse_mode": "HTML"},
            timeout=15
        )
    print(f"ROI Optimizer OK | Prioritarios: {len(prioritarios)} | Recortes: {len(recortes)}")


if __name__ == "__main__":
    ejecutar_optimizador_semanal()
