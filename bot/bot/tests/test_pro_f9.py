from bot.pro_intelligence_v4 import (
    evaluar_candidato_pro,
    calcular_factor_enfriamiento,
    calcular_stake_kelly_v4,
    _norm_liga,
)
from bot.pipeline_runner import marca_partido

REGLAS_V4 = {
    "cuota_minima": 1.75,
    "kelly_fraccion": 0.25,
    "edge_minimo": 0.05,
    "dispersion_remates": 0.18,
    "dispersion_corners": 0.22,
    "margen_casa_default": 0.055,
    "topes_unidades_por_liga": {
        "laliga": 0.25,
        "curazao": 0.25,
        "esports": 0.25,
        "nhl": 0.50,
        "nba": 0.50,
        "default": 0.50,
    },
}

PAYLOAD_V4 = {
    "banca": {"bancaTotal": 225720, "rotacion60": 135432, "unidad1u": 3386},
    "exposicion": {"cupoLibre": 27086},
    "riesgo": {"stopLossActivo": False},
    "recientes": [{"estado": "Ganado"}, {"estado": "Perdido"}],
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
    assert res["aprobado"] and 846 <= res["stake_cop"] <= 1693


def test_tope_laliga_con_espacio_es_025u():
    stake, _ = calcular_stake_kelly_v4(0.9, 2.0, "La Liga", REGLAS_V4, PAYLOAD_V4, 1.0)
    assert stake == round(PAYLOAD_V4["banca"]["unidad1u"] * 0.25)


def test_tope_por_defecto_es_05u():
    stake, _ = calcular_stake_kelly_v4(0.9, 2.0, "Eredivisie", REGLAS_V4, PAYLOAD_V4, 1.0)
    assert stake == round(PAYLOAD_V4["banca"]["unidad1u"] * 0.5)


def test_tope_esports_es_025u():
    stake, _ = calcular_stake_kelly_v4(0.9, 2.0, "Esports - eSoccer Battle", REGLAS_V4, PAYLOAD_V4, 1.0)
    assert stake == round(PAYLOAD_V4["banca"]["unidad1u"] * 0.25)


def test_norm_liga_ignora_espacios_y_acentos():
    assert _norm_liga("La Liga") == _norm_liga("LaLiga") and _norm_liga("Curaçao") == "curacao"


def test_marca_partido_estable():
    assert marca_partido("  Boston Celtics vs Washington Wizards ") == "c5311e"
