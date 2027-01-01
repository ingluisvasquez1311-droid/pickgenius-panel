"""
Blindaje de riesgo PickGenius:
1. Filtro de correlación: bloquea boletos opuestos o sobreexpuestos en el mismo partido.
2. Freno de línea (Sharp Guard): pausa un pick si la cuota cayó o subió bruscamente.
"""
import re

def _clave_partido(partido: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(partido or "").lower())

def _direccion_mercado(mercado: str) -> str:
    m = str(mercado or "").lower()
    if any(k in m for k in ("más de", "mas de", "over", "1+", "+")):
        return "OVER"
    if any(k in m for k in ("menos de", "under")):
        return "UNDER"
    if any(k in m for k in ("local", "home", "1x")):
        return "LOCAL"
    if any(k in m for k in ("visitante", "away", "x2")):
        return "VISITANTE"
    return "OTRO"

def filtrar_correlacion(candidatos: list[dict], max_por_partido: int = 2) -> tuple[list[dict], list[dict]]:
    """Separa candidatos aprobados y bloqueados por choque o exceso en el mismo juego."""
    aprobados, bloqueados = [], []
    por_juego: dict[str, list[str]] = {}

    for c in candidatos:
        clave = _clave_partido(c.get("partido") or c.get("id"))
        dir_actual = _direccion_mercado(c.get("mercado", ""))
        previos = por_juego.get(clave, [])

        # Bloquear direcciones opuestas en el mismo partido
        choque = (
            (dir_actual == "OVER" and "UNDER" in previos)
            or (dir_actual == "UNDER" and "OVER" in previos)
            or (dir_actual == "LOCAL" and "VISITANTE" in previos)
            or (dir_actual == "VISITANTE" and "LOCAL" in previos)
        )
        if choque:
            bloqueados.append({**c, "motivo_bloqueo": "Correlación opuesta en el mismo partido"})
        elif len(previos) >= max_por_partido:
            bloqueados.append({**c, "motivo_bloqueo": f"Tope de {max_por_partido} picks por partido"})
        else:
            por_juego.setdefault(clave, []).append(dir_actual)
            aprobados.append(c)

    return aprobados, bloqueados

def verificar_movimiento_linea(cuota_apertura: float, cuota_actual: float, umbral_pct: float = 8.0) -> tuple[bool, str]:
    """Pausa el pick si la cuota se movió >= umbral_pct% (dinero profesional / noticia)."""
    if not cuota_apertura or cuota_apertura <= 1.0 or not cuota_actual:
        return (True, "OK")
    delta_pct = ((cuota_actual - cuota_apertura) / cuota_apertura) * 100.0
    if abs(delta_pct) >= umbral_pct:
        sentido = "subió" if delta_pct > 0 else "cayó"
        return (False, f"PAUSA SHARP: cuota {sentido} {abs(delta_pct):.1f}% ({cuota_apertura:.2f} -> {cuota_actual:.2f})")
    return (True, "OK")

if __name__ == "__main__":
    muestra = [
        {"partido": "Lakers vs Nuggets", "mercado": "Total Más de 224.5", "cuota": 1.90},
        {"partido": "Lakers vs Nuggets", "mercado": "Total Menos de 226.5", "cuota": 1.85},
        {"partido": "Bruins vs Blackhawks", "mercado": "Goles Más de 5.5", "cuota": 1.95},
    ]
    ok, bloq = filtrar_correlacion(muestra)
    print(f"Aprobados: {len(ok)} | Bloqueados: {len(bloq)} -> {[b['motivo_bloqueo'] for b in bloq]}")
    print("Freno línea:", verificar_movimiento_linea(2.10, 1.88, umbral_pct=8.0))
