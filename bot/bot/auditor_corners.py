from typing import Optional, Dict

def evaluar_mercado_corners(
    proyeccion_opta: float,
    mercados_betano: list,
    es_fase_eliminatoria: bool = False,
    cuota_minima: float = 1.45,
) -> Optional[Dict]:
    """
    Reglas blindadas de Córners:
    1. Prohibido aprobar sin cuota real de Betano (cero 'ref. ESPN 1.65').
    2. OVER solo permitido hasta línea <= 9.5 (o 10.5 si proyeccion >= 12.5 y margen >= 2.0).
    3. UNDER DE SEGURIDAD: Si la línea real de Betano está inflada (>= 11.5) en fase regular
       y la proyección no justifica ese techo extremo, busca Menos de 12.5 o Menos de 13.5.
    """
    if not mercados_betano:
        return None  # Sin datos reales de Betano -> NO OPERAR

    candidatos_over = []
    candidatos_under = []

    for item in mercados_betano:
        sel = (item.get("seleccion") or "").lower()
        cuota = item.get("cuota_betano")
        linea = item.get("linea")

        if cuota is None or linea is None or cuota < cuota_minima:
            continue

        linea = float(linea)
        cuota = float(cuota)

        # 1. Filtro estricto para OVER
        if "más" in sel or "over" in sel:
            margen = proyeccion_opta - linea
            if (linea <= 9.5 and margen >= 1.5) or (linea == 10.5 and proyeccion_opta >= 12.5 and margen >= 2.0):
                candidatos_over.append({
                    "tipo": "OVER_CONSERVADOR",
                    "seleccion": f"Más de {linea} córners",
                    "linea": linea,
                    "cuota_betano": cuota,
                    "margen_proyeccion": round(margen, 2),
                })

        # 2. Modo UNDER de seguridad (tu regla anti-inflación)
        if ("menos" in sel or "under" in sel) and not es_fase_eliminatoria:
            if linea in (12.5, 13.5) and proyeccion_opta <= (linea - 1.5):
                candidatos_under.append({
                    "tipo": "UNDER_SEGURIDAD",
                    "seleccion": f"Menos de {linea} córners",
                    "linea": linea,
                    "cuota_betano": cuota,
                    "colchon_techo": round(linea - proyeccion_opta, 2),
                })

    # Prioriza el Under de seguridad si hay líneas infladas disponibles; si no, el mejor Over conservador
    if candidatos_under:
        return sorted(candidatos_under, key=lambda x: x["colchon_techo"], reverse=True)[0]
    if candidatos_over:
        return sorted(candidatos_over, key=lambda x: x["margen_proyeccion"], reverse=True)[0]

    return None
