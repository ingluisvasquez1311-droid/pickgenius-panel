/**
 * Módulo de Reestructuración y Sincronización Quant (PickGenius)
 * Compatible con bot/liquidador_roi.py y docs/stats.json
 */

function reestructurarSheetPickGenius() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const creadas = [];

  if (typeof repararHojaCompletaPickGenius === 'function') {
    try { repararHojaCompletaPickGenius(); } catch (e) {}
  }

  // 1) Pestaña ROI_Deportes (espejo de data/resumen_roi.json)
  let shRoi = ss.getSheetByName('ROI_Deportes');
  if (!shRoi) {
    shRoi = ss.insertSheet('ROI_Deportes');
    creadas.push('ROI_Deportes');
  }
  const headersRoi = [['Deporte', 'Total Picks', 'Ganados', 'Perdidos', 'Pendientes', 'Win Rate (%)', 'Beneficio Neto (u)', 'ROI (%)', 'Actualizado']];
  if (shRoi.getLastRow() === 0) {
    shRoi.getRange(1, 1, 1, headersRoi[0].length).setValues(headersRoi);
  }
  shRoi.getRange(1, 1, 1, headersRoi[0].length).setFontWeight('bold').setBackground('#1b5e20').setFontColor('#ffffff');
  shRoi.setFrozenRows(1);
  shRoi.setTabColor('#2e7d32');

  // 2) Pestaña Auditoria_Masiva (espejo de data/auditoria_masiva.jsonl)
  let shAud = ss.getSheetByName('Auditoria_Masiva');
  if (!shAud) {
    shAud = ss.insertSheet('Auditoria_Masiva');
    creadas.push('Auditoria_Masiva');
  }
  const headersAud = [['Fecha', 'Deporte', 'Liga', 'Partido', 'Mercado', 'Cuota', 'Stake (u)', 'Estado', 'PnL (u)', 'Filtro Blindaje']];
  if (shAud.getLastRow() === 0) {
    shAud.getRange(1, 1, 1, headersAud[0].length).setValues(headersAud);
  }
  shAud.getRange(1, 1, 1, headersAud[0].length).setFontWeight('bold').setBackground('#0d47a1').setFontColor('#ffffff');
  shAud.setFrozenRows(1);
  shAud.setTabColor('#1565c0');

  // 3) Asegurar Quant_Dashboard actualizado con banca real 82,345 COP si está vacío o desfasado
  let shQuant = ss.getSheetByName('Quant_Dashboard') || ss.insertSheet('Quant_Dashboard');
  shQuant.setTabColor('#f57c00');
  if (shQuant.getLastRow() < 2) {
    const ahora = new Date().toISOString();
    const banca = 82345;
    shQuant.getRange(1, 1, 5, 3).setValues([
      ['Métrica', 'Valor', 'Actualizado (UTC)'],
      ['Banca Total (COP)', banca, ahora],
      ['Bóveda Blindada 40% (COP)', Math.round(banca * 0.40), ahora],
      ['Rotación Activa 60% (COP)', Math.round(banca * 0.60), ahora],
      ['Tope Diario 45% Rotación (COP)', Math.round(banca * 0.60 * 0.45), ahora]
    ]);
    shQuant.getRange(1, 1, 1, 3).setFontWeight('bold').setBackground('#e65100').setFontColor('#ffffff');
    shQuant.setFrozenRows(1);
  }

  return { ok: true, creadas: creadas, total_hojas: ss.getSheets().length };
}

function actualizarRoiDeportes_(payload) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sh = ss.getSheetByName('ROI_Deportes') || ss.insertSheet('ROI_Deportes');
  const ahora = payload.timestamp || new Date().toISOString();
  const rows = [
    ['Deporte', 'Total Picks', 'Ganados', 'Perdidos', 'Pendientes', 'Win Rate (%)', 'Beneficio Neto (u)', 'ROI (%)', 'Actualizado']
  ];

  // Fila global
  const g = Number(payload.ganados || 0);
  const p = Number(payload.perdidos || 0);
  const wrGlobal = (g + p) > 0 ? Number(((g / (g + p)) * 100).toFixed(1)) : 0;
  rows.push([
    'GLOBAL',
    Number(payload.total_picks || 0),
    g,
    p,
    Number(payload.pendientes || 0),
    wrGlobal,
    Number(payload.beneficio_neto || 0),
    Number(payload.roi_global_pct || 0),
    ahora
  ]);

  // Filas por deporte
  const porDeporte = payload.por_deporte || {};
  Object.keys(porDeporte).sort().forEach(function (dep) {
    const d = porDeporte[dep] || {};
    const dg = Number(d.ganados || 0);
    const dp = Number(d.perdidos || 0);
    const wr = (dg + dp) > 0 ? Number(((dg / (dg + dp)) * 100).toFixed(1)) : 0;
    rows.push([
      dep,
      Number(d.total || (dg + dp + Number(d.pendientes || 0))),
      dg,
      dp,
      Number(d.pendientes || 0),
      wr,
      Number(d.neto || 0),
      Number(d.roi_pct || 0),
      ahora
    ]);
  });

  sh.clearContents();
  sh.getRange(1, 1, rows.length, rows[0].length).setValues(rows);
  sh.getRange(1, 1, 1, rows[0].length).setFontWeight('bold').setBackground('#1b5e20').setFontColor('#ffffff');
  sh.getRange(2, 1, 1, rows[0].length).setFontWeight('bold').setBackground('#e8f5e9');
  sh.setFrozenRows(1);

  return { ok: true, sheet: 'ROI_Deportes', filas: rows.length - 1 };
}