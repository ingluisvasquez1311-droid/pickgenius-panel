import re

CUOTA_MIN, CUOTA_MAX, MAX_PATAS_COMBINADA = 1.45, 3.20, 1

def validar_pick(deporte: str, mercado: str, cuota: float, evento: str = "") -> tuple:
    dep, mer, evt = str(deporte or "").strip().lower(), str(mercado or "").strip().lower(), str(evento or "").strip()
    if cuota < CUOTA_MIN or cuota > CUOTA_MAX:
        return (False, f"Cuota fuera de rango ({cuota:.2f})")
    patas = len([p for p in evt.split("+") if p.strip()])
    if patas > MAX_PATAS_COMBINADA:
        return (False, f"Combinada rechazada: {patas} selecciones")
    if "nhl" in dep or "hockey" in dep:
        if any(k in mer for k in ("tiros", "shots", "sog", "portería", "porteria")):
            return (False, "NHL bloqueado: prohibido tiros a portería")
        ok_pts = bool(re.search(r"puntos?\s*1\+|1\+\s*puntos?|points?\s*1\+|over\s*0\.5\s*points?|m[aá]s\s*de\s*0\.5\s*puntos?", mer))
        ok_gol = bool(re.search(r"gol|goals|total", mer))
        return (True, "OK") if (ok_pts or ok_gol) else (False, f"NHL bloqueado: {mercado}")
    if any(k in dep for k in ("beisbol", "béisbol", "mlb")):
        ok = any(k in mer for k in ("ganador", "moneyline", "carrera", "run", "hándicap", "handicap", "total", "más de", "menos de", "margen", "equipo"))
        return (True, "OK") if ok else (False, f"Béisbol bloqueado: {mercado}")
    if any(k in dep for k in ("esport", "e-sport", "lol", "cs2", "csgo", "valorant", "dota")):
        ok = any(k in mer for k in ("ganador", "mapa", "map", "hándicap", "handicap", "total", "más de", "menos de", "margen", "ronda", "kill", "baja"))
        return (True, "OK") if ok else (False, f"eSports bloqueado: {mercado}")
    return (True, "OK")
