/**
 * ============================================================================
 * PICKGENIUS — CORTE Y REINICIO AUTOMÁTICO DIARIO (FASE 8 / v4.0)
 * Archivo: CorteDiario_PickGenius.gs
 *
 * Qué hace automáticamente cada día a las 06:00 COT (o al ejecutarlo manual):
 * 1. Sincroniza los resultados reales (Ganado=1 / Perdido=0) desde
 *    Boletos_Auditados hacia Calibracion_Quant (con LockService, sin pisar
 *    fórmulas y excluyendo combinadas).
 * 2. Restaura el selector dinámico de Rotacion_24h (celda A5 = TODAY())
 *    para mostrar la jornada actual limpia mediante FILTER.
 * 3. Dispara sincronizarCuotasBetPlay24h() para traer cuotas-24h.json desde
 *    GitHub, refrescar Propuestas_24h / Boletos_IA_24h y enviar botones.
 * ============================================================================
 */

function corteYReinicioDiarioPickGenius() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const tz = (typeof CONFIG !== 'undefined' && CONFIG.ZONA_HORARIA) ? CONFIG.ZONA_HORARIA : 'America/Bogota';
  const hoyFmt = Utilities.formatDate(new Date(), tz, 'dd/MM/yyyy');

  let auditados = 0;
  let rotacionReset = 'OMITIDO_LOCK';

  // 1 y 2. Operaciones de escritura protegidas con LockService
  const lock = LockService.getScriptLock();
  if (lock.tryLock(15000)) {
    try {
      auditados = sincronizarCalibracionConAuditados_(ss);
      rotacionReset = reiniciarBloqueRotacionDiaria_(ss, hoyFmt);
      SpreadsheetApp.flush();
    } catch (err) {
      if (typeof registrarLog_ === 'function') {
        registrarLog_('CorteDiario_Write', err && err.message ? err.message : String(err));
      } else {
        Logger.log('Error en corte diario: ' + err);
      }
    } finally {
      lock.releaseLock();
    }
  } else if (typeof registrarLog_ === 'function') {
    registrarLog_('CorteDiario_Lock', 'No se obtuvo LockService para ejecutar el corte diario.');
  }

  // 3. Ejecutar sincronización de cartelera desde GitHub (cuotas-24h.json)
  let syncRes = { ok: false, eventos: 0, propuestas: 0 };
  if (typeof sincronizarCuotasBetPlay24h === 'function') {
    try {
      syncRes = sincronizarCuotasBetPlay24h() || syncRes;
    } catch (e) {
      if (typeof registrarLog_ === 'function') registrarLog_('CorteDiario_Sync24h', e.message);
      syncRes = { ok: false, eventos: 0, propuestas: 0, error: e.message };
    }
  }

  SpreadsheetApp.flush();

  const resumenLog =
    'Corte diario completado (' + hoyFmt + '): ' +
    auditados + ' picks actualizados en Calibracion_Quant, ' +
    'Rotacion_24h=' + rotacionReset + ', Sync24h=' + (syncRes.ok ? 'OK' : 'ERROR') + '.';
  Logger.log(resumenLog);

  // Notificación HTML segura a Telegram
  try {
    const estadoSync = syncRes.ok
      ? `<b>${syncRes.eventos || 0}</b> eventos (${syncRes.propuestas || 0} propuestas)`
      : `⚠️ Error (${escCorteHtml_(syncRes.error || 'revisar Logs_Errores')})`;

    const msg =
      `🌅 <b>Corte Diario PickGenius v4 (${hoyFmt})</b>\n` +
      `• <code>Calibracion_Quant</code>: <b>${auditados}</b> pick(s) auditado(s)\n` +
      `• <code>Rotacion_24h</code>: Filtro dinámico reiniciado a <b>HOY</b>\n` +
      `• <code>Cartelera 24h</code>: ${estadoSync}`;

    if (typeof enviarTelegram_ === 'function') {
      enviarTelegram_(msg);
    } else if (typeof enviarTelegramFase8_ === 'function') {
      enviarTelegramFase8_(msg);
    }
  } catch (e) {
    if (typeof registrarLog_ === 'function') registrarLog_('CorteDiario_TG', e.message);
  }

  return { ok: true, fecha: hoyFmt, auditados: auditados, rotacionReset: rotacionReset, sync: syncRes };
}

