"""
Enviador del Panel Interactivo de Botones (InlineKeyboardMarkup) para Telegram.
Deja todos los controles de PickGenius a un solo clic.
"""
import os
import json
import requests
from pathlib import Path

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
VERCEL_URL = os.getenv("PICKGENIUS_WEB_URL", "https://github.com/ingluisvasquez1311-droid/pickgenius-panel").strip()

def enviar_panel_botones() -> None:
    if not BOT_TOKEN or not CHAT_ID:
        print("[telegram_menu] Define TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en tu sesión.")
        return

    teclado = {
        "inline_keyboard": [
            [
                {"text": "🚀 Motor F9 (Normal)", "callback_data": "run_motor_normal"},
                {"text": "📡 Estado último run", "callback_data": "check_last_run"},
            ],
            [
                {"text": "⚡ Estado Quant (CB/CLV)", "callback_data": "show_quant_status"},
                {"text": "📊 Resumen Semanal", "callback_data": "run_weekly_report"},
            ],
            [
                {"text": "💰 Banca 40/60", "callback_data": "show_banca"},
                {"text": "🔄 Sync Quant_Dashboard", "callback_data": "sync_quant_now"},
            ],
            [
                {"text": "🌐 Abrir Panel Web", "url": VERCEL_URL},
            ],
        ]
    }

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": "🎛️ <b>PANEL DE CONTROL — PICKGENIUS</b>\nTodo a un clic, sin comandos:",
        "parse_mode": "HTML",
        "reply_markup": teclado,
    }
    r = requests.post(url, json=payload, timeout=20)
    print(f"[telegram_menu] HTTP {r.status_code}: {r.text[:160]}")

if __name__ == "__main__":
    enviar_panel_botones()
