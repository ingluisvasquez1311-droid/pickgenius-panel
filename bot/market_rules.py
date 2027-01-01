CUOTA_MIN, CUOTA_MAX, MAX_PATAS_COMBINADA = 1.45, 3.20, 1

VALOR_EXTRA = (
    "asiático", "asiatico", "asian", "sin empate", "dnb",
    "mitad", "descanso", "half", "1h", "2h", "cuarto", "quarter", "1q", "2q", "3q", "4q",
    "inning", "entrada", "f5", "carrera a", "race to", "primero en", "first to",
)

def validar_pick(deporte: str, mercado: str, cuota: float, evento: str = "") -> tuple:
    dep = str(deporte or "").strip().lower()
    mer = str(mercado or "").strip().lower()
    evt = str(evento or "").strip()

    if cuota < CUOTA_MIN or cuota > CUOTA_MAX:
        return (False, f"Cuota fuera de rango ({cuota:.2f})")

    patas = len([p for p in evt.split("+") if p.strip()])
    if patas > MAX_PATAS_COMBINADA:
        return (False, f"Combinada rechazada: {patas} selecciones")

    if "nhl" in dep or "hockey" in dep:
        return (True, "OK")

    if any(k in dep for k in ("beisbol", "béisbol", "mlb")):
        ok_mlb = ("ganador", "moneyline", "carrera", "run", "hándicap", "handicap", "total", "más de", "menos de", "margen", "equipo") + VALOR_EXTRA
        return (True, "OK") if any(k in mer for k in ok_mlb) else (False, f"Béisbol bloqueado: {mercado}")

    if any(k in dep for k in ("esport", "e-sport", "lol", "cs2", "csgo", "valorant", "dota")):
        ok_esp = ("ganador", "mapa", "map", "hándicap", "handicap", "total", "más de", "menos de", "margen", "ronda", "kill", "baja") + VALOR_EXTRA
        return (True, "OK") if any(k in mer for k in ok_esp) else (False, f"eSports bloqueado: {mercado}")

    return (True, "OK")
