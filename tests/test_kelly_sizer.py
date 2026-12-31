from bot.kelly_sizer import calcular_stake_kelly


def test_kelly_ev_positivo_con_tope():
    # Cuota 2.00, prob 60% -> EV +20%, Kelly full 20%, 0.25x = 5% -> tope 3% = 3000 COP
    res = calcular_stake_kelly(cuota=2.0, prob_estimada=0.60, bankroll_cop=100000)
    assert res["valido"] is True
    assert res["stake_cop"] == 3000
    assert res["pct_bankroll"] == 3.0
    assert res["ev_pct"] == 20.0


def test_kelly_ev_negativo_rechazado():
    res = calcular_stake_kelly(cuota=1.80, prob_estimada=0.50, bankroll_cop=100000)
    assert res["valido"] is False
    assert res["stake_cop"] == 0


def test_kelly_moderado_sin_tope():
    # Cuota 2.00, prob 54% -> EV +8%, Kelly full 8%, 0.25x = 2% = 2000 COP
    res = calcular_stake_kelly(cuota=2.0, prob_estimada=0.54, bankroll_cop=100000)
    assert res["valido"] is True
    assert res["stake_cop"] == 2000
    assert res["pct_bankroll"] == 2.0
