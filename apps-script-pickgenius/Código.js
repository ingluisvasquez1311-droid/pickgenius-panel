/**
 * ============================================================================
 * PICKGENIUS — FASE 8 + BLINDAJE v4.0 FINAL (BLOQUES A–E + PROPUESTAS_24H F9)
 * - Conserva 100% de funciones Fase 8 (Botones, Auditoría Betano, CLV, Auto-Sync 5m)
 * - Bloque A: doGet con API Key, LockService, update_id dedup, Chat ID obligatorio,
 *   /cerrar solo en Pendiente, Cierre Móvil inline, Telegram HTML + Logs_Errores
 * - Bloque B: Fuente única REGLAS_MAESTRAS, NHL Whitelist, Stop-Loss -15% activo,
 *   lectura estricta de banca (sin fallback), Unidades_Reales y Disciplina Real
 * - Bloques C/D/E: Propuestas_24h -> Motor Pro F9 (Dinámico + Estilizado + 1-Clic IA), Calibracion_Quant
 * - Bloque F9-Sheets: Botón disparo GitHub Actions + Fórmula =AUDITAR_PICK()
 * - Fase 10: WEBHOOK_SECRET, marcaPartido_, topeUnidadesParaLiga_, anti-duplicados 300 filas,
 *   reparador ligero sin pisar fórmulas col 17, drop_pending_updates en setWebhook
 * ============================================================================
 */

const CONFIG = {
  HOJA_BANCA: 'Banca_40_60',
  HOJA_BOLETOS: 'Boletos_Auditados',
  HOJA_MOTOR: 'Motor_Cuantitativo',
  HOJA_CALIBRACION: 'Calibracion_Quant',
  HOJA_ARCHIVO: 'Historico_Archivado',
  HOJA_CANDIDATOS: 'Propuestas_24h',
  HOJA_LOGS: 'Logs_Errores',
  WEBAPP_URL_FALLBACK: 'https://script.google.com/macros/s/AKfycbxCiL5UD_82iR2kx2WAe-H64w9sy5vf0Vnefzr-kkYYCC51Waj_AwAywLRJkJSU3VEA/exec',
  ZONA_HORARIA: 'America/Bogota'
};

// FUENTE ÚNICA DE REGLAS (Apps Script y Python leen exactamente esta configuración)
const REGLAS_MAESTRAS = {
  version: '4.0-F8',
  moneda: 'COP',
  cuota_minima: 1.40,
  pct_boveda: 0.40,
  pct_rotacion: 0.60,
  pct_unidad_sobre_rotacion: 0.025,
  techo_exposicion_pct: 0.20,
  stop_loss_diario_pct: 0.15,
  umbral_ev_alerta: 0.05,
  kelly_fraccion: 0.25,
  edge_minimo: 0.05,
  dispersion_remates: 0.18,
  dispersion_corners: 0.22,
  margen_casa_default: 0.055,
  topes_unidades_por_liga: {
    laliga: 0.25,
    curazao: 0.25,
    esports: 0.25,
    nhl: 0.50,
    nba: 0.50,
    default: 0.50
  },
  estados_validos: ['Pendiente', 'Ganado', 'Perdido', 'Cash Out', 'Nulo', 'Descartado/Latencia']
};

// ============================================================================
// 0. CREDENCIALES SEGURAS, ESCAPE HTML Y LOG DE ERRORES
// ============================================================================

function getProp_(clave) {
  return String(PropertiesService.getScriptProperties().getProperty(clave) || '').trim();
}

function getTelegramToken_() {
  const token = getProp_('TELEGRAM_BOT_TOKEN') || getProp_('TELEGRAM_TOKEN');
  if (!token) registrarLog_('Config', 'Falta ScriptProperty TELEGRAM_BOT_TOKEN');
  return token;
}

function getTelegramChatIdObligatorio_() {
  const chatId = getProp_('TELEGRAM_CHAT_ID');
  if (!chatId) {
    registrarLog_('Seguridad', 'TELEGRAM_CHAT_ID no configurado en ScriptProperties. Acceso rechazado.');
  }
  return chatId;
}

function verificarApiKey_(keyRecibida) {
  const esperada = getProp_('SYNC_API_KEY');
  return Boolean(esperada && keyRecibida && String(keyRecibida).trim() === esperada);
}

function escapeHtml_(texto) {
  return String(texto === null || texto === undefined ? '' : texto)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function registrarLog_(origen, detalle) {
  Logger.log(`[${origen}] ${detalle}`);
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    let hoja = ss.getSheetByName(CONFIG.HOJA_LOGS);
    if (!hoja) {
      hoja = ss.insertSheet(CONFIG.HOJA_LOGS);
      hoja.appendRow(['Timestamp', 'Origen', 'Detalle']);
    }
    hoja.appendRow([
      Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd HH:mm:ss'),
      String(origen),
      String(detalle).substring(0, 1000)
    ]);
  } catch (e) {
    Logger.log('No se pudo escribir en Logs_Errores: ' + e.message);
  }
}

function respuestaJSON_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

// ============================================================================
// 1. MENÚ AVANZADO EN GOOGLE SHEETS (PROTEGIDO CONTRA CONTEXTOS HEADLESS)
// ============================================================================

function onOpen() {
  try {
    const ui = SpreadsheetApp.getUi();
    ui.createMenu('⚡ PickGenius Fase 8 (v4)')
      .addSubMenu(ui.createMenu('✅ Liquidación Rápida (Fila Activa)')
        .addItem('Marcar como GANADO', 'liquidarGanado')
        .addItem('Marcar como PERDIDO', 'liquidarPerdido')
        .addItem('Marcar como CASH OUT', 'liquidarCashOut')
        .addItem('Marcar como NULO / VOID', 'liquidarNulo'))
      .addSeparator()
      .addSubMenu(ui.createMenu('📲 Alertas, Botones y CLV (Fase 8)')
        .addItem('🤖 Activar Webhook Bidireccional (1 clic)', 'activarWebhookTelegram')
        .addItem('⚡ Sincronizar Cartelera 24h + Botones', 'sincronizarCuotasBetPlay24h')
        .addItem('🧠 Auditar Propuestas_24h con IA Ahora', 'dispararPipelineIAEnGitHub')
        .addItem('🎯 Capturar Cuotas de Cierre (CLV%) Ahora', 'capturarCuotasCierreCLV')
        .addItem('⏱️ Activar Captura CLV cada 15 min', 'instalarActivadoresFase8')
        .addSeparator()
        .addItem('⏱️ Activar Auto-Sync cada 5 min (1 clic)', 'activarAutoSync5Min')
        .addItem('⏸️ Detener Auto-Sync 5 min', 'detenerAutoSync5Min')
        .addSeparator()
        .addItem('Enviar Oportunidades +EV del Motor', 'enviarAlertasEV')
        .addItem('Verificar Riesgo / Stop-Loss Hoy', 'verificarStopLossDiario')
        .addItem('Enviar Resumen de Cierre Diario', 'enviarResumenCierreDiario'))
      .addSeparator()
      .addItem('🛠️ Reparar y Actualizar Todas las Hojas', 'repararHojaCompletaPickGenius')
      .addItem('📦 Archivar Boletos Liquidados (+30 días)', 'archivarBoletosAntiguos')
      .addItem('🔍 Probar JSON del Panel Web', 'probarPayloadPanel')
      .addSeparator()
      .addItem('🤖 Auditar y Liquidar Boletos Ahora', 'ejecutarLiquidadorAutomatico')
      .addToUi();
  } catch (e) {
    Logger.log('onOpen omitido en contexto no interactivo: ' + e.message);
  }
}

// ============================================================================
// 2. API WEB PROTEGIDA CON CLAVE (doGet — VERCEL SERVERLESS & PYTHON)
// ============================================================================

function doGet(e) {
  try {
    const params = (e && e.parameter) ? e.parameter : {};
    if (!verificarApiKey_(params.key)) {
      registrarLog_('doGet_Auth', 'Intento de acceso sin clave válida.');
      return respuestaJSON_({ ok: false, error: 'Unauthorized' });
    }

    const action = String(params.action || 'dashboard').toLowerCase();
    if (action === 'rules') {
      return respuestaJSON_({ ok: true, rules: REGLAS_MAESTRAS });
    }
    if (action === 'candidatos') {
      return respuestaJSON_({ ok: true, candidatos: leerCandidatosPendientes_() });
    }
    if (action === 'historial') {
      return respuestaJSON_({ ok: true, historial: leerHistorialParaCalibracion_() });
    }

    const payload = construirPayloadPanel_();
    return respuestaJSON_(payload);
  } catch (err) {
    registrarLog_('doGet', err && err.message ? err.message : err);
    return respuestaJSON_({ ok: false, error: err && err.message ? err.message : String(err) });
  }
}

// ============================================================================
// 3. WEBHOOK BIDIRECCIONAL DE TELEGRAM + PIPELINE GITHUB (doPost)
// ============================================================================

