import re


def _normalizar_evento(pick: dict) -> str:
    raw = str(
        pick.get("event_id")
        or pick.get("id_evento")
        or pick.get("evento")
        or pick.get("match")
        or ""
    ).strip().lower()
    return re.sub(r"\s+", " ", raw)


def verificar_stop_loss(
    pnl_diario_cop: float,
    bankroll_cop: float,
    max_loss_pct: float = 0.06,
) -> dict:
    """
    Bloquea nuevas alertas si la pérdida neta del día (pnl_diario_cop < 0)
    alcanza o supera el porcentaje máximo permitido del bankroll.
    """
    if bankroll_cop <= 0:
        return {"bloqueado": True, "perdida_pct": 100.0, "motivo": "Bankroll inválido."}

    if pnl_diario_cop >= 0:
        return {"bloqueado": False, "perdida_pct": 0.0, "motivo": "OK"}

    perdida_abs = abs(pnl_diario_cop)
    perdida_pct = round((perdida_abs / bankroll_cop) * 100.0, 2)
    limite_pct = round(max_loss_pct * 100.0, 2)

    if (perdida_abs / bankroll_cop) >= max_loss_pct:
        return {
            "bloqueado": True,
            "perdida_pct": perdida_pct,
            "motivo": f"Stop-Loss diario activado (-{perdida_pct}% >= -{limite_pct}%).",
        }

    return {"bloqueado": False, "perdida_pct": perdida_pct, "motivo": "OK"}


def filtrar_anticorrelacion(
    picks_candidatos: list[dict],
    eventos_abiertos: list[str] | set[str] | None = None,
    max_por_evento: int = 1,
) -> tuple[list[dict], list[dict]]:
    """
    Evita exposición correlacionada en el mismo partido.
    Prioriza siempre el pick con mayor EV+ por evento y rechaza los excedentes.
    """
    abiertos = {re.sub(r"\s+", " ", str(e).strip().lower()) for e in (eventos_abiertos or []) if str(e).strip()}

    # Ordenar de mayor a menor EV para quedarse con la mejor oportunidad de cada partido
    ordenados = sorted(
        picks_candidatos,
        key=lambda p: float(p.get("ev") or p.get("ev_pct") or p.get("edge_pct") or 0.0),
        reverse=True,
    )

    aprobados = []
    rechazados = []
    conteo = {}

    for p in ordenados:
        ev_key = _normalizar_evento(p)
        if not ev_key:
            aprobados.append(p)
            continue

        if ev_key in abiertos:
            copia = dict(p)
            copia["motivo_rechazo"] = "Evento ya tiene apuesta abierta (anti-correlación)."
            rechazados.append(copia)
            continue

        actuales = conteo.get(ev_key, 0)
        if actuales >= max_por_evento:
            copia = dict(p)
            copia["motivo_rechazo"] = f"Máximo {max_por_evento} pick por evento (anti-correlación)."
            rechazados.append(copia)
            continue

        conteo[ev_key] = actuales + 1
        aprobados.append(p)

    return aprobados, rechazados
