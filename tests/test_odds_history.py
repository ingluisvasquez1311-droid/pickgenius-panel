import json
from bot.odds_history import actualizar_historial, calcular_clv


def test_calcular_clv_positivo_y_negativo():
    assert calcular_clv(2.10, 1.90) == 10.53
    assert calcular_clv(1.80, 2.00) == -10.0


def test_actualizar_historial_guarda_apertura_y_cierre(tmp_path):
    cuotas_file = tmp_path / "cuotas.json"
    hist_file = tmp_path / "history.json"

    cuotas_file.write_text(json.dumps([
        {"id": "ev1", "evento": "Junior vs Nacional", "cuotas": {"1": 2.20, "2": 3.10}}
    ]), encoding="utf-8")
    res1 = actualizar_historial(cuotas_file, hist_file, now_ts=1000)
    assert res1["actualizados"] == 1

    cuotas_file.write_text(json.dumps([
        {"id": "ev1", "evento": "Junior vs Nacional", "cuotas": {"1": 1.95, "2": 3.50}}
    ]), encoding="utf-8")
    res2 = actualizar_historial(cuotas_file, hist_file, now_ts=2000)
    assert res2["total"] == 1

    data = json.loads(hist_file.read_text(encoding="utf-8"))
    assert data["ev1"]["apertura"]["1"] == 2.20
    assert data["ev1"]["ultima"]["1"] == 1.95
    assert data["ev1"]["muestras"] == 2
