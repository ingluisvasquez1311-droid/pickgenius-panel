/**
 * ============================================================================
 * PICKGENIUS FASE 12 — BUCLE DE RETROALIMENTACIÓN AUTOMÁTICO (IA)
 * Archivo: BucleRetroalimentacion.gs
 *
 * - Analiza el historial de Boletos_Auditados (fallos, rangos de cuota,
 *   ligas y sub-mercados de volumen).
 * - Detecta fugas de unidades (cuotas altas, mercados volátiles, sesgos).
 * - Guarda las reglas aprendidas en la hoja `Retroalimentacion_IA` y en
 *   ScriptProperties (`REGLAS_RETRO_IA`) para inyectarlas en futuros análisis.
 * - Envía el diagnóstico accionable a Telegram en formato HTML seguro.
 * ============================================================================
 */

const RETRO_CONFIG = {
  HOJA_RETRO: 'Retroalimentacion_IA',
  PROP_REGLAS: 'REGLAS_RETRO_IA',
  MAX_FALLOS_PROMPT: 50,
  MIN_BOLETOS_ANALISIS: 5
};

/**
 * Ejecuta la auditoría de retroalimentación sobre Boletos_Auditados.
 * Puedes correrla manualmente desde el editor o programarla a diario.
 */
function analizarBucleRetroalimentacion() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hojaBoletos = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  if (!hojaBoletos || hojaBoletos.getLastRow() < 2) {
    registrarLog_('BucleRetro', 'No hay datos suficientes en Boletos_Auditados.');
    return;
  }

  const datos = hojaBoletos.getDataRange().getValues();
  const headers = datos[0].map(h => String(h || '').trim().toLowerCase());

  const idxFecha = findCol_(headers, ['fecha']);
  const idxPartido = findCol_(headers, ['partido']);
  const idxMercado = findCol_(headers, ['mercado']);
  const idxLiga = findCol_(headers, ['liga']);
  const idxCuota = findCol_(headers, ['cuota']);
  const idxStake = findCol_(headers, ['stake_cop', 'stake']);
  const idxEstado = findCol_(headers, ['estado']);
  const idxGanancia = findCol_(headers, ['ganancia_neta_cop', 'ganancia neta', 'ganancia']);
  const idxNotas = findCol_(headers, ['notas', 'veredicto']);

  const fallos = [];
  const rangosCuota = {
    '1.40-1.69': { n: 0, ganados: 0, perdidos: 0, stake: 0, ganancia: 0 },
    '1.70-1.99': { n: 0, ganados: 0, perdidos: 0, stake: 0, ganancia: 0 },
    '2.00+':     { n: 0, ganados: 0, perdidos: 0, stake: 0, ganancia: 0 }
  };
  let totalLiquidados = 0;

  for (let i = 1; i < datos.length; i++) {
    const row = datos[i];
    const estado = String(row[idxEstado] || '').trim().toLowerCase();
    if (estado !== 'ganado' && estado !== 'perdido' && estado !== 'cash out') continue;

    const cuota = toNum_(row[idxCuota]);
    const stake = toNum_(row[idxStake]);
    const ganancia = toNum_(row[idxGanancia]);
    if (stake <= 0) continue;

    totalLiquidados++;

    const bucket = cuota >= 2.0 ? '2.00+' : (cuota >= 1.70 ? '1.70-1.99' : '1.40-1.69');
    rangosCuota[bucket].n++;
    rangosCuota[bucket].stake += stake;
    rangosCuota[bucket].ganancia += ganancia;
    if (estado === 'ganado') rangosCuota[bucket].ganados++;
    if (estado === 'perdido') rangosCuota[bucket].perdidos++;

    if (estado === 'perdido') {
      fallos.push({
        fecha: formatDate_(row[idxFecha]),
        liga: String(row[idxLiga] || 'Otras').trim(),
        partido: String(row[idxPartido] || '').trim(),
        mercado: String(row[idxMercado] || '').trim(),
        submercado: typeof clasificarMercado_ === 'function' ? clasificarMercado_(row[idxMercado]) : 'Otros',
        cuota: cuota,
        stake_cop: Math.round(stake),
        perdida_cop: Math.round(ganancia),
        notas: String(row[idxNotas] || '').trim().substring(0, 80)
      });
    }
  }

  if (totalLiquidados < RETRO_CONFIG.MIN_BOLETOS_ANALISIS || fallos.length === 0) {
    registrarLog_('BucleRetro', `Muestra insuficiente (liquidados=${totalLiquidados}, fallos=${fallos.length}).`);
    return;
  }

  const resumenCuotas = {};
  Object.keys(rangosCuota).forEach(k => {
    const r = rangosCuota[k];
    resumenCuotas[k] = {
      boletos: r.n,
      ganados: r.ganados,
      perdidos: r.perdidos,
      roi_pct: r.stake > 0 ? Number(((r.ganancia / r.stake) * 100).toFixed(1)) : 0,
      ganancia_cop: Math.round(r.ganancia)
    };
  });

  const apiKey = getProp_('GEMINI_API_KEY');
  if (!apiKey) {
    registrarLog_('BucleRetro', 'Falta GEMINI_API_KEY en Propiedades del Script.');
    return;
  }

  const prompt = [
    'Eres el Auditor Cuantitativo de PickGenius (banca en COP, enfoque en volumen de fútbol, NBA y NHL).',
    'Analiza el rendimiento por rango de cuota y los últimos boletos perdidos para retroalimentar el sistema.',
    'Ten en cuenta que en deportes existe varianza/factor humano (ej. tarjetas rojas, lesiones en vivo), pero busca fugas sistemáticas reales (ej. cuotas 2.00+, mercados o ligas con pérdida recurrente).',
    '',
    'RESUMEN POR RANGO DE CUOTA:',
    JSON.stringify(resumenCuotas),
    '',
    'ÚLTIMOS BOLETOS PERDIDOS:',
    JSON.stringify(fallos.slice(-RETRO_CONFIG.MAX_FALLOS_PROMPT)),
    '',
    'Responde EXCLUSIVAMENTE con JSON válido con esta estructura exacta:',
    '{',
    '  "patron_principal": "1 frase clara sobre la mayor fuga detectada",',
    '  "alerta_cuotas": "1 frase sobre qué rango de cuota está fallando o funcionando mejor",',
    '  "reglas_filtro": ["Regla corta y accionable 1", "Regla corta y accionable 2", "Regla corta y accionable 3"],',
    '  "mercados_a_priorizar": ["Mercado o liga fuerte 1", "Mercado o liga fuerte 2"]',
    '}'
  ].join('\n');

    const url = `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key=${encodeURIComponent(apiKey)}`;

  const resp = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      contents: [{ parts: [{ text: prompt }] }],
      generationConfig: {
        temperature: 0.15,
        responseMimeType: 'application/json'
      }
    }),
    muteHttpExceptions: true
  });

  if (resp.getResponseCode() !== 200) {
    registrarLog_('BucleRetro_HTTP', `HTTP ${resp.getResponseCode()}: ${resp.getContentText().substring(0, 300)}`);
    return;
  }

  try {
    const body = JSON.parse(resp.getContentText());
    const rawText = body.candidates[0].content.parts[0].text;
    const resultado = JSON.parse(rawText);

    guardarResultadoRetroalimentacion_(ss, totalLiquidados, fallos.length, resultado);
    notificarRetroalimentacionTelegram_(totalLiquidados, fallos.length, resumenCuotas, resultado);
  } catch (err) {
    registrarLog_('BucleRetro_Parse', err.message);
  }
}

