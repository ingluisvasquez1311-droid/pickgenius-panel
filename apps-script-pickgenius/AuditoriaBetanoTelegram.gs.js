/**
 * ============================================================================
 * PICKGENIUS FASE 8 (v4.0) — AUDITORÍA PREVIA PARA BETANO (FLUJO 2 PASOS)
 * Archivo: AuditoriaBetanoTelegram.gs
 *
 * - Usa construirPayloadPanel_() (sin fallbacks silenciosos de banca)
 * - Aplica REGLAS_MAESTRAS: Stop-Loss -15%, cuota >= 1.40, Premier Under 2.5,
 *   bloqueo Under 4.5 global y Under 3.5 en copas, NHL whitelist y topes por liga
 * - Registra vía registrarBoletoConLock_() (LockService + 17 cols + Unidades_Reales)
 * - Telegram en parse_mode: "HTML" con escapeHtml_() y Logs_Errores
 * - Fase 10: Validación marcaPartido_ y escritura de decisión en columna 12 (L)
 * ============================================================================
 */

function manejarCallbackAuditoriaBetano_(cbQuery) {
  const data = String(cbQuery.data || "");
  if (!data.startsWith("auditar:") && !data.startsWith("confirmar_betano:") && !data.startsWith("descartar_pick:")) {
    return false;
  }

  const chatId = String(cbQuery.message.chat.id);
  const messageId = cbQuery.message.message_id;
  const p = data.split(":");

  if (typeof responderCallbackTelegram_ === "function" && cbQuery.id) {
    try { responderCallbackTelegram_(cbQuery.id); } catch (e) {}
  }

  try {
    if (data.startsWith("auditar:")) {
      return ejecutarAuditoriaPreviaBetano_(chatId, parseInt(p[1], 10), p[2] || "");
    }
    if (data.startsWith("confirmar_betano:")) {
      return confirmarRegistroEnBetano_(chatId, messageId, parseInt(p[1], 10), parseInt(p[2], 10), p[3] || "");
    }
    if (data.startsWith("descartar_pick:")) {
      return descartarPickIA_(chatId, messageId, parseInt(p[1], 10), p[2] || "");
    }
  } catch (err) {
    const detalle = err && err.message ? err.message : String(err);
    registrarLog_("AuditoriaBetano_Crash", detalle);
    enviarMensajeTelegramConTeclado_(
      chatId,
      `🚨 <b>ERROR EN AUDITORÍA BETANO</b>\n<code>${escapeHtml_(detalle)}</code>`,
      null
    );
    return true;
  }
  return false;
}

/**
 * Paso 1: Audita el pick contra construirPayloadPanel_(), REGLAS_MAESTRAS y Calibracion_Quant.
 */