function doPost(e) {
  try {
    if (!e || !e.postData || !e.postData.contents) {
      return ContentService.createTextOutput('OK');
    }

    const update = JSON.parse(e.postData.contents);
    
    // 0.00) Sincronización directa Quant_Dashboard desde PowerShell / Python
    if (update.action === 'sync_quant') {
      const ss = SpreadsheetApp.getActiveSpreadsheet();
      const sh = ss.getSheetByName('Quant_Dashboard') || ss.insertSheet('Quant_Dashboard');
      sh.clearContents();
      const rows = [
        ['Métrica', 'Valor', 'Actualizado (UTC)'],
        ['Banca Total (COP)', update.banca_total, update.timestamp],
        ['Bóveda Blindada 40% (COP)', update.boveda_40, update.timestamp],
        ['Rotación Activa 60% (COP)', update.rotacion_60, update.timestamp],
        ['Tope Diario 45% Rotación (COP)', update.tope_exposicion_cop, update.timestamp],
        ['Modo Circuit Breaker', update.cb_modo, update.timestamp],
        ['Multiplicador Stake', update.cb_multiplicador, update.timestamp],
        ['Motivo Circuit Breaker', update.cb_motivo, update.timestamp],
        ['CLV Total Picks', update.clv_total, update.timestamp],
        ['CLV Promedio (%)', update.clv_promedio_pct, update.timestamp],
        ['Backtest Win Rate (%)', update.bt_win_rate_pct, update.timestamp],
        ['Backtest ROI (%)', update.bt_roi_pct, update.timestamp],
        ['Backtest Max Drawdown (%)', update.bt_max_drawdown_pct, update.timestamp],
      ];
      sh.getRange(1, 1, rows.length, 3).setValues(rows);
      return respuestaJSON_({ ok: true, sheet: 'Quant_Dashboard' });
    }

    // 0.00b) Sincronización de ROI por deporte desde liquidador_roi.py
    if (update.action === 'sync_roi') {
      return respuestaJSON_(actualizarRoiDeportes_(update));
    }

    // 0.00c) Reestructuración remota de pestañas PickGenius
    if (update.action === 'reestructurar_sheet') {
      return respuestaJSON_(reestructurarSheetPickGenius());
    }
        // 0.01) Consulta de acierto y estado desde bot_voz.py
    if (update.action === 'auditoria_acierto' || update.action === 'estado_banca') {
      return ContentService.createTextOutput(obtenerResumenAcierto_());
    }
    
    // 0.02) Endpoint JSON para GitHub Actions (pickgenius_ci_sync.yml) y Vercel
    if (update.action === 'auditoria_acierto_json') {
      return ContentService
        .createTextOutput(JSON.stringify(obtenerResumenAciertoJSON_()))
        .setMimeType(ContentService.MimeType.JSON);
    }

    // 0.03) Endpoint de Estado Completo del Panel (Vercel /api/estado)
    if (update.action === 'estado' || update.action === 'dashboard') {
      return respuestaJSON_(construirPayloadPanel_());
    }

    // 0) Peticiones autenticadas desde GitHub Actions / Pipeline Python
    if (update.source === 'github_pickgenius') {
      if (!verificarApiKey_(update.api_key)) {
        registrarLog_('doPost_Auth', 'API Key inválida desde github_pickgenius.');
        return respuestaJSON_({ ok: false, error: 'Unauthorized' });
      }
      return manejarAccionGitHub_(update);
    }

    // 0.0) Validación de WEBHOOK_SECRET en query param ?s= (Fase 10)
    const webhookSecret = getProp_('WEBHOOK_SECRET');
    const secretRecibido = (e && e.parameter && e.parameter.s) ? String(e.parameter.s).trim() : '';
    if (webhookSecret && secretRecibido !== webhookSecret) {
      registrarLog_('Telegram_Webhook_Auth', 'Secreto de webhook inválido o ausente.');
      return ContentService.createTextOutput('OK');
    }

    // 0.1) Deduplicación obligatoria por update_id de Telegram (CacheService 5 min)
    if (update.update_id !== undefined && update.update_id !== null) {
      const cache = CacheService.getScriptCache();
      const cacheKey = 'tg_upd_' + String(update.update_id);
      if (cache.get(cacheKey)) {
        return ContentService.createTextOutput('OK');
      }
      cache.put(cacheKey, '1', 300);
    }

    // 0.2) TELEGRAM_CHAT_ID obligatorio para cualquier interacción
    const chatAutorizado = getTelegramChatIdObligatorio_();
    if (!chatAutorizado) {
      return ContentService.createTextOutput('OK');
    }
    
  // 0.3) Interceptar /menu o /panel antes del panel viejo
  if (update.message && update.message.text && /^\/(menu|panel)(@\w+)?$/i.test(String(update.message.text).trim())) {
    if (typeof manejarPanelControlTelegram_ === 'function' && manejarPanelControlTelegram_(update)) {
      return ContentService.createTextOutput('OK');
    }
  }

    // 1) Clics en botones inline (validando chat autorizado)
    if (update.callback_query) {
      const cbChatId = update.callback_query.message && update.callback_query.message.chat
        ? String(update.callback_query.message.chat.id)
        : '';
      if (cbChatId !== chatAutorizado) {
        registrarLog_('Telegram_Auth', 'Callback rechazado de chat no autorizado: ' + cbChatId);
        return ContentService.createTextOutput('OK');
      }

      // 1.0) Botones interactivos Fase 16 (cmd_*)
      if (update.callback_query.data && String(update.callback_query.data).startsWith('cmd_')) {
        procesarComandoFase16_(update.callback_query.data);
        if (typeof responderCallbackTelegram_ === 'function') {
          responderCallbackTelegram_(update.callback_query.id);
        }
        return ContentService.createTextOutput('OK');
      }

           // 1.0b) Panel GitHub Actions (/run -> gh_run|...)
      if (update.callback_query.data && String(update.callback_query.data).startsWith('gh_run|')) {
        if (typeof responderCallbackTelegram_ === 'function') {
          responderCallbackTelegram_(update.callback_query.id);
        }
        const partesGh = String(update.callback_query.data).split('|');
        const wf = partesGh[1];
        const modo = partesGh[2] || '';

        if (wf === 'STATUS') {
          enviarTelegram_(consultarUltimosRunsGitHub());
        } else if (wf === 'ALL') {
          const lista = ['actualizar-marcadores.yml', 'pickgenius_ci_sync.yml', 'resumen_y_grading.yml'];
          const resultados = lista.map(w => dispararWorkflowGitHub(w));
          enviarTelegram_('⚡ <b>DISPARO MASIVO:</b>\n\n' + resultados.join('\n\n'));
        } else if (modo === 'dry_run') {
          enviarTelegram_(dispararWorkflowGitHub(wf, { modo: 'dry_run' }));
        } else {
          enviarTelegram_(dispararWorkflowGitHub(wf));
        }
        return ContentService.createTextOutput('OK');
      }
 

      // 1a) Panel de Control (panel|...)
      if (update.callback_query.data && String(update.callback_query.data).indexOf('panel|') === 0) {
        if (typeof manejarPanelControlTelegram_ === 'function') {
          manejarPanelControlTelegram_(update);
        }
        return ContentService.createTextOutput('OK');
      }

      // 1b) Auditoría Previa Betano
      if (
        typeof manejarCallbackAuditoriaBetano_ === 'function' &&
        manejarCallbackAuditoriaBetano_(update.callback_query)
      ) {
        responderCallbackTelegram_(update.callback_query.id);
        return ContentService.createTextOutput('OK');
      }

      // 1b.2) Cierre móvil de pendientes (cerrar|fila|estado)
      if (
        typeof manejarCallbackCierreMovil_ === 'function' &&
        manejarCallbackCierreMovil_(update.callback_query)
      ) {
        return ContentService.createTextOutput('OK');
      }

      // 1b.3) Tarjetas Estratégicas Pro F9 (f9_ok|fila|stake|marca / f9_no|fila|0|marca)
      if (
        update.callback_query.data &&
        (String(update.callback_query.data).indexOf('f9_ok|') === 0 ||
         String(update.callback_query.data).indexOf('f9_no|') === 0)
      ) {
        manejarCallbackF9_(update.callback_query);
        return ContentService.createTextOutput('OK');
      }

      // 1c) Resto de botones inline -> Fase 8
      if (typeof procesarWebhookFase8_ === 'function') {
        procesarWebhookFase8_(e);
      }
      return ContentService.createTextOutput('OK');
    }

    const msg = update.message || update.edited_message;
    if (!msg || !msg.text) return ContentService.createTextOutput('OK');

    const chatId = String(msg.chat.id);
    if (chatId !== chatAutorizado) {
      registrarLog_('Telegram_Auth', 'Mensaje rechazado de chat no autorizado: ' + chatId);
      return ContentService.createTextOutput('OK');
    }

    const texto = msg.text.trim();
    const cmd = texto.split(/\s+/)[0].toLowerCase();

    // 4) Comandos /menu o /panel -> Centro de Control Telegram
    if (/^\/(menu|panel)(@\w+)?$/i.test(cmd)) {
      if (typeof manejarPanelControlTelegram_ === 'function') {
        manejarPanelControlTelegram_(update);
      }
      return ContentService.createTextOutput('OK');
    }

    // 5) Comando /auditar <fila_Boletos_IA_24h>
        if (/^\/bloque_sistema(@\w+)?$/i.test(cmd)) {
      if (typeof enviarBloqueSistemaTelegram_ === 'function') {
        enviarBloqueSistemaTelegram_(chatId, 4, 4);
      }
      return ContentService.createTextOutput('OK');
    }

    if (/^\/auditar(@\w+)?$/i.test(cmd)) {
      const filaNum = parseInt(texto.replace(/^\/auditar(@\w+)?\s*/i, '').trim(), 10);
      if (isNaN(filaNum) || filaNum < 2) {
        enviarTelegram_('⚠️ Indica la fila de <code>Boletos_IA_24h</code> que deseas auditar.\n<i>Ej:</i> <code>/auditar 21</code>');
      } else if (typeof ejecutarAuditoriaPreviaBetano_ === 'function') {
        ejecutarAuditoriaPreviaBetano_(chatId, filaNum);
      } else {
        enviarTelegram_('⚠️ Falta el archivo <code>AuditoriaBetanoTelegram.gs</code> en Apps Script.');
      }
      return ContentService.createTextOutput('OK');
    }

    // 6) Comando /pendientes -> Tarjetas de cierre rápido
    if (/^\/pendientes(@\w+)?$/i.test(cmd)) {
      if (typeof enviarTarjetasPendientesCierre_ === 'function') {
        enviarTarjetasPendientesCierre_(chatId);
      } else if (typeof procesarWebhookFase8_ === 'function') {
        procesarWebhookFase8_(e);
      }
      return ContentService.createTextOutput('OK');
    }

    // 6b) Comandos Fase 16 (/banca, /clv, /inplay on|off, /steam on|off, /estado)
    if (typeof procesarComandoFase16_ === 'function' && procesarComandoFase16_(texto)) {
      return ContentService.createTextOutput('OK');
    }

    // 7) Comandos manuales protegidos con LockService y reglas v4
    if (cmd === '/run') {
      enviarMenuRunTelegram(chatId);
      return ContentService.createTextOutput('OK');
    }

    if (cmd === '/pick') {
      procesarComandoPick_(texto);
      return ContentService.createTextOutput('OK');
    }
    if (cmd === '/cerrar') {
      procesarComandoCerrar_(texto);
      return ContentService.createTextOutput('OK');
    }
    if (cmd === '/clv' && texto.includes('|')) {
      procesarComandoClv_(texto);
      return ContentService.createTextOutput('OK');
    }

    // 8) Comandos Fase 8 (/banca, /activos, /saldo <monto>, /clv automático)
    if (typeof procesarWebhookFase8_ === 'function' && procesarWebhookFase8_(e)) {
      return ContentService.createTextOutput('OK');
    }

    // 9) Fallback y menú de ayuda unificado
    if (cmd === '/banca') {
      responderBancaTelegram_();
    } else if (cmd === '/ayuda' || cmd === '/help' || cmd === '/start') {
      enviarTelegram_(
        `🤖 <b>COMANDOS PICKGENIUS FASE 8 (v4.0)</b>\n\n` +
        `• <code>/run</code> — Disparar workflows de GitHub Actions desde Telegram.\n` +
        `• <code>/menu</code> o <code>/panel</code> — Panel interactivo y GitHub Actions.\n` +
        `• <code>/auditar 21</code> — Audita fila de <code>Boletos_IA_24h</code> antes de Betano.\n` +
        `• <code>/pendientes</code> — Tarjetas para cerrar boletos pendientes.\n` +
        `• <code>/banca</code> — Patrimonio, Bóveda 40%, Rotación 60%, Stop-Loss y disciplina.\n` +
        `• <code>/activos</code> — Lista de boletos Pendientes hoy.\n` +
        `• <code>/saldo 71500</code> — Cuadra el saldo real de Betano en Banca_40_60.\n` +
        `• <code>/pick Liga | Partido | Mercado | Cuota | Stake</code> — Registro validado v4.\n` +
        `• <code>/cerrar Fila | Estado | [CashOut]</code> — Liquida solo filas Pendientes.\n` +
        `• <code>/clv</code> o <code>/clv Fila | CuotaCierre</code> — Captura CLV%.`
      );
    }
  } catch (err) {
    registrarLog_('doPost', err && err.message ? err.message : err);
  }
  return ContentService.createTextOutput('OK');
}

function manejarAccionGitHub_(body) {
  try {
    if (body.action === 'registrar_pick') {
      const res = registrarBoletoConLock_(body.pick);
      if (res.ok) enviarTelegram_(res.mensaje);
      return respuestaJSON_(res);
    }
    if (body.action === 'liquidar_pick' || body.action === 'liquidar_boleto') {
      const res = liquidarBoletoSeguro_(parseInt(body.fila, 10), body.estado, body.retorno);
      enviarTelegram_(res.mensaje);
      return respuestaJSON_(res);
    }
    if (body.action === 'marcar_candidato') {
      marcarEstadoCandidato_(parseInt(body.fila, 10), body.estado, body.motivo);
      return respuestaJSON_({ ok: true });
    }
    if (body.action === 'actualizar_cuota_cierre' || body.action === 'registrar_clv') {
      actualizarCuotaCierre_(parseInt(body.fila, 10), toNum_(body.cuota_cierre));
      return respuestaJSON_({ ok: true });
    }
    if (body.action === 'guardar_calibracion') {
      guardarCalibracionQuant_(body.calibracion);
      return respuestaJSON_({ ok: true });
    }
    if (body.action === 'reporte_diario') {
      enviarResumenCierreDiario();
      return respuestaJSON_({ ok: true });
    }
    if (body.action === 'reparar') {
      repararHojaCompletaPickGenius();
      return respuestaJSON_({ ok: true, mensaje: 'Reparación ejecutada' });
    }
    return respuestaJSON_({ ok: true, data: construirPayloadPanel_() });
  } catch (err) {
    registrarLog_('manejarAccionGitHub', err.message);
    return respuestaJSON_({ ok: false, error: err.message });
  }
}

function responderCallbackTelegram_(callbackQueryId) {
  const token = getTelegramToken_();
  if (!callbackQueryId || !token) return;
  try {
    UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/answerCallbackQuery`, {
      method: 'post',
      contentType: 'application/json',
      payload: JSON.stringify({ callback_query_id: callbackQueryId }),
      muteHttpExceptions: true
    });
  } catch (e) {
    registrarLog_('CallbackTelegram', e.message);
  }
}

function activarWebhookTelegram() {
  const token = getTelegramToken_();
  if (!token) {
    try { SpreadsheetApp.getUi().alert('❌ Configura TELEGRAM_BOT_TOKEN en Propiedades del Script.'); } catch (_) {}
    return;
  }
  const svcUrl = ScriptApp.getService().getUrl();
  const propUrl = getProp_('WEBAPP_URL');
  const urlDestino = (propUrl && propUrl.indexOf('https://script.google.com/macros/s/') === 0)
    ? propUrl
    : ((svcUrl && svcUrl.endsWith('/exec')) ? svcUrl : CONFIG.WEBAPP_URL_FALLBACK);

  const webhookSecret = getProp_('WEBHOOK_SECRET');
  const urlFinal = webhookSecret
    ? urlDestino + (urlDestino.indexOf('?') === -1 ? '?s=' : '&s=') + encodeURIComponent(webhookSecret)
    : urlDestino;

  const url = `https://api.telegram.org/bot${token}/setWebhook?url=${encodeURIComponent(urlFinal)}&drop_pending_updates=true`;
  const resp = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
  let ok = false;
  try {
    const data = JSON.parse(resp.getContentText());
    ok = Boolean(data && data.ok);
  } catch (_) {
    ok = false;
  }
  const msg = ok
    ? `✅ Webhook Fase 10 (v4) activado y cola limpiada en:\n${urlDestino}` + (webhookSecret ? '\n(Protegido con WEBHOOK_SECRET)' : '')
    : '❌ Error activando Webhook: ' + resp.getContentText();
  try { SpreadsheetApp.getUi().alert(msg); } catch (_) { Logger.log(msg); }
}

function responderBancaTelegram_() {
  const payload = construirPayloadPanel_();
  const b = payload.banca;
  const r = payload.riesgo;
  const sem = r.stopLossActivo ? '🔴 STOP-LOSS ACTIVO (-15%)' : '🟢 OPERATIVO';

  enviarTelegram_(
    `💰 <b>ESTADO DE BANCA PICKGENIUS v4</b>\n\n` +
    `• Estado: <b>${sem}</b>\n` +
    `• Banca Total: <b>$${Math.round(b.bancaTotal).toLocaleString('es-CO')} COP</b>\n` +
    `• Bóveda Blindada (40%): $${Math.round(b.boveda40).toLocaleString('es-CO')} COP\n` +
    `• Rotación Activa (60%): $${Math.round(b.rotacion60).toLocaleString('es-CO')} COP\n` +
    `• Unidad 1.0u: <b>$${Math.round(b.unidad1u).toLocaleString('es-CO')} COP</b> ` +
    `(0.5u: $${Math.floor(b.unidad1u / 2).toLocaleString('es-CO')} | 0.25u: $${Math.round(b.unidad1u * 0.25).toLocaleString('es-CO')})\n` +
    `• P&amp;L Hoy: <b>$${r.pnlHoy.toLocaleString('es-CO')} COP</b> (Límite: $${r.limiteStopLossCop.toLocaleString('es-CO')})\n` +
    `• Exposición: $${payload.exposicion.stakeActivo.toLocaleString('es-CO')} | Cupo libre: <b>$${payload.exposicion.cupoLibre.toLocaleString('es-CO')}</b>\n` +
    `• Disciplina Real (≤1.0u): <b>${payload.disciplina.disciplinaPct}%</b> (${payload.disciplina.boletosSobre1u} &gt;1.0u de ${payload.disciplina.totalAuditados})\n` +
    `• CLV% Promedio: <b>${payload.clv.promedioPct}%</b> (${payload.clv.conCierre} cierres)`
  );
}

// ============================================================================
// 3B. VALIDADOR UNIFICADO (BLOQUE B + FASE 10) Y REGISTRO/CIERRE CON LOCKSERVICE
// ============================================================================

function normalizarLiga_(s) {
  return String(s || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]/g, '');
}

function topeUnidadesParaLiga_(liga, partido) {
  const topes = REGLAS_MAESTRAS.topes_unidades_por_liga;
  const textoRaw = `${String(liga || '')} ${String(partido || '')}`.toLowerCase();
  const ligaNorm = normalizarLiga_(liga);
  const textoNorm = normalizarLiga_(textoRaw);

  if (/(?:esport|esoccer|ebasketball|eafc|nba2k)/i.test(textoNorm) || /\b2x[46]\b/i.test(textoRaw)) {
    return Number(topes.esports || 0.25);
  }

  let topeU = Number(topes.default || 0.50);
  const claves = Object.keys(topes);
  for (let i = 0; i < claves.length; i++) {
    const k = claves[i];
    if (k === 'default' || k === 'esports') continue;
    const kNorm = normalizarLiga_(k);
    if (kNorm && (ligaNorm.indexOf(kNorm) !== -1 || (k === 'nhl' && ligaNorm.indexOf('hockey') !== -1))) {
      topeU = Number(topes[k]);
      break;
    }
  }
  return topeU;
}

