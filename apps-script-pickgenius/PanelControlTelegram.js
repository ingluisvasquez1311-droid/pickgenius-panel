/**
 * ============================================================================
 * PICKGENIUS — CENTRO DE CONTROL MÓVIL TELEGRAM + GITHUB ACTIONS (FASE 8 / v4.0)
 * Archivo: PanelControlTelegram.gs
 *
 * - Usa getTelegramToken_() y getTelegramChatIdObligatorio_() (Code.gs v4.0)
 * - Bloquea cualquier mensaje o callback si falta TELEGRAM_CHAT_ID o no coincide
 * - Evita triggers duplicados al alternar automatizaciones desde Telegram
 * - Registra errores HTTP de Telegram y GitHub en Logs_Errores
 * - Muestra semáforo Stop-Loss (-15%), Disciplina Real y Quant_Dashboard
 * ============================================================================
 */

// ----------------------------------------------------------------------------
// 1. CONFIGURACIÓN DE GITHUB (SEGURA CONTRA SOBRESCRITURA ACCIDENTAL)
// ----------------------------------------------------------------------------
function configurarCredencialesGitHub() {
  const props = PropertiesService.getScriptProperties();

  const nuevosValores = {
    GITHUB_OWNER: 'ingluisvasquez1311-droid',
    GITHUB_REPO: 'pickgenius-panel',
    GITHUB_WORKFLOW: props.getProperty('GITHUB_WORKFLOW') || 'actualizar-marcadores.yml',
    GITHUB_BRANCH: 'main'
  };

  // Solo actualiza GITHUB_TOKEN si se reemplazó el placeholder explícitamente
  const tokenManual = 'PEGA_AQUI_TU_TOKEN_GITHUB';
  if (tokenManual && tokenManual !== 'PEGA_AQUI_TU_TOKEN_GITHUB') {
    nuevosValores.GITHUB_TOKEN = tokenManual;
  }

  props.setProperties(nuevosValores);
  Logger.log('✅ Propiedades de GitHub verificadas/guardadas sin sobrescribir tokens existentes.');
}

function obtenerConfigPanel_() {
  const props = PropertiesService.getScriptProperties();
  const token = (typeof getTelegramToken_ === 'function')
    ? getTelegramToken_()
    : String(props.getProperty('TELEGRAM_BOT_TOKEN') || props.getProperty('TELEGRAM_TOKEN') || '').trim();
  const chatId = (typeof getTelegramChatIdObligatorio_ === 'function')
    ? getTelegramChatIdObligatorio_()
    : String(props.getProperty('TELEGRAM_CHAT_ID') || '').trim();

  return {
    BOT_TOKEN: token,
    CHAT_ID: chatId,
    GH_OWNER: String(props.getProperty('GITHUB_OWNER') || 'ingluisvasquez1311-droid').trim(),
    GH_REPO: String(props.getProperty('GITHUB_REPO') || 'pickgenius-panel').trim(),
    GH_WORKFLOW: String(props.getProperty('GITHUB_WORKFLOW') || 'actualizar-marcadores.yml').trim(),
    GH_BRANCH: String(props.getProperty('GITHUB_BRANCH') || 'main').trim(),
    GH_TOKEN: String(props.getProperty('GITHUB_TOKEN') || '').trim()
  };
}

