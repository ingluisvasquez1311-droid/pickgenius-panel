"""
Módulo de Proyección Interna de Volumen (Remates y Córners) para Betano
con etiquetado de rotación 24/7 en hora Colombia (COT, UTC-5).
"""

from datetime import datetime, timedelta, timezone

COT_TZ = timezone(timedelta(hours=-5))

# Ligas habilitadas para proyección interna de volumen (Remates / Córners) en Betano
LIGAS_PROYECCION_BETANO = (
    # Inglaterra
    "championship",
    "fa cup",
    "carabao cup",
    "efl cup",
    # Europa alto volumen
    "eredivisie",
    "jupiler pro league",
    "belgian pro league",
    "pro league",
    "eliteserien",
    "super league greece",
    "super league 1",
    # América (tarde / noche / madrugada COT)
    "brasileirao",
    "serie a brasil",
    "brazil serie a",
    "liga profesional",
    "primera division argentina",
    "copa argentina",
    "mls",
    "major league soccer",
)

# Promedios base por liga (fallback si un equipo no está en HISTORICO_EQUIPOS)
PROMEDIOS_LIGA_DEFAULT = {
    # Inglaterra
    "championship":               {"remates_favor": 13.2, "remates_contra": 12.8, "corners_favor": 5.3, "corners_contra": 5.1},
    "fa cup":                     {"remates_favor": 13.8, "remates_contra": 13.0, "corners_favor": 5.5, "corners_contra": 5.2},
    "carabao cup":                {"remates_favor": 13.5, "remates_contra": 13.2, "corners_favor": 5.4, "corners_contra": 5.3},
    "efl cup":                    {"remates_favor": 13.5, "remates_contra": 13.2, "corners_favor": 5.4, "corners_contra": 5.3},
    # Europa alto volumen
    "eredivisie":                 {"remates_favor": 14.6, "remates_contra": 13.9, "corners_favor": 5.6, "corners_contra": 5.3},
    "jupiler pro league":         {"remates_favor": 13.8, "remates_contra": 13.4, "corners_favor": 5.4, "corners_contra": 5.2},
    "belgian pro league":         {"remates_favor": 13.8, "remates_contra": 13.4, "corners_favor": 5.4, "corners_contra": 5.2},
    "pro league":                 {"remates_favor": 13.8, "remates_contra": 13.4, "corners_favor": 5.4, "corners_contra": 5.2},
    "eliteserien":                {"remates_favor": 14.2, "remates_contra": 13.7, "corners_favor": 5.7, "corners_contra": 5.4},
    "super league greece":        {"remates_favor": 12.9, "remates_contra": 12.4, "corners_favor": 5.1, "corners_contra": 4.9},
    "super league 1":             {"remates_favor": 12.9, "remates_contra": 12.4, "corners_favor": 5.1, "corners_contra": 4.9},
    # América
    "brasileirao":                {"remates_favor": 13.4, "remates_contra": 12.6, "corners_favor": 5.4, "corners_contra": 5.0},
    "serie a brasil":             {"remates_favor": 13.4, "remates_contra": 12.6, "corners_favor": 5.4, "corners_contra": 5.0},
    "brazil serie a":             {"remates_favor": 13.4, "remates_contra": 12.6, "corners_favor": 5.4, "corners_contra": 5.0},
    "liga profesional":           {"remates_favor": 12.1, "remates_contra": 11.9, "corners_favor": 4.9, "corners_contra": 4.8},
    "primera division argentina": {"remates_favor": 12.1, "remates_contra": 11.9, "corners_favor": 4.9, "corners_contra": 4.8},
    "copa argentina":             {"remates_favor": 12.3, "remates_contra": 12.0, "corners_favor": 5.0, "corners_contra": 4.9},
    "mls":                        {"remates_favor": 14.1, "remates_contra": 13.6, "corners_favor": 5.3, "corners_contra": 5.1},
    "major league soccer":        {"remates_favor": 14.1, "remates_contra": 13.6, "corners_favor": 5.3, "corners_contra": 5.1},
}