function marcaPartido_(partido) {
  const texto = String(partido || '').trim().toLowerCase();
  const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.MD5, texto, Utilities.Charset.UTF_8);
  return digest.map(b => (b < 0 ? b + 256 : b).toString(16).padStart(2, '0')).join('').substring(0, 6);
}

function validarReglasPick_(pick, payload) {
  const liga = String(pick.liga || '').toLowerCase();
  const mercado = String(pick.mercado || '').toLowerCase();
  const cuota = toNum_(pick.cuota);
  const stake = Math.round(toNum_(pick.stake));
  const errores = [];

  // 1. Stop-Loss diario REAL (-15% sobre Rotación)
  if (payload.riesgo.stopLossActivo) {
    errores.push(
      `🛑 STOP-LOSS DIARIO ACTIVO: P&amp;L hoy ($${payload.riesgo.pnlHoy.toLocaleString('es-CO')}) ` +
      `alcanzó el límite ($${payload.riesgo.limiteStopLossCop.toLocaleString('es-CO')} COP).`
    );
  }

  // 2. Cuota mínima obligatoria
  if (cuota < REGLAS_MAESTRAS.cuota_minima) {
    errores.push(`🚫 CUOTA BAJA (${cuota}): Mínimo permitido ${REGLAS_MAESTRAS.cuota_minima}.`);
  }

  // 3. Prohibición Premier League / Inglaterra Under 2.5 Goles
  if (
    (liga.includes('premier') || liga.includes('inglaterra') || liga.includes('epl') || liga.includes('england')) &&
    (mercado.includes('menos de 2.5') || mercado.includes('under 2.5') || mercado.includes('menos 2.5'))
  ) {
    errores.push('🚫 BLOQUEADO PREMIER/INGLATERRA: Prohibido "Menos de 2.5 Goles".');
  }

  // 4. NHL Whitelist estricta: SOLO "Puntos 1+" o "Total de goles Más de 5.5"
  if (liga.includes('nhl') || liga.includes('hockey')) {
    const esPuntos = mercado.includes('puntos 1+') || mercado.includes('1+ punto') || mercado.includes('1+ pts');
    const esTotalGoles = (mercado.includes('más de 5.5') || mercado.includes('mas de 5.5') || mercado.includes('over 5.5') || mercado.includes('+5.5')) &&
      mercado.includes('gol');
    if (!esPuntos && !esTotalGoles) {
      errores.push('🚫 BLOQUEADO NHL: Solo se permite "Puntos 1+" o "Total de goles Más de 5.5".');
    }
  }

  // 5. Topes por liga y Anti-Tilt (Fase 10)
  const topeU = topeUnidadesParaLiga_(pick.liga, pick.partido);
  const topeCop = Math.max(500, Math.round(payload.banca.unidad1u * topeU));
  if (stake <= 0 || stake > topeCop + 10) {
    errores.push(`🚫 TOPE EXCEDIDO: Stake $${stake.toLocaleString('es-CO')} supera ${topeU}u ($${topeCop.toLocaleString('es-CO')} COP).`);
  }

     // 6. Exposición simultánea máxima (40% de Rotación - solo HOY/MAÑANA <= 36h)
  const _shBol = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.HOJA_BOLETOS);
  const _exp = (_shBol && typeof calcularExposicionPorFecha_ === 'function')
    ? calcularExposicionPorFecha_(_shBol)
    : { exposicionHoy: payload.exposicion.stakeActivo || 0, exposicionFutura: 0 };

  const PORCENTAJE_TECHO = 0.40; // 40% de Rotación (cámbialo a 0.35 o 0.50 si prefieres)
  const _baseRotacion = (payload.banca && payload.banca.rotacion60)
    ? payload.banca.rotacion60
    : ((payload.exposicion.techo20 || 0) / 0.20);
  const _techoAmpliado = Math.round(_baseRotacion * PORCENTAJE_TECHO);
  const _cupoLibreHoy = Math.max(0, _techoAmpliado - _exp.exposicionHoy);

  if (stake > _cupoLibreHoy) {
    errores.push(`⛔ EXPOSICIÓN MÁXIMA HOY (${Math.round(PORCENTAJE_TECHO * 100)}%): Cupo libre hoy/mañana $${_cupoLibreHoy.toLocaleString('es-CO')} COP (futuros lejanos excluidos: $${_exp.exposicionFutura.toLocaleString('es-CO')} COP).`);
  }

      return { aprobado: errores.length === 0, errores };
}

function registrarBoletoConLock_(pick) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    return { ok: false, mensaje: '⏳ Sistema ocupado procesando otro registro. Intenta en 5 segundos.' };
  }
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const sheet = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
    if (!sheet) {
      return { ok: false, mensaje: `⚠️ No existe la pestaña "${escapeHtml_(CONFIG.HOJA_BOLETOS)}".` };
       } 

    const payload = construirPayloadPanel_(); // Lanza error si falla lectura de banca
    const val = validarReglasPick_(pick, payload);
    if (!val.aprobado) {
      return { ok: false, mensaje: val.errores.join('\n') };
    }

    // Fecha nativa (sin hora) para compatibilidad exacta con FILTER(=TODAY()) en Rotacion_24h
    const hoyIso = Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd');

    // Bloqueo de duplicados en las últimas 300 filas (misma fecha, partido y mercado, excluyendo Descartado/Latencia)
    const lastRowActual = sheet.getLastRow();
    if (lastRowActual >= 2) {
      const startDup = Math.max(2, lastRowActual - 299);
      const numDup = lastRowActual - startDup + 1;
      const ultimasFilas = sheet.getRange(startDup, 1, numDup, 7).getValues();
      const partNuevo = String(pick.partido || '').trim().toLowerCase();
      const mercNuevo = String(pick.mercado || '').trim().toLowerCase();
      for (let i = 0; i < ultimasFilas.length; i++) {
        const fExist = formatDate_(ultimasFilas[i][0]);
        const pExist = String(ultimasFilas[i][2] || '').trim().toLowerCase();
        const mExist = String(ultimasFilas[i][3] || '').trim().toLowerCase();
        const eExist = String(ultimasFilas[i][6] || '').trim().toLowerCase();
        if (
          fExist === hoyIso &&
          pExist === partNuevo &&
          mExist === mercNuevo &&
          eExist.indexOf('descartado') === -1 &&
          eExist.indexOf('latencia') === -1
        ) {
          return {
            ok: false,
            mensaje: `🚫 <b>BOLETO DUPLICADO BLOQUEADO:</b> Ya existe un registro hoy para <b>${escapeHtml_(pick.partido)}</b> (${escapeHtml_(pick.mercado)}) en la fila ${startDup + i}.`
          };
        }
      }
    }

    const pFecha = hoyIso.split('-').map(Number);
    const fechaNativaHoy = new Date(pFecha[0], pFecha[1] - 1, pFecha[2]);

    const maxCheck = Math.max(sheet.getLastRow(), 2);
    const colC = sheet.getRange(2, 3, maxCheck, 1).getValues();
    let filaDestino = sheet.getLastRow() + 1;
    for (let i = 0; i < colC.length; i++) {
      if (!String(colC[i][0] || '').trim()) {
        filaDestino = i + 2;
        break;
      }
    }

    const cuota = toNum_(pick.cuota);
    const stake = Math.round(toNum_(pick.stake));
    const unidadesReales = Number((stake / payload.banca.unidad1u).toFixed(2));

    // Asegura encabezado Q: Unidades_Reales
    if (!String(sheet.getRange(1, 17).getValue() || '').trim()) {
      sheet.getRange(1, 17).setValue('Unidades_Reales');
    }

    sheet.getRange(filaDestino, 1, 1, 17).setValues([[
      pick.fecha || fechaNativaHoy,
      pick.origen || 'PickGenius Bot',
      pick.partido,
      pick.mercado,
      cuota,
      stake,
      'Pendiente',
      0,
      0,
      pick.veredicto || 'Validado v4',
      pick.casa || 'Betano',
      pick.liga,
      pick.tipoEntrada || 'Pre-Partido Temprano',
      pick.cuotaCierre || '',
      `=IF(AND(ISNUMBER(E${filaDestino}),ISNUMBER(N${filaDestino}),N${filaDestino}>0),(E${filaDestino}/N${filaDestino})-1,"")`,
      `=IF(ISNUMBER(O${filaDestino}),IF(O${filaDestino}>0,"SÍ","NO"),"")`,
      unidadesReales
    ]]);
    sheet.getRange(filaDestino, 1).setNumberFormat('dd/MM/yyyy');
    SpreadsheetApp.flush();
    if (typeof distribuirPickAprobado_ === 'function') {
      distribuirPickAprobado_(pick, unidadesReales);
    }

    const retornoPot = Math.round(stake * cuota);
    const cashOut85 = Math.round(retornoPot * 0.85);

    return {
      ok: true,
      fila: filaDestino,
      mensaje:
        `✅ <b>BOLETO REGISTRADO EN BETANO (Fila ${filaDestino})</b>\n\n` +
        `• <b>${escapeHtml_(pick.partido)}</b> (${escapeHtml_(pick.liga)})\n` +
        `• Mercado: ${escapeHtml_(pick.mercado)}\n` +
        `• Cuota: <code>${cuota}</code> | Stake: <b>$${stake.toLocaleString('es-CO')} COP</b> (${unidadesReales}u)\n` +
        `• Retorno Pot.: <b>$${retornoPot.toLocaleString('es-CO')}</b> | Cash Out 85%: <b>$${cashOut85.toLocaleString('es-CO')}</b>\n` +
        `• Cerrar luego: <code>/cerrar ${filaDestino} | Ganado</code> | CLV: <code>/clv ${filaDestino} | CUOTA</code>`
    };
  } finally {
    lock.releaseLock();
  }
}

function procesarComandoPick_(texto) {
  const cuerpo = texto.replace(/^\/pick\s*/i, '').trim();
  const partes = cuerpo.split('|').map(p => p.trim());
  if (partes.length < 4) {
    enviarTelegram_('⚠️ Formato esperado:\n<code>/pick Liga | Partido | Mercado | Cuota | Stake</code>\n<i>Ej:</i> <code>/pick Ligue 1 | Lyon vs Marseille | Marseille Córners +4.5 | 2.00 | 0.5u</code>');
    return;
  }

  let banca;
  try {
    banca = leerBancaObligatoria_(SpreadsheetApp.getActiveSpreadsheet());
  } catch (err) {
    enviarTelegram_(`🚨 <b>ERROR DE BANCA:</b> ${escapeHtml_(err.message)}`);
    return;
  }

  const liga = partes[0];
  const partido = partes[1];
  const mercado = partes[2];
  const cuota = toNum_(partes[3]);
  const rawStake = partes[4] ? partes[4].toLowerCase() : '';

  let stake = Math.floor(banca.unidad1u / 2);
  if (rawStake === '1u' || rawStake === '1.0u') stake = Math.round(banca.unidad1u);
  else if (rawStake === '0.5u' || rawStake === '.5u') stake = Math.floor(banca.unidad1u / 2);
  else if (rawStake === '0.25u' || rawStake === '.25u') stake = Math.round(banca.unidad1u * 0.25);
  else if (rawStake) stake = Math.round(toNum_(partes[4]));

  const res = registrarBoletoConLock_({
    liga, partido, mercado, cuota, stake,
    origen: 'PickGenius Bot', casa: 'Betano', veredicto: 'Registrado vía Telegram (v4)'
  });
  enviarTelegram_(res.mensaje);
}

function liquidarBoletoSeguro_(fila, nuevoEstadoRaw, retornoCashOut) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    return { ok: false, mensaje: '⏳ Sistema ocupado. Reintenta en 5 segundos.' };
  }
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const sheet = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
    if (!sheet) return { ok: false, mensaje: '⚠️ No existe Boletos_Auditados.' };

    const maxRow = sheet.getLastRow();
    if (isNaN(fila) || fila < 2 || fila > maxRow) {
      return { ok: false, mensaje: `❌ Fila inválida (${fila}). Rango permitido: 2 a ${maxRow}.` };
    }

    const estadoNorm = normalizarEstado_(nuevoEstadoRaw);
    if (!estadoNorm || estadoNorm === 'Pendiente') {
      return { ok: false, mensaje: '❌ Estado inválido. Usa: Ganado, Perdido, Cash Out, Nulo o Descartado/Latencia.' };
    }

    const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0].map(h => String(h || '').trim().toLowerCase());
    const colCuota = findCol_(headers, ['cuota']) + 1;
    const colStake = findCol_(headers, ['stake_cop', 'stake']) + 1;
    const colEstado = findCol_(headers, ['estado']) + 1;
    const colRetorno = findCol_(headers, ['retorno_cop', 'retorno']) + 1;
    const colGanancia = findCol_(headers, ['ganancia_neta_cop', 'ganancia']) + 1;

    const estadoActual = String(sheet.getRange(fila, colEstado).getValue() || '').trim();
    if (estadoActual.toLowerCase() !== 'pendiente') {
      return {
        ok: false,
        mensaje: `🚫 Bloqueado: La fila ${fila} está en estado "<b>${escapeHtml_(estadoActual || 'Vacío')}</b>". Solo se pueden cerrar filas en estado <b>Pendiente</b>.`
      };
    }

    const cuota = toNum_(sheet.getRange(fila, colCuota).getValue());
    const stake = Math.round(toNum_(sheet.getRange(fila, colStake).getValue()));
    let retorno = 0;
    let ganancia = 0;

    if (estadoNorm === 'Ganado') {
      retorno = Math.round(stake * cuota);
      ganancia = retorno - stake;
    } else if (estadoNorm === 'Perdido') {
      retorno = 0;
      ganancia = -stake;
    } else if (estadoNorm === 'Nulo' || estadoNorm === 'Descartado/Latencia') {
      retorno = estadoNorm === 'Nulo' ? stake : 0;
      ganancia = 0;
    } else if (estadoNorm === 'Cash Out') {
      const monto = toNum_(retornoCashOut);
      if (monto <= 0) {
        return { ok: false, mensaje: '⚠️ Para Cash Out debes indicar el monto recibido.\n<i>Ej:</i> <code>/cerrar 101 | Cash Out | 1520</code>' };
      }
      retorno = Math.round(monto);
      ganancia = retorno - stake;
    }

    sheet.getRange(fila, colEstado).setValue(estadoNorm);
    sheet.getRange(fila, colRetorno).setValue(retorno);
    sheet.getRange(fila, colGanancia).setValue(ganancia);
    SpreadsheetApp.flush();

    return {
      ok: true,
      mensaje: `✅ Fila <b>${fila}</b> liquidada como <b>${escapeHtml_(estadoNorm)}</b> | Ganancia neta: <b>$${ganancia.toLocaleString('es-CO')} COP</b>.`
    };
  } finally {
    lock.releaseLock();
  }
}

