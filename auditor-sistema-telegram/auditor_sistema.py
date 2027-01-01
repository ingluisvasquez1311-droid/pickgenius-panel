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


def cargar_picks_sheets() -> List[Pick]:
    creds_path = os.environ["GOOGLE_CREDENTIALS_JSON"]
    sheet_id = os.environ["SHEET_ID"]
    sheet_name = os.getenv("SHEET_NAME", "Picks")

    scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    creds = Credentials.from_service_account_file(creds_path, scopes=scopes)
    client = gspread.authorize(creds)
    ws = client.open_by_key(sheet_id).worksheet(sheet_name)
    filas = ws.get_all_values()[1:]  # omite encabezados

    picks: List[Pick] = []
    for fila in filas:
        if len(fila) < 7:
            continue
        deporte, partido, mercado, seleccion, c_ini, c_act, estado = fila[:7]
        url = fila[7].strip() if len(fila) > 7 and fila[7].strip() else "https://www.betano.com.co/"

        if not partido.strip() or not seleccion.strip():
            continue
        if estado.strip().upper() not in ("AUDITADO", "APROBADO"):
            continue
        if not any(m in mercado.strip().upper() for m in MERCADOS_PERMITIDOS):
            continue

        try:
            ini_val = float(str(c_ini).replace(",", ".").strip() or 0)
            act_val = float(str(c_act).replace(",", ".").strip() or 0)
        except ValueError:
            ini_val, act_val = 0.0, 0.0

        picks.append(
            Pick(
                deporte=deporte.strip() or "General",
                partido=partido.strip(),
                mercado=mercado.strip(),
                seleccion=seleccion.strip(),
                cuota_ini=ini_val,
                cuota_act=act_val,
                estado=estado.strip().upper(),
                url=url,
            )
        )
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
