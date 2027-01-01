/**
 * ============================================================================
 * PICKGENIUS FASE 14 — AUTOMATIZACIÓN TOTAL (CLV, STAKE DINÁMICO Y ARCHIVADO)
 * Archivo: Fase14_AutomatizacionTotal.gs
 * ============================================================================
 */

const FASE14_CONFIG = {
  HOJA_HISTORICO: 'Historico_Archivado',
  HOJA_LOGS: 'Logs_Errores',
  HOJA_MATRIZ_EDGE: 'Matriz_Edge',
  HOJA_BANCA: 'Banca_40_60',
  HOJA_PROPUESTAS: 'Propuestas_24h',
  MAX_LOGS_ACTIVOS: 100,
  TECHO_EXPOSICION_PCT: 0.20, // Máx. 20% del fondo operativo en riesgo simultáneo
  TOPE_UNIDADES_PICK: 1.0     // Freno Anti-Tilt estricto: nunca superar 1.0u
};

/**
 * 1. ARCHIVADO MENSUAL AUTOMÁTICO + LIMPIEZA DE LOGS
 * Mueve a `Historico_Archivado` todos los boletos liquidados de meses anteriores
 * al mes actual y recorta `Logs_Errores` a los últimos 100 registros.
 */
function archivarBoletosMensualesYLimpiarLogs() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hojaBoletos = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  const hojaHist = ss.getSheetByName(FASE14_CONFIG.HOJA_HISTORICO);
  if (!hojaBoletos || !hojaHist || hojaBoletos.getLastRow() < 2) return;

  const datos = hojaBoletos.getDataRange().getValues();
  const headers = datos[0].map(h => String(h || '').trim().toLowerCase());
  const idxFecha = headers.indexOf('fecha');
  const idxEstado = headers.indexOf('estado');
  if (idxFecha === -1 || idxEstado === -1) return;

  const ahora = new Date();
  const mesActualStr = Utilities.formatDate(ahora, CONFIG.ZONA_HORARIA, 'yyyy-MM');

  const paraArchivar = [];
  const filasAEliminar = [];

  for (let i = 1; i < datos.length; i++) {
    const row = datos[i];
    const estado = String(row[idxEstado] || '').trim().toLowerCase();
    const esLiquidado = (estado === 'ganado' || estado === 'perdido' || estado === 'anulado' || estado === 'cash out');
    if (!esLiquidado) continue;

    const fechaVal = row[idxFecha];
    const fechaStr = (fechaVal instanceof Date)
      ? Utilities.formatDate(fechaVal, CONFIG.ZONA_HORARIA, 'yyyy-MM')
      : String(fechaVal || '').trim().substring(0, 7);

    if (fechaStr && fechaStr < mesActualStr) {
      paraArchivar.push(row);
      filasAEliminar.push(i + 1); // Índice 1-based en la hoja
    }
  }

  if (paraArchivar.length > 0) {
    const startRow = hojaHist.getLastRow() + 1;
    hojaHist.getRange(startRow, 1, paraArchivar.length, paraArchivar[0].length).setValues(paraArchivar);

    // Eliminamos de abajo hacia arriba para no desplazar índices
    for (let j = filasAEliminar.length - 1; j >= 0; j--) {
      hojaBoletos.deleteRow(filasAEliminar[j]);
    }
  }

  // Limpieza de Logs_Errores (conserva encabezado + últimos 100)
  let logsBorrados = 0;
  const hojaLogs = ss.getSheetByName(FASE14_CONFIG.HOJA_LOGS);
  if (hojaLogs && hojaLogs.getLastRow() > FASE14_CONFIG.MAX_LOGS_ACTIVOS + 1) {
    logsBorrados = hojaLogs.getLastRow() - 1 - FASE14_CONFIG.MAX_LOGS_ACTIVOS;
    hojaLogs.deleteRows(2, logsBorrados);
  }

  const resumen = `Archivados: ${paraArchivar.length} boletos | Logs depurados: ${logsBorrados}`;
  registrarLog_('Fase14_Archivo', resumen);
  if (paraArchivar.length > 0 || logsBorrados > 0) {
    enviarTelegram_(`🗄️ <b>MANTENIMIENTO MENSUAL PICKGENIUS</b>\n\n✅ ${resumen}`);
  }
}