function procesarComandoCerrar_(texto) {
  const cuerpo = texto.replace(/^\/cerrar\s*/i, '').trim();
  const partes = cuerpo.split('|').map(p => p.trim());
  if (partes.length < 2) {
    enviarTelegram_('⚠️ Formato esperado:\n<code>/cerrar Fila | Ganado</code>\n<code>/cerrar Fila | Cash Out | 1520</code>');
    return;
  }
  const res = liquidarBoletoSeguro_(parseInt(partes[0], 10), partes[1], partes[2]);
  enviarTelegram_(res.mensaje);
}

function procesarComandoClv_(texto) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    enviarTelegram_('⏳ Sistema ocupado. Reintenta en 5 segundos.');
    return;
  }
  try {
    const cuerpo = texto.replace(/^\/clv\s*/i, '').trim();
    const partes = cuerpo.split('|').map(p => p.trim());
    if (partes.length < 2) {
      enviarTelegram_('⚠️ Formato esperado: <code>/clv Fila | CuotaCierre</code>\n<i>Ej:</i> <code>/clv 73 | 1.65</code>');
      return;
    }

    const fila = parseInt(partes[0], 10);
    const cuotaCierre = toNum_(partes[1]);
    if (isNaN(fila) || fila < 2 || cuotaCierre <= 1) {
      enviarTelegram_('⚠️ Fila o cuota de cierre inválida.');
      return;
    }

    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const sheet = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
    if (!sheet || fila > sheet.getLastRow()) return;
    const partido = String(sheet.getRange(fila, 3).getValue() || '').trim();
    const cuotaTomada = toNum_(sheet.getRange(fila, 5).getValue());

    if (!partido || cuotaTomada <= 1) {
      enviarTelegram_(`⚠️ No encontré un boleto válido en la fila ${fila}.`);
      return;
    }

    sheet.getRange(fila, 14).setValue(cuotaCierre);
    if (!sheet.getRange(fila, 15).getFormula() && sheet.getRange('O2').getFormula()) {
      sheet.getRange('O2:P2').copyTo(sheet.getRange(fila, 15, 1, 2), SpreadsheetApp.CopyPasteType.PASTE_FORMULA, false);
    }
    SpreadsheetApp.flush();

    const clvPct = Number((((cuotaTomada / cuotaCierre) - 1) * 100).toFixed(2));
    const badge = clvPct > 0 ? '🟢 SÍ (+CLV)' : (clvPct === 0 ? '⚪ EMPATE' : '🔴 NO (-CLV)');

    enviarTelegram_(
      `📈 <b>CLV REGISTRADO (Fila ${fila})</b>\n\n` +
      `• Partido: <b>${escapeHtml_(partido)}</b>\n` +
      `• Tomada: <code>${cuotaTomada}</code> vs. Cierre: <code>${cuotaCierre}</code>\n` +
      `• CLV%: <b>${clvPct >= 0 ? '+' : ''}${clvPct}%</b> — ${badge}`
    );
  } finally {
    lock.releaseLock();
  }
}

// ============================================================================
// 4. CONSTRUCCIÓN DE PAYLOAD (BANCA ESTRICTA, DISCIPLINA REAL, ROI, CURVA)
// ============================================================================

function construirPayloadPanel_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const banca = leerBancaObligatoria_(ss); // Sin fallback silencioso
  const bo = leerBoletos_(ss, banca.unidad1u);
  const opps = leerMotorCuantitativo_(ss);
  const stakeActivo = bo.activos.reduce((acc, a) => acc + a.stake, 0);
  const techo20 = Math.round(banca.rotacion60 * REGLAS_MAESTRAS.techo_exposicion_pct);

  const hoy = Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd');
  const regHoy = bo.daily.find(d => d.fecha === hoy);
  const pnlHoy = regHoy ? regHoy.ganancia : 0;
  const limiteStopLossCop = -Math.round(banca.rotacion60 * REGLAS_MAESTRAS.stop_loss_diario_pct);
  const stopLossActivo = pnlHoy <= limiteStopLossCop;

  return {
    ok: true,
    version: REGLAS_MAESTRAS.version,
    updatedAt: Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd HH:mm:ss'),
    rules: REGLAS_MAESTRAS,
    banca: banca,
    exposicion: {
      boletosAbiertos: bo.activos.length,
      stakeActivo: Math.round(stakeActivo),
      techo20: techo20,
      cupoLibre: Math.max(0, techo20 - Math.round(stakeActivo)),
      exposicionPct: banca.rotacion60 > 0 ? Number(((stakeActivo / banca.rotacion60) * 100).toFixed(1)) : 0
    },
    riesgo: {
      pnlHoy: Math.round(pnlHoy),
      limiteStopLossCop: limiteStopLossCop,
      stopLossActivo: stopLossActivo
    },
    disciplina: bo.disciplina,
    activos: bo.activos,
    recientes: bo.recientes,
    resumen: bo.resumenBoletos,
    clv: bo.clv,
    daily: bo.daily,
    leagues: bo.leagues,
    markets: bo.markets,
    opps: opps
  };
}

// Lectura estricta sin fallback silencioso
function leerBancaObligatoria_(ss) {
  const sheet = ss.getSheetByName(CONFIG.HOJA_BANCA);
  if (!sheet) {
    throw new Error(`No existe la pestaña "${CONFIG.HOJA_BANCA}". Operación detenida.`);
  }

  const res = {
    capitalInicial: 0, gananciaNeta: 0, movimientosNetos: 0,
    bancaTotal: 0, boveda40: 0, rotacion60: 0, unidad1u: 0
  };

  const data = sheet.getDataRange().getValues();
  let unidadAjustada = 0;

  for (let i = 0; i < data.length; i++) {
    const label = String(data[i][0] || '').trim().toLowerCase();
    const val = toNum_(data[i][1]);

    if (label.includes('capital inicial') && !label.includes('aportado')) res.capitalInicial = val;
    else if (label.includes('ganancia neta auditada') && !label.includes('p&l puro')) res.gananciaNeta = val;
    else if (label.includes('movimientos netos')) res.movimientosNetos = val;
    else if (label.includes('banca total actual')) res.bancaTotal = val;
    else if ((label.includes('bóveda blindada') || label.includes('boveda blindada')) && !label.includes('trinquete')) res.boveda40 = val;
    else if (label.includes('rotación activa') || label.includes('rotacion activa')) res.rotacion60 = val;
    else if (label.includes('unidad máxima ajustada hoy') || label.includes('unidad maxima ajustada hoy')) unidadAjustada = val;
    else if (label.includes('valor de 1 unidad') || label.includes('unidad operativa')) res.unidad1u = val;
  }
  if (unidadAjustada > 0) res.unidad1u = unidadAjustada;

  if (res.bancaTotal <= 0 || res.rotacion60 <= 0 || res.unidad1u <= 0) {
    throw new Error(
      `Lectura inválida en ${CONFIG.HOJA_BANCA} (bancaTotal=${res.bancaTotal}, rotacion60=${res.rotacion60}, unidad1u=${res.unidad1u}). ` +
      'Se detiene la operación para evitar operar con valores erróneos.'
    );
  }
  return res;
}

// Alias de compatibilidad para otros archivos .gs de Fase 8
function leerBanca_(ss) {
  return leerBancaObligatoria_(ss);
}

function leerBoletos_(ss, unidad1uActual) {
  const sheet = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  if (!sheet || sheet.getLastRow() < 2) {
    return {
      daily: [], leagues: [], markets: [], activos: [], recientes: [],
      resumenBoletos: {},
      disciplina: { disciplinaPct: 100, boletosSobre1u: 0, totalAuditados: 0 },
      clv: { promedioPct: 0, conCierre: 0, positivos: 0, beatPct: 0 }
    };
  }

  const values = sheet.getDataRange().getValues();
  const headers = values[0].map(h => String(h || '').trim().toLowerCase());

  const idxFecha = findCol_(headers, ['fecha']);
  const idxPartido = findCol_(headers, ['partido']);
  const idxMercado = findCol_(headers, ['mercado']);
  const idxLiga = findCol_(headers, ['liga']);
  const idxCuota = findCol_(headers, ['cuota']);
  const idxStake = findCol_(headers, ['stake_cop', 'stake']);
  const idxEstado = findCol_(headers, ['estado']);
  const idxGanancia = findCol_(headers, ['ganancia_neta_cop', 'ganancia neta', 'ganancia']);
  const idxCierre = findCol_(headers, ['cuota_cierre']);
  const idxUnidades = headers.findIndex(h => h === 'unidades_reales' || h.includes('unidades_reales'));

  const dailyMap = {};
  const leagueMap = {};
  const marketMap = {};
  const activos = [];
  const recientes = [];
  let totalBoletos = 0, ganados = 0, perdidos = 0, pendientes = 0, stakeTotal = 0, gananciaTotal = 0;
  let clvSum = 0, clvCount = 0, clvPos = 0;
  let totalAuditados = 0, boletosSobre1u = 0;

  for (let i = 1; i < values.length; i++) {
    const row = values[i];
    const stake = toNum_(row[idxStake]);
    if (stake <= 0) continue;

    const fecha = formatDate_(row[idxFecha]);
    if (!fecha) continue;

    const liga = String(row[idxLiga] || 'Otras').trim() || 'Otras';
    const mercado = String(row[idxMercado] || '').trim();
    const estadoRaw = String(row[idxEstado] || '').trim();
    const estadoLow = estadoRaw.toLowerCase();
    const ganancia = toNum_(row[idxGanancia]);
    const cuota = toNum_(row[idxCuota]);
    const cierre = idxCierre > 0 ? toNum_(row[idxCierre]) : 0;
    const uGuardadas = idxUnidades >= 0 ? toNum_(row[idxUnidades]) : 0;
    const unidadesReales = uGuardadas > 0
      ? Number(uGuardadas.toFixed(2))
      : (unidad1uActual > 0 ? Number((stake / unidad1uActual).toFixed(2)) : 0);

    if (cuota > 1 && cierre > 1) {
      const clvVal = (cuota / cierre) - 1;
      clvSum += clvVal;
      clvCount++;
      if (clvVal > 0) clvPos++;
    }

    const esGanado = estadoLow === 'ganado';
    const esPerdido = estadoLow === 'perdido';
    const esCashOut = estadoLow === 'cash out';
    const esPendiente = estadoLow === 'pendiente' || estadoLow === 'abierto' || estadoLow === '';

    totalBoletos++;
    stakeTotal += stake;
    gananciaTotal += ganancia;

    if (esGanado || esPerdido || esCashOut) {
      totalAuditados++;
      if (unidadesReales > 1.02) boletosSobre1u++;
    }

    if (esGanado) ganados++;
    else if (esPerdido) perdidos++;
    else if (esPendiente) {
      pendientes++;
      activos.push({
        fila: i + 1, fecha, liga,
        partido: String(row[idxPartido] || '').trim(),
        mercado, cuota, stake: Math.round(stake),
        unidadesReales,
        cuotaCierre: cierre > 1 ? cierre : null
      });
    }

    if (!dailyMap[fecha]) dailyMap[fecha] = { fecha, boletos: 0, stake: 0, ganancia: 0, ganados: 0, perdidos: 0 };
    dailyMap[fecha].boletos++;
    dailyMap[fecha].stake += stake;
    dailyMap[fecha].ganancia += ganancia;
    if (esGanado) dailyMap[fecha].ganados++;
    if (esPerdido) dailyMap[fecha].perdidos++;

    if (!leagueMap[liga]) leagueMap[liga] = { liga, boletos: 0, ganados: 0, perdidos: 0, stake: 0, ganancia: 0 };
    leagueMap[liga].boletos++;
    leagueMap[liga].stake += stake;
    leagueMap[liga].ganancia += ganancia;
    if (esGanado) leagueMap[liga].ganados++;
    if (esPerdido) leagueMap[liga].perdidos++;

    const catMercado = clasificarMercado_(mercado);
    if (!marketMap[catMercado]) marketMap[catMercado] = { mercado: catMercado, boletos: 0, ganados: 0, perdidos: 0, stake: 0, ganancia: 0 };
    marketMap[catMercado].boletos++;
    marketMap[catMercado].stake += stake;
    marketMap[catMercado].ganancia += ganancia;
    if (esGanado) marketMap[catMercado].ganados++;
    if (esPerdido) marketMap[catMercado].perdidos++;

    recientes.push({
      fila: i + 1, fecha, liga,
      partido: String(row[idxPartido] || '').trim(),
      mercado, cuota, stake: Math.round(stake),
      unidadesReales, estado: estadoRaw || 'Pendiente',
      ganancia: Math.round(ganancia)
    });
  }

  const daily = Object.values(dailyMap).sort((a, b) => a.fecha.localeCompare(b.fecha));
  let acum = 0, maxHistorico = 0;
  daily.forEach(d => {
    acum += d.ganancia;
    d.acumulado = Math.round(acum);
    d.ganancia = Math.round(d.ganancia);
    d.stake = Math.round(d.stake);
    if (d.acumulado > maxHistorico) maxHistorico = d.acumulado;
  });

  const leagues = Object.values(leagueMap).map(l => ({
    liga: l.liga, boletos: l.boletos, ganados: l.ganados, perdidos: l.perdidos,
    stake: Math.round(l.stake), ganancia: Math.round(l.ganancia),
    win_rate: l.boletos > 0 ? Number(((l.ganados / l.boletos) * 100).toFixed(1)) : 0,
    roi: l.stake > 0 ? Number(((l.ganancia / l.stake) * 100).toFixed(1)) : 0
  })).sort((a, b) => b.ganancia - a.ganancia);

  const markets = Object.values(marketMap).map(m => ({
    mercado: m.mercado, boletos: m.boletos, ganados: m.ganados, perdidos: m.perdidos,
    stake: Math.round(m.stake), ganancia: Math.round(m.ganancia),
    win_rate: m.boletos > 0 ? Number(((m.ganados / m.boletos) * 100).toFixed(1)) : 0,
    roi: m.stake > 0 ? Number(((m.ganancia / m.stake) * 100).toFixed(1)) : 0
  })).sort((a, b) => b.roi - a.roi);

  const disciplinaPct = totalAuditados > 0
    ? Number((((totalAuditados - boletosSobre1u) / totalAuditados) * 100).toFixed(1))
    : 100.0;

  return {
    daily,
    leagues,
    markets,
    activos,
    recientes: recientes.slice(-20).reverse(),
    disciplina: { disciplinaPct, boletosSobre1u, totalAuditados },
    clv: {
      promedioPct: clvCount > 0 ? Number(((clvSum / clvCount) * 100).toFixed(2)) : 0,
      conCierre: clvCount,
      positivos: clvPos,
      beatPct: clvCount > 0 ? Number(((clvPos / clvCount) * 100).toFixed(1)) : 0
    },
    resumenBoletos: {
      totalBoletos, ganados, perdidos, pendientes,
      stakeTotal: Math.round(stakeTotal),
      gananciaTotal: Math.round(gananciaTotal),
      roi: stakeTotal > 0 ? Number(((gananciaTotal / stakeTotal) * 100).toFixed(2)) : 0,
      maxHistoricoPnL: Math.round(maxHistorico)
    }
  };
}