// ----------------------------------------------------------------------------
// 2. ENRUTADOR PRINCIPAL PARA doPost(e)
// ----------------------------------------------------------------------------
function manejarPanelControlTelegram_(update) {
  if (!update) return false;
  const cfg = obtenerConfigPanel_();

  // Seguridad obligatoria: sin TELEGRAM_CHAT_ID configurado se rechaza todo
  if (!cfg.CHAT_ID) {
    if (typeof registrarLog_ === 'function') {
      registrarLog_('PanelControl_Auth', 'TELEGRAM_CHAT_ID no configurado. Acceso bloqueado.');
    }
    return false;
  }

  // A. Comandos de texto: /menu o /panel
  if (update.message && update.message.text) {
    const chatId = String(update.message.chat.id);
    if (chatId !== cfg.CHAT_ID) {
      if (typeof registrarLog_ === 'function') {
        registrarLog_('PanelControl_Auth', 'Comando /menu rechazado de chat no autorizado: ' + chatId);
      }
      return false;
    }

    const texto = String(update.message.text).trim();
    if (/^\/(menu|panel)(@\w+)?$/i.test(texto)) {
      enviarMenuPrincipalPanel_(chatId, null);
      return true;
    }
  }

  // B. Clics en botones inline: panel|...
  if (update.callback_query && update.callback_query.data) {
    const data = String(update.callback_query.data);
    if (data.indexOf('panel|') !== 0) return false;

    const chatId = update.callback_query.message && update.callback_query.message.chat
      ? String(update.callback_query.message.chat.id)
      : '';
    if (chatId !== cfg.CHAT_ID) {
      if (typeof registrarLog_ === 'function') {
        registrarLog_('PanelControl_Auth', 'Callback panel| rechazado de chat no autorizado: ' + chatId);
      }
      return false;
    }

    const msgId = update.callback_query.message.message_id;
    const cbId = update.callback_query.id;
    const partes = data.split('|');
    const accion = partes[1] || '';
    const sub = partes[2] || '';

    try {
      if (accion === 'home') {
        responderCallbackPanel_(cbId, '🏠 Menú principal');
        enviarMenuPrincipalPanel_(chatId, msgId);
        return true;
      }

      if (accion === 'sync_all') {
        responderCallbackPanel_(cbId, '⚡ Actualizando todas las hojas...');
        const resumen = actualizarTodoElSheetCompleto_();
        editarMensajePanel_(chatId, msgId, resumen, tecladoVolverPanel_('home'));
        return true;
      }

      if (accion === 'quant_status') {
        responderCallbackPanel_(cbId, '⚡ Leyendo Quant_Dashboard...');
        const resumenQuant = leerQuantDashboardPanel_();
        editarMensajePanel_(chatId, msgId, resumenQuant, tecladoVolverPanel_('home'));
        return true;
      }

      if (accion === 'roi_deportes') {
        responderCallbackPanel_(cbId, '📈 Leyendo ROI_Deportes...');
        const resumenRoi = leerRoiDeportesPanel_();
        editarMensajePanel_(chatId, msgId, resumenRoi, tecladoVolverPanel_('home'));
        return true;
      }

      if (accion === 'reestructurar') {
        responderCallbackPanel_(cbId, '🛠️ Verificando hojas del Sheet...');
        const resR = (typeof reestructurarSheetPickGenius === 'function')
          ? reestructurarSheetPickGenius()
          : { ok: false, error: 'Falta Reestructuracion_Quant.js' };
        const txtR = resR.ok
          ? ('🛠️ <b>ESTRUCTURA PICKGENIUS OK</b>\n\n• Total hojas: <b>' + resR.total_hojas + '</b>\n• Creadas: <code>' + ((resR.creadas && resR.creadas.length) ? resR.creadas.join(', ') : 'Todas ya existían') + '</code>')
          : ('⚠️ Error reestructurando: ' + (resR.error || 'Desconocido'));
        editarMensajePanel_(chatId, msgId, txtR, tecladoVolverPanel_('home'));
        return true;
      }

      if (accion === 'sync_quant') {
        responderCallbackPanel_(cbId, '🔄 Disparando Weekly / Quant...');
        const resWf = dispararWorkflowEspecificoGitHub_(cfg, 'weekly_report.yml');
        editarMensajePanel_(chatId, msgId, resWf, tecladoVolverPanel_('github'));
        return true;
      }

      if (accion === 'github_run') {
        responderCallbackPanel_(cbId, '🚀 Enviando señal a GitHub...');
        const resGh = dispararWorkflowGitHub_(cfg);
        editarMensajePanel_(chatId, msgId, resGh, tecladoVolverPanel_('github'));
        return true;
      }

      if (accion === 'github_status') {
        responderCallbackPanel_(cbId, '🔍 Consultando GitHub Actions...');
        const stGh = consultarUltimoRunGitHub_(cfg);
        editarMensajePanel_(chatId, msgId, stGh, tecladoVolverPanel_('github'));
        return true;
      }

      if (accion === 'sync_cuotas') {
        responderCallbackPanel_(cbId, '🔄 Sincronizando cuotas...');
        if (typeof sincronizarCuotasBetPlay24h === 'function') {
          const rSync = sincronizarCuotasBetPlay24h() || {};
          SpreadsheetApp.flush();
          const detalle = rSync.ok
            ? 'Se leyó <code>cuotas-24h.json</code> (' + (rSync.eventos || 0) + ' eventos) y se generaron <b>' + (rSync.propuestas || 0) + '</b> propuesta(s).' +
              (rSync.stopLossActivo ? '\n🛑 <b>Stop-Loss activo:</b> sin nuevas entradas hoy.' : '')
            : '⚠️ Error: ' + escaparHtmlPanel_(rSync.error || 'revisa Logs_Errores');
          editarMensajePanel_(chatId, msgId, '✅ <b>Sincronización ejecutada</b>\n' + detalle, tecladoVolverPanel_('home'));
        } else {
          editarMensajePanel_(chatId, msgId, '⚠️ No se encontró la función <code>sincronizarCuotasBetPlay24h()</code>.', tecladoVolverPanel_('home'));
        }
        return true;
      }

      if (accion === 'clv_ahora') {
        responderCallbackPanel_(cbId, '📊 Capturando CLV%...');
        if (typeof capturarCuotasCierreCLV === 'function') {
          const rClv = capturarCuotasCierreCLV() || {};
          SpreadsheetApp.flush();
          editarMensajePanel_(
            chatId,
            msgId,
            '✅ <b>Captura de CLV% ejecutada</b>\nSe actualizaron <b>' + (rClv.actualizados || 0) + '</b> cuota(s) de cierre en <code>Boletos_Auditados</code>.',
            tecladoVolverPanel_('home')
          );
        } else {
          editarMensajePanel_(chatId, msgId, '⚠️ No se encontró la función <code>capturarCuotasCierreCLV()</code>.', tecladoVolverPanel_('home'));
        }
        return true;
      }

      if (accion === 'corte_ahora') {
        responderCallbackPanel_(cbId, '🧹 Ejecutando corte diario...');
        if (typeof corteYReinicioDiarioPickGenius === 'function') {
          const rCorte = corteYReinicioDiarioPickGenius() || {};
          SpreadsheetApp.flush();
          editarMensajePanel_(
            chatId,
            msgId,
            '✅ <b>Corte diario completado</b>\n' +
            '• <code>Calibracion_Quant</code>: <b>' + (rCorte.auditados || 0) + '</b> pick(s) auditado(s)\n' +
            '• <code>Rotacion_24h</code>: Filtro reiniciado a hoy\n' +
            '• Cartelera GitHub sincronizada.',
            tecladoVolverPanel_('home')
          );
        } else {
          editarMensajePanel_(chatId, msgId, '⚠️ No se encontró la función <code>corteYReinicioDiarioPickGenius()</code>.', tecladoVolverPanel_('home'));
        }
        return true;
      }

      if (accion === 'ver_banca') {
        responderCallbackPanel_(cbId, '💰 Consultando Banca 40/60...');
        if (typeof responderBancaTelegram_ === 'function') {
          responderBancaTelegram_();
        } else if (typeof responderEstadoBancaFase8_ === 'function') {
          responderEstadoBancaFase8_();
        }
        return true;
      }

      if (accion === 'ver_activos') {
        responderCallbackPanel_(cbId, '📋 Listando activos...');
        if (typeof responderBoletosActivosFase8_ === 'function') {
          responderBoletosActivosFase8_();
        }
        return true;
      }

      if (accion === 'pendientes') {
        responderCallbackPanel_(cbId, '⏳ Cargando pendientes...');
        if (typeof enviarTarjetasPendientesCierre_ === 'function') {
          enviarTarjetasPendientesCierre_(chatId);
        } else {
          enviarMensajePanel_(chatId, '⚠️ Instala <code>CierreMovilTelegram.gs</code> para liquidar pendientes con botones.', null);
        }
        return true;
      }

      if (accion === 'auto_menu') {
        responderCallbackPanel_(cbId, '⏱️ Panel de automatizaciones');
        mostrarSubmenuAutomatizaciones_(chatId, msgId);
        return true;
      }

      if (accion === 'toggle') {
        const msgToggle = alternarActivadorPanel_(sub);
        responderCallbackPanel_(cbId, msgToggle);
        mostrarSubmenuAutomatizaciones_(chatId, msgId);
        return true;
      }

      if (accion === 'auto_all_on') {
        activarTodosLosTriggersPanel_();
        responderCallbackPanel_(cbId, '✅ Automatizaciones activadas');
        mostrarSubmenuAutomatizaciones_(chatId, msgId);
        return true;
      }

      if (accion === 'auto_all_off') {
        pausarTodosLosTriggersPanel_();
        responderCallbackPanel_(cbId, '⏸️ Automatizaciones pausadas');
        mostrarSubmenuAutomatizaciones_(chatId, msgId);
        return true;
      }
    } catch (err) {
      if (typeof registrarLog_ === 'function') {
        registrarLog_('PanelControl_Action', `${accion}: ${err && err.message ? err.message : err}`);
      }
      responderCallbackPanel_(cbId, '❌ Error');
      editarMensajePanel_(
        chatId,
        msgId,
        '❌ <b>Error al ejecutar acción:</b>\n<code>' + escaparHtmlPanel_(err && err.message ? err.message : err) + '</code>',
        tecladoVolverPanel_('home')
      );
      return true;
    }
  }

  return false;
}

