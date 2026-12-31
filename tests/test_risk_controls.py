from bot.risk_controls import filtrar_anticorrelacion, verificar_stop_loss


def test_stop_loss_se_activa_al_superar_limite():
    res = verificar_stop_loss(pnl_diario_cop=-6500, bankroll_cop=100000, max_loss_pct=0.06)
    assert res["bloqueado"] is True
    assert res["perdida_pct"] == 6.5


def test_stop_loss_permite_operar_bajo_limite():
    res = verificar_stop_loss(pnl_diario_cop=-3000, bankroll_cop=100000, max_loss_pct=0.06)
    assert res["bloqueado"] is False


def test_anticorrelacion_deja_solo_mejor_ev_y_bloquea_abiertos():
    candidatos = [
        {"evento": "Real Madrid vs Sevilla", "mercado": "Corners", "ev": 4.2},
        {"evento": "Real Madrid vs Sevilla", "mercado": "Tiros", "ev": 7.8},
        {"evento": "Arsenal vs Chelsea", "mercado": "Tiros", "ev": 6.1},
    ]
    aprobados, rechazados = filtrar_anticorrelacion(
        candidatos,
        eventos_abiertos=["Arsenal vs Chelsea"],
        max_por_evento=1,
    )
    assert len(aprobados) == 1
    assert aprobados[0]["mercado"] == "Tiros"
    assert aprobados[0]["evento"] == "Real Madrid vs Sevilla"
    assert len(rechazados) == 2