function ejecutarAuditoriaPreviaBetano_(chatId, filaIA, marcaEsperada) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const shIA = ss.getSheetByName("Boletos_IA_24h");
  const shCalib = ss.getSheetByName(CONFIG.HOJA_CALIBRACION);

  if (!shIA || isNaN(filaIA) || filaIA < 2 || filaIA > shIA.getLastRow()) {
    enviarMensajeTelegramConTeclado_(chatId, "⚠️ No se encontró el pick en <code>Boletos_IA_24h</code>.", null);
    return true;
  }

  // Leer fila del pick en Boletos_IA_24h
  const row = shIA.getRange(filaIA, 1, 1, 10).getValues()[0];
  const tipo = String(row[1] || "Simple").trim();
  const hora = (row[2] instanceof Date)
    ? Utilities.formatDate(row[2], CONFIG.ZONA_HORARIA, "HH:mm") + " COT"
    : String(row[2] || "").trim();
  const liga = String(row[3] || "").trim();
  const partido = String(row[4] || "").trim();
  const mercado = String(row[5] || "").trim();
  const cuota = toNum_(row[6]);

  if (!partido || cuota <= 1) {
    enviarMensajeTelegramConTeclado_(chatId, `⚠️ La fila #${filaIA} de <code>Boletos_IA_24h</code> no contiene un pick válido.`, null);
    return true;
  }

  if (marcaEsperada && marcaEsperada !== marcaPartido_(partido)) {
    enviarMensajeTelegramConTeclado_(chatId, "⚠️ Tarjeta obsoleta: la cartelera cambió. Espera la siguiente sincronización.", null);
    return true;
  }

  // Lectura estricta de banca, exposición y Stop-Loss (sin fallbacks)
  let payload;
  try {
    payload = construirPayloadPanel_();
  } catch (err) {
    registrarLog_("AuditoriaBetano_Banca", err.message);
    enviarMensajeTelegramConTeclado_(chatId, `🚨 <b>ERROR CRÍTICO DE BANCA:</b>\n${escapeHtml_(err.message)}`, null);
    return true;
  }

  // Bloqueo inmediato por Stop-Loss diario (-15%)
  if (payload.riesgo.stopLossActivo) {
    const msgSL =
      `🛑 <b>STOP-LOSS DIARIO ACTIVO (-15%)</b>\n\n` +
      `• P&amp;L hoy: <b>$${formatearCOP_(payload.riesgo.pnlHoy)} COP</b>\n` +
      `• Límite: <b>$${formatearCOP_(payload.riesgo.limiteStopLossCop)} COP</b>\n` +
      `⛔ No se aprueban nuevas entradas en Betano por hoy.`;
    enviarMensajeTelegramConTeclado_(chatId, msgSL, null);
    return true;
  }

  // Validar cuota mínima y reglas técnicas unificadas
  const evalTec = validarReglasTecnicasDeporte_(liga, mercado, tipo, cuota);
  if (!evalTec.permitido) {
    const msgRechazo =
      `⛔ <b>AUDITORÍA RECHAZADA — NO APOSTAR EN BETANO</b>\n\n` +
      `🏟️ <b>${escapeHtml_(partido)}</b> (${escapeHtml_(liga)})\n` +
      `🎯 Mercado: ${escapeHtml_(mercado)} @ <code>${cuota.toFixed(2)}</code>\n` +
      `❌ Motivo: ${escapeHtml_(evalTec.motivo)}`;
    enviarMensajeTelegramConTeclado_(chatId, msgRechazo, null);
    return true;
  }

  const unidad1u = payload.banca.unidad1u;
  const _shBol = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.HOJA_BOLETOS);
const _exp = (_shBol && typeof calcularExposicionPorFecha_ === 'function')
  ? calcularExposicionPorFecha_(_shBol)
  : { exposicionHoy: payload.exposicion.stakeActivo || 0, exposicionFutura: 0 };

const PORCENTAJE_TECHO = 0.40;
const _baseRotacion = (payload.banca && payload.banca.rotacion60)
  ? payload.banca.rotacion60
  : ((payload.exposicion.techo20 || 0) / 0.20);
