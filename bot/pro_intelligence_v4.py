import math
import os
import re
import requests
import time
import unicodedata
from typing import Dict, List, Optional, Tuple

APPS_SCRIPT_WEBHOOK = os.getenv("APPS_SCRIPT_WEBHOOK", "").strip()
SYNC_API_KEY = os.getenv("SYNC_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def _norm_liga(s: str) -> str:
    """Minúsculas, sin acentos, espacios ni símbolos: 'La Liga' == 'LaLiga'."""
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s)


# ============================================================================
# 1. CONEXIÓN ESTRICTA CON APPS SCRIPT v4.0 (CON REINTENTOS ANTI-TIMEOUT)
# ============================================================================
def obtener_contexto_v4() -> Tuple[Dict, Dict]:
    """Lee REGLAS_MAESTRAS y el estado real de banca/riesgo desde Code.gs v4.0."""
    if not APPS_SCRIPT_WEBHOOK or not SYNC_API_KEY:
        raise RuntimeError("Faltan APPS_SCRIPT_WEBHOOK o SYNC_API_KEY en variables de entorno.")

    resp = None
    for intento in range(3):
        try:
            resp = requests.get(
                APPS_SCRIPT_WEBHOOK,
                params={"key": SYNC_API_KEY, "action": "dashboard"},
                timeout=60
            )
            resp.raise_for_status()
            break
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            if intento == 2:
                raise RuntimeError(f"Apps Script no respondió tras 3 intentos: {e}") from e
            time.sleep(5)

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
# 2. MODELO PROBABILÍSTICO: BINOMIAL NEGATIVA + NORMAL F9 + DEVIGGING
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


def _normal_cdf(x: float, mu: float, sigma: float) -> float:
    """CDF de la distribución Normal usando math.erf (sin dependencias externas)."""
    if sigma <= 0:
        return 1.0 if x >= mu else 0.0
    z = (x - mu) / (sigma * math.sqrt(2.0))
    return 0.5 * (1.0 + math.erf(z))