/**
 * Guarda el reporte en la hoja `Retroalimentacion_IA` y actualiza ScriptProperties
 * para que el resto del sistema pueda leer las reglas aprendidas.
 */
function guardarResultadoRetroalimentacion_(ss, totalLiquidados, totalFallos, res) {
  let hoja = ss.getSheetByName(RETRO_CONFIG.HOJA_RETRO);
  if (!hoja) {
    hoja = ss.insertSheet(RETRO_CONFIG.HOJA_RETRO);
    hoja.appendRow([
      'Fecha', 'Liquidados', 'Fallos', 'Patron_Principal',
      'Alerta_Cuotas', 'Reglas_Filtro', 'Mercados_Priorizar'
    ]);
  }

  const reglasTxt = (res.reglas_filtro || []).join(' | ');
  const priorizarTxt = (res.mercados_a_priorizar || []).join(', ');

  hoja.appendRow([
    Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'yyyy-MM-dd HH:mm:ss'),
    totalLiquidados,
    totalFallos,
    String(res.patron_principal || ''),
    String(res.alerta_cuotas || ''),
    reglasTxt,
    priorizarTxt
  ]);

  const bloqueMemoria =
    `REGLAS APRENDIDAS POR RETROALIMENTACIÓN IA:\n` +
    `• Patrón a vigilar: ${res.patron_principal || ''}\n` +
    `• Cuotas: ${res.alerta_cuotas || ''}\n` +
    `• Filtros activos: ${reglasTxt}`;

  PropertiesService.getScriptProperties().setProperty(RETRO_CONFIG.PROP_REGLAS, bloqueMemoria);
}

