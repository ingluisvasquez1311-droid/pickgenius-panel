"""
Reporte Semanal PickGenius (Betano Colombia - COP)
Lee Boletos_Auditados (o caché local) y envía resumen a Telegram.
"""
import os
import json
import requests
from collections import defaultdict
from pathlib import Path

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
def _obtener_banca_real() -> float:
    for ruta in (Path("data/auditoria_acierto.json"), Path("bot/cache_sheets.json")):
        if ruta.exists():
            try:
                d = json.loads(ruta.read_text(encoding="utf-8"))
                val = d.get("banca_total") or (d.get("data", {}) if isinstance(d.get("data"), dict) else {}).get("banca_total")
                if val and float(val) > 0:
                    return float(val)
            except Exception:
                pass
    return float(os.getenv("BANCA_TOTAL_COP", "82345"))

BANCA_TOTAL = _obtener_banca_real()

try:
    from bot.risk_guard import calcular_banca
except Exception:
    from risk_guard import calcular_banca

def cargar_boletos():
    cache_path = Path("bot/cache_sheets.json")
    if cache_path.exists():
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        for k in ("boletos_auditados", "get_boletos", "sheets_default"):
            bloque = data.get(k, {}).get("data")
            if isinstance(bloque, list):
                return bloque
            if isinstance(bloque, dict) and isinstance(bloque.get("rows"), list):
                return bloque["rows"]
    return []

def generar_resumen(boletos: list) -> str:
    banca = calcular_banca(BANCA_TOTAL)
    total = ganados = perdidos = pendientes = 0
    stake_total = 0.0
    pnl_total = 0.0
    por_liga = defaultdict(lambda: {"pnl": 0.0, "stake": 0.0, "g": 0, "p": 0})

    for b in boletos:
        if not isinstance(b, dict):
            continue
        estado = str(b.get("estado", b.get("resultado", ""))).strip().lower()
        stake = float(b.get("stake", 0) or 0)
        pnl = float(b.get("ganancia_neta", b.get("pnl", 0)) or 0)
        liga = str(b.get("liga", b.get("deporte", "Otras"))).strip() or "Otras"

        if "pendiente" in estado:
            pendientes += 1
            continue
        if "ganad" in estado:
            ganados += 1
            total += 1
            por_liga[liga]["g"] += 1
        elif "perdid" in estado:
            perdidos += 1
            total += 1
            por_liga[liga]["p"] += 1
        else:
            continue

        stake_total += stake
        pnl_total += pnl
        por_liga[liga]["stake"] += stake
        por_liga[liga]["pnl"] += pnl

    win_rate = (ganados / total * 100.0) if total else 0.0
    roi = (pnl_total / stake_total * 100.0) if stake_total else 0.0

    mejor = max(por_liga.items(), key=lambda x: x[1]["pnl"], default=(None, {"pnl": 0}))
    peor = min(por_liga.items(), key=lambda x: x[1]["pnl"], default=(None, {"pnl": 0}))

    msg = [
        "📊 <b>RESUMEN SEMANAL — PICKGENIUS</b>",
        f"💰 Banca Total: <b>${banca['banca_total']:,} COP</b>",
        f"🔒 Bóveda (40%): ${banca['boveda_40']:,} COP",
        f"⚡ Rotación (60%): ${banca['rotacion_60']:,} COP",
        f"🛡️ Tope Diario (45% rot.): ${banca['tope_exposicion_cop']:,} COP",
        "",
        f"🎟️ Resueltos: <b>{total}</b> (✅ {ganados} / ❌ {perdidos} / ⏳ {pendientes})",
        f"🎯 Win Rate: <b>{win_rate:.1f}%</b> | ROI: <b>{roi:+.1f}%</b>",
        f"💵 PnL Neto: <b>${pnl_total:+,.0f} COP</b>",
    ]
    if mejor[0]:
        msg.append(f"🏆 Mejor liga: {mejor[0]} (${mejor[1]['pnl']:+,.0f} COP)")
    if peor[0] and peor[0] != mejor[0]:
        msg.append(f"⚠️ Peor liga: {peor[0]} (${peor[1]['pnl']:+,.0f} COP)")
    return "\n".join(msg)

def enviar_telegram(texto: str):
    if not BOT_TOKEN or not CHAT_ID:
        print(texto)
        print("[WeeklyReport] Sin TELEGRAM_BOT_TOKEN/CHAT_ID; solo impreso en consola.")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    r = requests.post(url, json={"chat_id": CHAT_ID, "text": texto, "parse_mode": "HTML"}, timeout=20)
    print(f"[WeeklyReport] Telegram status: {r.status_code}")

if __name__ == "__main__":
    texto = generar_resumen(cargar_boletos())
    enviar_telegram(texto)
