/**
 * Consolida picks aprobados/auditados de Boletos_IA_24h en un bloque Sistema
 * y envía un resumen único a Telegram.
 */
function enviarBloqueSistemaTelegram_(chatId, systemSize, divisorTramo) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const shIA = ss.getSheetByName("Boletos_IA_24h");
  if (!shIA) {
    enviarMensajeTelegramConTeclado_(chatId, "⚠️ No existe <code>Boletos_IA_24h</code>.", null);
    return;
  }

  const lastRow = shIA.getLastRow();
  if (lastRow < 2) {
    enviarMensajeTelegramConTeclado_(chatId, "⚠️ Sin filas en <code>Boletos_IA_24h</code>.", null);
    return;
  }

  const rows = shIA.getRange(2, 1, lastRow - 1, 12).getValues();
  const picks = [];

  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    const partido = String(r[4] || "").trim();
    const mercado = String(r[5] || "").trim();
    const cuota = toNum_(r[6]);
    const estado = String(r[11] || "").trim();

    if (!partido || cuota <= 1) continue;
    if (!/^(Aprobado Betano|AUDITADO|APROBADO)/i.test(estado)) continue;

    picks.push({
      fila: i + 2,
      liga: String(r[3] || "").trim(),
      partido: partido,
      mercado: mercado,
      cuota: cuota
    });
    if (picks.length >= 6) break;
  }

  if (picks.length === 0) {
    enviarMensajeTelegramConTeclado_(
      chatId,
      "ℹ️ No hay picks <b>Aprobado Betano</b> o <b>AUDITADO</b> en <code>Boletos_IA_24h</code>.",
      null
    );
    return;
  }

  const n = picks.length;
  const k = Math.min(systemSize || 4, n);
  const comb = (n >= k) ? combinatoriaSistema_(n, k) : 1;
  const div = Math.max(divisorTramo || 4, 1);

  const payload = construirPayloadPanel_();
  const baseComb = Math.max(500, Math.round((payload.banca.unidad1u || 2000) * 0.25));
  const totalEstimado = comb * baseComb;
  const porTramo = Math.round(totalEstimado / div);

  const items = picks.map((p, idx) =>
    `${idx + 1}. <b>${escapeHtml_(p.partido)}</b> (${escapeHtml_(p.liga)})\n` +
    `   ${escapeHtml_(p.mercado)} @ <code>${p.cuota.toFixed(2)}</code> [Fila #${p.fila}]`
  ).join("\n");

  const msg =
    `📦 <b>BLOQUE CONSOLIDADO — MODO SISTEMA</b>\n` +
    `• Selecciones: <b>${n}</b> | Sistema: <b>${k} de ${n}</b> (<b>${comb}</b> comb.)\n` +
    `• Base/comb. ref.: <b>$${formatearCOP_(baseComb)} COP</b>\n` +
    `• Total estimado: <b>$${formatearCOP_(totalEstimado)} COP</b>\n` +
    `• Tramo (÷${div}): <b>$${formatearCOP_(porTramo)} COP</b>\n\n` +
    `${items}`;

  enviarMensajeTelegramConTeclado_(chatId, msg, null);
}

function combinatoriaSistema_(n, k) {
  if (k > n) return 0;
  if (k === 0 || k === n) return 1;
  let res = 1;
  for (let i = 1; i <= k; i++) {
    res = (res * (n - k + i)) / i;
  }
  return Math.round(res);
}