import re
from datetime import datetime, timedelta, timezone
import unicodedata
import math
import os
from dataclasses import dataclass
from typing import List
import gspread
import requests
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials

MERCADOS_PERMITIDOS = (
    "GOLES",
    "CORNERS",
    "ESQUINAS",
    "REMATES",
    "TIROS",
    "OVER",
    "UNDER",
)


@dataclass
class Pick:
    deporte: str
    partido: str
    mercado: str
    seleccion: str
    cuota_ini: float
    cuota_act: float
    estado: str
    url: str

    @property
    def alerta_cuota(self) -> str:
        if self.cuota_ini <= 0 or self.cuota_act <= 0:
            return "SIN_DATO"
        ratio = self.cuota_act / self.cuota_ini
        umbral_caida = float(os.getenv("UMBRAL_CAIDA_RATIO", "0.72"))
        umbral_pico = float(os.getenv("UMBRAL_PICO_RATIO", "1.80"))
        if ratio <= umbral_caida:
            return f"CAIDA ({self.cuota_ini:.2f} -> {self.cuota_act:.2f})"
        if ratio >= umbral_pico:
            return f"DISPARO ({self.cuota_ini:.2f} -> {self.cuota_act:.2f})"
        return f"ESTABLE ({self.cuota_ini:.2f} -> {self.cuota_act:.2f})"


def _norm(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "")) if unicodedata.category(c) != "Mn").strip().upper()
def _to_float(v):
    s = str(v or "").strip().replace(",", ".")
    return float(s) if s else 0.0
def _es_hoy_o_futuro(texto_fecha: str) -> bool:
    s = str(texto_fecha or "").strip()
    if not s:
        return True
    hoy_cot = datetime.now(timezone(timedelta(hours=-5))).date()
    m1 = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m1:
        y, mo, d = map(int, m1.groups())
        return datetime(y, mo, d).date() >= hoy_cot
    m2 = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m2:
        d, mo, y = map(int, m2.groups())
        return datetime(y, mo, d).date() >= hoy_cot
    return True