const _techoAmpliado = Math.round(_baseRotacion * PORCENTAJE_TECHO);
const cupoLibre = Math.max(0, _techoAmpliado - _exp.exposicionHoy);

  // Consultar factor de calibración por liga y cruzar con tope de REGLAS_MAESTRAS
  const factorLiga = obtenerFactorLigaCalibracion_(shCalib, liga);
  const factorFinal = Math.min(evalTec.factorMax, factorLiga.factor);
  let stakeSugerido = Math.round(unidad1u * factorFinal);

  // Si hay cupo pero el cálculo cae bajo el piso mínimo de Betano ($500 COP), ajustar a $500
  if (stakeSugerido < 500 && cupoLibre >= 500) {
    stakeSugerido = 500;
  }

  // Proteger techo simultáneo del 40%
  if (stakeSugerido > cupoLibre) {
    stakeSugerido = Math.max(0, Math.floor(cupoLibre));
  }

  if (cupoLibre < 500 || stakeSugerido < 500) {
    enviarMensajeTelegramConTeclado_(
      chatId,
      `🛡️ <b>CUPO INSUFICIENTE (TECHO 40%)</b>\nCupo libre actual: <b>$${formatearCOP_(cupoLibre)} COP</b>. Espera liquidación antes de abrir otro boleto en Betano.`,
      null
    );
    return true;
  }

  const retornoPot = Math.round(stakeSugerido * cuota);
  const cashOut85 = Math.round(retornoPot * 0.85);
  const estadoVeredicto = (factorFinal >= 1.0)
    ? "✅ APTO PARA BETANO (1.0u)"
    : `🟡 APTO SELECTIVO (${factorFinal}u)`;

  const texto =
    `🔍 <b>AUDITORÍA PICKGENIUS → BETANO (v4)</b>\n\n` +
    `<b>Veredicto:</b> ${estadoVeredicto}\n` +
    `🏟️ <b>Partido:</b> ${escapeHtml_(partido)} (${escapeHtml_(hora)})\n` +
    `🏆 <b>Liga:</b> ${escapeHtml_(liga)} (${escapeHtml_(factorLiga.etiqueta)})\n` +
    `🎯 <b>Mercado Betano:</b> ${escapeHtml_(mercado)}\n` +
    `📈 <b>Cuota:</b> <code>${cuota.toFixed(2)}</code>\n` +
    `📌 <b>Guía Técnica:</b> ${escapeHtml_(evalTec.notaTecnica)}\n\n` +
    `💰 <b>Stake Sugerido:</b> $${formatearCOP_(stakeSugerido)} COP\n` +
    `🏆 <b>Retorno Potencial:</b> $${formatearCOP_(retornoPot)} COP\n` +
    `⚡ <b>Regla Cash Out (85%):</b> Cerrar si ofrece ≥ $${formatearCOP_(cashOut85)} COP\n` +
    `🛡️ <b>Cupo Libre 40%:</b> $${formatearCOP_(cupoLibre)} COP\n\n` +
    `👇 <b>Confirma solo cuando vayas a meter el boleto en Betano:</b>`;

  const marca = marcaPartido_(partido);
  const teclado = {
    inline_keyboard: [
      [
        {
          text: "✅ Confirmar en Betano ($" + formatearCOP_(stakeSugerido) + " COP)",
          callback_data: "confirmar_betano:" + filaIA + ":" + stakeSugerido + ":" + marca
        }
      ],
      [
        {
          text: "❌ Descartar Pick",
          callback_data: "descartar_pick:" + filaIA + ":" + marca
        }
      ]
    ]
  };

  enviarMensajeTelegramConTeclado_(chatId, texto, teclado);
  return true;
}

/**
 * Paso 2: Registra el boleto confirmado vía registrarBoletoConLock_() (LockService + 17 cols).
 */
function confirmarRegistroEnBetano_(chatId, messageId, filaIA, stakeCop, marcaEsperada) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const shIA = ss.getSheetByName("Boletos_IA_24h");
  if (!shIA || isNaN(filaIA) || filaIA < 2 || filaIA > shIA.getLastRow()) return true;

  const row = shIA.getRange(filaIA, 1, 1, 12).getValues()[0];
  const liga = String(row[3] || "Otras").trim();
  const partido = String(row[4] || "").trim();
  const mercado = String(row[5] || "").trim();
  const cuota = toNum_(row[6]);
  const decisionPrevia = String(row[11] || "").trim();

  if (marcaEsperada && marcaEsperada !== marcaPartido_(partido)) {
    limpiarBotonesTelegram_(chatId, messageId);
    enviarMensajeTelegramConTeclado_(chatId, "⚠️ Tarjeta obsoleta: la cartelera cambió. No se registró nada.", null);
    return true;
  }
  if (/^(Aprobado Betano|Enviado a Auditados)/i.test(decisionPrevia)) {
    enviarMensajeTelegramConTeclado_(
      chatId,
      `ℹ️ El pick #${filaIA} ya fue registrado previamente (<b>${escapeHtml_(decisionPrevia)}</b>).`,
      null
    );
    return true;
  }

  const res = registrarBoletoConLock_({
    liga: liga, partido: partido, mercado: mercado, cuota: cuota, stake: stakeCop,
    origen: "PickGenius Auditor Betano", casa: "Betano",
    veredicto: "Auditado y aprobado para Betano vía Telegram (v4)"
  });

  if (res.ok) {
    shIA.getRange(filaIA, 12).setValue("Aprobado Betano (#" + res.fila + ")");
    SpreadsheetApp.flush();
    limpiarBotonesTelegram_(chatId, messageId);
  }
  enviarMensajeTelegramConTeclado_(chatId, res.mensaje, null);
  return true;
}