// ----------------------------------------------------------------------------
// 3. ACTUALIZACIÓN GLOBAL DE TODAS LAS HOJAS DEL LIBRO (1 CLIC)
// ----------------------------------------------------------------------------
function actualizarTodoElSheetCompleto_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const tz = (typeof CONFIG !== 'undefined' && CONFIG.ZONA_HORARIA) ? CONFIG.ZONA_HORARIA : 'America/Bogota';
  const horaCot = Utilities.formatDate(new Date(), tz, 'dd/MM/yyyy HH:mm');
  const pasos = [];

  if (typeof ejecutarLiquidadorAutomatico === 'function') {
    try {
      const rLiq = ejecutarLiquidadorAutomatico() || {};
      pasos.push(
        '✅ Liquidador: <b>' + (rLiq.liquidados || 0) + '</b> cerrado(s) de ' +
        (rLiq.pendientes || 0) + ' pendiente(s)'
      );
    } catch (e) {
      if (typeof registrarLog_ === 'function') registrarLog_('SyncAll_Liq', e.message);
      pasos.push('⚠️ Liquidador: ' + escaparHtmlPanel_(e.message || e));
    }
  }

  if (typeof sincronizarCuotasBetPlay24h === 'function') {
    try {
      const rSync = sincronizarCuotasBetPlay24h() || {};
      pasos.push(
        '✅ Cartelera 24h: <b>' + (rSync.eventos || 0) + '</b> eventos (' +
        (rSync.propuestas || 0) + ' propuestas)' +
        (rSync.stopLossActivo ? ' [Stop-Loss]' : '')
      );
    } catch (e) {
      if (typeof registrarLog_ === 'function') registrarLog_('SyncAll_Cuotas', e.message);
      pasos.push('⚠️ Sync Cuotas: ' + escaparHtmlPanel_(e.message || e));
    }
  }

  if (typeof capturarCuotasCierreCLV === 'function') {
    try {
      const rClv = capturarCuotasCierreCLV() || {};
      pasos.push('✅ CLV% actualizado (' + (rClv.actualizados || 0) + ' cuotas de cierre)');
    } catch (e) {
      if (typeof registrarLog_ === 'function') registrarLog_('SyncAll_CLV', e.message);
      pasos.push('⚠️ CLV%: ' + escaparHtmlPanel_(e.message || e));
    }
  }

  if (typeof sincronizarCalibracionConAuditados_ === 'function') {
    try {
      const nCal = sincronizarCalibracionConAuditados_(ss);
      pasos.push('✅ Calibracion_Quant al día (+' + nCal + ' auditados)');
    } catch (e) {
      if (typeof registrarLog_ === 'function') registrarLog_('SyncAll_Calib', e.message);
      pasos.push('⚠️ Calibracion_Quant: ' + escaparHtmlPanel_(e.message || e));
    }
  }

  const hojaRot = ss.getSheetByName('Rotacion_24h');
  if (hojaRot) {
    const celdaFecha = hojaRot.getRange('A5');
    if (!celdaFecha.getFormula() && !celdaFecha.getValue()) {
      celdaFecha.setFormula('=TODAY()');
      celdaFecha.setNumberFormat('dd/MM/yyyy');
    }
  }

  SpreadsheetApp.flush();
  pasos.push('✅ Recálculo global en Dashboard, Banca_40_60, Rotacion_24h, Calendario_PnL y Motor');

  let bloqueEstado = '';
  try {
    const p = construirPayloadPanel_();
    const sem = p.riesgo.stopLossActivo ? '🔴 STOP-LOSS ACTIVO (-15%)' : '🟢 OPERATIVO';
    bloqueEstado =
      '🚦 <b>Semáforo:</b> ' + sem + '\n' +
      '🛡️ <b>Disciplina Real (≤1.0u):</b> ' + p.disciplina.disciplinaPct + '% (' + p.disciplina.boletosSobre1u + ' &gt;1.0u)\n' +
      '📌 <b>Pendientes actuales:</b> ' + p.exposicion.boletosAbiertos + ' boletos ($' +
      Math.round(p.exposicion.stakeActivo).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ' COP)';
  } catch (err) {
    if (typeof registrarLog_ === 'function') registrarLog_('SyncAll_Banca', err.message);
    bloqueEstado = '🚨 <b>Alerta Banca:</b> ' + escaparHtmlPanel_(err.message);
  }

  return (
    '⚡ <b>ACTUALIZACIÓN TOTAL COMPLETADA (v4.0)</b>\n' +
    '🕒 <code>' + horaCot + ' COT</code>\n\n' +
    pasos.join('\n') + '\n\n' +
    bloqueEstado
  );
}

