import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bot.telegram_notifier import send_telegram

TARGET_FILE = "cuotas-24h.json"
MAX_AGE_HOURS = float(os.getenv("WATCHDOG_MAX_HOURS", "3.5"))


def get_last_commit_ts(filepath: str) -> int:
    try:
        out = subprocess.check_output(
            ["git", "log", "-1", "--format=%ct", "--", filepath],
            text=True,
        ).strip()
        return int(out) if out else 0
    except Exception as e:
        print(f"[Watchdog] Error leyendo git log: {e}")
        return 0


def main() -> None:
    last_ts = get_last_commit_ts(TARGET_FILE)
    if last_ts == 0:
        msg = (
            "⚠️ <b>WATCHDOG TERMUX</b>\n"
            f"No se encontró historial de <code>{TARGET_FILE}</code> en el repositorio."
        )
        print(msg)
        send_telegram(msg)
        return

    age_hours = (time.time() - last_ts) / 3600.0
    print(f"[Watchdog] Última actualización de {TARGET_FILE}: hace {age_hours:.2f} horas (límite: {MAX_AGE_HOURS}h).")

    if age_hours > MAX_AGE_HOURS:
        msg = (
            "🚨 <b>NODO TERMUX CAÍDO / SIN ACTUALIZAR</b>\n"
            f"📄 Archivo: <code>{TARGET_FILE}</code>\n"
            f"⏱️ Último envío: hace <b>{age_hours:.1f} horas</b>\n"
            "📱 Revisa en tu celular que Termux esté abierto, con datos y <code>crond</code> activo."
        )
        send_telegram(msg)
        print("[Watchdog] Alerta enviada a Telegram.")
    else:
        print("[Watchdog] Nodo Termux saludable. Sin alertas.")


if __name__ == "__main__":
    main()
