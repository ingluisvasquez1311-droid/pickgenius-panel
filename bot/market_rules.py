"""
Reglas duras de mercado PickGenius (Betano Colombia - COP)
Filtro rápido en Python: el valor (EV+) manda sobre el mercado.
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

    # 3. Regla estricta NHL: solo Goles totales o Goles por equipo (prohibido props de jugadores y tiros)
    if "nhl" in dep or "hockey" in dep:
        if any(k in mer for k in ("tiros", "shots", "sog", "portería", "porteria")):
            return (False, "NHL bloqueado: prohibido tiros a portería")
        if re.search(r"puntos?\s*1\+|1\+\s*puntos?|points?\s*1\+|over\s*0\.5\s*points?|asistencia|jugador|player|anotador|scorer", mer):
            return (False, f"NHL bloqueado: prohibido props de jugadores ({mercado})")
        if not re.search(r"gol|goals|total", mer):
            return (False, f"NHL bloqueado: solo goles totales o por equipo (recibido: {mercado})")

    # 4. Fútbol y NBA: libertad total por EV+ (remates, córners, tarjetas, puntos, rebotes, asistencias, triples)
    return (True, "OK")

if __name__ == "__main__":
    pruebas = [
        ("NHL", "Tiros a portería Más de 2.5", 1.80, "Oilers vs Flames"),
        ("NHL", "Connor McDavid Puntos 1+", 1.55, "Oilers vs Flames"),
        ("NHL", "Total de goles Menos de 6.5", 1.78, "Oilers vs Flames"),
        ("Fútbol", "Menos de 4.5 tarjetas", 1.85, "Arsenal vs Aston Villa"),
        ("Fútbol", "Más de 2.5 goles", 1.85, "A vs B + C vs D"),
        ("NBA", "Nikola Jokic Rebotes 11.5+", 1.88, "Lakers vs Nuggets"),
    ]
    for d, m, c, e in pruebas:
        print(d, "|", m, "->", validar_pick(d, m, c, e))