// ----------------------------------------------------------------------------
// 3B. LECTURA EN VIVO DE Quant_Dashboard PARA TELEGRAM
// ----------------------------------------------------------------------------
function leerQuantDashboardPanel_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sh = ss.getSheetByName('Quant_Dashboard');
  if (!sh) {
    return '⚠️ Aún no existe la pestaña <code>Quant_Dashboard</code>. Pulsa <b>Sync Quant_Dashboard</b> para generarla.';
  }
  const rows = sh.getDataRange().getValues();
  if (!rows || rows.length === 0) {
    return '📭 La pestaña <code>Quant_Dashboard</code> está vacía.';
  }
  const lineas = [];
  for (let i = 0; i < Math.min(rows.length, 20); i++) {
    const k = String(rows[i][0] || '').trim();
    const v = String(rows[i][1] !== undefined ? rows[i][1] : '').trim();
    if (k || v) {
      lineas.push('• <b>' + escaparHtmlPanel_(k) + ':</b> <code>' + escaparHtmlPanel_(v) + '</code>');
    }
  }
  return '⚡ <b>ESTADO QUANT — Quant_Dashboard</b>\n\n' + lineas.join('\n');
}

// ----------------------------------------------------------------------------
// 4. INTERFAZ DEL MENÚ PRINCIPAL Y SUBMENÚ DE AUTOMATIZACIONES
// ----------------------------------------------------------------------------
function enviarMenuPrincipalPanel_(chatId, msgId) {
  const est = obtenerEstadoTriggersPanel_();
  const activos = (est.corte ? 1 : 0) + (est.clv ? 1 : 0) + (est.liq ? 1 : 0) + (est.sync ? 1 : 0) + (est.sync5 ? 1 : 0);

  let lineaEstado = '';
  try {
    const p = construirPayloadPanel_();
    lineaEstado = p.riesgo.stopLossActivo
      ? '🚦 <b>Estado:</b> 🔴 STOP-LOSS ACTIVO (-15%)\n'
      : '🚦 <b>Estado:</b> 🟢 OPERATIVO | Disciplina: <b>' + p.disciplina.disciplinaPct + '%</b>\n';
  } catch (err) {
    lineaEstado = '🚨 <b>Banca:</b> Error de lectura (revisa <code>Banca_40_60</code>)\n';
  }

  const texto =
    '🎛️ <b>PICKGENIUS — CENTRO DE CONTROL FASE 8 (v4.0)</b>\n' +
    lineaEstado +
    'Gestiona actualizaciones, GitHub Actions, liquidaciones y automatizaciones desde aquí:\n\n' +
    '⏱️ <b>Automatizaciones activas:</b> ' + activos + '/5\n' +
    '• Corte diario (06:00 COT): ' + (est.corte ? '🟢 ON' : '🔴 OFF') + '\n' +
    '• Captura CLV% (15 min): ' + (est.clv ? '🟢 ON' : '🔴 OFF') + '\n' +
    '• Liquidador ESPN (30 min): ' + (est.liq ? '🟢 ON' : '🔴 OFF') + '\n' +
    '• Sync Cuotas (1 hora): ' + (est.sync ? '🟢 ON' : '🔴 OFF') + '\n' +
    '• Auto-Sync +EV/SL (5 min): ' + (est.sync5 ? '🟢 ON' : '🔴 OFF');

  const teclado = {
    inline_keyboard: [
      [
        { text: '⚡ Actualizar TODO el Sheet (Todas las Hojas)', callback_data: 'panel|sync_all' }
      ],
      [
        { text: '🚀 Run Workflow (GitHub)', callback_data: 'panel|github_run' },
        { text: '📡 Estado GitHub', callback_data: 'panel|github_status' }
      ],
      [
        { text: '⚡ Estado Quant (CB/CLV)', callback_data: 'panel|quant_status' },
        { text: '🔄 Sync Quant_Dashboard', callback_data: 'panel|sync_quant' }
      ],
      [
        { text: '📈 ROI por Deporte', callback_data: 'panel|roi_deportes' },
        { text: '🛠️ Reestructurar Sheet', callback_data: 'panel|reestructurar' }
      ],
      [
        { text: '🔄 Sync Cuotas', callback_data: 'panel|sync_cuotas' },
        { text: '📊 Capturar CLV%', callback_data: 'panel|clv_ahora' }
      ],
      [
        { text: '🧹 Corte Diario', callback_data: 'panel|corte_ahora' },
        { text: '⏳ Liquidar Pendientes', callback_data: 'panel|pendientes' }
      ],
      [
        { text: '💰 Estado Banca', callback_data: 'panel|ver_banca' },
        { text: '📋 Ver Activos', callback_data: 'panel|ver_activos' }
      ],
      [
        { text: '⏱️ Gestionar Automáticos (ON/OFF)', callback_data: 'panel|auto_menu' }
      ]
    ]
  };

  if (msgId) {
    editarMensajePanel_(chatId, msgId, texto, teclado);
  } else {
    enviarMensajePanel_(chatId, texto, teclado);
  }
}

