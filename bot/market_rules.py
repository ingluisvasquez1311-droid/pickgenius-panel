"""
Reglas duras de mercado PickGenius (Betano Colombia - COP)
Filtro rápido en Python antes de enviar candidatos a IA o Telegram.
"""
import re

CUOTA_MIN = 1.35
CUOTA_MAX = 3.50
MAX_PATAS_COMBINADA = 2

def validar_pick(deporte: str, mercado: str, cuota: float, evento: str = "") -> tuple:
    dep = str(deporte or "").strip().lower()
    mer = str(mercado or "").strip().lower()
    evt = str(evento or "").strip()

    # 1. Rango de cuotas
    if cuota < CUOTA_MIN or cuota > CUOTA_MAX:
        return (False, f"Cuota fuera de rango ({cuota:.2f}; permitido {CUOTA_MIN}-{CUOTA_MAX})")

    # 2. Tope de selecciones en combinadas (separadas por '+')
    patas = len([p for p in evt.split("+") if p.strip()])
    if patas > MAX_PATAS_COMBINADA:
        return (False, f"Combinada rechazada: {patas} selecciones (máx. {MAX_PATAS_COMBINADA})")

    # 3. Regla estricta NHL: solo Puntos 1+ o Total de goles Más de 5.5 (prohibido tiros a portería)
    if "nhl" in dep or "hockey" in dep:
        if any(k in mer for k in ("tiros", "shots", "sog", "portería", "porteria")):
            return (False, "NHL bloqueado: prohibido tiros a portería")
        permitido_puntos = bool(re.search(r"puntos?\s*1\+|1\+\s*puntos?|points?\s*1\+|over\s*0\.5\s*points?", mer))
        permitido_goles = bool(re.search(r"(m[aá]s de|over)\s*5\.5.*gol|total.*5\.5", mer))
        if not (permitido_puntos or permitido_goles):
            return (False, f"NHL bloqueado: solo Puntos 1+ o Total goles Más de 5.5 (recibido: {mercado})")

    return (True, "OK")

if __name__ == "__main__":
    pruebas = [
        ("NHL", "Tiros a portería Más de 2.5", 1.80, "Oilers vs Flames"),
        ("NHL", "Connor McDavid Puntos 1+", 1.55, "Oilers vs Flames"),
        ("NHL", "Total de goles Más de 5.5", 1.78, "Oilers vs Flames"),
        ("Fútbol", "Más de 2.5 goles", 1.85, "A vs B + C vs D + E vs F"),
        ("NBA", "LeBron James Rebotes 6+", 1.72, "Lakers vs Nuggets"),
    ]
    for d, m, c, e in pruebas:
        print(d, "|", m, "->", validar_pick(d, m, c, e))