function clasificarMercado_(mercado) {
  const m = String(mercado || '').toLowerCase();
  if (m.includes('córner') || m.includes('corner') || m.includes('esquina')) return 'Tiros de Esquina';
  if (m.includes('a puerta') || m.includes('al arco') || m.includes('on target')) return 'Tiros a Puerta';
  if (m.includes('remate') || m.includes('tiro')) return 'Remates Totales';
  if (m.includes('rebote')) return 'NBA Rebotes';
  if (m.includes('puntos 1+') || m.includes('1+ punto')) return 'NHL Puntos';
  if (m.includes('gol') || m.includes('ambos') || m.includes('btts')) return 'Goles / BTTS';
  return 'Otros';
}

function leerMotorCuantitativo_(ss) {
  const sheet = ss.getSheetByName(CONFIG.HOJA_MOTOR);
  if (!sheet) return [];
  const data = sheet.getDataRange().getValues();
  const opps = [];
  let modeloActual = 'Poisson';

  for (let i = 0; i < data.length; i++) {
    const row = data[i];
    const col0 = String(row[0] || '').trim();
    const rowText = row.join(' ').toLowerCase();
    if (rowText.includes('distribución de poisson') || rowText.includes('lambda')) { modeloActual = 'Poisson'; continue; }
    if (rowText.includes('distribución normal') || rowText.includes('media proyectada')) { modeloActual = 'Normal'; continue; }
    if (!col0 || col0.toLowerCase().startsWith('partido') || col0.toLowerCase().includes('guía operativa')) continue;

    const offset = (modeloActual === 'Normal') ? 1 : 0;
    const veredicto = String(row[11 + offset] || '').trim();
    if (!veredicto) continue;

    opps.push({
      modelo: modeloActual, partido: col0, liga: String(row[1] || '').trim(),
      mercado: String(row[2] || '').trim(), direccion: String(row[3] || '').trim(),
      linea: toNum_(row[4]), cuota: toNum_(row[6 + offset]),
      probReal: toPct_(row[7 + offset]), probImplicita: toPct_(row[8 + offset]),
      edge: toPct_(row[9 + offset]), ev: toPct_(row[10 + offset]),
      veredicto: veredicto, kelly: toPct_(row[12 + offset]),
      estaca: Math.round(toNum_(row[13 + offset]))
    });
  }
  return opps;
}

// ============================================================================
// 4B. SOPORTE PIPELINE AUTOMÁTICO: PROPUESTAS_24H -> F9, ESTÉTICA, 1-CLIC, CLV Y CALIBRACIÓN
// ============================================================================

function parsearMejorCuotaBetplay_(texto, mercadoBase) {
  if (!texto) return null;
  const partes = String(texto).split('|');
  for (let i = 0; i < partes.length; i++) {
    const tramo = partes[i].trim();
    const match = tramo.match(/^(.+?):\s*(\d+(?:\.\d+)?)$/);
    if (match) {
      const seleccionRaw = match[1].replace(/\s*\([^)]*\)/g, '').trim();
      const cuota = parseFloat(match[2]);
      if (cuota >= REGLAS_MAESTRAS.cuota_minima && cuota <= 1.99) {
        const numMatch = seleccionRaw.match(/(\d+(?:\.\d+)?)/);
        const linea = numMatch ? parseFloat(numMatch[1]) : 0;
        const tipoLinea = /menos|under/i.test(seleccionRaw) ? 'under' : 'over';
        return {
          mercado: mercadoBase ? (mercadoBase + ' - ' + seleccionRaw) : seleccionRaw,
          cuota: cuota,
          linea: linea,
          tipo_linea: tipoLinea
        };
      }
    }
  }
  return null;
}

function ajustarEsteticaColumnasF9_(sheet, headerRow, colEstado, colMotivo) {
  const headerRange = sheet.getRange(headerRow, colEstado, 1, 2);
  headerRange
    .setFontFamily('Arial')
    .setFontSize(9)
    .setFontWeight('bold')
    .setHorizontalAlignment('center')
    .setVerticalAlignment('middle')
    .setWrap(true)
    .setBackground('#1E293B')
    .setFontColor('#FFFFFF')
    .setBorder(true, true, true, true, true, true, '#0F172A', SpreadsheetApp.BorderStyle.SOLID);

  sheet.setColumnWidth(colEstado, 130);
  sheet.setColumnWidth(colMotivo, 270);
}

function estilizarCeldaF9_(sheet, fila, colEstado, colMotivo, estado) {
  const rango = sheet.getRange(fila, colEstado, 1, 2);
  const st = String(estado || '').trim();

  if (!st) {
    rango
      .clearFormat()
      .setFontFamily('Arial')
      .setFontSize(9);
    return;
  }

  rango
    .setFontFamily('Arial')
    .setFontSize(9)
    .setVerticalAlignment('middle')
    .setWrap(true)
    .setBorder(true, true, true, true, true, true, '#CBD5E1', SpreadsheetApp.BorderStyle.SOLID);

  sheet.getRange(fila, colEstado).setHorizontalAlignment('center');
  sheet.getRange(fila, colMotivo).setHorizontalAlignment('left');

  let bg = '#F1F5F9';
  let fg = '#334155';
  let bold = false;

  if (/aprob|value|listo|ok|registrado/i.test(st)) {
    bg = '#DCFCE7';
    fg = '#166534';
    bold = true;
  } else if (/rechaz|error|bloque|descart/i.test(st)) {
    bg = '#FEE2E2';
    fg = '#991B1B';
    bold = true;
  } else if (/omitido|regla/i.test(st)) {
    bg = '#FEF3C7';
    fg = '#92400E';
    bold = true;
  } else if (/fuera_rango|sin_cuota/i.test(st)) {
    bg = '#F8FAFC';
    fg = '#64748B';
    bold = false;
  }

  sheet.getRange(fila, colEstado)
    .setBackground(bg)
    .setFontColor(fg)
    .setFontWeight(bold ? 'bold' : 'normal');

  sheet.getRange(fila, colMotivo)
    .setBackground('#FFFFFF')
    .setFontColor('#1E293B')
    .setFontWeight('normal');
}

function resolverColumnasPropuestas24h_(sheet) {
  const maxRow = Math.max(sheet.getLastRow(), 1);
  const maxCol = Math.max(sheet.getLastColumn(), 9);
  const scanRows = Math.min(maxRow, 20);
  const grid = sheet.getRange(1, 1, scanRows, maxCol).getValues();

  let headerRow = 0;
  for (let r = 0; r < grid.length; r++) {
    const rowLower = grid[r].map(c => String(c || '').trim().toLowerCase());
    if (rowLower.includes('partido') || rowLower.includes('oportunidad_cuota')) {
      headerRow = r + 1;
      break;
    }
  }

  if (!headerRow) {
    headerRow = 1;
  }

  const headers = sheet.getRange(headerRow, 1, 1, Math.max(sheet.getLastColumn(), 1)).getValues()[0];
  let colEstado = -1;
  let colMotivo = -1;
  let colDeporte = -1;
  let colLiga = -1;
  let colPartido = -1;
  let colMercado = -1;
  let colCuotas = -1;
  let colOportunidad = -1;

  for (let c = 0; c < headers.length; c++) {
    const h = String(headers[c] || '').trim().toLowerCase();
    if (h === 'estado_f9') colEstado = c + 1;
    else if (h === 'motivo_f9') colMotivo = c + 1;
    else if (h === 'deporte') colDeporte = c + 1;
    else if (h === 'liga') colLiga = c + 1;
    else if (h === 'partido') colPartido = c + 1;
    else if (h.includes('mercado')) colMercado = c + 1;
    else if (h.includes('cuotas')) colCuotas = c + 1;
    else if (h.includes('oportunidad')) colOportunidad = c + 1;
  }

  if (colDeporte === -1) colDeporte = 2;
  if (colLiga === -1) colLiga = 3;
  if (colPartido === -1) colPartido = 4;
  if (colMercado === -1) colMercado = 5;
  if (colCuotas === -1) colCuotas = 6;
  if (colOportunidad === -1) colOportunidad = 7;

  let nextCol = headers.length;
  while (nextCol > 0 && String(headers[nextCol - 1] || '').trim() === '') {
    nextCol--;
  }
  nextCol += 1;

  if (colEstado === -1) {
    colEstado = nextCol++;
    sheet.getRange(headerRow, colEstado).setValue('Estado_F9');
  }
  if (colMotivo === -1) {
    colMotivo = nextCol++;
    sheet.getRange(headerRow, colMotivo).setValue('Motivo_F9');
  }

  ajustarEsteticaColumnasF9_(sheet, headerRow, colEstado, colMotivo);

  return {
    headerRow: headerRow,
    startDataRow: headerRow + 1,
    colDeporte: colDeporte,
    colLiga: colLiga,
    colPartido: colPartido,
    colMercado: colMercado,
    colCuotas: colCuotas,
    colOportunidad: colOportunidad,
    colEstado: colEstado,
    colMotivo: colMotivo
  };
}

function leerCandidatosPendientes_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(CONFIG.HOJA_CANDIDATOS);
  if (!sheet) return [];

  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return [];

  const cfgCols = resolverColumnasPropuestas24h_(sheet);
  if (lastRow < cfgCols.startDataRow) return [];

  const totalCols = Math.max(sheet.getLastColumn(), cfgCols.colMotivo, 9);
  const numFilas = lastRow - cfgCols.headerRow;
  const data = sheet.getRange(cfgCols.startDataRow, 1, numFilas, totalCols).getValues();
  const res = [];

  for (let i = 0; i < data.length; i++) {
    const row = data[i];
    const filaReal = cfgCols.startDataRow + i;
    const deporte = String(row[cfgCols.colDeporte - 1] || '').trim();
    const liga = String(row[cfgCols.colLiga - 1] || '').trim();
    const partido = String(row[cfgCols.colPartido - 1] || '').trim();
    const mercadoBase = String(row[cfgCols.colMercado - 1] || '').trim();
    const cuotasRaw = String(row[cfgCols.colCuotas - 1] || '').trim();
    const oportunidad = String(row[cfgCols.colOportunidad - 1] || '').trim();
    const estadoF9 = String(row[cfgCols.colEstado - 1] || '').trim();

    if (!partido) {
      if (estadoF9 !== '' || String(row[cfgCols.colMotivo - 1] || '').trim() !== '') {
        sheet.getRange(filaReal, cfgCols.colEstado, 1, 2).setValues([['', '']]);
      }
      estilizarCeldaF9_(sheet, filaReal, cfgCols.colEstado, cfgCols.colMotivo, '');
      continue;
    }

    if (estadoF9 !== '') {
      estilizarCeldaF9_(sheet, filaReal, cfgCols.colEstado, cfgCols.colMotivo, estadoF9);
      continue;
    }

    if (oportunidad.indexOf('Zona Valor') === -1) {
      sheet.getRange(filaReal, cfgCols.colEstado, 1, 2).setValues([
        ['Fuera_Rango', 'Fuera de Zona Valor (1.40-1.99)']
      ]);
      estilizarCeldaF9_(sheet, filaReal, cfgCols.colEstado, cfgCols.colMotivo, 'Fuera_Rango');
      continue;
    }

    const parsed = parsearMejorCuotaBetplay_(cuotasRaw, mercadoBase);
    if (!parsed) {
      sheet.getRange(filaReal, cfgCols.colEstado, 1, 2).setValues([
        ['Sin_Cuota_Val', 'Sin cuota en rango 1.40-1.99']
      ]);
      estilizarCeldaF9_(sheet, filaReal, cfgCols.colEstado, cfgCols.colMotivo, 'Sin_Cuota_Val');
      continue;
    }

    if (deporte.toLowerCase() === 'hockey' || liga.toUpperCase() === 'NHL') {
      const mLow = parsed.mercado.toLowerCase();
      const esGol55 = mLow.indexOf('más de 5.5') !== -1 || mLow.indexOf('mas de 5.5') !== -1;
      const esPuntos = mLow.indexOf('puntos 1+') !== -1;
      if (!esGol55 && !esPuntos) {
        sheet.getRange(filaReal, cfgCols.colEstado, 1, 2).setValues([
          ['Omitido_Regla', 'Regla NHL: solo Más de 5.5 goles o Puntos 1+']
        ]);
        estilizarCeldaF9_(sheet, filaReal, cfgCols.colEstado, cfgCols.colMotivo, 'Omitido_Regla');
        continue;
      }
    }

    const catLow = parsed.mercado.toLowerCase();
    let categoria = 'goles';
    if (catLow.includes('córner') || catLow.includes('corner')) categoria = 'corners';
    else if (catLow.includes('remate') || catLow.includes('tiro')) categoria = 'remates';
    else if (catLow.includes('punto')) categoria = 'puntos';

    res.push({
      fila: filaReal,
      partido: partido,
      liga: liga,
      mercado: parsed.mercado,
      categoria: categoria,
      tipo_linea: parsed.tipo_linea,
      linea: parsed.linea,
      cuota: parsed.cuota,
      cuota_opuesta: null,
      lambda_real: parsed.linea > 0 ? Number((parsed.linea * 1.08).toFixed(2)) : 0,
      posesion_pct: 50
    });
  }
  return res;
}

function marcarEstadoCandidato_(fila, estado, motivo) {
  const sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.HOJA_CANDIDATOS);
  if (!sheet || !fila || fila < 2) return;

  const cfgCols = resolverColumnasPropuestas24h_(sheet);
  if (fila < cfgCols.startDataRow) return;

  const partido = String(sheet.getRange(fila, cfgCols.colPartido).getValue() || '').trim();
  if (!partido) {
    sheet.getRange(fila, cfgCols.colEstado, 1, 2).setValues([['', '']]);
    estilizarCeldaF9_(sheet, fila, cfgCols.colEstado, cfgCols.colMotivo, '');
    return;
  }

  const st = String(estado || '');
  sheet.getRange(fila, cfgCols.colEstado, 1, 2).setValues([[st, String(motivo || '')]]);
  estilizarCeldaF9_(sheet, fila, cfgCols.colEstado, cfgCols.colMotivo, st);
}