/**
 * 2. CAPTURA AUTOMÁTICA DE CUOTA DE CIERRE Y CÁLCULO DE CLV%
 * Revisa los boletos pendientes en `Boletos_Auditados` sin `Cuota_Cierre`,
 * busca su última cuota disponible en `Propuestas_24h` y calcula CLV_% y Beat_Closing.
 */
function actualizarCLVPendientes() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hojaBoletos = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  const hojaProp = ss.getSheetByName(FASE14_CONFIG.HOJA_PROPUESTAS);
  if (!hojaBoletos || !hojaProp || hojaBoletos.getLastRow() < 2 || hojaProp.getLastRow() < 2) return;

  const datosB = hojaBoletos.getDataRange().getValues();
  const hB = datosB[0].map(h => String(h || '').trim().toLowerCase());

  const idxPartidoB = hB.indexOf('partido');
  const idxMercadoB = hB.indexOf('mercado');
  const idxCuotaB = hB.indexOf('cuota');
  const idxEstadoB = hB.indexOf('estado');
  const idxCierre = hB.indexOf('cuota_cierre');
  const idxClv = hB.indexOf('clv_%');
  const idxBeat = hB.indexOf('beat_closing');

  if (idxCierre === -1 || idxClv === -1 || idxBeat === -1) return;

  // Mapa rápido de últimas cuotas vistas en Propuestas_24h
  const datosP = hojaProp.getDataRange().getValues();
  const hP = datosP[0].map(h => String(h || '').trim().toLowerCase());
  const idxPartidoP = hP.indexOf('partido');
  const idxMercadoP = hP.findIndex(h => h.includes('mercado') || h.includes('seleccion'));
  const idxCuotaP = hP.indexOf('cuota');

  const mapaCuotas = {};
  if (idxPartidoP !== -1 && idxCuotaP !== -1) {
    for (let i = 1; i < datosP.length; i++) {
      const clave = normKey_(datosP[i][idxPartidoP]) + '|' + normKey_(idxMercadoP !== -1 ? datosP[i][idxMercadoP] : '');
      const cuotaActual = Number(datosP[i][idxCuotaP]) || 0;
      if (cuotaActual > 1.01) {
        mapaCuotas[clave] = cuotaActual;
      }
    }
  }

  let actualizados = 0;
  for (let r = 1; r < datosB.length; r++) {
    const estado = String(datosB[r][idxEstadoB] || '').trim().toLowerCase();
    const cuotaTomada = Number(datosB[r][idxCuotaB]) || 0;
    if (estado !== 'pendiente' || cuotaTomada <= 1.01) continue;

    const claveExacta = normKey_(datosB[r][idxPartidoB]) + '|' + normKey_(datosB[r][idxMercadoB]);
    const cuotaCierre = mapaCuotas[claveExacta];
    if (!cuotaCierre || cuotaCierre <= 1.01) continue;

    const clvDecimal = (cuotaTomada / cuotaCierre) - 1;
    const beat = clvDecimal > 0 ? 'SI' : 'NO';

    hojaBoletos.getRange(r + 1, idxCierre + 1).setValue(Number(cuotaCierre.toFixed(2)));
    hojaBoletos.getRange(r + 1, idxClv + 1).setValue(Number(clvDecimal.toFixed(4)));
    hojaBoletos.getRange(r + 1, idxBeat + 1).setValue(beat);
    actualizados++;
  }

  if (actualizados > 0) {
    registrarLog_('Fase14_CLV', `CLV actualizado en ${actualizados} boletos pendientes.`);
  }
}

/**
 * 3. STAKE DINÁMICO + FRENO ANTI-TILT CONECTADO A MATRIZ_EDGE Y BANCA_40_60
 * Retorna { stake_cop, unidades, motivo } respetando ROI por mercado,
 * tope máximo de 1.0u y techo de exposición del 20% del fondo operativo.
 */
