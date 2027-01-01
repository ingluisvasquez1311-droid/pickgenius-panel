/**
 * ============================================================================
 * PICKGENIUS — CIERRE MÓVIL DE PENDIENTES CON BOTONES (FASE 8 / v4.0)
 * Archivo: CierreMovilTelegram.gs
 *
 * - /pendientes envía una tarjeta por cada boleto en estado "Pendiente"
 * - Botones inline: ✅ Ganado | ❌ Perdido | ♻️ Nulo
 * - Delega la liquidación a liquidarBoletoSeguro_() (LockService + solo Pendientes)
 * - Usa getTelegramToken_(), getTelegramChatIdObligatorio_() y registrarLog_()
 * ============================================================================
 */

function obtenerConfigCierre_() {
  return {
    BOT_TOKEN: (typeof getTelegramToken_ === 'function') ? getTelegramToken_() : '',
    CHAT_ID: (typeof getTelegramChatIdObligatorio_ === 'function') ? getTelegramChatIdObligatorio_() : ''
  };
}

function enviarTarjetasPendientesCierre_(chatIdDestino) {
  const cfg = obtenerConfigCierre_();
  const chatId = String(chatIdDestino || cfg.CHAT_ID || '').trim();
  if (!cfg.BOT_TOKEN || !chatId) return;

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const nombreHoja = (typeof CONFIG !== 'undefined' && CONFIG.HOJA_BOLETOS) ? CONFIG.HOJA_BOLETOS : 'Boletos_Auditados';
  const hoja = ss.getSheetByName(nombreHoja);
  if (!hoja || hoja.getLastRow() < 2) {
    enviarMensajeCierre_(chatId, '📋 No hay boletos en <code>Boletos_Auditados</code>.', null);
    return;
  }

  const datos = hoja.getRange(2, 1, hoja.getLastRow() - 1, 12).getValues();
  const pendientes = [];

  for (let i = 0; i < datos.length; i++) {
    const estado = String(datos[i][6] || '').trim();
    const partido = String(datos[i][2] || '').trim();
    if (!partido || !/^Pendiente$/i.test(estado)) continue;

    pendientes.push({
      fila: i + 2,
      partido: partido,
      mercado: String(datos[i][3] || '').trim(),
      cuota: Number(String(datos[i][4] || '0').replace(',', '.')) || 0,
      stake: Number(datos[i][5]) || 0,
      liga: String(datos[i][11] || 'Otras').trim()
    });
  }

  if (pendientes.length === 0) {
    enviarMensajeCierre_(chatId, '✅ <b>0 boletos pendientes</b> por liquidar en este momento.', null);
    return;
  }

  pendientes.forEach(p => {
    const retornoPot = Math.round(p.stake * p.cuota);
    const texto =
      `⏳ <b>BOLETO PENDIENTE (Fila #${p.fila})</b>\n` +
      `🏟️ <b>${escaparHtmlCierre_(p.partido)}</b> (${escaparHtmlCierre_(p.liga)})\n` +
      `🎯 ${escaparHtmlCierre_(p.mercado)} @ <code>${p.cuota.toFixed(2)}</code>\n` +
      `💰 Stake: <b>$${formatoCopCierre_(p.stake)} COP</b> | Retorno Pot.: $${formatoCopCierre_(retornoPot)} COP\n` +
      `<i>Para Cash Out escribe:</i> <code>/cerrar ${p.fila} | Cash Out | MONTO</code>`;

    const teclado = {
      inline_keyboard: [[
        { text: '✅ Ganado', callback_data: `cerrar|${p.fila}|Ganado` },
        { text: '❌ Perdido', callback_data: `cerrar|${p.fila}|Perdido` },
        { text: '♻️ Nulo', callback_data: `cerrar|${p.fila}|Nulo` }
      ]]
    };

    enviarMensajeCierre_(chatId, texto, teclado);
  });
}

function manejarCallbackCierreMovil_(cbQuery) {
  if (!cbQuery || !cbQuery.data) return false;
  const data = String(cbQuery.data);
  if (data.indexOf('cerrar|') !== 0) return false;

  const cfg = obtenerConfigCierre_();
  const chatId = cbQuery.message && cbQuery.message.chat ? String(cbQuery.message.chat.id) : '';
  if (!cfg.CHAT_ID || chatId !== cfg.CHAT_ID) return true;

  const partes = data.split('|');
  const fila = parseInt(partes[1], 10);
  const nuevoEstado = String(partes[2] || '').trim();

  const res = (typeof liquidarBoletoSeguro_ === 'function')
    ? liquidarBoletoSeguro_(fila, nuevoEstado, null)
    : { ok: false, mensaje: '⚠️ Falta liquidarBoletoSeguro_() en Code.gs.' };

  responderCallbackCierre_(cbQuery.id, res.ok ? `Fila #${fila}: ${nuevoEstado}` : 'No se pudo liquidar');
  editarMensajeCierre_(chatId, cbQuery.message.message_id, res.mensaje);
  return true;
}

function enviarMensajeCierre_(chatId, texto, replyMarkup) {
  const token = obtenerConfigCierre_().BOT_TOKEN;
  if (!token || !chatId) return;

  const payload = { chat_id: String(chatId), text: texto, parse_mode: 'HTML' };
  if (replyMarkup) payload.reply_markup = replyMarkup;

  const resp = UrlFetchApp.fetch('https://api.telegram.org/bot' + token + '/sendMessage', {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify(payload),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === 'function') {
    registrarLog_('Cierre_Send_Error', `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function editarMensajeCierre_(chatId, messageId, texto) {
  const token = obtenerConfigCierre_().BOT_TOKEN;
  if (!token || !chatId || !messageId) return;

  const resp = UrlFetchApp.fetch('https://api.telegram.org/bot' + token + '/editMessageText', {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      chat_id: String(chatId),
      message_id: messageId,
      text: texto,
      parse_mode: 'HTML'
    }),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === 'function') {
    registrarLog_('Cierre_Edit_Error', `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function responderCallbackCierre_(callbackId, texto) {
  const token = obtenerConfigCierre_().BOT_TOKEN;
  if (!token || !callbackId) return;

  const resp = UrlFetchApp.fetch('https://api.telegram.org/bot' + token + '/answerCallbackQuery', {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      callback_query_id: callbackId,
      text: String(texto || '').substring(0, 190)
    }),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === 'function') {
    registrarLog_('Cierre_Callback_Error', `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function formatoCopCierre_(num) {
  return Math.round(Number(num) || 0).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

function escaparHtmlCierre_(txt) {
  return (typeof escapeHtml_ === 'function')
    ? escapeHtml_(txt)
    : String(txt || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}