function limpiarBotonesTelegram_(chatId, messageId) {
  const token = getTelegramToken_();
  if (!token || !chatId || !messageId) return;
  try {
    UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/editMessageReplyMarkup`, {
      method: 'post',
      contentType: 'application/json',
      payload: JSON.stringify({
        chat_id: chatId,
        message_id: messageId,
        reply_markup: { inline_keyboard: [] }
      }),
      muteHttpExceptions: true
    });
  } catch (e) {
    registrarLog_('LimpiarBotonesTG', e.message);
  }
}

function manejarCallbackF9_(cb) {
  responderCallbackTelegram_(cb.id);

  const partes = String(cb.data || '').split('|');
  const accion = partes[0];
  const fila = parseInt(partes[1], 10);
  const stakeCop = Math.round(toNum_(partes[2]));
  const marcaEsperada = partes[3] ? String(partes[3]).trim() : '';
  const chatId = cb.message && cb.message.chat ? String(cb.message.chat.id) : '';
  const messageId = cb.message ? cb.message.message_id : null;

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(CONFIG.HOJA_CANDIDATOS);
  if (!sheet || isNaN(fila) || fila < 2 || fila > sheet.getLastRow()) {
    enviarTelegram_(`⚠️ No se encontró la fila <b>${fila}</b> en <code>${escapeHtml_(CONFIG.HOJA_CANDIDATOS)}</code>.`);
    return;
  }

  const cfgCols = resolverColumnasPropuestas24h_(sheet);
  if (fila < cfgCols.startDataRow) {
    enviarTelegram_(`⚠️ Fila <b>${fila}</b> fuera del rango de datos.`);
    return;
  }

  const estadoActual = String(sheet.getRange(fila, cfgCols.colEstado).getValue() || '').trim();
  if (estadoActual === 'Registrado_F9' || estadoActual === 'Descartado_Usuario') {
    limpiarBotonesTelegram_(chatId, messageId);
    enviarTelegram_(`ℹ️ La fila <b>${fila}</b> ya fue procesada anteriormente (<b>${escapeHtml_(estadoActual)}</b>).`);
    return;
  }

  const liga = String(sheet.getRange(fila, cfgCols.colLiga).getValue() || '').trim();
  const partido = String(sheet.getRange(fila, cfgCols.colPartido).getValue() || '').trim();
  const mercadoBase = String(sheet.getRange(fila, cfgCols.colMercado).getValue() || '').trim();
  const cuotasRaw = String(sheet.getRange(fila, cfgCols.colCuotas).getValue() || '').trim();

  if (marcaEsperada && marcaEsperada !== marcaPartido_(partido)) {
    limpiarBotonesTelegram_(chatId, messageId);
    enviarTelegram_('⚠️ Tarjeta obsoleta: la cartelera cambió. No se registró nada.');
    return;
  }

  if (accion === 'f9_no') {
    marcarEstadoCandidato_(fila, 'Descartado_Usuario', 'Descartado con 1 clic desde Telegram');
    limpiarBotonesTelegram_(chatId, messageId);
    enviarTelegram_(`❌ <b>PICK DESCARTADO (Fila ${fila})</b>\n• ${escapeHtml_(partido)} (${escapeHtml_(liga)})`);
    return;
  }

  if (accion === 'f9_ok') {
    const parsed = parsearMejorCuotaBetplay_(cuotasRaw, mercadoBase);
    if (!parsed) {
      enviarTelegram_(`⚠️ No se pudo extraer la cuota vigente de la fila <b>${fila}</b> (${escapeHtml_(partido)}).`);
      return;
    }

    const res = registrarBoletoConLock_({
      liga: liga,
      partido: partido,
      mercado: parsed.mercado,
      cuota: parsed.cuota,
      stake: stakeCop,
      origen: 'PickGenius Pro F9 (IA)',
      casa: 'Betano',
      veredicto: 'Auditado IA + 1-Clic Telegram'
    });

    if (res.ok) {
      marcarEstadoCandidato_(
        fila,
        'Registrado_F9',
        `Registrado en Boletos_Auditados Fila ${res.fila} ($${stakeCop.toLocaleString('es-CO')} COP)`
      );
      limpiarBotonesTelegram_(chatId, messageId);
      enviarTelegram_(res.mensaje);
    } else {
      marcarEstadoCandidato_(fila, 'Bloqueado_F9', res.mensaje.replace(/<[^>]+>/g, '').substring(0, 180));
      enviarTelegram_(`🚫 <b>REGISTRO BLOQUEADO (Fila ${fila})</b>\n\n${res.mensaje}`);
    }
  }
}

function actualizarCuotaCierre_(fila, cuotaCierre) {
  const hoja = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.HOJA_BOLETOS);
  if (hoja && fila >= 2 && cuotaCierre > 1.0) {
    hoja.getRange(fila, 14).setValue(cuotaCierre);
  }
}

function leerHistorialParaCalibracion_() {
  const hoja = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(CONFIG.HOJA_BOLETOS);
  if (!hoja || hoja.getLastRow() < 2) return [];
  const datos = hoja.getRange(2, 1, hoja.getLastRow() - 1, 12).getValues();
  return datos.filter(r => ['Ganado', 'Perdido'].includes(String(r[6]).trim())).map(r => ({
    cuota: toNum_(r[4]),
    resultado: String(r[6]).trim() === 'Ganado' ? 1 : 0,
    mercado: String(r[3] || ''),
    liga: String(r[11] || '')
  }));
}

function guardarCalibracionQuant_(cal) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let hoja = ss.getSheetByName(CONFIG.HOJA_CALIBRACION);
  if (!hoja) {
    hoja = ss.insertSheet(CONFIG.HOJA_CALIBRACION);
    hoja.appendRow(['Fecha', 'Muestra_N', 'Brier_Score', 'Nota_Calibracion', 'Buckets_JSON']);
  }
  hoja.appendRow([
    Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd HH:mm:ss'),
    cal.n, cal.brier_score, cal.nota, JSON.stringify(cal.buckets || [])
  ]);
}

// ============================================================================
// 5. LIQUIDACIÓN RÁPIDA, ARCHIVADO Y ALERTAS (HTML SEGURO)
// ============================================================================

function liquidarGanado() { liquidarFilaActiva_('Ganado'); }
function liquidarPerdido() { liquidarFilaActiva_('Perdido'); }
function liquidarNulo() { liquidarFilaActiva_('Nulo'); }

function liquidarCashOut() {
  const ui = SpreadsheetApp.getUi();
  const resp = ui.prompt('Cash Out', 'Ingresa el monto recibido de Cash Out en COP:', ui.ButtonSet.OK_CANCEL);
  if (resp.getSelectedButton() !== ui.Button.OK) return;
  const monto = toNum_(resp.getResponseText());
  if (monto <= 0) { ui.alert('Monto inválido.'); return; }
  liquidarFilaActiva_('Cash Out', monto);
}

function liquidarFilaActiva_(nuevoEstado, montoCashOut) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getActiveSheet();
  const ui = SpreadsheetApp.getUi();
  if (sheet.getName() !== CONFIG.HOJA_BOLETOS) { ui.alert('Sitúate en "' + CONFIG.HOJA_BOLETOS + '".'); return; }
  const rowIdx = sheet.getActiveCell().getRow();
  if (rowIdx < 2) { ui.alert('Selecciona una fila de boleto (fila 2 o inferior).'); return; }

  const res = liquidarBoletoSeguro_(rowIdx, nuevoEstado, montoCashOut);
  ss.toast(res.mensaje.replace(/<[^>]+>/g, ''), 'PickGenius', 5);
}

function archivarBoletosAntiguos() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const src = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  if (!src || src.getLastRow() < 2) return;
  let dst = ss.getSheetByName(CONFIG.HOJA_ARCHIVO);
  const values = src.getDataRange().getValues();
  const headers = values[0];
  const headersLow = headers.map(h => String(h || '').trim().toLowerCase());
  if (!dst) { dst = ss.insertSheet(CONFIG.HOJA_ARCHIVO); dst.appendRow(headers); }

  const idxFecha = findCol_(headersLow, ['fecha']);
  const idxEstado = findCol_(headersLow, ['estado']);
  const limite = new Date(); limite.setDate(limite.getDate() - 30);

  const filasParaArchivar = [], indicesBorrar = [];
  for (let i = 1; i < values.length; i++) {
    const estado = String(values[i][idxEstado] || '').trim().toLowerCase();
    const fechaVal = values[i][idxFecha];
    const fechaObj = (fechaVal instanceof Date) ? fechaVal : new Date(fechaVal);
    if (['ganado', 'perdido', 'cash out', 'nulo', 'descartado/latencia'].includes(estado) && !isNaN(fechaObj.getTime()) && fechaObj < limite) {
      filasParaArchivar.push(values[i]);
      indicesBorrar.push(i + 1);
    }
  }
  if (filasParaArchivar.length === 0) { SpreadsheetApp.getUi().alert('No hay boletos liquidados con más de 30 días.'); return; }
  dst.getRange(dst.getLastRow() + 1, 1, filasParaArchivar.length, headers.length).setValues(filasParaArchivar);
  for (let j = indicesBorrar.length - 1; j >= 0; j--) src.deleteRow(indicesBorrar[j]);
  SpreadsheetApp.getUi().alert(`Se archivaron ${filasParaArchivar.length} boletos.`);
}

function enviarAlertasEV() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const opps = leerMotorCuantitativo_(ss).filter(o => o.veredicto.toUpperCase().includes('VALUE') && (o.ev / 100) >= REGLAS_MAESTRAS.umbral_ev_alerta);
  if (opps.length === 0) { ss.toast('No hay oportunidades +EV activas.', 'Telegram'); return; }
  let msg = '🎯 <b>PICKGENIUS — OPORTUNIDADES +EV DETECTADAS</b>\n\n';
  opps.forEach((o, idx) => {
    msg += `<b>${idx + 1}. ${escapeHtml_(o.partido)}</b> (${escapeHtml_(o.liga)})\n` +
      `• ${escapeHtml_(o.mercado)} (${escapeHtml_(o.direccion)} ${o.linea}) | ${escapeHtml_(o.modelo)}\n` +
      `• Cuota: <code>${o.cuota}</code> | Prob: <b>${o.probReal}%</b> | EV: <b>+${o.ev}%</b> | Estaca: <b>$${o.estaca.toLocaleString('es-CO')} COP</b>\n\n`;
  });
  enviarTelegram_(msg);
}

function verificarStopLossDiario() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const payload = construirPayloadPanel_();
  const hoy = Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd');
  if (payload.riesgo.stopLossActivo) {
    enviarTelegram_(
      `🚨 <b>ALERTA STOP-LOSS PICKGENIUS</b>\n` +
      `Fecha: ${hoy}\n` +
      `PnL hoy: <b>$${payload.riesgo.pnlHoy.toLocaleString('es-CO')} COP</b>\n` +
      `Límite (-15%): <b>$${payload.riesgo.limiteStopLossCop.toLocaleString('es-CO')} COP</b>\n` +
      `⛔ Entradas bloqueadas automáticamente por hoy.`
    );
  } else {
    try { ss.toast('Riesgo diario dentro de parámetros seguros.', 'Stop-Loss'); } catch (_) {}
  }
}

function enviarResumenCierreDiario() {
  const payload = construirPayloadPanel_();
  const b = payload.banca;
  const hoy = Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd');
  const regHoy = payload.daily.find(d => d.fecha === hoy) || { boletos: 0, ganados: 0, perdidos: 0, ganancia: 0 };
  const sem = payload.riesgo.stopLossActivo ? '🔴 STOP-LOSS ACTIVO' : '🟢 OPERATIVO';

  enviarTelegram_(
    `📊 <b>CIERRE DIARIO PICKGENIUS (${hoy})</b>\n\n` +
    `• Semáforo: <b>${sem}</b>\n` +
    `• Boletos hoy: ${regHoy.boletos} (✅ ${regHoy.ganados} | ❌ ${regHoy.perdidos})\n` +
    `• PnL del día: <b>$${regHoy.ganancia.toLocaleString('es-CO')} COP</b>\n` +
    `• Exposición activa: $${payload.exposicion.stakeActivo.toLocaleString('es-CO')} (${payload.exposicion.exposicionPct}%)\n` +
    `• Disciplina Real (≤1.0u): <b>${payload.disciplina.disciplinaPct}%</b> (${payload.disciplina.boletosSobre1u} &gt;1.0u)\n` +
    `• CLV% Promedio: <b>${payload.clv.promedioPct}%</b> (${payload.clv.conCierre} cierres)\n` +
    `────────────────────\n` +
    `💰 Banca Total: <b>$${Math.round(b.bancaTotal).toLocaleString('es-CO')} COP</b>\n` +
    `🛡️ Bóveda (40%): $${Math.round(b.boveda40).toLocaleString('es-CO')} COP\n` +
    `⚙️ Rotación (60%): $${Math.round(b.rotacion60).toLocaleString('es-CO')} COP\n` +
    `🎯 Unidad (1.0u): <b>$${Math.round(b.unidad1u).toLocaleString('es-CO')} COP</b>`
  );
}

function enviarTelegram_(htmlTexto) {
  const token = getTelegramToken_();
  const chatId = getTelegramChatIdObligatorio_();
  if (!token || !chatId) return;

  const url = `https://api.telegram.org/bot${token}/sendMessage`;
  const resp = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({ chat_id: chatId, text: htmlTexto, parse_mode: 'HTML' }),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200) {
    registrarLog_('Telegram_HTTP_Error', `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

// ============================================================================
// 6. UTILIDADES INTERNAS
// ============================================================================

function probarPayloadPanel() {
  Logger.log(JSON.stringify(construirPayloadPanel_(), null, 2));
  SpreadsheetApp.getUi().alert('JSON Fase 8 (v4) generado correctamente. Revisa Ejecuciones en Apps Script.');
}

function normalizarEstado_(texto) {
  const t = String(texto || '').trim().toLowerCase();
  if (/^ganad|verde|win/.test(t)) return 'Ganado';
  if (/^perdid|rojo|loss/.test(t)) return 'Perdido';
  if (/^cash/.test(t)) return 'Cash Out';
  if (/^nul|void/.test(t)) return 'Nulo';
  if (/^descart/.test(t)) return 'Descartado/Latencia';
  if (/^pend/.test(t)) return 'Pendiente';
  return '';
}

function findCol_(headers, aliases) {
  for (const a of aliases) {
    const idx = headers.findIndex(h => h === a || h.includes(a));
    if (idx !== -1) return idx;
  }
  return 0;
}

function toNum_(v) {
  if (typeof v === 'number') return isNaN(v) ? 0 : v;
  if (!v) return 0;
  let s = String(v).replace(/[$%\s]/g, '');
  if (s.includes(',') && s.includes('.')) s = s.replace(/\./g, '').replace(',', '.');
  else if (s.includes(',')) s = s.replace(',', '.');
  const n = parseFloat(s);
  return isNaN(n) ? 0 : n;
}

function toPct_(v) {
  if (typeof v === 'number') return Number((Math.abs(v) <= 2 ? v * 100 : v).toFixed(1));
  return Number(toNum_(v).toFixed(1));
}

function formatDate_(v) {
  if (!v) return '';
  if (v instanceof Date) return Utilities.formatDate(v, CONFIG.ZONA_HORARIA, 'yyyy-MM-dd');
  return String(v).trim().substring(0, 10);
}

// ============================================================================
// 7. AUTO-SINCRONIZACIÓN EN SEGUNDO PLANO CADA 5 MINUTOS (ANTI-SPAM)
// ============================================================================

function activarAutoSync5Min() {
  detenerAutoSync5Min_(true);
  ScriptApp.newTrigger('sincronizacionAutomatica5Min')
    .timeBased()
    .everyMinutes(5)
    .create();
  SpreadsheetApp.getUi().alert(
    '✅ Auto-Sync cada 5 minutos activado.\n\n' +
    'Cada 5 min revisará nuevas entradas +EV y el Stop-Loss diario sin spam.'
  );
}

function detenerAutoSync5Min() {
  const eliminados = detenerAutoSync5Min_(false);
  SpreadsheetApp.getUi().alert(
    eliminados > 0
      ? '⏸️ Auto-Sync cada 5 minutos detenido.'
      : 'No había ningún activador de 5 minutos activo.'
  );
}

function detenerAutoSync5Min_(silencioso) {
  const triggers = ScriptApp.getProjectTriggers();
  let count = 0;
  triggers.forEach(t => {
    if (t.getHandlerFunction() === 'sincronizacionAutomatica5Min') {
      ScriptApp.deleteTrigger(t);
      count++;
    }
  });
  return count;
}

function sincronizacionAutomatica5Min() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  SpreadsheetApp.flush();

  const props = PropertiesService.getScriptProperties();
  const hoy = Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd');

  let payload;
  try {
    payload = construirPayloadPanel_();
  } catch (err) {
    registrarLog_('AutoSync5Min_Banca', err.message);
    const yaAlertadoErr = props.getProperty('ERR_BANCA_FECHA');
    if (yaAlertadoErr !== hoy) {
      enviarTelegram_(`🚨 <b>ERROR CRÍTICO DE BANCA (Auto-Sync)</b>\n${escapeHtml_(err.message)}`);
      props.setProperty('ERR_BANCA_FECHA', hoy);
    }
    return;
  }

  // 1. Stop-Loss Diario (máximo 1 alerta al día)
  if (payload.riesgo.stopLossActivo) {
    const yaAlertadoSL = props.getProperty('SL_ALERTA_FECHA');
    if (yaAlertadoSL !== hoy) {
      enviarTelegram_(
        `🚨 <b>ALERTA STOP-LOSS PICKGENIUS (Auto-Sync)</b>\n\n` +
        `• Fecha: ${hoy}\n` +
        `• PnL hoy: <b>$${payload.riesgo.pnlHoy.toLocaleString('es-CO')} COP</b>\n` +
        `• Límite (-15% Rotación): <b>$${payload.riesgo.limiteStopLossCop.toLocaleString('es-CO')} COP</b>\n` +
        `⛔ Entradas bloqueadas automáticamente por hoy.`
      );
      props.setProperty('SL_ALERTA_FECHA', hoy);
    }
  }

  // 2. Oportunidades +EV nuevas en Motor_Cuantitativo (sin repetir)
  const opps = payload.opps.filter(o =>
    o.veredicto.toUpperCase().includes('VALUE') && (o.ev / 100) >= REGLAS_MAESTRAS.umbral_ev_alerta
  );

  if (opps.length > 0) {
    const firmaActual = opps.map(o => `${o.partido}|${o.mercado}|${o.cuota}|${o.ev}`).join('||');
    const firmaPrevia = props.getProperty('ULTIMA_FIRMA_EV') || '';

    if (firmaActual !== firmaPrevia) {
      let msg = '🎯 <b>NUEVA SEÑAL +EV DETECTADA (Auto-Sync 5m)</b>\n\n';
      opps.forEach((o, idx) => {
        msg += `<b>${idx + 1}. ${escapeHtml_(o.partido)}</b> (${escapeHtml_(o.liga)})\n` +
          `• ${escapeHtml_(o.mercado)} (${escapeHtml_(o.direccion)} ${o.linea}) | ${escapeHtml_(o.modelo)}\n` +
          `• Cuota: <code>${o.cuota}</code> | Prob: <b>${o.probReal}%</b> | EV: <b>+${o.ev}%</b>\n` +
          `• Estaca sugerida: <b>$${o.estaca.toLocaleString('es-CO')} COP</b>\n\n`;
      });
      enviarTelegram_(msg);
      props.setProperty('ULTIMA_FIRMA_EV', firmaActual);
    }
  }
}

// ============================================================================
// 8. REPARACIÓN INTEGRAL POR LOTES (SIN TIMEOUTS + COLUMNA Unidades_Reales)
// ============================================================================

function repararHojaCompletaPickGenius() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const log = [];

  // 1. Verificar / crear pestañas base del sistema
  const hojasRequeridas = [
    CONFIG.HOJA_BANCA,
    CONFIG.HOJA_BOLETOS,
    CONFIG.HOJA_MOTOR,
    CONFIG.HOJA_CALIBRACION,
    CONFIG.HOJA_ARCHIVO,
    CONFIG.HOJA_LOGS,
    'Rotacion_24h',
    'Propuestas_24h',
    'Boletos_IA_24h'
  ];

  hojasRequeridas.forEach(nombre => {
    let sh = ss.getSheetByName(nombre);
    if (!sh) {
      sh = ss.insertSheet(nombre);
      if (nombre === CONFIG.HOJA_LOGS) {
        sh.appendRow(['Timestamp', 'Origen', 'Detalle']);
      }
      log.push('Creada pestaña faltante: ' + nombre);
    }
  });

  // 2. Reparar Boletos_Auditados por lotes (elimina Exceeded maximum execution time)
  const shBoletos = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  if (shBoletos) {
    if (shBoletos.getLastRow() < 1) {
      shBoletos.getRange(1, 1, 1, 17).setValues([[
        'Fecha', 'Origen', 'Partido', 'Mercado', 'Cuota', 'Stake_COP',
        'Estado', 'Retorno_COP', 'Ganancia_Neta_COP', 'Notas', 'Casa',
        'Liga', 'Tipo', 'Cuota_Cierre', 'CLV_Pct', 'Beat_Cierre', 'Unidades_Reales'
      ]]);
      log.push('Encabezados A:Q creados en Boletos_Auditados.');
    } else if (!String(shBoletos.getRange(1, 17).getValue() || '').trim()) {
      shBoletos.getRange(1, 17).setValue('Unidades_Reales');
      log.push('Agregada columna Q: Unidades_Reales.');
    }

    const rowCount = shBoletos.getLastRow();
    if (rowCount >= 2) {
      let unidadRef = 0;
      try { unidadRef = leerBancaObligatoria_(ss).unidad1u; } catch (_) { unidadRef = 0; }

      const numFilas = rowCount - 1;
      const totalCols = Math.max(shBoletos.getLastColumn(), 17);
      const data = shBoletos.getRange(1, 1, rowCount, totalCols).getValues();
      const headers = data[0].map(h => String(h || '').trim().toLowerCase());

      const idxCuota = findCol_(headers, ['cuota']);
      const idxStake = findCol_(headers, ['stake_cop', 'stake']);
      const idxEstado = findCol_(headers, ['estado']);
      const idxRetorno = findCol_(headers, ['retorno_cop', 'retorno']);
      const idxGanancia = findCol_(headers, ['ganancia_neta_cop', 'ganancia']);

      const colEstados = [];
      const colRetornos = [];
      const colGanancias = [];
      const colUnidades = [];
      let corregidos = 0;

      const qFormulas = shBoletos.getRange(2, 17, numFilas, 1).getFormulas();

      for (let r = 1; r < data.length; r++) {
        const partido = String(data[r][2] || '').trim();
        const stake = toNum_(data[r][idxStake]);
        const cuota = toNum_(data[r][idxCuota]);
        let estado = String(data[r][idxEstado] || '').trim();
        let ret = data[r][idxRetorno];
        let gan = data[r][idxGanancia];
        let uReal = toNum_(data[r][16]);

        if (partido || stake > 0) {
          if (!estado) { estado = 'Pendiente'; corregidos++; }
          const estLow = estado.toLowerCase();
          if (estLow === 'perdido' && stake > 0) {
            ret = 0; gan = -Math.round(stake); corregidos++;
          } else if (estLow === 'ganado' && stake > 0 && cuota > 1) {
            ret = Math.round(stake * cuota); gan = ret - Math.round(stake); corregidos++;
          } else if (estLow === 'nulo' && stake > 0) {
            ret = Math.round(stake); gan = 0; corregidos++;
          }
          if (uReal <= 0 && stake > 0 && unidadRef > 0) {
            uReal = Number((stake / unidadRef).toFixed(2));
          }
        }

        colEstados.push([estado]);
        colRetornos.push([ret]);
        colGanancias.push([gan]);
        colUnidades.push([qFormulas[r - 1][0] || (uReal > 0 ? uReal : '')]);
      }

      // Escritura masiva por lotes (menos de 1 segundo)
      shBoletos.getRange(2, idxEstado + 1, numFilas, 1).setValues(colEstados);
      shBoletos.getRange(2, idxRetorno + 1, numFilas, 1).setValues(colRetornos);
      shBoletos.getRange(2, idxGanancia + 1, numFilas, 1).setValues(colGanancias);
      shBoletos.getRange(2, 17, numFilas, 1).setValues(colUnidades);

      const reglaEstado = SpreadsheetApp.newDataValidation()
        .requireValueInList(REGLAS_MAESTRAS.estados_validos, true)
        .setAllowInvalid(true)
        .build();
      shBoletos.getRange(2, idxEstado + 1, numFilas, 1).setDataValidation(reglaEstado);

      const fO2 = shBoletos.getRange('O2').getFormula();
      const fP2 = shBoletos.getRange('P2').getFormula();
      if (fO2 && fP2 && rowCount >= 3) {
        shBoletos.getRange('O2:P2').copyTo(
          shBoletos.getRange(3, 15, rowCount - 2, 2),
          SpreadsheetApp.CopyPasteType.PASTE_FORMULA,
          false
        );
      }
      log.push(`Boletos_Auditados revisado por lotes (${numFilas} filas, ${corregidos} ajustes).`);
    }
  }

  // 3. Escanear errores de fórmula en todas las pestañas
  const erroresCeldas = [];
  ss.getSheets().forEach(sh => {
    const vals = sh.getDataRange().getValues();
    for (let r = 0; r < vals.length; r++) {
      for (let c = 0; c < vals[r].length; c++) {
        const cellStr = String(vals[r][c] || '');
        if (
          cellStr.indexOf('#REF!') !== -1 ||
          cellStr.indexOf('#NAME?') !== -1 ||
          cellStr.indexOf('#VALUE!') !== -1 ||
          cellStr.indexOf('#DIV/0!') !== -1 ||
          cellStr.indexOf('Err:') === 0
        ) {
          erroresCeldas.push(`${sh.getName()}!R${r + 1}C${c + 1}: ${cellStr}`);
        }
      }
    }
  });

  SpreadsheetApp.flush();

  const resumen =
    '=== REPORTE REPARACIÓN PICKGENIUS v4 ===\n' +
    log.join('\n') +
    '\nErrores de fórmula detectados: ' + (erroresCeldas.length ? '\n - ' + erroresCeldas.join('\n - ') : 'Ninguno');

  Logger.log(resumen);
  try {
    SpreadsheetApp.getUi().alert(resumen.substring(0, 1500));
  } catch (_) {}
}

// ============================================================================
// 9. DISPARADOR DESDE GOOGLE SHEETS -> GITHUB ACTIONS + FÓRMULA =AUDITAR_PICK()
// ============================================================================

function dispararPipelineIAEnGitHub() {
  const ui = SpreadsheetApp.getUi();
  const pat = getProp_('GITHUB_PAT') || getProp_('GITHUB_TOKEN');
  if (!pat || pat.indexOf('PEGA_AQUI') === 0) {
    ui.alert(
      '⚠️ Falta token real de GitHub',
      'Reemplaza PEGA_AQUI_TU_TOKEN_GITHUB en GITHUB_TOKEN (o crea GITHUB_PAT) en Propiedades de la secuencia de comandos.',
      ui.ButtonSet.OK
    );
    return;
  }

  const owner = getProp_('GITHUB_OWNER') || 'ingluisvasquez1311-droid';
  const repoName = getProp_('GITHUB_REPO') || 'pickgenius-panel';
  const repo = repoName.indexOf('/') !== -1 ? repoName : `${owner}/${repoName}`;
  const branch = getProp_('GITHUB_BRANCH') || 'main';
  const workflowFile = getProp_('GITHUB_WORKFLOW') || 'pickgenius_ci_sync.yml';
  const url = `https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(workflowFile)}/dispatches`;

  try {
    const resp = UrlFetchApp.fetch(url, {
      method: 'post',
      contentType: 'application/json',
      headers: {
        'Authorization': 'Bearer ' + pat,
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28'
      },
      payload: JSON.stringify({ ref: branch }),
      muteHttpExceptions: true
    });

    const code = resp.getResponseCode();
    if (code === 204 || code === 200) {
      SpreadsheetApp.getActiveSpreadsheet().toast(
        'Pipeline Pro F9 + IA lanzado en GitHub Actions. Revisa Telegram en ~30-45s.',
        'PickGenius IA',
        8
      );
      registrarLog_('GitHub_Dispatch', `Workflow ${workflowFile} (${branch}) disparado en ${repo} (HTTP ${code})`);
    } else {
      const errTxt = resp.getContentText();
      registrarLog_('GitHub_Dispatch_Error', `HTTP ${code}: ${errTxt}`);
      ui.alert('❌ Error al lanzar GitHub Actions', `HTTP ${code}\n${errTxt.substring(0, 400)}`, ui.ButtonSet.OK);
    }
  } catch (err) {
    registrarLog_('GitHub_Dispatch_Ex', err.message);
    ui.alert('❌ Excepción al conectar con GitHub', err.message, ui.ButtonSet.OK);
  }
}

/**
 * Fórmula en celda para Google Sheets:
 * =AUDITAR_PICK(partido; liga; mercado; cuota)
 * Devuelve: "VEREDICTO (xFactor | Riesgo) — Razonamiento"
 */
function AUDITAR_PICK(partido, liga, mercado, cuota) {
  if (!partido || !mercado) return '⚠️ Falta partido o mercado';
  const cuotaNum = Number(cuota) || 0;
  if (cuotaNum < REGLAS_MAESTRAS.cuota_minima) return `🚫 RECHAZAR — Cuota ${cuotaNum} < ${REGLAS_MAESTRAS.cuota_minima} mínima`;

  const ligaLow = String(liga || '').toLowerCase();
  const mercLow = String(mercado || '').toLowerCase();

  if (ligaLow.includes('nhl') || ligaLow.includes('hockey')) {
    const okGol = (mercLow.includes('5.5') && (mercLow.includes('más') || mercLow.includes('mas') || mercLow.includes('over')));
    const okPts = (mercLow.includes('puntos 1+') || mercLow.includes('1+ punto'));
    if (!okGol && !okPts) return '🚫 RECHAZAR — NHL solo Más de 5.5 goles o Puntos 1+';
  }

  if ((ligaLow.includes('premier') || ligaLow.includes('inglaterra')) &&
      (mercLow.includes('menos de 2.5') || mercLow.includes('under 2.5'))) {
    return '🚫 RECHAZAR — Prohibido Under 2.5 en Premier League';
  }

  const apiKey = getProp_('GEMINI_API_KEY');
  if (!apiKey) return '⚠️ Configura GEMINI_API_KEY en Propiedades del Script';

  const prompt = [
    'Eres el Auditor Estratégico de PickGenius (banca en COP, 40% bóveda / 60% rotación).',
    'Evalúa este pick de forma estricta y concisa:',
    `Partido: ${partido} | Liga: ${liga} | Mercado: ${mercado} | Cuota: ${cuotaNum}`,
    'Reglas: priorizar Remates/Córners en fútbol con cobertura y Rebotes/Asistencias/PRA en baloncesto; penalizar ritmo defensivo en torneos/copas; NHL solo Más de 5.5 goles o Puntos 1+.',
    'Responde SOLO con JSON válido: {"veredicto":"APROBAR|AJUSTAR_STAKE|RECHAZAR","factor":1.0,"riesgo":"BAJO|MEDIO|ALTO","motivo":"1 frase corta"}'
  ].join('\n');

  const url = `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${encodeURIComponent(apiKey)}`;
  const resp = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      contents: [{ parts: [{ text: prompt }] }],
      generationConfig: { temperature: 0.15, responseMimeType: 'application/json' }
    }),
    muteHttpExceptions: true
  });

  if (resp.getResponseCode() !== 200) {
    return `⚠️ Error Gemini HTTP ${resp.getResponseCode()}`;
  }

  try {
    const body = JSON.parse(resp.getContentText());
    const raw = body.candidates[0].content.parts[0].text;
    const data = JSON.parse(raw);
    const factor = Math.max(0, Math.min(1, Number(data.factor) || 0));
    return `${data.veredicto} (${factor}x | ${data.riesgo}) — ${data.motivo}`;
  } catch (e) {
    return '⚠️ Error parseando respuesta de Gemini';
  }
}

// ============================================================================
// 10. PRUEBA RÁPIDA FASE 10 + PANEL /run GITHUB ACTIONS
// ============================================================================

function probarFase10() {
  Logger.log('marca (debe ser c5311e): ' + marcaPartido_('Boston Celtics vs Washington Wizards'));
  ['La Liga', 'LaLiga', 'Curazao', 'Esports eSoccer', 'NBA', 'Ligue 1', 'ATP Challenger']
    .forEach(l => Logger.log(l + ' => ' + topeUnidadesParaLiga_(l, '') + 'u'));
}
function dispararWorkflowGitHub(workflowFile, inputs) {
  const token = getProp_('GITHUB_TOKEN') || getProp_('GITHUB_PAT');
  if (!token) return '❌ Falta configurar GITHUB_TOKEN en Propiedades de script.';

  const owner = getProp_('GITHUB_OWNER') || 'ingluisvasquez1311-droid';
  const repoName = getProp_('GITHUB_REPO') || 'pickgenius-panel';
  const repo = repoName.indexOf('/') !== -1 ? repoName : `${owner}/${repoName}`;
  const branch = getProp_('GITHUB_BRANCH') || 'main';

  const body = { ref: branch };
  if (inputs && Object.keys(inputs).length > 0) {
    body.inputs = inputs;
  }

  const url = `https://api.github.com/repos/${repo}/actions/workflows/${encodeURIComponent(workflowFile)}/dispatches`;
  const resp = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    headers: {
      Authorization: 'Bearer ' + token,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28'
    },
    payload: JSON.stringify(body),
    muteHttpExceptions: true
  });

  if (resp.getResponseCode() === 204) {
    const extra = inputs ? ` | Modo: <code>${escapeHtml_(JSON.stringify(inputs))}</code>` : '';
    return `✅ <b>Workflow disparado:</b> <code>${escapeHtml_(workflowFile)}</code>${extra}\nUsa <b>📡 Ver último run</b> en ~25s para confirmar el estado.`;
  }
  return `⚠️ Error GitHub (${resp.getResponseCode()}): ${escapeHtml_(resp.getContentText().slice(0, 140))}`;
}

