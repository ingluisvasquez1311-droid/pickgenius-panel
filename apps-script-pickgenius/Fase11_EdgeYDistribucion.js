/**
 * ============================================================================
 * PICKGENIUS FASE 11 — MATRIZ EDGE DE VOLUMEN + PUENTE DE DISTRIBUCIÓN
 * Archivo: Fase11_EdgeYDistribucion.gs
 *
 * - Paso 2: leerReglasMatrizEdge_(ss) calcula ROI real por sub-mercado de
 *   volumen (Remates Totales, Tiros a Puerta, Tiros de Esquina) y por liga,
 *   e inyecta reglas dinámicas al prompt de SincronizadorCuotas24h.gs.
 * - Paso 3: distribuirPickAprobado_(pick, unidadesReales) reenvía los picks
 *   confirmados a un Canal de Telegram y/o Webhook de WhatsApp (Make/n8n/Evolution).
 * ============================================================================
 */

const EDGE_CONFIG_F11 = {
  MIN_MUESTRA_MERCADO: 5,
  MIN_MUESTRA_LIGA_MERCADO: 4,
  ROI_FUERTE_PCT: 8.0,
  ROI_DEBIL_PCT: -12.0
};

// ============================================================================
// PASO 2: MATRIZ EDGE DINÁMICA (SE CONECTA SOLO CON SincronizadorCuotas24h.gs)
// ============================================================================

function calcularMatrizEdge_(ss) {
  const sheet = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  if (!sheet || sheet.getLastRow() < 2) {
    return { porMercado: [], porCombo: [] };
  }

  const values = sheet.getDataRange().getValues();
  const headers = values[0].map(h => String(h || '').trim().toLowerCase());

  const idxMercado = findCol_(headers, ['mercado']);
  const idxLiga = findCol_(headers, ['liga']);
  const idxStake = findCol_(headers, ['stake_cop', 'stake']);
  const idxEstado = findCol_(headers, ['estado']);
  const idxGanancia = findCol_(headers, ['ganancia_neta_cop', 'ganancia neta', 'ganancia']);

  const mapMercado = {};
  const mapCombo = {};

  for (let i = 1; i < values.length; i++) {
    const row = values[i];
    const estado = String(row[idxEstado] || '').trim().toLowerCase();
    if (estado !== 'ganado' && estado !== 'perdido' && estado !== 'cash out') continue;

    const stake = toNum_(row[idxStake]);
    if (stake <= 0) continue;

    const ganancia = toNum_(row[idxGanancia]);
    const liga = String(row[idxLiga] || 'Otras').trim() || 'Otras';
    const subMercado = clasificarMercado_(row[idxMercado]);
    const claveCombo = `${liga} | ${subMercado}`;

    if (!mapMercado[subMercado]) {
      mapMercado[subMercado] = { nombre: subMercado, n: 0, ganados: 0, stake: 0, ganancia: 0 };
    }
    mapMercado[subMercado].n++;
    if (estado === 'ganado') mapMercado[subMercado].ganados++;
    mapMercado[subMercado].stake += stake;
    mapMercado[subMercado].ganancia += ganancia;

    if (!mapCombo[claveCombo]) {
      mapCombo[claveCombo] = { nombre: claveCombo, n: 0, ganados: 0, stake: 0, ganancia: 0 };
    }
    mapCombo[claveCombo].n++;
    if (estado === 'ganado') mapCombo[claveCombo].ganados++;
    mapCombo[claveCombo].stake += stake;
    mapCombo[claveCombo].ganancia += ganancia;
  }

  const enriquecer = (obj) => ({
    nombre: obj.nombre,
    n: obj.n,
    winRate: Number(((obj.ganados / obj.n) * 100).toFixed(1)),
    roi: Number(((obj.ganancia / obj.stake) * 100).toFixed(1)),
    ganancia: Math.round(obj.ganancia)
  });

  const porMercado = Object.values(mapMercado)
    .filter(x => x.n >= EDGE_CONFIG_F11.MIN_MUESTRA_MERCADO)
    .map(enriquecer)
    .sort((a, b) => b.roi - a.roi);

  const porCombo = Object.values(mapCombo)
    .filter(x => x.n >= EDGE_CONFIG_F11.MIN_MUESTRA_LIGA_MERCADO)
    .map(enriquecer)
    .sort((a, b) => b.roi - a.roi);

  return { porMercado, porCombo };
}