def calcular_probabilidad_f9(
    candidato: Dict,
    alpha: float
) -> Tuple[float, str]:
    """
    Calcula la probabilidad real usando metricas_f9 (ESPN) cuando está disponible:
    - Totales altos (NBA/NFL): Distribución Normal con proyección real.
    - Hándicaps/Spreads: Distribución Normal con margen esperado real.
    - Totales bajos (Fútbol/NHL/MLB): Binomial Negativa con proyección real.
    - Fallback sin metricas_f9: Binomial Negativa clásica v4.0.
    """
    liga = str(candidato.get("liga", "")).lower()
    mercado = str(candidato.get("mercado", "")).lower()
    partido = str(candidato.get("partido", "")).lower()
    linea = float(candidato["linea"])
    tipo_linea = str(candidato["tipo_linea"]).lower()
    metricas = candidato.get("metricas_f9") or {}

    es_handicap = any(k in mercado for k in ("hándicap", "handicap", "spread", "run line"))
    es_total = any(k in mercado for k in ("total", "más de", "mas de", "menos de", "over", "under"))

    # A. HÁNDICAP / SPREAD con margen real de ESPN
    if es_handicap and "margen_esperado_local" in metricas:
        margen_local = float(metricas["margen_esperado_local"])
        sigma = 11.5 if ("nba" in liga or "ncaa" in liga) else (
            13.5 if "nfl" in liga else (3.2 if "mlb" in liga else 1.4)
        )
        # Determinar si el pick respalda al equipo local o visitante
        equipos = [e.strip() for e in partido.split(" vs ")] if " vs " in partido else []
        es_visita = bool(len(equipos) == 2 and equipos[1] and equipos[1] in mercado)
        margen_pick = -margen_local if es_visita else margen_local
        # Cubrir línea sp (ej. -9.5) equivale a margen_pick + sp > 0 -> margen_pick > -sp
        p_real = 1.0 - _normal_cdf(-linea, margen_pick, sigma)
        p_real = max(0.05, min(0.95, p_real))
        return p_real, f"Normal-Spread μ={margen_pick:+.1f} σ={sigma}"

    # B. TOTALES ALTOS (NBA / NCAA / NFL) con proyección real de puntos
    if es_total and "proyeccion_total" in metricas and linea >= 20.0:
        proy_total = float(metricas["proyeccion_total"])
        sigma = 16.5 if ("nba" in liga or "ncaa" in liga) else 13.0
        cdf = _normal_cdf(linea, proy_total, sigma)
        p_real = (1.0 - cdf) if tipo_linea == "over" else cdf
        p_real = max(0.05, min(0.95, p_real))
        return p_real, f"Normal-Total μ={proy_total:.1f} σ={sigma}"

    # C. TOTALES BAJOS (Fútbol / NHL / MLB) con proyección real en Binomial Negativa
    if es_total and "proyeccion_total" in metricas and linea < 20.0:
        lambda_f9 = float(metricas["proyeccion_total"])
        p_real = prob_binomial_negativa(lambda_f9, linea, tipo_linea, alpha)
        return p_real, f"NB-F9 α={alpha} λ={lambda_f9:.2f}"

    # D. FALLBACK CLÁSICO v4.0 (Props o pruebas unitarias sin metricas_f9)
    lambda_real = float(candidato["lambda_real"])
    p_real = prob_binomial_negativa(lambda_real, linea, tipo_linea, alpha)
    return p_real, f"NB α={alpha} λ={lambda_real:.2f}"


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
        es_prop = any(k in mercado for k in ("puntos 1+", "1+ punto", "1+ pts", "tiros", "shots", "sog", "asistencia", "jugador", "anotador"))
        es_goles = any(k in mercado for k in ("gol", "goals", "total"))
        if es_prop or not es_goles:
            return False, "BLOQUEADO NHL: Prohibido props de jugadores/tiros; solo goles totales o por equipo."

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
# 4. KELLY FRACCIONAL EN COP + EVALUACIÓN COMPLETA PRO F9
# ============================================================================
PISO_BETANO_COP = 500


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

    # Topes por liga desde REGLAS_MAESTRAS + blindaje estricto Esports (0.25u)
    topes = reglas["topes_unidades_por_liga"]
    liga_l = _norm_liga(liga)
    if any(k in liga_l for k in ("esport", "esoccer", "ebasketball", "eafc", "nba2k")):
        tope_u = 0.25
    else:
        tope_u = float(topes["default"])
        for k, v in topes.items():
            if k != "default" and _norm_liga(k) in liga_l:
                tope_u = float(v)
                break

    tope_cop = max(PISO_BETANO_COP, round(u1 * tope_u))

    # Si hay cupo para al menos $500 COP, garantiza el piso mínimo de Betano CO
    if cupo_libre < PISO_BETANO_COP:
        stake_final = 0
    else:
        stake_objetivo = max(PISO_BETANO_COP, stake_bruto)
        stake_final = min(stake_objetivo, tope_cop, cupo_libre)

    return stake_final, f"Kelly {reglas['kelly_fraccion']}x ({kelly_frac*100:.2f}%) | Tope {tope_u}u | Piso ${PISO_BETANO_COP}"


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

    cuota = float(candidato["cuota"])
    p_real, etiqueta_modelo = calcular_probabilidad_f9(candidato, alpha)

    # Escudo Anti-Lesiones: ajuste conservador si hay >= 6 bajas críticas reportadas
    lesiones = candidato.get("lesiones") or {}
    total_bajas = len(lesiones.get("local") or []) + len(lesiones.get("visita") or [])
    nota_lesiones = ""
    if total_bajas >= 6:
        p_real = max(0.05, p_real - 0.015)
        nota_lesiones = f" | Bajas({total_bajas})"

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
            "motivo": f"Edge insuficiente tras {etiqueta_modelo} ({edge*100:+.1f}% vs mín +{reglas['edge_minimo']*100:.1f}%)"
        }

    factor_enf, alerta_racha = calcular_factor_enfriamiento(payload.get("recientes", []))
    stake_cop, detalle_kelly = calcular_stake_kelly_v4(
        p_real, cuota, str(candidato["liga"]), reglas, payload, factor_enf
    )

    if stake_cop < PISO_BETANO_COP:
        return {
            "aprobado": False,
            "motivo": f"Sin cupo suficiente para el piso operativo Betano (${PISO_BETANO_COP:,} COP)."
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
            f"PRO F9 ({score}/100) | {etiqueta_modelo}{nota_lesiones} | "
            f"P={p_real*100:.1f}% vs Justa={p_justa*100:.1f}% | Edge {edge*100:+.1f}% | {detalle_kelly}"
        )
    }


# ============================================================================
# 5. JERARQUÍA DE LIGAS, DOMINIO TERRITORIAL Y SHARP MONEY (v4)
# ============================================================================
def _normalizar_texto(texto: str) -> str:
    txt = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return txt.lower().strip()