function instalarActivadorCorteDiario() {
  const triggers = ScriptApp.getProjectTriggers();
  for (let i = 0; i < triggers.length; i++) {
    if (triggers[i].getHandlerFunction() === 'corteYReinicioDiarioPickGenius') {
      ScriptApp.deleteTrigger(triggers[i]);
    }
  }

  // Todos los días a las 06:00 hora Colombia (America/Bogota)
  ScriptApp.newTrigger('corteYReinicioDiarioPickGenius')
    .timeBased()
    .atHour(6)
    .nearMinute(0)
    .everyDays(1)
    .inTimezone('America/Bogota')
    .create();

  const msg =
    '✅ Activador diario instalado (06:00 COT).\n\n' +
    'Cada día a las 6:00 a. m. actualizará Calibracion_Quant, ' +
    'reiniciará el filtro dinámico de Rotacion_24h a =TODAY() y sincronizará cuotas-24h.json desde GitHub.';

  try {
    SpreadsheetApp.getUi().alert(msg);
  } catch (_) {
    Logger.log(msg);
  }
}

function sincronizarCalibracionConAuditados_(ss) {
  const nomCal = (typeof CONFIG !== 'undefined' && CONFIG.HOJA_CALIBRACION) ? CONFIG.HOJA_CALIBRACION : 'Calibracion_Quant';
  const nomAud = (typeof CONFIG !== 'undefined' && CONFIG.HOJA_BOLETOS) ? CONFIG.HOJA_BOLETOS : 'Boletos_Auditados';

  const hojaCal = ss.getSheetByName(nomCal);
  const hojaAud = ss.getSheetByName(nomAud);
  if (!hojaCal || !hojaAud || hojaAud.getLastRow() < 2) return 0;

  const audVals = hojaAud.getDataRange().getValues();
  const registrosAud = [];

  for (let i = 1; i < audVals.length; i++) {
    const partido = String(audVals[i][2] || '').trim();
    const mercado = String(audVals[i][3] || '').trim();
    const estado = String(audVals[i][6] || '').trim().toLowerCase();
    if (!partido) continue;

    // Excluir combinadas para no contaminar la calibración individual por partido
    if (partido.includes('+') || /combinada/i.test(mercado)) continue;

    if (estado === 'ganado' || estado === 'perdido') {
      registrosAud.push({
        norm: normTextoCorte_(partido),
        resultado: estado === 'ganado' ? 1 : 0
      });
    }
  }

  if (registrosAud.length === 0) return 0;

  const calRange = hojaCal.getDataRange();
  const calVals = calRange.getValues();
  const calFormulas = calRange.getFormulas();
  let actualizados = 0;

  for (let r = 0; r < calVals.length; r++) {
    const fechaVal = calVals[r][0];
    const partidoCal = String(calVals[r][1] || '').trim();
    const resultadoActual = calVals[r][5]; // Columna F (índice 5)

    const esFechaValida =
      (fechaVal instanceof Date) ||
      /^\d{4}-\d{2}-\d{2}$/.test(String(fechaVal || '').trim()) ||
      /^\d{2}\/\d{2}\/\d{4}$/.test(String(fechaVal || '').trim());

    if (!esFechaValida || !partidoCal) continue;
    if (resultadoActual !== '' && resultadoActual !== null) continue;

    const match = buscarResultadoPartido_(partidoCal, registrosAud);
    if (match !== null) {
      hojaCal.getRange(r + 1, 6).setValue(match); // Columna F: 1 o 0

      // Solo escribe en Columna I (Estado) si NO tiene fórmula dinámica
      if (!calFormulas[r][8]) {
        const estadoActual = String(calVals[r][8] || '').trim();
        if (!estadoActual || /pendiente/i.test(estadoActual)) {
          hojaCal.getRange(r + 1, 9).setValue('AUDITADO');
        }
      }
      actualizados++;
    }
  }

  return actualizados;
}