function calcularStakeDinamicoConEdge_(mercado, unidadesSugeridas) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hojaBanca = ss.getSheetByName(FASE14_CONFIG.HOJA_BANCA);
  const hojaBoletos = ss.getSheetByName(CONFIG.HOJA_BOLETOS);

  // Leemos Fondo Operativo (60%) y Unidad Base (1.0u)
  const fondoOperativo = hojaBanca ? (Number(hojaBanca.getRange('B8').getValue()) || 137702) : 137702;
  const unidadBase = Math.round(fondoOperativo * 0.025); // 2.5% del fondo operativo = 1.0u
  const techoExposicion = Math.round(fondoOperativo * FASE14_CONFIG.TECHO_EXPOSICION_PCT);

  // Calculamos exposición actual en boletos pendientes
  let exposicionActual = 0;
  if (hojaBoletos && hojaBoletos.getLastRow() >= 2) {
    const datos = hojaBoletos.getDataRange().getValues();
    const h = datos[0].map(x => String(x || '').trim().toLowerCase());
    const iEst = h.indexOf('estado');
    const iStk = h.indexOf('stake_cop') !== -1 ? h.indexOf('stake_cop') : h.indexOf('stake');
    for (let i = 1; i < datos.length; i++) {
      if (String(datos[i][iEst] || '').trim().toLowerCase() === 'pendiente') {
        exposicionActual += Number(datos[i][iStk]) || 0;
      }
    }
  }

  const cupoDisponible = Math.max(0, techoExposicion - exposicionActual);
  if (cupoDisponible < Math.round(unidadBase * 0.25)) {
    return {
      stake_cop: 0,
      unidades: 0,
      motivo: `BLOQUEADO: Techo de exposición 20% alcanzado ($${exposicionActual.toLocaleString('es-CO')} / $${techoExposicion.toLocaleString('es-CO')} COP).`
    };
  }

  // Consultamos ROI histórico del mercado en Matriz_Edge
  let roiMercado = null;
  const hojaEdge = ss.getSheetByName(FASE14_CONFIG.HOJA_MATRIZ_EDGE);
  if (hojaEdge && hojaEdge.getLastRow() >= 2) {
    const mNorm = normKey_(mercado);
    const filasEdge = hojaEdge.getDataRange().getValues();
    for (let i = 1; i < filasEdge.length; i++) {
      const textoFila = normKey_(filasEdge[i].join(' '));
      if (mNorm && textoFila.indexOf(mNorm) !== -1) {
        // Buscamos la primera celda que parezca ROI decimal (-1 a 2)
        for (let c = 1; c < filasEdge[i].length; c++) {
          const val = filasEdge[i][c];
          if (typeof val === 'number' && val > -1 && val < 2 && val !== 0) {
            roiMercado = val;
            break;
          }
        }
        break;
      }
    }
  }

  // Freno Anti-Tilt y ajuste por Edge real
  let unidades = Math.min(Number(unidadesSugeridas) || 0.5, FASE14_CONFIG.TOPE_UNIDADES_PICK);
  let motivo = 'Stake estándar dentro de tope 1.0u';

  if (roiMercado !== null && roiMercado <= -0.15) {
    unidades = Math.min(unidades, 0.25);
    motivo = `Freno por ROI negativo (${(roiMercado * 100).toFixed(1)}%): reducido a 0.25u`;
  } else if (roiMercado !== null && roiMercado >= 0.10) {
    unidades = Math.min(Math.max(unidades, 0.5), FASE14_CONFIG.TOPE_UNIDADES_PICK);
    motivo = `Mercado rentable (ROI ${(roiMercado * 100).toFixed(1)}%): autorizado hasta ${unidades}u`;
  }

  const stakeFinal = Math.min(Math.round(unidadBase * unidades), cupoDisponible);
  return {
    stake_cop: stakeFinal,
    unidades: Number((stakeFinal / unidadBase).toFixed(2)),
    motivo: motivo
  };
}

function normKey_(txt) {
  return String(txt || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]/g, '');
}

/**
 * Activa los triggers automáticos de la Fase 14:
 * - Captura CLV cada 30 minutos.
 * - Archivado mensual el día 1 de cada mes a las 02:00 COT.
 */
function activarTriggersFase14() {
  ScriptApp.getProjectTriggers().forEach(t => {
    const fn = t.getHandlerFunction();
    if (fn === 'actualizarCLVPendientes' || fn === 'archivarBoletosMensualesYLimpiarLogs') {
      ScriptApp.deleteTrigger(t);
    }
  });

  ScriptApp.newTrigger('actualizarCLVPendientes')
    .timeBased()
    .everyMinutes(30)
    .create();

  ScriptApp.newTrigger('archivarBoletosMensualesYLimpiarLogs')
    .timeBased()
    .onMonthDay(1)
    .atHour(2)
    .create();

  registrarLog_('Fase14', 'Triggers activados: CLV cada 30 min + Archivado mensual día 1 a las 02:00 COT.');
}
