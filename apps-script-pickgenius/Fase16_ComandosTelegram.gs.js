/**
 * ============================================================================
 * PICKGENIUS FASE 16 — CENTRO DE MANDO TOTAL DESDE TELEGRAM
 * Archivo: Fase16_ComandosTelegram.gs
 *
 * Conectar con 1 línea dentro de tu doPost(e) existente:
 *   if (procesarComandoFase16_(texto)) return;
 * ============================================================================
 */

function procesarComandoFase16_(textoRaw) {
  const cmd = String(textoRaw || '').trim().toLowerCase();
  if (!cmd.startsWith('/')) return false;

  if (cmd === '/banca') {
    enviarResumenBancaTelegram_();
    return true;
  }
  if (cmd === '/pendientes') {
    enviarPendientesTelegram_();
    return true;
  }
  if (cmd === '/clv') {
    if (typeof actualizarCLVPendientes === 'function') actualizarCLVPendientes();
    enviarTelegram_('✅ <b>CLV% actualizado</b> sobre tus boletos pendientes.');
    return true;
  }
  if (cmd === '/inplay on') {
    if (typeof activarTriggerInPlay === 'function') activarTriggerInPlay();
    enviarTelegram_('🟢 <b>Monitor In-Play ACTIVADO</b> (cada 10 min, 07:00–22:00 COT).');
    return true;
  }
  if (cmd === '/inplay off') {
    if (typeof desactivarTriggerInPlay === 'function') desactivarTriggerInPlay();
    enviarTelegram_('🔴 <b>Monitor In-Play PAUSADO</b>.');
    return true;
  }
  if (cmd === '/steam on') {
    if (typeof activarTriggerSteamMoves === 'function') activarTriggerSteamMoves();
    enviarTelegram_('🟢 <b>Detector de Steam Moves ACTIVADO</b> (cada 15 min).');
    return true;
  }
  if (cmd === '/steam off') {
    ScriptApp.getProjectTriggers().forEach(t => {
      if (t.getHandlerFunction() === 'detectarSteamMoves') ScriptApp.deleteTrigger(t);
    });
    enviarTelegram_('🔴 <b>Detector de Steam Moves PAUSADO</b>.');
    return true;
  }
  if (cmd === '/estado') {
    enviarEstadoSistemaTelegram_();
    return true;
  }

  return false; // No era un comando de Fase 16; sigue el flujo normal de tu bot
}

function enviarResumenBancaTelegram_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hojaBoletos = ss.getSheetByName(CONFIG.HOJA_BOLETOS);

  const resumen = obtenerResumenBanca4060_(ss);
  const boveda = resumen.boveda40;
  const operativo = resumen.rotacion60;
  const total = resumen.bancaTotal;
  const u1 = resumen.unidad1u;
  const techo20 = Math.round(operativo * 0.20);

  let expActual = 0;
  let cantPend = 0;
  if (hojaBoletos && hojaBoletos.getLastRow() >= 2) {
    const datos = hojaBoletos.getDataRange().getValues();
    const h = datos[0].map(x => String(x || '').trim().toLowerCase());
    const iEst = h.indexOf('estado');
    const iStk = h.indexOf('stake_cop') !== -1 ? h.indexOf('stake_cop') : h.indexOf('stake');
    for (let i = 1; i < datos.length; i++) {
      if (String(datos[i][iEst] || '').trim().toLowerCase() === 'pendiente') {
        expActual += Number(datos[i][iStk]) || 0;
        cantPend++;
      }
    }
  }

  const cupo = Math.max(0, techo20 - expActual);
  const pctExp = operativo > 0 ? ((expActual / operativo) * 100).toFixed(1) : '0.0';

  const msg =
    `💰 <b>BANCA PICKGENIUS (40/60)</b>\n\n` +
    `🏦 Total: <b>$${total.toLocaleString('es-CO')} COP</b>\n` +
    `🔒 Bóveda (40%): <b>$${boveda.toLocaleString('es-CO')} COP</b>\n` +
    `⚡ Operativo (60%): <b>$${operativo.toLocaleString('es-CO')} COP</b>\n` +
    `🎯 Unidad Base (1.0u): <b>$${u1.toLocaleString('es-CO')} COP</b>\n\n` +
    `🛡️ <b>CONTROL DE RIESGO</b>\n` +
    `📌 Pendientes: <b>${cantPend}</b> ($${expActual.toLocaleString('es-CO')} COP | <b>${pctExp}%</b>)\n` +
    `✅ Cupo libre (Techo 20%): <b>$${cupo.toLocaleString('es-CO')} COP</b>`;

  enviarTelegram_(msg);
}

function enviarPendientesTelegram_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hoja = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  if (!hoja || hoja.getLastRow() < 2) {
    enviarTelegram_('📭 No hay boletos registrados.');
    return;
  }

  const datos = hoja.getDataRange().getValues();
  const h = datos[0].map(x => String(x || '').trim().toLowerCase());
  const iPart = h.indexOf('partido');
  const iMerc = h.indexOf('mercado');
  const iCuota = h.indexOf('cuota');
  const iStk = h.indexOf('stake_cop') !== -1 ? h.indexOf('stake_cop') : h.indexOf('stake');
  const iEst = h.indexOf('estado');
  const iClv = h.indexOf('clv_%');

  const abiertos = [];
  for (let i = 1; i < datos.length; i++) {
    if (String(datos[i][iEst] || '').trim().toLowerCase() === 'pendiente') {
      abiertos.push(datos[i]);
    }
  }

  if (abiertos.length === 0) {
    enviarTelegram_('✅ No tienes boletos pendientes en este momento.');
    return;
  }

  let msg = `📋 <b>BOLETOS PENDIENTES (${abiertos.length})</b>\n\n`;
  abiertos.slice(0, 10).forEach((r, idx) => {
    const stk = Number(r[iStk] || 0).toLocaleString('es-CO');
    const clvNum = (iClv !== -1 && r[iClv] !== '') ? Number(String(r[iClv]).replace('%', '').replace(',', '.')) : NaN;
    const clvVal = !isNaN(clvNum) ? `${(Math.abs(clvNum) <= 1 ? clvNum * 100 : clvNum).toFixed(1)}%` : 'N/D';

    msg +=
      `${idx + 1}. <b>${escapeHtml_(r[iPart])}</b>\n` +
      `   🎯 ${escapeHtml_(r[iMerc])} | @<b>${r[iCuota]}</b> | $${stk} | CLV: <b>${clvVal}</b>\n`;
  });

  enviarTelegram_(msg);
}