function consultarUltimosRunsGitHub() {
  const token = getProp_('GITHUB_TOKEN') || getProp_('GITHUB_PAT');
  if (!token) return '❌ Falta configurar GITHUB_TOKEN en Propiedades de script.';

  const owner = getProp_('GITHUB_OWNER') || 'ingluisvasquez1311-droid';
  const repoName = getProp_('GITHUB_REPO') || 'pickgenius-panel';
  const repo = repoName.indexOf('/') !== -1 ? repoName : `${owner}/${repoName}`;

  const url = `https://api.github.com/repos/${repo}/actions/runs?per_page=15`;
  const resp = UrlFetchApp.fetch(url, {
    method: 'get',
    headers: {
      Authorization: 'Bearer ' + token,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28'
    },
    muteHttpExceptions: true
  });

  if (resp.getResponseCode() !== 200) {
    return `⚠️ Error consultando runs (${resp.getResponseCode()}): ${escapeHtml_(resp.getContentText().slice(0, 120))}`;
  }

  const data = JSON.parse(resp.getContentText());
  const runs = (data.workflow_runs || [])
    .filter(r => !String(r.name || '').toLowerCase().includes('pages build'))
    .slice(0, 4);

  if (!runs.length) return 'ℹ️ No hay ejecuciones recientes de PickGenius en GitHub Actions.';

  const lines = runs.map(r => {
    const st = r.status;
    const conc = r.conclusion;
    const icon = st === 'in_progress' || st === 'queued'
      ? '⏳'
      : (conc === 'success' ? '🟢' : (conc === 'failure' ? '🔴' : '⚪'));
    const estadoTxt = st === 'completed' ? (conc || 'completed') : st;
    const fecha = Utilities.formatDate(new Date(r.created_at), CONFIG.ZONA_HORARIA, 'dd/MM HH:mm');
    return `${icon} <b>${escapeHtml_(r.name)}</b> #${r.run_number}\n   Estado: <code>${estadoTxt}</code> | ${fecha}`;
  });

  return `📡 <b>ÚLTIMOS RUNS — PICKGENIUS</b>\n\n` + lines.join('\n\n');
}