# 1. Ligas Tier-1 de GOLES PUROS (Prioridad 1 directa en goles)
LIGAS_TIER1_GOLES = (
    "aruba", "division di honor", "aruban division di honor",
    "curazao", "curacao", "prome divishon", "sekshon paga",
)

# 2. Ligas de fútbol con feed de REMATES confirmado en Betano Colombia
LIGAS_CON_REMATES = (
    # América con remates
    "mls", "major league soccer",
    "brasileirao", "serie a brasil", "brazil", "brasil",
    "liga profesional", "liga argentina", "argentina", "primera division argentina",
    "liga mx", "mexico",
    # Europa Tier-1 / Copas / Championship
    "premier league", "championship", "efl championship",
    "laliga", "la liga", "serie a", "bundesliga",
    "ligue 1", "champions league", "europa league", "eredivisie",
)

# 3. Ligas sudamericanas SIN remates en Betano (SOLO esquinas y goles)
LIGAS_SOLO_ESQUINAS_Y_GOLES = (
    "colombia", "liga betplay", "primera a",
    "chile", "campeonato nacional", "primera division chile",
    "ecuador", "ligapro", "liga pro",
    "peru", "liga 1",
    "bolivia", "division profesional",
    "venezuela", "liga futve", "futve",
)


def clasificar_mercado_futbol(mercado: str) -> str:
    m = _normalizar_texto(mercado)
    if any(k in m for k in ("remate", "tiros totales", "disparo", "shot")):
        return "remates"
    if any(k in m for k in ("esquina", "corner", "tiros de esquina")):
        return "esquinas"
    if any(k in m for k in ("gol", "ambos anotan", "ambos equipos", "btts", "over", "under", "mas de", "menos de")):
        return "goles"
    return "otro"


def validar_mercado_por_liga(liga: str, mercado: str) -> Tuple[bool, str, int]:
    """
    Valida si el mercado existe en Betano para la liga y devuelve su prioridad
    (1 = máxima prioridad Tier-1).
    """
    l_norm = _normalizar_texto(liga)
    tipo_mercado = clasificar_mercado_futbol(mercado)

    es_tier1_goles = any(k in l_norm for k in LIGAS_TIER1_GOLES)
    es_solo_esquinas_goles = (not es_tier1_goles) and any(k in l_norm for k in LIGAS_SOLO_ESQUINAS_Y_GOLES)
    es_con_remates = (not es_tier1_goles) and (not es_solo_esquinas_goles) and any(k in l_norm for k in LIGAS_CON_REMATES)

    # 1. Aruba y Curazao -> Prioridad 1 directa en Goles
    if es_tier1_goles:
        if tipo_mercado == "goles":
            return True, "OK (Tier-1 Prioridad 1 - Goles Aruba/Curazao)", 1
        return False, "Bloqueado: Aruba/Curazao operan exclusivamente en mercado de Goles", 99

    # 2. Ligas sudamericanas sin remates (CO, CL, EC, PE, BO, VE)
    if es_solo_esquinas_goles:
        if tipo_mercado == "remates":
            return False, "Bloqueado: liga sin mercado de remates en Betano", 99
        if tipo_mercado == "esquinas":
            return True, "OK (Prioridad 1 - Esquinas)", 1
        if tipo_mercado == "goles":
            return True, "OK (Prioridad 2 - Goles)", 2
        return True, "OK (Alternativo por Valor EV+)", 3

    # 3. Ligas con remates confirmados (MLS, Brasil, Argentina, México, Europa Tier-1, Championship)
    if es_con_remates:
        if tipo_mercado == "remates":
            return True, "OK (Tier-1 Prioridad 1 - Remates)", 1
        if tipo_mercado == "esquinas":
            return True, "OK (Prioridad 2 - Esquinas)", 2
        if tipo_mercado == "goles":
            return True, "OK (Prioridad 3 - Goles fallback)", 3
        return True, "OK (Otro mercado)", 4

    # 4. Otras ligas (NBA, NHL, NCAA, etc.) pasan sin restricción de fútbol
    return True, "OK (No fútbol / Otra liga)", 1