function leerReglasMatrizEdge_(ss) {
  try {
    const matriz = calcularMatrizEdge_(ss || SpreadsheetApp.getActiveSpreadsheet());
    const fuertes = [];
    const debiles = [];

    matriz.porMercado.forEach(m => {
      const txt = `${m.nombre} (ROI ${m.roi >= 0 ? '+' : ''}${m.roi}%, n=${m.n})`;
      if (m.roi >= EDGE_CONFIG_F11.ROI_FUERTE_PCT) fuertes.push(txt);
      else if (m.roi <= EDGE_CONFIG_F11.ROI_DEBIL_PCT) debiles.push(txt);
    });

    matriz.porCombo.forEach(c => {
      const txt = `${c.nombre} (ROI ${c.roi >= 0 ? '+' : ''}${c.roi}%, n=${c.n})`;
      if (c.roi >= EDGE_CONFIG_F11.ROI_FUERTE_PCT) fuertes.push(txt);
      else if (c.roi <= EDGE_CONFIG_F11.ROI_DEBIL_PCT) debiles.push(txt);
    });

    if (fuertes.length === 0 && debiles.length === 0) return '';

    let bloque = '\nMATRIZ EDGE FASE 11 (RENDIMIENTO HISTÓRICO REAL EN BETANO):\n';
    if (fuertes.length > 0) {
      bloque += `• PRIORIZAR (Edge positivo comprobado): ${fuertes.slice(0, 6).join('; ')}.\n`;
    }
    if (debiles.length > 0) {
      bloque += `• PENALIZAR / BAJAR STAKE A 0.25u O EVITAR (ROI negativo): ${debiles.slice(0, 6).join('; ')}.\n`;
    }
    return bloque;
  } catch (err) {
    registrarLog_('MatrizEdge_F11', err.message);
    return '';
  }
}

/**
 * Ejecútala manualmente cuando quieras ver en Telegram tu ROI real por mercado de volumen.
 */
function enviarReporteMatrizEdgeTelegram() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const matriz = calcularMatrizEdge_(ss);

  if (matriz.porMercado.length === 0) {
    enviarTelegram_(`📊 <b>MATRIZ EDGE FASE 11</b>\n\nAún no hay mercados con al menos ${EDGE_CONFIG_F11.MIN_MUESTRA_MERCADO} boletos liquidados.`);
    return;
  }

  let msg = '📊 <b>MATRIZ EDGE FASE 11 — ROI POR MERCADO</b>\n\n';
  matriz.porMercado.forEach(m => {
    const ic = m.roi >= EDGE_CONFIG_F11.ROI_FUERTE_PCT ? '🟢' : (m.roi <= EDGE_CONFIG_F11.ROI_DEBIL_PCT ? '🔴' : '🟡');
    msg += `${ic} <b>${escapeHtml_(m.nombre)}</b>: ROI <b>${m.roi >= 0 ? '+' : ''}${m.roi}%</b> | WR ${m.winRate}% (n=${m.n})\n`;
  });

  if (matriz.porCombo.length > 0) {
    msg += '\n<b>Top / Bottom Liga + Mercado:</b>\n';
    matriz.porCombo.slice(0, 8).forEach(c => {
      const ic = c.roi >= EDGE_CONFIG_F11.ROI_FUERTE_PCT ? '🟢' : (c.roi <= EDGE_CONFIG_F11.ROI_DEBIL_PCT ? '🔴' : '⚪');
      msg += `${ic} ${escapeHtml_(c.nombre)}: <b>${c.roi >= 0 ? '+' : ''}${c.roi}%</b> (n=${c.n})\n`;
    });
  }

  enviarTelegram_(msg);
}