function mostrarSubmenuAutomatizaciones_(chatId, msgId) {
  const est = obtenerEstadoTriggersPanel_();

  const texto =
    '⏱️ <b>GESTIÓN DE AUTOMATIZACIONES (TRIGGERS)</b>\n' +
    'Toca cualquier botón para encender o pausar su ejecución automática:\n\n' +
    '1. <b>Corte Diario (06:00 COT):</b> ' + (est.corte ? '🟢 ACTIVO' : '🔴 PAUSADO') + '\n' +
    '2. <b>Captura CLV% (cada 15 min):</b> ' + (est.clv ? '🟢 ACTIVO' : '🔴 PAUSADO') + '\n' +
    '3. <b>Liquidador ESPN (cada 30 min):</b> ' + (est.liq ? '🟢 ACTIVO' : '🔴 PAUSADO') + '\n' +
    '4. <b>Sync Cuotas GitHub (cada 1 h):</b> ' + (est.sync ? '🟢 ACTIVO' : '🔴 PAUSADO') + '\n' +
    '5. <b>Auto-Sync +EV/Stop-Loss (5 min):</b> ' + (est.sync5 ? '🟢 ACTIVO' : '🔴 PAUSADO');

  const teclado = {
    inline_keyboard: [
      [{ text: (est.corte ? '🟢 Corte 06:00 (Pausar)' : '🔴 Corte 06:00 (Activar)'), callback_data: 'panel|toggle|corte' }],
      [{ text: (est.clv ? '🟢 CLV% 15m (Pausar)' : '🔴 CLV% 15m (Activar)'), callback_data: 'panel|toggle|clv' }],
      [{ text: (est.liq ? '🟢 Liquidador 30m (Pausar)' : '🔴 Liquidador 30m (Activar)'), callback_data: 'panel|toggle|liq' }],
      [{ text: (est.sync ? '🟢 Sync 1h (Pausar)' : '🔴 Sync 1h (Activar)'), callback_data: 'panel|toggle|sync' }],
      [{ text: (est.sync5 ? '🟢 Auto-Sync 5m (Pausar)' : '🔴 Auto-Sync 5m (Activar)'), callback_data: 'panel|toggle|sync5' }],
      [
        { text: '▶️ Activar Todo', callback_data: 'panel|auto_all_on' },
        { text: '⏸️ Pausar Todo', callback_data: 'panel|auto_all_off' }
      ],
      [{ text: '⬅️ Volver al Menú Principal', callback_data: 'panel|home' }]
    ]
  };

  editarMensajePanel_(chatId, msgId, texto, teclado);
}

function tecladoVolverPanel_(modo) {
  const filas = [];
  if (modo === 'github') {
    filas.push([
      { text: '📡 Ver Estado GitHub', callback_data: 'panel|github_status' },
      { text: '⚡ Actualizar TODO el Sheet', callback_data: 'panel|sync_all' }
    ]);
  }
  filas.push([{ text: '⬅️ Volver al Menú Principal', callback_data: 'panel|home' }]);
  return { inline_keyboard: filas };
}

// ----------------------------------------------------------------------------
// 5. CONEXIÓN CON GITHUB ACTIONS (RUN WORKFLOW + AUTODETECCIÓN + ESTADO)
// ----------------------------------------------------------------------------
function dispararWorkflowEspecificoGitHub_(cfg, workflowFile) {
  if (!cfg.GH_TOKEN || cfg.GH_TOKEN === 'PEGA_AQUI_TU_TOKEN_GITHUB') {
    return '⚠️ <b>Falta configurar GITHUB_TOKEN</b> en Propiedades del Script.';
  }
  const res = llamarDispatchGitHub_(cfg.GH_OWNER, cfg.GH_REPO, workflowFile, cfg.GH_BRANCH, cfg.GH_TOKEN);
  const code = res.getResponseCode();
  if (code === 204) {
    return (
      '🚀 <b>Workflow disparado correctamente</b>\n' +
      '⚙️ Flujo: <code>' + escaparHtmlPanel_(workflowFile) + '</code>\n' +
      'Espera ~30-60 segundos y pulsa <b>⚡ Estado Quant (CB/CLV)</b>.'
    );
  }
  if (typeof registrarLog_ === 'function') {
    registrarLog_('Panel_GH_Dispatch', `${workflowFile} -> HTTP ${code}: ${res.getContentText().substring(0, 300)}`);
  }
  return '❌ No se pudo disparar <code>' + escaparHtmlPanel_(workflowFile) + '</code> (HTTP ' + code + ').';
}