function enviarMenuRunTelegram(chatId) {
  const token = getTelegramToken_();
  if (!token) return;
  const teclado = {
    inline_keyboard: [
      [{ text: '⚡ Correr TODO (Los 3 workflows)', callback_data: 'gh_run|ALL' }],
      [
        { text: '🚀 Motor F9 (Normal)', callback_data: 'gh_run|pickgenius_ci_sync.yml|normal' },
        { text: '🧪 F9 (Dry-Run)', callback_data: 'gh_run|pickgenius_ci_sync.yml|dry_run' }
      ],
      [
        { text: '🤖 Auto-Grader + CLV', callback_data: 'gh_run|resumen_y_grading.yml' },
        { text: '⚽ Marcadores', callback_data: 'gh_run|actualizar-marcadores.yml' }
      ],
      [{ text: '📡 Ver último run (Estado real)', callback_data: 'gh_run|STATUS' }]
    ]
  };
  UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      chat_id: chatId,
      text: '🎛️ <b>PANEL GITHUB ACTIONS PRO</b>\nDispara workflows, prueba en Dry-Run o consulta el estado real:',
      parse_mode: 'HTML',
      reply_markup: teclado
    }),
    muteHttpExceptions: true
  });
}

function enviarMenuPrincipal_(chatId) {
  const token = getProp_('TELEGRAM_BOT_TOKEN');
  const url = 'https://api.telegram.org/bot' + token + '/sendMessage';

  const teclado = {
    inline_keyboard: [
      [
        { text: '🚀 Motor F9 (Normal)', callback_data: 'run_motor_normal' },
        { text: '📡 Estado último run', callback_data: 'check_last_run' }
      ],
      [
        { text: '⚡ Estado Quant (CB/CLV)', callback_data: 'show_quant_status' },
        { text: '📊 Resumen Semanal', callback_data: 'run_weekly_report' }
      ],
      [
        { text: '💰 Banca 40/60', callback_data: 'show_banca' },
        { text: '🔄 Sync Quant_Dashboard', callback_data: 'sync_quant_now' }
      ],
      [
        { text: '🌐 Abrir Panel Web (Vercel)', url: 'https://github.com/ingluisvasquez1311-droid/pickgenius-panel' }
      ]
    ]
  };

  UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      chat_id: chatId,
      text: '🎛️ <b>PANEL DE CONTROL — PICKGENIUS</b>\nToca un botón para ejecutar al instante:',
      parse_mode: 'HTML',
      reply_markup: teclado
    })
  });
}

// 1. Llamar apenas el bot envía la tarjeta (estado inicial: SIN_ACCION)
function registrarPickEnviado_(pickId, partido, mercado, cuota, stakeCop) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sh = ss.getSheetByName("PICKS_AUDITORIA") || ss.insertSheet("PICKS_AUDITORIA");
  if (sh.getLastRow() === 0) {
    sh.appendRow(["FECHA", "PICK_ID", "PARTIDO", "MERCADO", "CUOTA", "STAKE_COP", "DECISION_USUARIO", "RESULTADO"]);
  }
  sh.appendRow([new Date(), pickId, partido, mercado, cuota, stakeCop, "SIN_ACCION", "PENDIENTE"]);
}

// 2. Actualizar la fila cuando pulsas "Auditar para Betano" o "Descartar"
function actualizarDecisionPick_(pickId, decision) {
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName("PICKS_AUDITORIA");
  if (!sh) return;
  const datos = sh.getDataRange().getValues();
  for (let i = 1; i < datos.length; i++) {
    if (String(datos[i][1]) === String(pickId)) {
      sh.getRange(i + 1, 7).setValue(decision); // Columna G: ACEPTADO o RECHAZADO
      return;
    }
  }
}

// 3. Calcular los 4 porcentajes de acierto
function obtenerResumenAcierto_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const pestanas = ["Boletos_Auditados", "Propuestas_24h", "Boletos_IA_24h", "PICKS_AUDITORIA"];
  let resumen = [];

  pestanas.forEach(nombre => {
    const sh = ss.getSheetByName(nombre);
    if (!sh || sh.getLastRow() < 2) return;

    const datos = sh.getDataRange().getValues();
    const total = datos.length - 1;
    let ganadas = 0, perdidas = 0, pendientes = 0;

    // Recorre cada fila buscando palabras clave de resultado sin depender de una sola columna fija
    for (let i = 1; i < datos.length; i++) {
      const filaTxt = datos[i].join(" ").toUpperCase();
      if (/\b(GANADA|GANADO|WIN|WON|ACERTADA|ACERTADO)\b/.test(filaTxt)) {
        ganadas++;
      } else if (/\b(PERDIDA|PERDIDO|LOSS|LOST|FALLADA|FALLADO)\b/.test(filaTxt)) {
        perdidas++;
      } else {
        pendientes++;
      }
    }

    const resueltos = ganadas + perdidas;
    const pct = resueltos > 0 ? ((ganadas / resueltos) * 100).toFixed(1) + "%" : "N/A";

    resumen.push(
      `📌 ${nombre} (${total} reg.):\n` +
      `   ✅ Ganados: ${ganadas} | ❌ Perdidos: ${perdidas} | ⏳ Pendientes: ${pendientes} | 🎯 Acierto: ${pct}`
    );
  });

  if (resumen.length === 0) {
    return "No se encontraron datos en Boletos_Auditados, Propuestas_24h ni Boletos_IA_24h.";
  }

  return "📊 AUDITORÍA DE PICKS (Histórico real):\n\n" + resumen.join("\n\n");
}
function obtenerResumenAciertoJSON_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const pestanas = ["Boletos_Auditados", "Propuestas_24h", "Boletos_IA_24h", "PICKS_AUDITORIA"];
  const salida = {
    updated_at: new Date().toISOString(),
    pestanas: {}
  };

  pestanas.forEach(nombre => {
    const sh = ss.getSheetByName(nombre);
    if (!sh || sh.getLastRow() < 2) return;

    const datos = sh.getDataRange().getValues();
    let ganadas = 0, perdidas = 0, pendientes = 0;

    for (let i = 1; i < datos.length; i++) {
      const filaTxt = datos[i].join(" ").toUpperCase();
      if (/\b(GANADA|GANADO|WIN|WON|ACERTADA|ACERTADO)\b/.test(filaTxt)) {
        ganadas++;
      } else if (/\b(PERDIDA|PERDIDO|LOSS|LOST|FALLADA|FALLADO)\b/.test(filaTxt)) {
        perdidas++;
      } else {
        pendientes++;
      }
    }

    const resueltos = ganadas + perdidas;
    salida.pestanas[nombre] = {
      total: datos.length - 1,
      ganadas: ganadas,
      perdidas: perdidas,
      pendientes: pendientes,
      acierto_pct: resueltos > 0 ? Number(((ganadas / resueltos) * 100).toFixed(1)) : null
    };
  });

  return salida;
}