function enviarEstadoSistemaTelegram_() {
  const triggers = ScriptApp.getProjectTriggers().map(t => t.getHandlerFunction());
  const on = fn => triggers.includes(fn) ? '🟢 ON' : '🔴 OFF';

  const msg =
    `⚙️ <b>ESTADO DEL ECOSISTEMA PICKGENIUS</b>\n\n` +
    `• Monitor In-Play: ${on('escanearPartidosInPlay')}\n` +
    `• Steam Moves: ${on('detectarSteamMoves')}\n` +
    `• Captura CLV%: ${on('actualizarCLVPendientes')}\n` +
    `• Archivado Mensual: ${on('archivarBoletosMensualesYLimpiarLogs')}\n\n` +
    `📱 <b>COMANDOS RÁPIDOS</b>\n` +
    `/banca — Saldo 40/60 y cupo 20%\n` +
    `/pendientes — Boletos abiertos y CLV\n` +
    `/clv — Actualizar CLV ahora\n` +
    `/inplay on | /inplay off\n` +
    `/steam on | /steam off`;

  enviarTelegram_(msg);
}

function probarBancaTelegram() {
  enviarResumenBancaTelegram_();
}

function escapeHtmlF16_(txt) {
  return String(txt || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function probarPendientesTelegram() {
  enviarPendientesTelegram_();
}

function enviarMenuInteractivo_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const resumenBanca = obtenerResumenBanca4060_(ss);
  const operativo = resumenBanca.rotacion60;
  const techo20 = Math.round(operativo * 0.20);

  const triggers = ScriptApp.getProjectTriggers().map(t => t.getHandlerFunction());
  const inplayON = triggers.includes('escanearPartidosInPlay');
  const steamON = triggers.includes('detectarSteamMoves');

  const teclado = {
    inline_keyboard: [
      [
        { text: '💰 Banca', callback_data: 'cmd_banca' },
        { text: '📋 Pendientes', callback_data: 'cmd_pendientes' }
      ],
      [
        { text: inplayON ? '🔴 In-Play OFF' : '🟢 In-Play ON', callback_data: inplayON ? 'cmd_inplay_off' : 'cmd_inplay_on' },
        { text: steamON ? '🔴 Steam OFF' : '🟢 Steam ON', callback_data: steamON ? 'cmd_steam_off' : 'cmd_steam_on' }
      ],
      [
        { text: '🔄 Actualizar CLV%', callback_data: 'cmd_clv' },
        { text: '📊 Estado General', callback_data: 'cmd_estado' }
      ]
    ]
  };

  const msg = `⚡ <b>CENTRO DE MANDO INTERACTIVO</b>\nOperativo: $${operativo.toLocaleString('es-CO')} | Techo 20%: $${techo20.toLocaleString('es-CO')}\n\nSelecciona una acción:`;

  const payload = {
    method: 'sendMessage',
    chat_id: getTelegramChatIdObligatorio_(),
    text: msg,
    parse_mode: 'HTML',
    reply_markup: JSON.stringify(teclado)
  };

  UrlFetchApp.fetch('https://api.telegram.org/bot' + getTelegramToken_() + '/', {
    method: 'post',
    payload: payload
  });
}

function probarMenuInteractivo() {
  enviarMenuInteractivo_();
}

function obtenerResumenBanca4060_(ss) {
  const hoja = ss.getSheetByName('Banca_40_60');
  if (!hoja) throw new Error('No se encontró la pestaña Banca_40_60');

  const datos = hoja.getDataRange().getValues();
  const normalizar = (txt) =>
    String(txt || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .trim();

  const buscarValor = (palabrasClave) => {
    for (let i = 0; i < datos.length; i++) {
      const etiqueta = normalizar(datos[i][0]);
      if (palabrasClave.some((k) => etiqueta.includes(k))) {
        for (let c = 1; c < datos[i].length; c++) {
          const val = Number(datos[i][c]);
          if (datos[i][c] !== '' && !isNaN(val)) return val;
        }
      }
    }
    return 0;
  };

  const bancaTotal = buscarValor(['banca total actual', 'banca total']);
  const boveda40 = buscarValor(['boveda blindada', 'boveda (40%)', 'boveda 40']) || Math.round(bancaTotal * 0.40);
  const rotacion60 = buscarValor(['rotacion activa', 'operativo (60%)', 'base operativa']) || Math.round(bancaTotal * 0.60);
  const unidad1u = buscarValor(['valor de 1 unidad', 'unidad base', '1.0u']) || Math.round(rotacion60 * 0.025);

  return {
    bancaTotal: Math.round(bancaTotal),
    boveda40: Math.round(boveda40),
    rotacion60: Math.round(rotacion60),
    unidad1u: Math.round(unidad1u),
  };
}
