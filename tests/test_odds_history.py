import json
from bot.odds_history import actualizar_historial, calcular_clv


def test_calcular_clv_positivo_y_negativo():
    assert calcular_clv(2.10, 1.90) == 10.53
    assert calcular_clv(1.80, 2.00) == -10.0


def test_actualizar_historial_guarda_apertura_y_cierre(tmp_path):
    cuotas_file = tmp_path / "cuotas.json"
    hist_file = tmp_path / "history.json"

    cuotas_file.write_text(json.dumps({
        "events": [{
            "id": "97053866",
            "name": "Leeds United - Everton FC",
            "league": "Premier League",
            "markets": {
                "Resultado del partido": [
                    {"name": "1", "price": 1.83, "handicap": 0.0},
                    {"name": "X", "price": 3.55, "handicap": 0.0},
                ]
            }
        }]
    }), encoding="utf-8")
    res1 = actualizar_historial(cuotas_file, hist_file, now_ts=1000)
    assert res1["actualizados"] == 1

    cuotas_file.write_text(json.dumps({
        "events": [{
            "id": "97053866",
            "name": "Leeds United - Everton FC",
            "league": "Premier League",
            "markets": {
                "Resultado del partido": [
                    {"name": "1", "price": 1.72, "handicap": 0.0},
                    {"name": "X", "price": 3.70, "handicap": 0.0},
                ]
            }
        }]
    }), encoding="utf-8")
    res2 = actualizar_historial(cuotas_file, hist_file, now_ts=2000)
    assert res2["total"] == 1

    data = json.loads(hist_file.read_text(encoding="utf-8"))
    assert data["97053866"]["apertura"]["Resultado del partido | 1"] == 1.83
    assert data["97053866"]["ultima"]["Resultado del partido | 1"] == 1.72
    assert data["97053866"]["muestras"] == 2