def cargar_picks_sheets() -> list[Pick]:
    creds = Credentials.from_service_account_file(os.environ["GOOGLE_CREDENTIALS_JSON"].strip(), scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    ws = gspread.authorize(creds).open_by_key(os.environ["SHEET_ID"].strip()).worksheet(os.environ.get("SHEET_NAME", "Boletos_IA_24h").strip())
    filas = ws.get_all_values()
    idx = next((i for i, r in enumerate(filas) if "Partido" in r), None)
    if idx is None: return []
    hdr = [h.strip() for h in filas[idx]]
    col_fecha = next((h for h in hdr if any(k in _norm(h) for k in ("FECHA", "DATE", "TIMESTAMP"))), None)
    picks = []
    for fila in reversed(filas[idx + 1:]):
        row = {hdr[i]: (fila[i].strip() if i < len(fila) else "") for i in range(len(hdr))}
        partido = row.get("Partido", "")
        if not partido: continue
        if col_fecha and not _es_hoy_o_futuro(row.get(col_fecha, "")): continue
        es_ia = "Seleccion_Mercado" in row
        deporte = row.get("Deporte_Liga") or row.get("Liga") or "General"
        mercado = row.get("Tipo", "Mercado") if es_ia else row.get("Mercado", "")
        seleccion = row.get("Seleccion_Mercado", "") if es_ia else row.get("Mercado", "")
        estado = row.get("Decision_Operativa", "") if es_ia else row.get("Estado", "")
        c_ini = row.get("Cuota_Ref", "") if es_ia else row.get("Cuota", "")
        c_act = row.get("Cuota_Cierre", "") or c_ini
        en = _norm(estado)
        if (es_ia and "DESCART" in en) or (not es_ia and en not in ("PENDIENTE", "AUDITADO", "APROBADO")): continue
        if not any(_norm(m) in _norm(f"{mercado} {seleccion}") for m in MERCADOS_PERMITIDOS): continue
        try:
            vi = _to_float(c_ini)
            va = _to_float(c_act) or vi
        except ValueError: continue
        if vi <= 1.0: continue
        picks.append(Pick(deporte=deporte, partido=partido, mercado=mercado, seleccion=seleccion, cuota_ini=vi, cuota_act=va, estado=estado or "PENDIENTE", url="https://www.betano.com.co/"))
    return picks


def _to_float(v):
    s = str(v or "").strip().replace(",", ".")
    return float(s) if s else 0.0
def cargar_picks_sheets() -> list[Pick]:
    creds = Credentials.from_service_account_file(os.environ["GOOGLE_CREDENTIALS_JSON"].strip(), scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    ws = gspread.authorize(creds).open_by_key(os.environ["SHEET_ID"].strip()).worksheet(os.environ.get("SHEET_NAME", "Boletos_IA_24h").strip())
    filas = ws.get_all_values()
    idx = next((i for i, r in enumerate(filas) if "Partido" in r), None)
    if idx is None: return []
    hdr = [h.strip() for h in filas[idx]]
    picks = []
    for fila in filas[idx + 1:]:
        row = {hdr[i]: (fila[i].strip() if i < len(fila) else "") for i in range(len(hdr))}
        partido = row.get("Partido", "")
        if not partido: continue
        es_ia = "Seleccion_Mercado" in row
        deporte = row.get("Deporte_Liga") or row.get("Liga") or "General"
        mercado = row.get("Tipo", "Mercado") if es_ia else row.get("Mercado", "")
        seleccion = row.get("Seleccion_Mercado", "") if es_ia else row.get("Mercado", "")
        estado = row.get("Decision_Operativa", "") if es_ia else row.get("Estado", "")
        c_ini = row.get("Cuota_Ref", "") if es_ia else row.get("Cuota", "")
        c_act = row.get("Cuota_Cierre", "") or c_ini
        en = _norm(estado)
        if (es_ia and "DESCART" in en) or (not es_ia and en not in ("PENDIENTE", "AUDITADO", "APROBADO")): continue
        if not any(_norm(m) in _norm(f"{mercado} {seleccion}") for m in MERCADOS_PERMITIDOS): continue
        try:
            vi = _to_float(c_ini)
            va = _to_float(c_act) or vi
        except ValueError: continue
        if vi <= 1.0: continue
        picks.append(Pick(deporte=deporte, partido=partido, mercado=mercado, seleccion=seleccion, cuota_ini=vi, cuota_act=va, estado=estado or "PENDIENTE", url="https://www.betano.com.co/"))
    return picks


def construir_bloque_y_mensaje(picks: List[Pick]) -> str:
    max_picks = int(os.getenv("MAX_PICKS_BLOQUE", "6"))
    system_size_cfg = int(os.getenv("SYSTEM_SIZE", "4"))
    stake_base = int(os.getenv("STAKE_BASE_COP", "2000"))
    divisor = int(os.getenv("DIVISOR_CUENTA", "4"))

    bloque = picks[:max_picks]
    n = len(bloque)
    k = min(system_size_cfg, n)
    combinaciones = math.comb(n, k) if n >= k else 1
    total_sistema = combinaciones * stake_base
    stake_tramo = round(total_sistema / max(divisor, 1))

    lineas = [
        "BLOQUE AUDITADO - MODO SISTEMA",
        f"Picks: {n} | Sistema: {k} de {n} ({combinaciones} comb.)",
        f"Base/comb.: ${stake_base:,} COP | Total: ${total_sistema:,} COP",
        f"Tramo (/{divisor}): ${stake_tramo:,} COP c/u",
        "--------------------",
    ]
    for i, p in enumerate(bloque, start=1):
        lineas.append(f"{i}. [{p.deporte}] {p.partido}")
        lineas.append(f"   {p.mercado}: {p.seleccion} | {p.alerta_cuota}")
        lineas.append(f"   Ref: {p.url}")
    return "\n".join(lineas)


def enviar_telegram(texto: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": texto,
            "disable_web_page_preview": True,
        },
        timeout=20,
    )
    resp.raise_for_status()


def main() -> None:
    load_dotenv("config.env")
    picks = cargar_picks_sheets()
    if not picks:
        enviar_telegram("Sin picks AUDITADO/APROBADO en los mercados configurados.")
        print("Sin picks validos.")
        return
    mensaje = construir_bloque_y_mensaje(picks)
    enviar_telegram(mensaje)
    print("Bloque enviado a Telegram correctamente.")


if __name__ == "__main__":
    main()
