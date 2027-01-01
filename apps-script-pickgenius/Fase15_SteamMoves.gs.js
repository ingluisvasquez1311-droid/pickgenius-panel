const MERCADOS_RUIDO_STEAM_ = /marcador\s*correcto|correct\s*score|resultado\s*exacto|exact\s*score|primer\s*goleador|anytime\s*goalscorer/i;
function esMercadoRuidoSteam_(mercado) {
  return MERCADOS_RUIDO_STEAM_.test(String(mercado || ""));
}
/**
 * ============================================================================
 * PICKGENIUS FASE 15 — DETECTOR DE STEAM MOVES (DINERO PROFESIONAL)
 * Archivo: Fase15_SteamMoves.gs
 *
 * - Compara las cuotas actuales en `Propuestas_24h` contra el snapshot previo.
 * - Detecta caídas bruscas de cuota (>= 8%) que indican entrada de sharp money.
 * - Deduplica alertas en caché (4 horas) y envía aviso inmediato a Telegram.
 * ============================================================================
 */

const STEAM_CONFIG = {
  HOJA_PROPUESTAS: 'Propuestas_24h',
  PROP_SNAPSHOT: 'PG_STEAM_SNAPSHOT_V1',
  CAIDA_MINIMA_PCT: 0.08,   // 8% de caída mínima (ej. de 2.10 a 1.93)
  CUOTA_MIN_VALIDA: 1.25,
  CUOTA_MAX_VALIDA: 6.00,
  HORA_INICIO_COT: 7,
  HORA_FIN_COT: 22,
  CACHE_ALERTA_SEG: 14400   // 4 horas sin repetir alerta del mismo mercado
};

/**
 * Escanea `Propuestas_24h` buscando caídas bruscas de cuota.
 */
function detectarSteamMoves() {
  const horaActual = Number(Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'H'));
  if (horaActual < STEAM_CONFIG.HORA_INICIO_COT || horaActual > STEAM_CONFIG.HORA_FIN_COT) {
    return;
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hoja = ss.getSheetByName(STEAM_CONFIG.HOJA_PROPUESTAS);
  if (!hoja || hoja.getLastRow() < 2) return;

  const datos = hoja.getDataRange().getValues();
  const headers = datos[0].map(h => String(h || '').trim().toLowerCase());

  const idxLiga = headers.findIndex(h => h.includes('liga'));
  const idxPartido = headers.indexOf('partido');
  const idxMercado = headers.findIndex(h => h.includes('mercado') || h.includes('seleccion'));
  const idxCuota = headers.indexOf('cuota');

  if (idxPartido === -1 || idxCuota === -1) return;

  const props = PropertiesService.getScriptProperties();
  const cache = CacheService.getScriptCache();

  let snapshotPrevio = {};
  try {
    const raw = props.getProperty(STEAM_CONFIG.PROP_SNAPSHOT);
    if (raw) snapshotPrevio = JSON.parse(raw);
  } catch (e) {
    snapshotPrevio = {};
  }

  const snapshotNuevo = {};
  const alertas = [];

  for (let i = 1; i < datos.length; i++) {
    const partido = String(datos[i][idxPartido] || '').trim();
    const mercado = idxMercado !== -1 ? String(datos[i][idxMercado] || '').trim() : 'Principal';
    const liga = idxLiga !== -1 ? String(datos[i][idxLiga] || '').trim() : 'General';
    const cuotaActual = Number(datos[i][idxCuota]) || 0;

    if (!partido || esMercadoRuidoSteam_(mercado) || cuotaActual < STEAM_CONFIG.CUOTA_MIN_VALIDA || cuotaActual > STEAM_CONFIG.CUOTA_MAX_VALIDA) {
      continue;
    }

    const clave = steamKey_(partido) + '|' + steamKey_(mercado);
    snapshotNuevo[clave] = cuotaActual;

    const cuotaPrevia = Number(snapshotPrevio[clave]) || 0;
    if (cuotaPrevia > cuotaActual) {
      const caidaPct = (cuotaPrevia - cuotaActual) / cuotaPrevia;
      if (caidaPct >= STEAM_CONFIG.CAIDA_MINIMA_PCT) {
        const claveCache = `steam_${clave}`;
        if (!cache.get(claveCache)) {
          alertas.push({
            liga,
            partido,
            mercado,
            cuotaPrevia,
            cuotaActual,
            caidaPct
          });
          cache.put(claveCache, '1', STEAM_CONFIG.CACHE_ALERTA_SEG);
        }
      }
    }
  }

  // Guardamos el nuevo snapshot para la siguiente comparación
  // Limitamos a 350 claves para no exceder el límite de PropertiesService (9 KB por propiedad)
  const claves = Object.keys(snapshotNuevo);
  const snapshotRecortado = {};
  claves.slice(-350).forEach(k => { snapshotRecortado[k] = snapshotNuevo[k]; });
  props.setProperty(STEAM_CONFIG.PROP_SNAPSHOT, JSON.stringify(snapshotRecortado));

  if (alertas.length === 0) return;

  // Ordenamos por mayor caída porcentual y enviamos hasta 5 alertas agrupadas
  alertas.sort((a, b) => b.caidaPct - a.caidaPct);
  const top = alertas.slice(0, 5);

  let msg = `⚡ <b>ALERTA STEAM MOVE — DINERO FUERTE DETECTADO</b>\n\n`;
  top.forEach(a => {
    const pct = (a.caidaPct * 100).toFixed(1);
    msg +=
      `🏟️ <b>${escapeHtml_(a.partido)}</b> (${escapeHtml_(a.liga)})\n` +
      `🎯 ${escapeHtml_(a.mercado)}\n` +
      `📉 Cuota: <b>${a.cuotaPrevia.toFixed(2)} → ${a.cuotaActual.toFixed(2)}</b> (<b>-${pct}%</b>)\n\n`;
  });
  msg += `🛡️ <i>Acción:</i> Verifica si Betano/BetPlay aún no ajusta líneas secundarias (córners/totales). Respeta tope <b>0.5u–1.0u</b>.`;

  enviarTelegram_(msg);
  registrarLog_('Fase15_Steam', `Alertas Steam Move enviadas: ${top.length}`);
}

function steamKey_(txt) {
  return String(txt || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]/g, '')
    .substring(0, 28);
}

/**
 * Activa el escáner de Steam Moves cada 15 minutos.
 */
function activarTriggerSteamMoves() {
  ScriptApp.getProjectTriggers().forEach(t => {
    if (t.getHandlerFunction() === 'detectarSteamMoves') {
      ScriptApp.deleteTrigger(t);
    }
  });

  ScriptApp.newTrigger('detectarSteamMoves')
    .timeBased()
    .everyMinutes(15)
    .create();

  registrarLog_('Fase15_Steam', 'Trigger Steam Moves activado (cada 15 min, 07:00-22:00 COT).');
}