// ============================================================================
// PASO 3: PUENTE DE DISTRIBUCIÓN (CANAL TELEGRAM + WEBHOOK WHATSAPP)
// ============================================================================

function distribuirPickAprobado_(pick, unidadesReales) {
  try {
    const canalesTg = getProp_('TELEGRAM_CANAL_ID');
    const waWebhook = getProp_('WHATSAPP_WEBHOOK_URL');
    if (!canalesTg && !waWebhook) return; // Opt-in: no hace nada si no están configurados

    const ocultarCop = getProp_('DISTRIBUCION_OCULTAR_COP').toLowerCase() !== 'false';
    const uTexto = `${unidadesReales}u`;
    const stakeLinea = ocultarCop
      ? uTexto
      : `${uTexto} ($${Math.round(toNum_(pick.stake)).toLocaleString('es-CO')} COP)`;

    // 1. Envío a Canal(es) de Telegram (acepta varios IDs separados por coma)
    if (canalesTg) {
      const token = getTelegramToken_();
      const htmlCanal =
        `⚡ <b>PICKGENIUS PRO — PICK OFICIAL</b>\n\n` +
        `🏟️ <b>${escapeHtml_(pick.partido)}</b>\n` +
        `🏆 ${escapeHtml_(pick.liga)}\n` +
        `🎯 <b>Mercado:</b> ${escapeHtml_(pick.mercado)}\n` +
        `📈 <b>Cuota:</b> <code>${escapeHtml_(String(pick.cuota))}</code> (${escapeHtml_(pick.casa || 'Betano')})\n` +
        `💰 <b>Stake:</b> ${escapeHtml_(stakeLinea)}`;

      canalesTg.split(',').map(id => id.trim()).filter(Boolean).forEach(canalId => {
        const resp = UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
          method: 'post',
          contentType: 'application/json',
          payload: JSON.stringify({
            chat_id: canalId,
            text: htmlCanal,
            parse_mode: 'HTML'
          }),
          muteHttpExceptions: true
        });
        if (resp.getResponseCode() !== 200) {
          registrarLog_('Distribucion_TG', `Canal ${canalId} HTTP ${resp.getResponseCode()}: ${resp.getContentText().substring(0, 200)}`);
        }
      });
    }

    // 2. Envío a WhatsApp vía Webhook (Make, n8n, Evolution API o servidor propio)
    if (waWebhook) {
      const textoWa =
        `⚡ *PICKGENIUS PRO — PICK OFICIAL*\n\n` +
        `🏟️ *${pick.partido}*\n` +
        `🏆 ${pick.liga}\n` +
        `🎯 *Mercado:* ${pick.mercado}\n` +
        `📈 *Cuota:* ${pick.cuota} (${pick.casa || 'Betano'})\n` +
        `💰 *Stake:* ${stakeLinea}`;

      const headers = { 'Content-Type': 'application/json' };
      const waToken = getProp_('WHATSAPP_WEBHOOK_TOKEN');
      if (waToken) headers['Authorization'] = 'Bearer ' + waToken;

      const respWa = UrlFetchApp.fetch(waWebhook, {
        method: 'post',
        headers: headers,
        payload: JSON.stringify({
          source: 'pickgenius_f11',
          partido: pick.partido,
          liga: pick.liga,
          mercado: pick.mercado,
          submercado: clasificarMercado_(pick.mercado),
          cuota: toNum_(pick.cuota),
          unidades: unidadesReales,
          casa: pick.casa || 'Betano',
          texto_whatsapp: textoWa
        }),
        muteHttpExceptions: true
      });
      if (respWa.getResponseCode() >= 300) {
        registrarLog_('Distribucion_WA', `HTTP ${respWa.getResponseCode()}: ${respWa.getContentText().substring(0, 200)}`);
      }
    }
  } catch (err) {
    registrarLog_('Distribucion_F11', err.message);
  }
}
