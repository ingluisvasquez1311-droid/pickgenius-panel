import json
import os
import requests

APPS_SCRIPT_WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
OFFSET_FILE = ".tg_offset"
FRENO_FILE = ".freno_activo"


def _send(texto: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        json={"chat_id": TELEGRAM_CHAT_ID, "text": texto, "parse_mode": "HTML"},
        timeout=15
    )


def _cargar_dashboard() -> dict:
    return requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "dashboard"},
        timeout=25
    ).json()


def procesar_comando(cmd: str):
    cmd = cmd.strip().lower().split()[0]

    if cmd == "/banca":
        d = _cargar_dashboard()
        b = d.get("banca", {})
        e = d.get("exposicion", {})
        _send(
            f"💰 <b>ESTADO DE BANCA PICKGENIUS (COP)</b>\n\n"
            f"• Bóveda (40%): <b>${int(b.get('boveda40', 0)):,} COP</b>\n"
            f"• Rotación (60%): <b>${int(b.get('rotacion60', 0)):,} COP</b>\n"
            f"• Unidad 1u: <b>${int(b.get('unidad1u', 0)):,} COP</b>\n"
            f"• Cupo Libre: <b>${int(e.get('cupoLibre', 0)):,} COP</b>"
        )
    elif cmd == "/pendientes":
        d = _cargar_dashboard()
        pends = [x for x in d.get("recientes", []) if str(x.get("estado", "")).lower() == "pendiente"]
        if not pends:
            _send("✅ No tienes boletos pendientes ahora mismo.")
            return
        lineas = ["📋 <b>BOLETOS ABIERTOS (PENDIENTES)</b>\n"]
        for p in pends[:10]:
            lineas.append(f"• <b>{p.get('partido')}</b> | <code>{p.get('mercado')}</code> @ {p.get('cuota')} (${int(float(p.get('stake', 0) or 0)):,} COP)")
        _send("\n".join(lineas))
    elif cmd == "/top":
        if not os.path.exists("cuotas-24h.json"):
            _send("⚠️ No hay cuotas-24h.json disponible en este momento.")
            return
        with open("cuotas-24h.json", "r", encoding="utf-8") as f:
            evs = json.load(f).get("events", [])[:6]
        lineas = ["🔥 <b>TOP EVENTOS BETANO CO (PRÓXIMAS HORAS)</b>\n"]
        for ev in evs:
            lineas.append(f"• <b>{ev.get('name')}</b> ({ev.get('league', 'Tier-1')})")
        _send("\n".join(lineas))
    elif cmd == "/freno":
        if os.path.exists(FRENO_FILE):
            os.remove(FRENO_FILE)
            _send("🟢 <b>MODO FRENO DESACTIVADO</b> — El bot vuelve a enviar alertas normales.")
        else:
            with open(FRENO_FILE, "w", encoding="utf-8") as f:
                f.write("1")
            _send("🛑 <b>MODO FRENO ACTIVADO</b> — Alertas pausadas hasta que envíes /freno de nuevo.")


def revisar_comandos_telegram():
    if not TELEGRAM_BOT_TOKEN:
        return
    offset = 0
    if os.path.exists(OFFSET_FILE):
        try:
            offset = int(open(OFFSET_FILE, "r", encoding="utf-8").read().strip())
        except ValueError:
            offset = 0

    r = requests.get(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates",
        params={"offset": offset, "timeout": 5},
        timeout=15
    ).json()

    procesados = 0
    for upd in r.get("result", []):
        offset = max(offset, int(upd["update_id"]) + 1)
        msg = upd.get("message") or {}
        chat_id = str(msg.get("chat", {}).get("id", ""))
        texto = str(msg.get("text", "")).strip()
        if chat_id == TELEGRAM_CHAT_ID and texto.startswith("/"):
            procesar_comando(texto)
            procesados += 1

    with open(OFFSET_FILE, "w", encoding="utf-8") as f:
        f.write(str(offset))
    print(f"Centro de Mando TG OK | Comandos procesados: {procesados}")


if __name__ == "__main__":
    revisar_comandos_telegram()
