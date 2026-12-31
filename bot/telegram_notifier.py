import json
import os
import sys
import urllib.request
import urllib.parse

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def send_telegram(text: str) -> bool:
    if not BOT_TOKEN or not CHAT_ID:
        print("[Telegram] Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID.")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"[Telegram] Error enviando mensaje: {e}")
        return False


def format_pick(pick: dict) -> str:
    evento = pick.get("evento") or pick.get("match") or "Evento"
    liga = pick.get("liga") or pick.get("league") or ""
    mercado = pick.get("mercado") or pick.get("market") or "Simple"
    seleccion = pick.get("seleccion") or pick.get("selection") or ""
    cuota = pick.get("cuota") or pick.get("odds") or "-"
    ev = pick.get("ev") or pick.get("ev_pct") or 0

    return (
        f"🔥 <b>PICK EV+ BETANO CO</b>\n"
        f"🏆 {liga}\n"
        f"⚽ <b>{evento}</b>\n"
        f"🎯 {mercado}: <b>{seleccion}</b>\n"
        f"💰 Cuota: <b>{cuota}</b> | 📈 EV: <b>+{ev:.2f}%</b>"
    )


def notify_picks(picks: list[dict], min_ev: float = 3.0) -> int:
    sent = 0
    for p in picks:
        ev = float(p.get("ev") or p.get("ev_pct") or 0)
        if ev >= min_ev:
            if send_telegram(format_pick(p)):
                sent += 1
    return sent


if __name__ == "__main__":
    if "--test" in sys.argv:
        ok = send_telegram("✅ <b>PickGenius conectado.</b> Alertas Betano CO activas.")
        print("Test enviado." if ok else "Fallo en test.")