function reiniciarBloqueRotacionDiaria_(ss, hoyFmt) {
  const hojaRot = ss.getSheetByName('Rotacion_24h');
  if (!hojaRot) return 'HOJA_NO_ENCONTRADA';

  // 1. Si el usuario escribió una fecha manual en A5 para consultar otro día, restaurar =TODAY()
  const celdaSelector = hojaRot.getRange('A5');
  const etiquetaA4 = String(hojaRot.getRange('A4').getValue() || '');
  if (/fecha/i.test(etiquetaA4) || celdaSelector.getValue() instanceof Date || /\d{2}\/\d{2}\/\d{4}/.test(String(celdaSelector.getDisplayValue() || ''))) {
    if (celdaSelector.getFormula().toUpperCase() !== '=TODAY()') {
      celdaSelector.setFormula('=TODAY()');
      celdaSelector.setNumberFormat('dd/MM/yyyy');
    }
  }

  // 2. Compatibilidad: actualiza cualquier encabezado legado con fecha dd/mm/yyyy sin tocar fórmulas
  const range = hojaRot.getDataRange();
  const vals = range.getValues();
  const formulas = range.getFormulas();
  let filasLimpiadas = 0;

  for (let r = 0; r < vals.length; r++) {
    for (let c = 0; c < vals[r].length; c++) {
      if (formulas[r][c]) continue;
      const cellStr = String(vals[r][c] || '');
      if (/(JORNADA|BLOQUE\s*3|NOCHE)/i.test(cellStr) && /\d{2}\/\d{2}\/\d{4}/.test(cellStr)) {
        const nuevoTexto = cellStr.replace(/\d{2}\/\d{2}\/\d{4}/g, hoyFmt);
        if (nuevoTexto !== cellStr) {
          hojaRot.getRange(r + 1, c + 1).setValue(nuevoTexto);
        }
      }
    }

    const codigo = String(vals[r][0] || '').trim();
    const estadoColJ = String(vals[r][9] || '').trim();
    if (/^N\d+$/i.test(codigo) && /^(Pendiente|Ganado|Perdido|Cash Out|Nulo)$/i.test(estadoColJ)) {
      hojaRot.getRange(r + 1, 1, 1, 10).clearContent();
      filasLimpiadas++;
    }
  }

  return 'TODAY_OK (limpiadas=' + filasLimpiadas + ')';
}

function buscarResultadoPartido_(partidoCal, registrosAud) {
  const normCal = normTextoCorte_(partidoCal);
  const equiposCal = normCal
    .split(/\s+(?:vs\.?|-)\s+/)
    .map(s => s.trim())
    .filter(s => s.length >= 4);

  for (let i = registrosAud.length - 1; i >= 0; i--) {
    const reg = registrosAud[i];
    if (reg.norm === normCal || reg.norm.includes(normCal) || normCal.includes(reg.norm)) {
      return reg.resultado;
    }
    if (equiposCal.length >= 2) {
      const coincideAmbos = equiposCal.every(eq => {
        const palabraClave = eq.split(' ').sort((a, b) => b.length - a.length)[0];
        return palabraClave.length >= 4 && reg.norm.includes(palabraClave);
      });
      if (coincideAmbos) return reg.resultado;
    }
  }
  return null;
}

function normTextoCorte_(txt) {
  return String(txt || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9\s.-]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function escCorteHtml_(txt) {
  return (typeof escapeHtml_ === 'function')
    ? escapeHtml_(txt)
    : String(txt || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}