def filtrar_y_priorizar_candidatos_futbol(candidatos: List[Dict]) -> List[Dict]:
    """
    - Aruba y Curazao: entran con Prioridad 1 exclusiva en Goles.
    - CO, CL, EC, PE, BO, VE: bloquea remates, prioriza Esquinas > Goles.
    - MLS, Brasil, Argentina, México y Europa Tier-1/Championship: Remates > Esquinas > Goles.
    """
    mejores_por_partido: Dict[str, Tuple[int, float, Dict]] = {}

    for cand in candidatos:
        liga = cand.get("liga", "")
        mercado = cand.get("mercado", "")
        partido_key = _normalizar_texto(cand.get("partido", ""))

        valido, motivo, prioridad = validar_mercado_por_liga(liga, mercado)
        if not valido:
            continue

        edge = float(cand.get("edge", 0.0))
        cand["motivo_mercado"] = motivo

        if partido_key not in mejores_por_partido:
            mejores_por_partido[partido_key] = (prioridad, edge, cand)
        else:
            prio_actual, edge_actual, _ = mejores_por_partido[partido_key]
            if (edge > edge_actual) or (edge == edge_actual and prioridad < prio_actual):
                mejores_por_partido[partido_key] = (prioridad, edge, cand)

    return [item[2] for item in mejores_por_partido.values()]


def validar_dominio_territorio(candidato: Dict) -> Tuple[bool, str]:
    """
    Filtro de Dominio y Territorio (Feed Opta / ESPN) para Remates y Esquinas.
    Evita falsas alarmas de equipos que rematan solo en contras aisladas.
    Si el feed no trae las métricas, deja pasar el candidato sin romper el flujo.
    """
    mercado = clasificar_mercado_futbol(candidato.get("mercado", ""))
    if mercado not in ("remates", "esquinas"):
        return True, "No aplica filtro de territorio"

    metricas = candidato.get("metricas_f9") or {}
    posesion = metricas.get("posesion_pct")                 # Ej: 56.0
    entradas_3er = metricas.get("entradas_ultimo_tercio")   # Ej: 38
    xg_equipo = metricas.get("xg_proyectado")               # Ej: 1.45

    # Si el feed aún no provee datos de dominio, pasa normal
    if posesion is None and entradas_3er is None and xg_equipo is None:
        return True, "Sin datos de territorio (bypass seguro)"

    # Umbrales mínimos para validar presión real
    if posesion is not None and float(posesion) < 46.0:
        return False, f"Descartado: baja posesión ({posesion}%)"

    if entradas_3er is not None and float(entradas_3er) < 25:
        return False, f"Descartado: pocas entradas al último tercio ({entradas_3er})"

    if xg_equipo is not None and float(xg_equipo) < 1.05:
        return False, f"Descartado: xG insuficiente ({xg_equipo})"

    return True, "OK (Dominio territorial validado)"


def detectar_sharp_money(candidato: Dict) -> Tuple[bool, str]:
    """
    Detecta movimiento fuerte de mercado (Sharp Money) comparando
    cuota/línea de apertura contra la actual en Betano.
    """
    cuota_actual = float(candidato.get("cuota", 0.0) or 0.0)
    cuota_apertura = float(candidato.get("cuota_apertura", 0.0) or 0.0)
    linea_actual = candidato.get("linea")
    linea_apertura = candidato.get("linea_apertura")

    alertas = []

    # Caída fuerte de cuota (>= 8% desde apertura indica dinero fuerte entrando)
    if cuota_apertura > 1.0 and cuota_actual > 1.0:
        caida_pct = ((cuota_apertura - cuota_actual) / cuota_apertura) * 100.0
        if caida_pct >= 8.0:
            alertas.append(f"Cuota cayó {caida_pct:.1f}% ({cuota_apertura:.2f} -> {cuota_actual:.2f})")

    # Desplazamiento de línea (>= 0.5)
    if linea_apertura is not None and linea_actual is not None:
        diff_linea = abs(float(linea_actual) - float(linea_apertura))
        if diff_linea >= 0.5:
            alertas.append(f"Línea movida {linea_apertura} -> {linea_actual}")

    if alertas:
        return True, "🔥 SHARP MONEY: " + " | ".join(alertas)

    return False, ""


def aplicar_filtros_futbol_v4(candidatos: List[Dict]) -> List[Dict]:
    """Aplica prioridad de ligas/mercados, dominio territorial y alerta Sharp Money."""
    candidatos = filtrar_y_priorizar_candidatos_futbol(candidatos)

    candidatos_validados = []
    for cand in candidatos:
        ok_dominio, motivo_dominio = validar_dominio_territorio(cand)
        if not ok_dominio:
            continue

        es_sharp, nota_sharp = detectar_sharp_money(cand)
        cand["motivo_dominio"] = motivo_dominio
        cand["alerta_sharp"] = nota_sharp
        candidatos_validados.append(cand)

    return candidatos_validados
