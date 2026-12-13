import math
import os
import requests
from typing import Dict, List, Optional, Tuple

APPS_SCRIPT_WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


# ============================================================================
# 1. CONEXIÓN ESTRICTA CON APPS SCRIPT v4.0 (SIN FALLBACKS SILENCIOSOS)
# ============================================================================
def obtener_contexto_v4() -> Tuple[Dict, Dict]:
    """Lee REGLAS_MAESTRAS y el estado real de banca/riesgo desde Code.gs v4.0."""
    if not APPS_SCRIPT_WEBHOOK or not SYNC_API_KEY:
        raise RuntimeError("Faltan APPS_SCRIPT_WEBHOOK o SYNC_API_KEY en variables de entorno.")

    resp = requests.get(
        APPS_SCRIPT_WEBHOOK,
        params={"key": SYNC_API_KEY, "action": "dashboard"},
        timeout=25
    )
    resp.raise_for_status()
    payload = resp.json()

    if not payload.get("ok"):
        raise RuntimeError(f"Apps Script rechazó la lectura: {payload.get('error')}")

    reglas = payload.get("rules")
    banca = payload.get("banca", {})
    if not reglas or banca.get("bancaTotal", 0) <= 0 or banca.get("unidad1u", 0) <= 0:
        raise RuntimeError("CRÍTICO: Lectura de banca o reglas inválida. Operación detenida.")

    return reglas, payload


def calcular_factor_enfriamiento(recientes: List[Dict]) -> Tuple[float, str]:
    """Reduce el stake al 50% si hay 3 o más rojos consecutivos en boletos liquidados."""
    rojos_seguidos = 0
    for b in recientes:
        st = str(b.get("estado", "")).strip().lower()
        if st == "perdido":
            rojos_seguidos += 1
        elif st in ("ganado", "cash out"):
            break

    if rojos_seguidos >= 3:
        return 0.50, f"MODO DEFENSIVO ({rojos_seguidos} rojos seguidos: stake al 50%)"
    return 1.00, "Operación Normal"


# ============================================================================
# 2. MODELO PROBABILÍSTICO: BINOMIAL NEGATIVA + DEVIGGING
# ============================================================================
def prob_implicita_sin_margen(
    cuota: float,
    cuota_opuesta: Optional[float] = None,
    margen_default: float = 0.055
) -> float:
    """Descuenta el margen (vig) de Betano para obtener la probabilidad justa."""
    p_bruta = 1.0 / cuota
    if cuota_opuesta and cuota_opuesta > 1.0:
        overround = (1.0 / cuota) + (1.0 / cuota_opuesta)
        return p_bruta / overround
    return p_bruta / (1.0 + margen_default)


def _nb_pmf(k: int, media: float, alpha: float) -> float:
    """P(X = k) bajo Binomial Negativa parametrizada por media y dispersión alpha."""
    if media <= 0:
        return 1.0 if k == 0 else 0.0
    if alpha <= 0:
        return math.exp(-media) * (media ** k) / math.factorial(k)

    r = 1.0 / alpha
    p = r / (r + media)
    log_comb = math.lgamma(k + r) - math.lgamma(k + 1) - math.lgamma(r)
    return math.exp(log_comb + r * math.log(p) + k * math.log(1.0 - p))


def prob_binomial_negativa(lambda_real: float, linea: float, tipo_linea: str, alpha: float) -> float:
    k_max = math.floor(linea)
    cdf = sum(_nb_pmf(k, lambda_real, alpha) for k in range(k_max + 1))
    cdf = max(0.0, min(1.0, cdf))
    return (1.0 - cdf) if tipo_linea.lower() == "over" else cdf


# ============================================================================
# 3. FILTROS UNIFICADOS v4.0 + ANTI-TRAMPA 0-0 (FASE 9)
# ============================================================================
def auditar_reglas_y_escenario(candidato: Dict, reglas: Dict, payload: Dict) -> Tuple[bool, str]:
    riesgo = payload.get("riesgo", {})
    if riesgo.get("stopLossActivo"):
        return False, "BLOQUEADO: Stop-Loss diario (-15%) activo."

    liga = str(candidato.get("liga", "")).lower()
    mercado = str(candidato.get("mercado", "")).lower()
    categoria = str(candidato.get("categoria", "")).lower()
    tipo_linea = str(candidato.get("tipo_linea", "")).lower()
    cuota = float(candidato.get("cuota", 0))

    # 1. Cuota mínima desde REGLAS_MAESTRAS
    if cuota < float(reglas["cuota_minima"]):
        return False, f"Cuota {cuota:.2f} menor al mínimo ({reglas['cuota_minima']})."

    # 2. Premier League / Inglaterra: prohibido Under 2.5 Goles
    if any(k in liga for k in ("premier", "inglaterra", "epl", "england")) and any(
        k in mercado for k in ("menos de 2.5", "under 2.5", "menos 2.5")
    ):
        return False, "BLOQUEADO: Prohibido Menos de 2.5 Goles en Premier League / Inglaterra."

    # 3. NHL Whitelist estricta
    if "nhl" in liga or "hockey" in liga:
        es_pts = any(k in mercado for k in ("puntos 1+", "1+ punto", "1+ pts"))
        es_goles = any(k in mercado for k in ("más de 5.5", "mas de 5.5", "over 5.5", "+5.5")) and "gol" in mercado
        if not (es_pts or es_goles):
            return False, "BLOQUEADO NHL: Solo se permite Puntos 1+ o Total de goles Más de 5.5."

    # 4. Filtro Anti-Trampa 0-0 (Under de remates contra bloque bajo o posesión alta)
    if "remate" in categoria and tipo_linea == "under":
        posesion = float(candidato.get("posesion_pct", 50.0))
        rival_concede = float(candidato.get("rival_concede", 0.0))
        bloque_bajo = bool(candidato.get("rival_bloque_bajo", False))
        if bloque_bajo or posesion >= 55.0 or rival_concede >= 15.5:
            return False, (
                f"TRAMPA 0-0 BLOQUEADA: Under de remates con posesión {posesion:.0f}% "
                f"o rival de bloque bajo (concede {rival_concede:.1f})."
            )

    return True, "OK"


