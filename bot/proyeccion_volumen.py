"""
Módulo de Proyección Interna de Volumen (Remates y Córners) para Betano.
Cubre ligas donde Betano abre Mercados de Estadísticas aunque el JSON de BetPlay no los traiga.
"""

# Ligas habilitadas (Fase 1: Inglaterra. Ir agregando Bélgica, Grecia, Noruega aquí)
LIGAS_PROYECCION_BETANO = (
    "championship",
    "fa cup",
    "carabao cup",
    "efl cup",
    # "jupiler pro league",  # Bélgica (activar tras auditoría Betano)
    # "super league greece", # Grecia
    # "eliteserien",         # Noruega
)

# Promedios base por liga (fallback si un equipo aún no está en tu histórico local)
PROMEDIOS_LIGA_DEFAULT = {
    "championship": {"remates_favor": 13.2, "remates_contra": 12.8, "corners_favor": 5.3, "corners_contra": 5.1},
    "fa cup":       {"remates_favor": 13.8, "remates_contra": 13.0, "corners_favor": 5.5, "corners_contra": 5.2},
    "carabao cup":  {"remates_favor": 13.5, "remates_contra": 13.2, "corners_favor": 5.4, "corners_contra": 5.3},
    "efl cup":      {"remates_favor": 13.5, "remates_contra": 13.2, "corners_favor": 5.4, "corners_contra": 5.3},
}

# Base histórica interna editable (promedios últimos 10 partidos: a favor / en contra)
HISTORICO_EQUIPOS = {
    "swansea city":       {"remates_favor": 14.5, "remates_contra": 12.1, "corners_favor": 5.8, "corners_contra": 4.9},
    "preston north end":  {"remates_favor": 11.8, "remates_contra": 13.9, "corners_favor": 4.7, "corners_contra": 5.6},
    "leeds united":       {"remates_favor": 16.4, "remates_contra": 9.8,  "corners_favor": 6.8, "corners_contra": 3.9},
    "burnley":            {"remates_favor": 13.9, "remates_contra": 10.4, "corners_favor": 5.6, "corners_contra": 4.2},
    "sheffield united":   {"remates_favor": 14.2, "remates_contra": 11.0, "corners_favor": 5.9, "corners_contra": 4.5},
    "sunderland":         {"remates_favor": 14.8, "remates_contra": 11.5, "corners_favor": 6.1, "corners_contra": 4.6},
}


def es_liga_proyeccion_betano(liga: str) -> str:
    """Devuelve la clave de liga si aplica para proyección interna, o cadena vacía."""
    liga_norm = str(liga or "").strip().lower()
    for clave in LIGAS_PROYECCION_BETANO:
        if clave in liga_norm:
            return clave
    return ""


def _separar_equipos(partido: str) -> tuple[str, str]:
    """Extrae (local, visita) de cadenas tipo 'Swansea City vs Preston North End'."""
    texto = str(partido or "").strip().lower()
    for sep in (" vs ", " v ", " - "):
        if sep in texto:
            partes = texto.split(sep, 1)
            return partes[0].strip(), partes[1].strip()
    return texto, ""


def _obtener_perfil_equipo(nombre: str, liga_clave: str, metricas_f9: dict | None, lado: str) -> dict:
    """Prioriza métricas reales de ESPN (metricas_f9); si faltan, usa HISTORICO_EQUIPOS o promedio de liga."""
    base = PROMEDIOS_LIGA_DEFAULT.get(liga_clave, PROMEDIOS_LIGA_DEFAULT["championship"]).copy()

    # 1. Buscar coincidencia en tu base histórica interna
    for eq_key, stats in HISTORICO_EQUIPOS.items():
        if eq_key in nombre or nombre in eq_key:
            base.update(stats)
            break

    # 2. Si metricas_f9 trae promedios recientes de remates/córners, promediarlos (60% F9 / 40% histórico)
    if isinstance(metricas_f9, dict):
        datos_lado = metricas_f9.get(lado) or {}
        if datos_lado.get("remates_prom"):
            base["remates_favor"] = round(0.6 * float(datos_lado["remates_prom"]) + 0.4 * base["remates_favor"], 2)
        if datos_lado.get("corners_prom"):
            base["corners_favor"] = round(0.6 * float(datos_lado["corners_prom"]) + 0.4 * base["corners_favor"], 2)

    return base


def proyectar_volumen_partido(candidato: dict) -> dict | None:
    """
    Calcula remates y córners esperados del partido combinando ataque vs defensa (local y visita).
    Retorna dict con sugerencia prioritaria para Betano o None si la liga no aplica.
    """
    liga_clave = es_liga_proyeccion_betano(candidato.get("liga", ""))
    if not liga_clave:
        return None

    local, visita = _separar_equipos(candidato.get("partido", ""))
    if not visita:
        return None

    m_f9 = candidato.get("metricas_f9")
    p_local = _obtener_perfil_equipo(local, liga_clave, m_f9, "local")
    p_visita = _obtener_perfil_equipo(visita, liga_clave, m_f9, "visita")

    # Proyección cruzada: (Ataque Local + Defensa Visita)/2 + (Ataque Visita + Defensa Local)/2
    remates_local = (p_local["remates_favor"] + p_visita["remates_contra"]) / 2.0
    remates_visita = (p_visita["remates_favor"] + p_local["remates_contra"]) / 2.0
    remates_totales = round(remates_local + remates_visita, 1)

    corners_local = (p_local["corners_favor"] + p_visita["corners_contra"]) / 2.0
    corners_visita = (p_visita["corners_favor"] + p_local["corners_contra"]) / 2.0
    corners_totales = round(corners_local + corners_visita, 1)

    # Selección de mercado único prioritario (sin duplicar picks)
    if remates_totales >= 26.5:
        sugerencia = f"Remates Totales Más de {int(remates_totales - 1.5)}.5 (Proy: {remates_totales})"
        prioridad = "REMATES"
    elif corners_totales >= 10.0:
        sugerencia = f"Córners Totales Más de {int(corners_totales - 1.5)}.5 (Proy: {corners_totales})"
        prioridad = "CORNERS"
    else:
        sugerencia = f"Volumen moderado (Proy: {remates_totales} remates | {corners_totales} córners)"
        prioridad = "NEUTRO"

    return {
        "remates_proy": remates_totales,
        "remates_local": round(remates_local, 1),
        "remates_visita": round(remates_visita, 1),
        "corners_proy": corners_totales,
        "prioridad_betano": prioridad,
        "sugerencia_betano": sugerencia,
    }
