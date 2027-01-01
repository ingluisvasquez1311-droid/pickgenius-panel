"""Consulta rápida del estado cuantitativo PickGenius (/quant) para Telegram."""
import os
import json
import requests
from pathlib import Path

STATS_PATH = Path("docs/stats.json")
ROI_PATH = Path("data/resumen_roi.json")
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def formatear_estado() -> str:
    if not STATS_PATH.exists():
        return "⚠️ Aún no existe docs/stats.json. Ejecuta sync_quant_sheets.py primero."
    d = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    modo = str(d.get("cb_modo", "NORMAL")).upper()
    icono = "🟢" if modo == "NORMAL" else ("🟡" if modo == "DEFENSA" else "🔴")

    msg = (
        f"⚡ <b>ESTADO QUANT — PICKGENIUS</b>\n"
        f"{icono} Modo: <b>{modo}</b> (Stake {d.get('cb_multiplicador', 1.0)}x)\n"
        f"📝 {d.get('cb_motivo', 'Operación normal')}\n\n"
        f"💰 Banca Total: <b>${round(float(d.get('banca_total', 0))):,} COP</b>\n"
        f"🔒 Bóveda (40%): ${round(float(d.get('boveda_40', 0))):,} COP\n"
        f"⚡ Rotación (60%): ${round(float(d.get('rotacion_60', 0))):,} COP\n"
        f"🛡️ Tope Diario: ${round(float(d.get('tope_exposicion_cop', 0))):,} COP\n\n"
        f"📈 CLV Promedio: <b>{float(d.get('clv_promedio_pct', 0)):+.2f}%</b> ({d.get('clv_total', 0)} picks)\n"
        f"🎯 Backtest WR: {float(d.get('bt_win_rate_pct', 0)):.1f}% | ROI: {float(d.get('bt_roi_pct', 0)):+.2f}%"
    )

    if ROI_PATH.exists():
        try:
            r = json.loads(ROI_PATH.read_text(encoding="utf-8"))
            if r.get("total_picks", 0) > 0:
                msg += (
                    f"\n\n📊 <b>Auditoría Real:</b> {r['ganados']}G-{r['perdidos']}P (⏳{r['pendientes']})\n"
                    f"💵 Neto: <b>{r['beneficio_neto']:+.2f}u</b> | ROI: <b>{r['roi_global_pct']:+.2f}%</b>"
                )
        except Exception:
            pass
    return msg


def enviar_telegram(texto: str) -> None:
    if not BOT_TOKEN or not CHAT_ID:
        print(texto)
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    r = requests.post(url, json={"chat_id": CHAT_ID, "text": texto, "parse_mode": "HTML"}, timeout=20)
    print(f"[quant_status] HTTP {r.status_code}")


if __name__ == "__main__":
    enviar_telegram(formatear_estado())