# ============================================================================
# 4. KELLY FRACCIONAL EN COP + EVALUACIÓN COMPLETA PRO
# ============================================================================
def calcular_stake_kelly_v4(
    prob_real: float,
    cuota: float,
    liga: str,
    reglas: Dict,
    payload: Dict,
    factor_enfriamiento: float
) -> Tuple[int, str]:
    b = cuota - 1.0
    q = 1.0 - prob_real
    kelly_puro = max(0.0, (b * prob_real - q) / b)
    kelly_frac = kelly_puro * float(reglas["kelly_fraccion"])

    rotacion = float(payload["banca"]["rotacion60"])
    u1 = float(payload["banca"]["unidad1u"])
    cupo_libre = int(payload["exposicion"]["cupoLibre"])

    stake_bruto = round(rotacion * kelly_frac * factor_enfriamiento)

    # Topes por liga desde REGLAS_MAESTRAS
    topes = reglas["topes_unidades_por_liga"]
    liga_l = liga.lower()
    tope_u = float(topes["default"])
    for k, v in topes.items():
        if k != "default" and k in liga_l:
            tope_u = float(v)
            break

    tope_cop = round(u1 * tope_u)
    stake_final = max(0, min(stake_bruto, tope_cop, cupo_libre))

    return stake_final, f"Kelly {reglas['kelly_fraccion']}x ({kelly_frac*100:.2f}%) | Tope {tope_u}u"


def evaluar_candidato_pro(candidato: Dict, reglas: Dict, payload: Dict) -> Dict:
    ok, motivo = auditar_reglas_y_escenario(candidato, reglas, payload)
    if not ok:
        return {"aprobado": False, "motivo": motivo}

    cat = str(candidato.get("categoria", "")).lower()
    alpha = (
        float(reglas["dispersion_corners"])
        if ("corner" in cat or "esquina" in cat)
        else float(reglas["dispersion_remates"])
    )

    lambda_real = float(candidato["lambda_real"])
    linea = float(candidato["linea"])
    tipo_linea = str(candidato["tipo_linea"]).lower()
    cuota = float(candidato["cuota"])

    p_real = prob_binomial_negativa(lambda_real, linea, tipo_linea, alpha)
    p_justa = prob_implicita_sin_margen(
        cuota=cuota,
        cuota_opuesta=candidato.get("cuota_opuesta"),
        margen_default=float(reglas["margen_casa_default"])
    )
    edge = p_real - p_justa
    ev = (p_real * cuota) - 1.0

    if edge < float(reglas["edge_minimo"]):
        return {
            "aprobado": False,
            "motivo": f"Edge insuficiente tras NB + Devigging ({edge*100:+.1f}% vs mín +{reglas['edge_minimo']*100:.1f}%)"
        }

    factor_enf, alerta_racha = calcular_factor_enfriamiento(payload.get("recientes", []))
    stake_cop, detalle_kelly = calcular_stake_kelly_v4(
        p_real, cuota, str(candidato["liga"]), reglas, payload, factor_enf
    )

    u025 = round(float(payload["banca"]["unidad1u"]) * 0.25)
    if stake_cop < u025:
        return {
            "aprobado": False,
            "motivo": f"Stake Kelly (${stake_cop:,} COP) menor al piso operativo 0.25u (${u025:,}) o sin cupo."
        }

    score = min(100, round(50 + (edge * 220) + (ev * 80)))
    return {
        "aprobado": True,
        "score_pro": score,
        "prob_real_pct": round(p_real * 100, 1),
        "prob_justa_pct": round(p_justa * 100, 1),
        "edge_pct": round(edge * 100, 1),
        "ev_pct": round(ev * 100, 1),
        "stake_cop": stake_cop,
        "alerta_racha": alerta_racha,
        "veredicto": (
            f"PRO F9 ({score}/100) | NB α={alpha} λ={lambda_real:.2f} | "
            f"P={p_real*100:.1f}% vs Justa={p_justa*100:.1f}% | Edge {edge*100:+.1f}% | {detalle_kelly}"
        )
    }
