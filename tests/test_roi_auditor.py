from bot.roi_auditor import calcular_auditoria_roi


def test_auditoria_roi_calcula_yield_y_drawdown():
    historial = [
        {"estado": "GANADA", "stake_cop": 1000, "cuota": 2.0, "liga": "Premier", "mercado": "Tiros"},
        {"estado": "PERDIDA", "stake_cop": 1000, "cuota": 2.1, "liga": "Premier", "mercado": "Tiros"},
        {"estado": "GANADA", "stake_cop": 2000, "cuota": 1.9, "liga": "NBA", "mercado": "Rebotes"},
        {"estado": "VOID", "stake_cop": 1000, "cuota": 1.8, "liga": "NBA", "mercado": "Rebotes"},
    ]
    res = calcular_auditoria_roi(historial)
    r = res["resumen"]

    assert r["liquidados"] == 3
    assert r["ganadas"] == 2
    assert r["perdidas"] == 1
    assert r["nulas"] == 1
    assert r["apostado_cop"] == 4000.0
    assert r["profit_cop"] == 1800.0
    assert r["yield_pct"] == 45.0
    assert r["max_drawdown_cop"] == 1000.0
    assert res["por_liga"]["NBA"]["yield_pct"] == 90.0