/**
 * Envía el diagnóstico limpio a Telegram usando escapeHtml_ para evitar errores de formato.
 */
function notificarRetroalimentacionTelegram_(totalLiquidados, totalFallos, resumenCuotas, res) {
  const r1 = resumenCuotas['1.40-1.69'];
  const r2 = resumenCuotas['1.70-1.99'];
  const r3 = resumenCuotas['2.00+'];

  const reglasHtml = (res.reglas_filtro || [])
    .map((r, idx) => `${idx + 1}. ${escapeHtml_(r)}`)
    .join('\n');

  const msg =
    `🔄 <b>BUCLE DE RETROALIMENTACIÓN IA — PICKGENIUS</b>\n\n` +
    `📊 Muestra: <b>${totalLiquidados}</b> liquidados (${totalFallos} perdidos)\n` +
    `• Cuota 1.40–1.69: ROI <b>${r1.roi_pct}%</b> (n=${r1.boletos})\n` +
    `• Cuota 1.70–1.99: ROI <b>${r2.roi_pct}%</b> (n=${r2.boletos})\n` +
    `• Cuota 2.00+: ROI <b>${r3.roi_pct}%</b> (n=${r3.boletos})\n\n` +
    `⚠️ <b>Fuga principal:</b> ${escapeHtml_(res.patron_principal || 'Sin patrón crítico')}\n` +
    `📈 <b>Cuotas:</b> ${escapeHtml_(res.alerta_cuotas || '')}\n\n` +
    `🛡️ <b>Reglas activas para próximas jornadas:</b>\n${reglasHtml}`;

  enviarTelegram_(msg);
}

/**
 * Función auxiliar para inyectar las reglas aprendidas en prompts de auditoría.
 */
function leerReglasRetroalimentacionIA_() {
  return getProp_(RETRO_CONFIG.PROP_REGLAS) || '';
}

/**
 * Programa la ejecución automática todos los días a las 11:30 PM COT.
 */
function activarTriggerRetroalimentacionDiaria() {
  ScriptApp.getProjectTriggers().forEach(t => {
    if (t.getHandlerFunction() === 'analizarBucleRetroalimentacion') {
      ScriptApp.deleteTrigger(t);
    }
  });
  ScriptApp.newTrigger('analizarBucleRetroalimentacion')
    .timeBased()
    .atHour(23)
    .nearMinute(30)
    .everyDays(1)
    .create();
  registrarLog_('BucleRetro', 'Trigger diario activado (23:30 COT).');
}
