"""
Reglas duras de mercado PickGenius (Betano Colombia - COP)
Multifunción: Fútbol (primarias y secundarias), NBA, NHL, Béisbol, eSports y Tenis.
"""
import re

CUOTA_MIN = 1.45
CUOTA_MAX = 3.20
MAX_PATAS_COMBINADA = 1  # Estrictamente apuestas simples


def validar_pick(deporte: str, mercado: str, cuota: float, evento: str = "") -> tuple:
    dep = str(deporte or "").strip().lower()
    mer = str(mercado or "").strip().lower()
    evt = str(evento or "").strip()

    # 1. Rango de cuotas seguro
    if cuota < CUOTA_MIN or cuota > CUOTA_MAX:
        return (False, f"Cuota fuera de rango ({cuota:.2f}; permitido {CUOTA_MIN}-{CUOTA_MAX})")

    # 2. Prohibido combinadas (solo boletos simples)
    patas = len([p for p in evt.split("+") if p.strip()])
    if patas > MAX_PATAS_COMBINADA:
        return (False, f"Combinada rechazada: {patas} selecciones (solo simples)")

    # 3. Regla estricta NHL: Puntos 1+ o Goles totales (prohibido tiros a portería)
    if "nhl" in dep or "hockey" in dep:
        if any(k in mer for k in ("tiros", "shots", "sog", "portería", "porteria")):
            return (False, "NHL bloqueado: prohibido tiros a portería")
        es_puntos_1_mas = bool(re.search(r"puntos?\s*1\+|1\+\s*puntos?|points?\s*1\+|over\s*0\.5\s*points?|m[aá]s\s*de\s*0\.5\s*puntos?", mer))
        es_goles = bool(re.search(r"gol|goals|total", mer))
        if not (es_puntos_1_mas or es_goles):
            return (False, f"NHL bloqueado: solo Puntos 1+ o goles totales (recibido: {mercado})")
        return (True, "OK")

    # 4. Béisbol: Ganador, Línea de carreras, Totales y Totales por equipo / Margen
    if "beisbol" in dep or "béisbol" in dep or "mlb" in dep:
        permitidos_mlb = ("ganador", "moneyline", "carrera", "run", "hándicap", "handicap", "total", "más de", "menos de", "margen", "equipo")
        if any(k in mer for k in permitidos_mlb):
            return (True, "OK")
        return (False, f"Béisbol bloqueado: mercado fuera de regla ({mercado})")

    # 5. eSports: Ganador, Hándicap de mapas, Totales de mapas, Margen y Totales por equipo
    if "esport" in dep or "e-sport" in dep or any(g in dep for g in ("lol", "cs2", "csgo", "valorant", "dota")):
        permitidos_esports = ("ganador", "mapa", "map", "hándicap", "handicap", "total", "más de", "menos de", "margen", "ronda", "kill", "baja")
        if any(k in mer for k in permitidos_esports):
            return (True, "OK")
        return (False, f"eSports bloqueado: mercado fuera de regla ({mercado})")

    # 6. Fútbol (primarias/secundarias), NBA y Tenis: libertad total por EV+
    return (True, "OK")


if __name__ == "__main__":
    pruebas = [
        ("NHL", "Tiros a portería Más de 2.5", 1.80, "Oilers vs Flames"),
        ("NHL", "Connor McDavid Puntos 1+", 1.55, "Oilers vs Flames"),
        ("Béisbol", "Línea de carreras -1.5", 1.95, "Yankees vs Red Sox"),
        ("eSports", "Hándicap de mapas -1.5", 1.85, "T1 vs Gen.G"),
        ("Fútbol", "Totales por equipo Más de 1.5", 1.90, "Leeds vs Everton"),
        ("NBA", "Nikola Jokic Rebotes 11.5+", 1.88, "Lakers vs Nuggets"),
    ]
    for d, m, c, e in pruebas:
        print(d, "|", m, "->", validar_pick(d, m, c, e))
