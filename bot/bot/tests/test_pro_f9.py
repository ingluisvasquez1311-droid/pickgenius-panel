from bot.pro_intelligence_v4 import (
    evaluar_candidato_pro,
    calcular_factor_enfriamiento
)

REGLAS_V4 = {
    "cuota_minima": 1.75,
    "kelly_fraccion": 0.25,
    "edge_minimo": 0.05,
    "dispersion_remates": 0.18,
    "dispersion_corners": 0.22,
    "margen_casa_default": 0.055,
    "topes_unidades_por_liga": {"laliga": 0.25, "curazao": 0.25, "nhl": 0.50, "nba": 0.50, "default": 1.00}
}

PAYLOAD_V4 = {
    "banca": {"bancaTotal": 225720, "rotacion60": 135432, "unidad1u": 3386},
    "exposicion": {"cupoLibre": 27086},
    "riesgo": {"stopLossActivo": False},
    "recientes": [{"estado": "Ganado"}, {"estado": "Perdido"}]
}


def test_anti_trampa_0_0_bloquea_under_remates():
    cand = {
        "partido": "Willem II vs ADO Den Haag", "liga": "Eredivisie",
        "mercado": "ADO Remates Menos de 14.5", "categoria": "remates",
        "tipo_linea": "under", "linea": 14.5, "cuota": 2.02,
        "lambda_real": 11.5, "posesion_pct": 58.0, "rival_bloque_bajo": True
    }
    res = evaluar_candidato_pro(cand, REGLAS_V4, PAYLOAD_V4)
    assert not res["aprobado"] and "TRAMPA 0-0" in res["motivo"]


def test_auto_enfriamiento_3_rojos_seguidos():
    recientes = [{"estado": "Perdido"}, {"estado": "Perdido"}, {"estado": "Perdido"}]
    factor, alerta = calcular_factor_enfriamiento(recientes)
    assert factor == 0.50 and "MODO DEFENSIVO" in alerta


def test_evaluacion_pro_corners_aprobada_con_kelly():
    cand = {
        "partido": "Lyon vs Marseille", "liga": "Ligue 1",
        "mercado": "Marseille Tiros de esquina: Más de 4.5", "categoria": "corners",
        "tipo_linea": "over", "linea": 4.5, "cuota": 2.00,
        "cuota_opuesta": 1.85, "lambda_real": 5.8, "posesion_pct": 52.0
    }
    res = evaluar_candidato_pro(cand, REGLAS_V4, PAYLOAD_V4)
    assert res["aprobado"] and 847 <= res["stake_cop"] <= 3386