function dispararWorkflowGitHub_(cfg) {
  if (!cfg.GH_TOKEN || cfg.GH_TOKEN === 'PEGA_AQUI_TU_TOKEN_GITHUB') {
    return (
      '⚠️ <b>Falta configurar GITHUB_TOKEN</b>\n' +
      'Agrega tu Personal Access Token en Apps Script:\n' +
      '<i>Configuración del proyecto → Propiedades de la secuencia de comandos</i>\n' +
      'Clave: <code>GITHUB_TOKEN</code>.'
    );
  }

  const activos = listarWorkflowsActivosGitHub_(cfg);
  const objetivos = activos.length > 0 ? activos : [cfg.GH_WORKFLOW, 'cuotas-24h.yml'];
  const unicos = [];
  for (let k = 0; k < objetivos.length; k++) {
    if (objetivos[k] && unicos.indexOf(objetivos[k]) === -1) unicos.push(objetivos[k]);
  }

  const disparados = [];
  const errores = [];

  for (let i = 0; i < unicos.length; i++) {
    const wf = unicos[i];
    const res = llamarDispatchGitHub_(cfg.GH_OWNER, cfg.GH_REPO, wf, cfg.GH_BRANCH, cfg.GH_TOKEN);
    const code = res.getResponseCode();
    if (code === 204) {
      disparados.push('<code>' + escaparHtmlPanel_(wf) + '</code>');
    } else {
      if (typeof registrarLog_ === 'function') {
        registrarLog_('Panel_GH_Dispatch', `${wf} -> HTTP ${code}: ${res.getContentText().substring(0, 300)}`);
      }
      errores.push('<code>' + escaparHtmlPanel_(wf) + '</code> (HTTP ' + code + ')');
    }
  }

  if (disparados.length > 0) {
    return (
      '🚀 <b>GitHub Actions disparado (' + disparados.length + ' flujo' + (disparados.length > 1 ? 's' : '') + ')</b>\n' +
      '📦 Repo: <code>' + escaparHtmlPanel_(cfg.GH_OWNER + '/' + cfg.GH_REPO) + '</code>\n' +
      '⚙️ Ejecutando: ' + disparados.join(' + ') + '\n' +
      (errores.length > 0 ? '⚠️ Omitidos: ' + errores.join(', ') + '\n' : '') +
      '\nEspera ~30-60 segundos, pulsa <b>Ver Estado GitHub</b> y luego <b>⚡ Actualizar TODO el Sheet</b>.'
    );
  }

  return (
    '❌ <b>No se pudo disparar ningún workflow</b>\n' +
    'Detalle: ' + errores.join(', ') + '\n' +
    'Verifica que el token tenga permiso <code>Actions: Read and write</code> y que el YAML tenga <code>workflow_dispatch:</code>.'
  );
}

function listarWorkflowsActivosGitHub_(cfg) {
  const url =
    'https://api.github.com/repos/' +
    encodeURIComponent(cfg.GH_OWNER) + '/' +
    encodeURIComponent(cfg.GH_REPO) + '/actions/workflows';

  const res = UrlFetchApp.fetch(url, {
    method: 'get',
    headers: {
      Authorization: 'Bearer ' + cfg.GH_TOKEN,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'PickGenius-AppsScript'
    },
    muteHttpExceptions: true
  });

  if (res.getResponseCode() !== 200) {
    if (typeof registrarLog_ === 'function') {
      registrarLog_('Panel_GH_List', `HTTP ${res.getResponseCode()}: ${res.getContentText().substring(0, 300)}`);
    }
    return [];
  }
  const json = JSON.parse(res.getContentText());
  const lista = Array.isArray(json.workflows) ? json.workflows : [];
  return lista
    .filter(w => w.state === 'active' && w.path && !/pages/i.test(w.name || ''))
    .map(w => w.path.split('/').pop());
}

function llamarDispatchGitHub_(owner, repo, workflowIdOrFile, branch, token) {
  const url =
    'https://api.github.com/repos/' +
    encodeURIComponent(owner) + '/' +
    encodeURIComponent(repo) + '/actions/workflows/' +
    encodeURIComponent(workflowIdOrFile) + '/dispatches';

  return UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    headers: {
      Authorization: 'Bearer ' + token,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'PickGenius-AppsScript'
    },
    payload: JSON.stringify({ ref: branch }),
    muteHttpExceptions: true
  });
}

