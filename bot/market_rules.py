import re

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

    # NHL: solo Puntos 1+ o goles totales (prohibido tiros a portería)
    if "nhl" in dep or "hockey" in dep:
        if any(k in mer for k in ("tiros", "shots", "sog", "portería", "porteria")):
            return (False, "NHL bloqueado: prohibido tiros a portería")
        ok_pts = bool(re.search(r"puntos?\s*1\+|1\+\s*puntos?|points?\s*1\+|over\s*0\.5\s*points?|m[aá]s\s*de\s*0\.5\s*puntos?", mer))
        ok_gol = bool(re.search(r"gol|goals|total", mer))
        return (True, "OK") if (ok_pts or ok_gol) else (False, f"NHL bloqueado: {mercado}")

    # Béisbol: principales + F5/entradas + líneas asiáticas + carrera a X
    if any(k in dep for k in ("beisbol", "béisbol", "mlb")):
        ok_mlb = ("ganador", "moneyline", "carrera", "run", "hándicap", "handicap", "total", "más de", "menos de", "margen", "equipo") + VALOR_EXTRA
        return (True, "OK") if any(k in mer for k in ok_mlb) else (False, f"Béisbol bloqueado: {mercado}")

    # eSports: principales + mapas/rondas + carrera a X kills/rondas
    if any(k in dep for k in ("esport", "e-sport", "lol", "cs2", "csgo", "valorant", "dota")):
        ok_esp = ("ganador", "mapa", "map", "hándicap", "handicap", "total", "más de", "menos de", "margen", "ronda", "kill", "baja") + VALOR_EXTRA
        return (True, "OK") if any(k in mer for k in ok_esp) else (False, f"eSports bloqueado: {mercado}")

    # Fútbol, NBA y Tenis: libertad total por EV+ (incluye mitades, cuartos, asiáticos y carrera a X)
    return (True, "OK")

if __name__ == "__main__":
    for d, m in [("Béisbol", "F5 Total carreras Más de 4.5"), ("NBA", "Carrera a 20 puntos"), ("Fútbol", "Hándicap Asiático -0.25 1ra Mitad"), ("NHL", "Tiros a portería Más de 2.5")]:
        print(d, "|", m, "->", validar_pick(d, m, 1.85, "A vs B"))