function descartarPickIA_(chatId, messageId, filaIA, marcaEsperada) {
  const shIA = SpreadsheetApp.getActiveSpreadsheet().getSheetByName("Boletos_IA_24h");
  if (shIA && filaIA >= 2 && filaIA <= shIA.getLastRow()) {
    const partido = String(shIA.getRange(filaIA, 5).getValue() || "").trim();
    if (marcaEsperada && marcaEsperada !== marcaPartido_(partido)) {
      limpiarBotonesTelegram_(chatId, messageId);
      enviarMensajeTelegramConTeclado_(chatId, "⚠️ Tarjeta obsoleta: la cartelera cambió. No se modificó nada.", null);
      return true;
    }
    shIA.getRange(filaIA, 12).setValue("Descartar");
  }
  limpiarBotonesTelegram_(chatId, messageId);
  enviarMensajeTelegramConTeclado_(chatId, `🗑️ Pick #${filaIA} descartado. No se registró en <code>Boletos_Auditados</code>.`, null);
  return true;
}

/**
 * Reglas técnicas unificadas con REGLAS_MAESTRAS (Code.gs).
 */
function validarReglasTecnicasDeporte_(liga, mercado, tipo, cuota) {
  const l = String(liga || "").toLowerCase();
  const m = String(mercado || "").toLowerCase();
  const esCombinada = String(tipo || "").toLowerCase().includes("combinada") || String(tipo || "").toLowerCase().includes("polla");
  const topes = REGLAS_MAESTRAS.topes_unidades_por_liga;

  // 0. Cuota mínima obligatoria
  if (cuota < REGLAS_MAESTRAS.cuota_minima) {
    return {
      permitido: false,
      motivo: `Cuota ${cuota.toFixed(2)} por debajo del mínimo exigido (${REGLAS_MAESTRAS.cuota_minima}).`
    };
  }

  // 0.1 Bloqueo global de trampas de goles alternativos (Menos de 4.5 / Under 4.5)
  if (
    (m.includes("menos de 4.5") || m.includes("under 4.5") || m.includes("menos 4.5") || m.includes("-4.5")) &&
    (m.includes("gol") || m.includes("alternativo") || m.includes("total"))
  ) {
    return {
      permitido: false,
      motivo: 'Trampa de goleada: PROHIBIDO "Menos de 4.5 goles". Buscar Remates Totales o Córners en Betano.'
    };
  }

  // 0.2 Bloqueo de Menos de 3.5 goles en copas / rondas eliminatorias desparejas
  const esCopa = /cup|copa|beker|pokal|round|ronda|conference|trofeo|taça/i.test(l);
  if (
    esCopa &&
    (m.includes("menos de 3.5") || m.includes("under 3.5") || m.includes("menos 3.5")) &&
    (m.includes("gol") || m.includes("alternativo") || m.includes("total"))
  ) {
    return {
      permitido: false,
      motivo: 'Copa despareja: PROHIBIDO "Menos de 3.5 goles". Priorizar Remates del Favorito o Córners.'
    };
  }

  // 1. Premier League / Inglaterra: prohibido Menos de 2.5 Goles
  if (
    (l.includes("premier") || l.includes("inglaterra") || l.includes("epl") || l.includes("england")) &&
    (m.includes("menos de 2.5") || m.includes("under 2.5") || m.includes("menos 2.5"))
  ) {
    return { permitido: false, motivo: 'Regla Premier/Inglaterra: PROHIBIDO "Menos de 2.5 Goles".' };
  }

  // 2. NHL Whitelist estricta: SOLO Puntos 1+ o Total de Goles Más de 5.5 (máx 0.5u)
  if (l.includes("nhl") || l.includes("hockey")) {
    const esPuntos = m.includes("puntos 1+") || m.includes("1+ punto") || m.includes("1+ pts");
    const esTotalGoles = (m.includes("más de 5.5") || m.includes("mas de 5.5") || m.includes("over 5.5") || m.includes("+5.5")) &&
      m.includes("gol");
    if (!esPuntos && !esTotalGoles) {
      return { permitido: false, motivo: 'Regla NHL: Solo se permite "Puntos 1+" o "Total de goles Más de 5.5".' };
    }
    return {
      permitido: true,
      factorMax: topes.nhl,
      notaTecnica: "NHL controlado (máx 0.5u): solo Puntos 1+ o Total de goles Más de 5.5."
    };
  }

  // 3. NBA / Baloncesto (máx 0.5u según REGLAS_MAESTRAS)
  if (l.includes("nba") || l.includes("ncaa") || l.includes("euroliga") || l.includes("fiba")) {
    return {
      permitido: true,
      factorMax: topes.nba,
      notaTecnica: "Baloncesto (máx 0.5u): priorizar Rebotes/Asistencias, Puntos Totales o Hándicap."
    };
  }

  // 4. Frenos específicos (LaLiga / Curazao -> máx 0.25u)
  if (l.includes("laliga") || l.includes("la liga") || l.includes("curazao")) {
    return {
      permitido: true,
      factorMax: topes.laliga,
      notaTecnica: "Liga con freno activo (máx 0.25u): priorizar Córners o Remates con Doble Candado."
    };
  }

  // 5. Fútbol Opta Tier-1 vs secundarias
  const esOpta = /premier|serie\s*a|bundesliga|ligue\s*1|champions|europa|conference|brasileir|liga\s*mx|argentina|eredivisie|betplay|primeira/i.test(liga);
  if (esOpta) {
    return {
      permitido: true,
      factorMax: esCombinada ? 0.5 : topes.default,
      notaTecnica: "Fútbol Opta Tier-1: prioridad absoluta a Remates Totales y Tiros de Esquina."
    };
  }

  return {
    permitido: true,
    factorMax: 0.5,
    notaTecnica: "Liga estándar (sin Opta): restringir a 1X2 o Total de Goles (máx 0.5u)."
  };
}

