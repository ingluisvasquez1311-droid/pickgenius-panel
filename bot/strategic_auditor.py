def construir_prompt_estrategico(candidato: dict, contexto_banca: dict, historial_propio: dict | None = None) -> str:
    liga = str(candidato.get("liga", ""))
    liga_low = liga.lower()
    es_sin_opta = any(x in liga_low for x in LIGAS_SIN_OPTA)
    es_torneo_defensivo = any(x in liga_low or x in str(candidato.get("partido", "")).lower() for x in TORNEOS_DEFENSIVOS)

    perfil_liga = (
        "LIGA SIN OPTA (priorizar Goles, Ambos Marcan/BTTS o Córners si abren; evitar props complejos; stake máx 0.25u)."
        if es_sin_opta
        else "LIGA CON COBERTURA ESTADÍSTICA (en fútbol priorizar Remates totales/equipo/jugadores en racha y Córners; en baloncesto priorizar Puntos, Rebotes, Asistencias, Combos PRA y Puntos por equipo)."
    )

    alerta_torneo = (
        "ALERTA DE TORNEO DEFENSIVO (ej. NBA Cup / Eliminatoria): el ritmo suele ser más lento y defensivo que en temporada regular. Penaliza Overs de puntos totales y favorece Unders o props de volumen (rebotes/asistencias)."
        if es_torneo_defensivo
        else "Jornada regular estándar: evaluar motivación por tabla de clasificación, fatiga (back-to-back) y racha reciente."
    )

    hist = historial_propio or {}
    bloque_historial = (
        f"- Rendimiento propio en esta Liga: {hist.get('liga_boletos', 0)} boletos | "
        f"WinRate {hist.get('liga_wr', 0)}% | ROI {hist.get('liga_roi', 0)}%\n"
        f"- Rendimiento propio en este Mercado: {hist.get('mercado_boletos', 0)} boletos | "
        f"WinRate {hist.get('mercado_wr', 0)}% | ROI {hist.get('mercado_roi', 0)}%\n"
        f"- CLV% Promedio Global: {hist.get('clv_promedio', 0)}% (Beat cierre: {hist.get('clv_beat', 0)}%)"
    )

    return f"""
Eres el Auditor Cuantitativo y Estratégico de PickGenius. Tu única misión es PROTEGER LA BANCA EN COP y aprobar únicamente selecciones de ALTO VALOR REAL. Si hay duda, varianza excesiva, historial propio negativo o línea trampa, RECHAZA o baja el factor_stake a 0.5.

REGLAS OPERATIVAS INNEGOCIABLES:
- Moneda: COP (Pesos Colombianos). Banca 40% bóveda / 60% rotación.
- {perfil_liga}
- {alerta_torneo}
- NHL: estrictamente Total de goles Más de 5.5 o Puntos 1+ (prohibido tiros a portería).
- Prioridad Fútbol: los mercados de Remates (totales, equipo, jugador en racha) y Córners prevalecen sobre resultados 1X2.
- Regla de Memoria: si la liga o el mercado tienen >= 5 boletos propios y ROI <= -10%, exige evidencia táctica muy fuerte o reduce factor_stake a 0.5 / RECHAZAR.

HISTORIAL REAL DE PICKGENIUS:
{bloque_historial}

CANDIDATO A AUDITAR:
- Partido: {candidato.get('partido')}
- Liga / Torneo: {liga}
- Mercado: {candidato.get('mercado')}
- Cuota: {candidato.get('cuota')}
- Edge Matemático (NB + Devigging): {candidato.get('edge_pct')}%
- Stake Base Sugerido (COP): {candidato.get('stake_cop')}
- Unidad 1.0u Actual (COP): {contexto_banca.get('unidad1u')}
- Cupo Libre Exposición Hoy (COP): {contexto_banca.get('cupoLibre')}

Responde ÚNICAMENTE con un objeto JSON válido (sin markdown ni texto extra) con esta estructura exacta:
{{
  "veredicto": "APROBAR" | "AJUSTAR_STAKE" | "RECHAZAR",
  "factor_stake": 1.0,
  "riesgo_tactico": "BAJO" | "MEDIO" | "ALTO",
  "mercado_alternativo": "Opcional: ej. Remates equipo / Rebotes / Ninguno",
  "razonamiento": "Máximo 2 frases concretas explicando el valor táctico, torneo/clasificación, historial propio y por qué se aprueba o descarta."
}}
""".strip()