function consultarUltimoRunGitHub_(cfg) {
  if (!cfg.GH_TOKEN || cfg.GH_TOKEN === 'PEGA_AQUI_TU_TOKEN_GITHUB') {
    return '⚠️ Configura <code>GITHUB_TOKEN</code> en las Propiedades del Script para consultar GitHub Actions.';
  }

  const url =
    'https://api.github.com/repos/' +
    encodeURIComponent(cfg.GH_OWNER) + '/' +
    encodeURIComponent(cfg.GH_REPO) + '/actions/runs?per_page=1';

  const res = UrlFetchApp.fetch(url, {
    method: 'get',
    headers: {
      Authorization: 'Bearer ' + cfg.GH_TOKEN,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'PickGenius-AppsScript'
    },
    muteHttpExceptions: true
  });

  if (res.getResponseCode() !== 200) {
    if (typeof registrarLog_ === 'function') {
      registrarLog_('Panel_GH_Runs', `HTTP ${res.getResponseCode()}: ${res.getContentText().substring(0, 300)}`);
    }
    return '❌ No se pudo consultar GitHub (HTTP ' + res.getResponseCode() + ').';
  }

  const json = JSON.parse(res.getContentText());
  const run = (json.workflow_runs && json.workflow_runs[0]) ? json.workflow_runs[0] : null;
  if (!run) return '📭 No hay ejecuciones recientes en GitHub Actions.';

  const icono = run.status !== 'completed'
    ? '⏳'
    : (run.conclusion === 'success' ? '✅' : '❌');

  return (
    icono + ' <b>Último Workflow en GitHub</b>\n' +
    '⚙️ Nombre: <b>' + escaparHtmlPanel_(run.name || cfg.GH_WORKFLOW) + '</b>\n' +
    '📌 Estado: <code>' + escaparHtmlPanel_(run.status) + '</code>' +
    (run.conclusion ? ' (' + escaparHtmlPanel_(run.conclusion) + ')' : '') + '\n' +
    '🕒 Actualizado: <code>' + escaparHtmlPanel_(run.updated_at || '') + '</code>'
  );
}

// ----------------------------------------------------------------------------
// 6. MOTOR DE ACTIVADORES (TRIGGERS ON/OFF — ANTI-DUPLICADOS)
// ----------------------------------------------------------------------------
function obtenerEstadoTriggersPanel_() {
  const triggers = ScriptApp.getProjectTriggers();
  const res = { corte: false, clv: false, liq: false, sync: false, sync5: false };
  for (let i = 0; i < triggers.length; i++) {
    const fn = triggers[i].getHandlerFunction();
    if (fn === 'corteYReinicioDiarioPickGenius') res.corte = true;
    if (fn === 'capturarCuotasCierreCLV') res.clv = true;
    if (fn === 'ejecutarLiquidadorAutomatico') res.liq = true;
    if (fn === 'sincronizarCuotasBetPlay24h') res.sync = true;
    if (fn === 'sincronizacionAutomatica5Min') res.sync5 = true;
  }
  return res;
}

function eliminarTriggerPorFuncion_(nombreFn) {
  const triggers = ScriptApp.getProjectTriggers();
  for (let i = 0; i < triggers.length; i++) {
    if (triggers[i].getHandlerFunction() === nombreFn) {
      ScriptApp.deleteTrigger(triggers[i]);
    }
  }
}

function alternarActivadorPanel_(tipo) {
  const est = obtenerEstadoTriggersPanel_();

  if (tipo === 'corte') {
    eliminarTriggerPorFuncion_('corteYReinicioDiarioPickGenius');
    if (est.corte) return '🔴 Corte diario pausado';
    ScriptApp.newTrigger('corteYReinicioDiarioPickGenius')
      .timeBased().atHour(6).nearMinute(0).everyDays(1).inTimezone('America/Bogota').create();
    return '🟢 Corte diario activado (06:00 COT)';
  }

  if (tipo === 'clv') {
    eliminarTriggerPorFuncion_('capturarCuotasCierreCLV');
    if (est.clv) return '🔴 Captura CLV% pausada';
    ScriptApp.newTrigger('capturarCuotasCierreCLV')
      .timeBased().everyMinutes(15).create();
    return '🟢 Captura CLV% activada (15 min)';
  }

  if (tipo === 'liq') {
    eliminarTriggerPorFuncion_('ejecutarLiquidadorAutomatico');
    if (est.liq) return '🔴 Liquidador ESPN pausado';
    ScriptApp.newTrigger('ejecutarLiquidadorAutomatico')
      .timeBased().everyMinutes(30).create();
    return '🟢 Liquidador ESPN activado (30 min)';
  }

  if (tipo === 'sync') {
    eliminarTriggerPorFuncion_('sincronizarCuotasBetPlay24h');
    if (est.sync) return '🔴 Sync cuotas pausado';
    ScriptApp.newTrigger('sincronizarCuotasBetPlay24h')
      .timeBased().everyHours(1).create();
    return '🟢 Sync cuotas activado (1 hora)';
  }

  if (tipo === 'sync5') {
    eliminarTriggerPorFuncion_('sincronizacionAutomatica5Min');
    if (est.sync5) return '🔴 Auto-Sync 5m pausado';
    ScriptApp.newTrigger('sincronizacionAutomatica5Min')
      .timeBased().everyMinutes(5).create();
    return '🟢 Auto-Sync 5m activado';
  }

  return '⚠️ Opción no reconocida';
}

function activarTodosLosTriggersPanel_() {
  const est = obtenerEstadoTriggersPanel_();
  if (!est.corte) alternarActivadorPanel_('corte');
  if (!est.clv) alternarActivadorPanel_('clv');
  if (!est.liq) alternarActivadorPanel_('liq');
  if (!est.sync) alternarActivadorPanel_('sync');
  if (!est.sync5) alternarActivadorPanel_('sync5');
}

function pausarTodosLosTriggersPanel_() {
  eliminarTriggerPorFuncion_('corteYReinicioDiarioPickGenius');
  eliminarTriggerPorFuncion_('capturarCuotasCierreCLV');
  eliminarTriggerPorFuncion_('ejecutarLiquidadorAutomatico');
  eliminarTriggerPorFuncion_('sincronizarCuotasBetPlay24h');
  eliminarTriggerPorFuncion_('sincronizacionAutomatica5Min');
}