function obtenerFactorLigaCalibracion_(shCalib, liga) {
  if (!shCalib || shCalib.getLastRow() < 12) return { factor: 1.0, etiqueta: "Estándar" };
  const vals = shCalib.getRange("A12:J30").getValues();
  const lNorm = String(liga || "").toLowerCase();
  for (let i = 0; i < vals.length; i++) {
    const lRow = String(vals[i][0] || "").toLowerCase();
    const ajuste = String(vals[i][9] || "");
    if (lRow && (lNorm.includes(lRow) || lRow.includes(lNorm))) {
      if (ajuste.includes("0.25u")) return { factor: 0.25, etiqueta: "Frenar 0.25u" };
      if (ajuste.includes("0.5u")) return { factor: 0.5, etiqueta: "Selectivo 0.5u" };
      if (ajuste.includes("1.0u")) return { factor: 1.0, etiqueta: "Escalar 1.0u" };
    }
  }
  return { factor: 0.5, etiqueta: "Muestra baja 0.5u" };
}

function formatearCOP_(n) {
  return Math.round(n || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

function enviarMensajeTelegramConTeclado_(chatId, htmlText, replyMarkup) {
  const token = getTelegramToken_();
  if (!token || !chatId) return;

  const payload = { chat_id: chatId, text: htmlText, parse_mode: "HTML" };
  if (replyMarkup) payload.reply_markup = replyMarkup;

  const resp = UrlFetchApp.fetch("https://api.telegram.org/bot" + token + "/sendMessage", {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify(payload),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200) {
    const errBody = resp.getContentText();
    registrarLog_("Telegram_Teclado_Error", `HTTP ${resp.getResponseCode()}: ${errBody}`);
    const plano = String(htmlText || "").replace(/<[^>]+>/g, "") + `\n\n[Aviso técnico HTTP ${resp.getResponseCode()}]`;
    UrlFetchApp.fetch("https://api.telegram.org/bot" + token + "/sendMessage", {
      method: "post",
      contentType: "application/json",
      payload: JSON.stringify({ chat_id: chatId, text: plano }),
      muteHttpExceptions: true
    });
  }
}

