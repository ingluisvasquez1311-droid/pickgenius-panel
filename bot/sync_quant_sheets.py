"""
Sincronizador Cuantitativo hacia Google Sheets (pestaña Quant_Dashboard)
Reutiliza APPS_SCRIPT_WEBHOOK con reintentos automáticos.
"""
import os
import sys
import time
import json
import requests
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from risk_guard import calcular_banca
from circuit_breaker import evaluar_circuit_breaker
from clv_tracker import resumen_clv
from backtest import simular_estrategia

WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
BANCA_TOTAL = float(os.getenv("BANCA_TOTAL_COP", "46918"))
PNL_DIARIO = float(os.getenv("PNL_DIARIO_COP", "0"))
PNL_SEMANAL = float(os.getenv("PNL_SEMANAL_COP", "0"))

def construir_payload() -> dict:
    banca = calcular_banca(BANCA_TOTAL)
    cb = evaluar_circuit_breaker(PNL_DIARIO, PNL_SEMANAL, banca["rotacion_60"])
    clv = resumen_clv()

    boletos = []
    cache_path = Path("bot/cache_sheets.json")
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
            for k in ("boletos_auditados", "get_boletos", "sheets_default"):
                bloque = cache.get(k, {}).get("data")
                if isinstance(bloque, list):
                    boletos = bloque
                    break
                if isinstance(bloque, dict) and isinstance(bloque.get("rows"), list):
                    boletos = bloque["rows"]
                    break
        except Exception:
            pass

    bt = simular_estrategia(boletos, banca_inicial=BANCA_TOTAL) if boletos else {
        "win_rate_pct": 0.0, "roi_pct": 0.0, "max_drawdown_pct": 0.0
    }

    return {
        "action": "sync_quant",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "banca_total": banca["banca_total"],
        "boveda_40": banca["boveda_40"],
        "rotacion_60": banca["rotacion_60"],
        "tope_exposicion_cop": banca["tope_exposicion_cop"],
        "cb_modo": cb["modo"],
        "cb_multiplicador": cb["multiplicador_stake"],
        "cb_motivo": cb["motivo"],
        "clv_total": clv["total"],
        "clv_promedio_pct": clv["clv_promedio_pct"],
        "bt_win_rate_pct": bt["win_rate_pct"],
        "bt_roi_pct": bt["roi_pct"],
        "bt_max_drawdown_pct": bt["max_drawdown_pct"],
    }

def enviar_a_sheets(payload: dict) -> None:
    if not WEBHOOK or not WEBHOOK.startswith("http"):
        print("[sync_quant] Falta una URL válida en APPS_SCRIPT_WEBHOOK. Payload generado:")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    for i in range(1, 4):
        try:
            r = requests.post(WEBHOOK, json=payload, timeout=90)
            print(f"[sync_quant] HTTP {r.status_code}: {r.text[:200]}")
            return
        except requests.RequestException as e:
            print(f"[sync_quant] Intento {i}/3 falló: {e}")
            if i == 3:
                raise
            time.sleep(5)


def exportar_stats_web(payload: dict) -> None:
    out_dir = Path("docs")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "stats.json"
    history = []
    if out_file.exists():
        try:
            prev = json.loads(out_file.read_text(encoding="utf-8"))
            if isinstance(prev.get("history"), list):
                history = prev["history"]
        except Exception:
            pass
    punto = {
        "t": payload.get("timestamp"),
        "banca": payload.get("banca_total", 0),
        "modo": payload.get("cb_modo", "NORMAL"),
    }
    if not history or history[-1].get("t") != punto["t"]:
        history.append(punto)
    payload_web = dict(payload)
    payload_web["history"] = history[-60:]
    out_file.write_text(json.dumps(payload_web, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[sync_quant] Exportado {out_file} para Vercel ({len(payload_web['history'])} puntos)")

if __name__ == "__main__":
    _pl = construir_payload()
    exportar_stats_web(_pl)
    enviar_a_sheets(_pl)
    raise SystemExit(0)

if False:
    enviar_a_sheets(construir_payload())