// ----------------------------------------------------------------------------
// 7. REGISTRO Y VERIFICACIÓN DE WEBHOOK DE TELEGRAM
// ----------------------------------------------------------------------------
function registrarWebhookTelegram() {
  if (typeof activarWebhookTelegram === 'function') {
    activarWebhookTelegram();
    return;
  }
  const cfg = obtenerConfigPanel_();
  if (!cfg.BOT_TOKEN) {
    Logger.log('ERROR: Falta TELEGRAM_BOT_TOKEN en Propiedades del Script.');
    return;
  }
  const svcUrl = ScriptApp.getService().getUrl();
  const propUrl = String(PropertiesService.getScriptProperties().getProperty('WEBAPP_URL') || '').trim();
  const fallback = (typeof CONFIG !== 'undefined' && CONFIG.WEBAPP_URL_FALLBACK) ? CONFIG.WEBAPP_URL_FALLBACK : '';
  const webAppUrl = (propUrl && propUrl.indexOf('https://script.google.com/macros/s/') === 0)
    ? propUrl
    : ((svcUrl && svcUrl.endsWith('/exec')) ? svcUrl : fallback);

  if (!webAppUrl || webAppUrl.indexOf('https://script.google.com/macros/s/') !== 0) {
    Logger.log('ERROR: WEBAPP_URL inválida o vacía: ' + webAppUrl);
    return;
  }
  const url = 'https://api.telegram.org/bot' + cfg.BOT_TOKEN + '/setWebhook?url=' + encodeURIComponent(webAppUrl);
  const res = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
  Logger.log('setWebhook (' + res.getResponseCode() + '): ' + res.getContentText());
}

function verificarWebhookTelegram() {
  const cfg = obtenerConfigPanel_();
  if (!cfg.BOT_TOKEN) {
    Logger.log('ERROR: Falta TELEGRAM_BOT_TOKEN en Propiedades del Script.');
    return;
  }
  const res = UrlFetchApp.fetch('https://api.telegram.org/bot' + cfg.BOT_TOKEN + '/getWebhookInfo', {
    muteHttpExceptions: true
  });
  Logger.log('getWebhookInfo: ' + res.getContentText());
}

// ----------------------------------------------------------------------------
// 8. UTILIDADES DE TELEGRAM (HTML SEGURO + LOGS DE ERROR)
// ----------------------------------------------------------------------------
function enviarMensajePanel_(chatId, texto, replyMarkup) {
  const token = obtenerConfigPanel_().BOT_TOKEN;
  if (!token || !chatId) return;
  const payload = { chat_id: String(chatId), text: texto, parse_mode: 'HTML' };
  if (replyMarkup) payload.reply_markup = replyMarkup;
  const resp = UrlFetchApp.fetch('https://api.telegram.org/bot' + token + '/sendMessage', {
    method: 'post', contentType: 'application/json', payload: JSON.stringify(payload), muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === 'function') {
    registrarLog_('Panel_TG_Send', `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function editarMensajePanel_(chatId, messageId, texto, replyMarkup) {
  const token = obtenerConfigPanel_().BOT_TOKEN;
  if (!token || !chatId || !messageId) return;
  const payload = { chat_id: String(chatId), message_id: messageId, text: texto, parse_mode: 'HTML' };
  if (replyMarkup) payload.reply_markup = replyMarkup;
  const resp = UrlFetchApp.fetch('https://api.telegram.org/bot' + token + '/editMessageText', {
    method: 'post', contentType: 'application/json', payload: JSON.stringify(payload), muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === 'function') {
    registrarLog_('Panel_TG_Edit', `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function responderCallbackPanel_(callbackId, texto) {
  const token = obtenerConfigPanel_().BOT_TOKEN;
  if (!token || !callbackId) return;
  const resp = UrlFetchApp.fetch('https://api.telegram.org/bot' + token + '/answerCallbackQuery', {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({ callback_query_id: callbackId, text: String(texto || '') }),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === 'function') {
    registrarLog_('Panel_TG_Answer', `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function escaparHtmlPanel_(s) {
  return String(s === undefined || s === null ? '' : s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}


function leerRoiDeportesPanel_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sh = ss.getSheetByName('ROI_Deportes');
  if (!sh || sh.getLastRow() < 2) {
    return '📈 <b>ROI POR DEPORTE</b>\n\nSin registros aún en <code>ROI_Deportes</code>. Ejecuta el workflow de GitHub para poblarla.';
  }
  const vals = sh.getRange(2, 1, sh.getLastRow() - 1, 9).getValues();
  let msg = '📈 <b>ROI POR DEPORTE (PickGenius)</b>\n\n';
  for (let i = 0; i < vals.length; i++) {
    const dep = String(vals[i][0] || '').trim();
    if (!dep) continue;
    const tot = Number(vals[i][1] || 0);
    const g = Number(vals[i][2] || 0);
    const p = Number(vals[i][3] || 0);
    const pend = Number(vals[i][4] || 0);
    const wr = Number(vals[i][5] || 0);
    const neto = Number(vals[i][6] || 0);
    const roi = Number(vals[i][7] || 0);
    const icono = dep === 'GLOBAL' ? '🏆' : (roi >= 0 ? '🟢' : '🔴');
    msg += icono + ' <b>' + dep + '</b>: ' + g + 'G-' + p + 'P (' + pend + ' pend) | WR ' + wr + '% | Neto ' + (neto >= 0 ? '+' : '') + neto + 'u | ROI <b>' + (roi >= 0 ? '+' : '') + roi + '%</b>\n';
  }
  const ult = String(vals[0][8] || '').trim();
  if (ult) msg += '\n🕒 <i>Actualizado: ' + ult + '</i>';
  return msg;
}