# Base histórica interna editable (promedios últimos 10 partidos: a favor / en contra)
HISTORICO_EQUIPOS = {
    # Inglaterra (Championship)
    "swansea city":       {"remates_favor": 14.5, "remates_contra": 12.1, "corners_favor": 5.8, "corners_contra": 4.9},
    "preston north end":  {"remates_favor": 11.8, "remates_contra": 13.9, "corners_favor": 4.7, "corners_contra": 5.6},
    "leeds united":       {"remates_favor": 16.4, "remates_contra": 9.8,  "corners_favor": 6.8, "corners_contra": 3.9},
    "burnley":            {"remates_favor": 13.9, "remates_contra": 10.4, "corners_favor": 5.6, "corners_contra": 4.2},
    "sheffield united":   {"remates_favor": 14.2, "remates_contra": 11.0, "corners_favor": 5.9, "corners_contra": 4.5},
    "sunderland":         {"remates_favor": 14.8, "remates_contra": 11.5, "corners_favor": 6.1, "corners_contra": 4.6},
    # Holanda (Eredivisie - alto volumen de remates)
    "psv":                {"remates_favor": 18.6, "remates_contra": 9.4,  "corners_favor": 7.1, "corners_contra": 3.8},
    "feyenoord":          {"remates_favor": 17.2, "remates_contra": 10.1, "corners_favor": 6.8, "corners_contra": 4.0},
    "ajax":               {"remates_favor": 16.1, "remates_contra": 11.2, "corners_favor": 6.3, "corners_contra": 4.4},
    "az alkmaar":         {"remates_favor": 15.8, "remates_contra": 11.4, "corners_favor": 6.2, "corners_contra": 4.5},
    "twente":             {"remates_favor": 15.1, "remates_contra": 11.8, "corners_favor": 5.9, "corners_contra": 4.7},
    # Bélgica (Jupiler Pro League)
    "club brugge":        {"remates_favor": 16.3, "remates_contra": 10.8, "corners_favor": 6.5, "corners_contra": 4.3},
    "anderlecht":         {"remates_favor": 14.9, "remates_contra": 11.6, "corners_favor": 5.9, "corners_contra": 4.8},
    "genk":               {"remates_favor": 15.6, "remates_contra": 11.5, "corners_favor": 6.1, "corners_contra": 4.6},
    "union saint-gilloise": {"remates_favor": 15.4, "remates_contra": 10.9, "corners_favor": 6.0, "corners_contra": 4.4},
    # Noruega (Eliteserien)
    "bodo/glimt":         {"remates_favor": 17.5, "remates_contra": 10.2, "corners_favor": 7.0, "corners_contra": 4.1},
    "molde":              {"remates_favor": 15.9, "remates_contra": 11.6, "corners_favor": 6.2, "corners_contra": 4.7},
    "brann":              {"remates_favor": 16.2, "remates_contra": 11.1, "corners_favor": 6.6, "corners_contra": 4.5},
    # Brasil / Argentina / MLS (referencia rápida)
    "flamengo":           {"remates_favor": 16.0, "remates_contra": 10.6, "corners_favor": 6.4, "corners_contra": 4.2},
    "palmeiras":          {"remates_favor": 15.7, "remates_contra": 10.3, "corners_favor": 6.5, "corners_contra": 4.1},
    "river plate":        {"remates_favor": 15.2, "remates_contra": 10.4, "corners_favor": 6.2, "corners_contra": 4.3},
    "inter miami":        {"remates_favor": 15.4, "remates_contra": 13.2, "corners_favor": 5.6, "corners_contra": 5.2},
    "lafc":               {"remates_favor": 16.1, "remates_contra": 11.8, "corners_favor": 6.1, "corners_contra": 4.6},
}


def obtener_franja_rotacion_cot(ahora: datetime | None = None) -> dict:
    """Devuelve la franja horaria activa (hora Colombia COT) para mantener la rotación 24/7."""
    dt = ahora or datetime.now(COT_TZ)
    hora = dt.hour
    if 6 <= hora < 13:
        return {"bloque": "MAÑANA", "foco": "Europa Fútbol"}
    if 13 <= hora < 18:
        return {"bloque": "TARDE", "foco": "Cierre Europa + Sudamérica / Previas NBA"}
    if 18 <= hora <= 23:
        return {"bloque": "NOCHE", "foco": "NBA + Fútbol América"}
    return {"bloque": "MADRUGADA", "foco": "Cierre NBA + Fútbol Nocturno"}


def es_liga_proyeccion_betano(liga: str) -> str:
    """Devuelve la clave de liga si aplica para proyección interna, o cadena vacía."""
    liga_norm = str(liga or "").strip().lower()
    for clave in LIGAS_PROYECCION_BETANO:
        if clave in liga_norm:
            return clave
    return ""


def _separar_equipos(partido: str) -> tuple[str, str]:
    """Extrae (local, visita) de cadenas tipo 'PSV vs Feyenoord'."""
    texto = str(partido or "").strip().lower()
    for sep in (" vs ", " v ", " - "):
        if sep in texto:
            partes = texto.split(sep, 1)
            return partes[0].strip(), partes[1].strip()
    return texto, ""


def _obtener_perfil_equipo(nombre: str, liga_clave: str, metricas_f9: dict | None, lado: str) -> dict:
    """Prioriza métricas reales de ESPN (metricas_f9); si faltan, usa HISTORICO_EQUIPOS o promedio de liga."""
    base = PROMEDIOS_LIGA_DEFAULT.get(liga_clave, PROMEDIOS_LIGA_DEFAULT["championship"]).copy()

    # 1. Buscar coincidencia en la base histórica interna
    for eq_key, stats in HISTORICO_EQUIPOS.items():
        if eq_key in nombre or nombre in eq_key:
            base.update(stats)
            break

    # 2. Si metricas_f9 trae promedios recientes, combinar (60% F9 / 40% histórico)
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
    Etiqueta el bloque horario 24/7 en COT y sugiere un mercado único prioritario para Betano.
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

    franja = obtener_franja_rotacion_cot()
    etiqueta_franja = f"[{franja['bloque']} COT]"

    # Selección de mercado único prioritario (sin duplicar picks)
    if remates_totales >= 26.5:
        sugerencia = f"{etiqueta_franja} Remates Totales Más de {int(remates_totales - 1.5)}.5 (Proy: {remates_totales})"
        prioridad = "REMATES"
    elif corners_totales >= 10.0:
        sugerencia = f"{etiqueta_franja} Córners Totales Más de {int(corners_totales - 1.5)}.5 (Proy: {corners_totales})"
        prioridad = "CORNERS"
    else:
        sugerencia = f"{etiqueta_franja} Volumen moderado (Proy: {remates_totales} remates | {corners_totales} córners)"
        prioridad = "NEUTRO"

    return {
        "franja_cot": franja["bloque"],
        "foco_franja": franja["foco"],
        "remates_proy": remates_totales,
        "remates_local": round(remates_local, 1),
        "remates_visita": round(remates_visita, 1),
        "corners_proy": corners_totales,
        "prioridad_betano": prioridad,
        "sugerencia_betano": sugerencia,
    }
