// ============================================================================
// PICKGENIUS — FASE 8 (v4.0): AUTONOMÍA CUANTITATIVA, CLV% Y EJECUCIÓN TELEGRAM
// Archivo: Fase8_MotorAutonomo.gs
// - Sin credenciales ni saldos quemados (usa ScriptProperties y construirPayloadPanel_)
// - Botones inline delegados a registrarBoletoConLock_() (LockService + 17 cols + reglas v4)
// - /saldo y captura CLV protegidos con LockService y Logs_Errores
// ============================================================================

function obtenerConfigFase8_() {
  return {
    URL_CUOTAS: "https://ingluisvasquez1311-droid.github.io/pickgenius-panel/cuotas-24h.json?t=" + Date.now(),
    BOT_TOKEN: (typeof getTelegramToken_ === "function") ? getTelegramToken_() : "",
    CHAT_ID: (typeof getTelegramChatIdObligatorio_ === "function") ? getTelegramChatIdObligatorio_() : ""
  };
}

// ----------------------------------------------------------------------------
// MÓDULO 1: CAPTURA AUTOMÁTICA DE CUOTA DE CIERRE Y CLV% (CADA 15 MIN)
// ----------------------------------------------------------------------------
function capturarCuotasCierreCLV() {
  const cfg = obtenerConfigFase8_();
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const nombreHoja = (typeof CONFIG !== "undefined" && CONFIG.HOJA_BOLETOS) ? CONFIG.HOJA_BOLETOS : "Boletos_Auditados";
  const hoja = ss.getSheetByName(nombreHoja);
  if (!hoja) return { actualizados: 0, alertas: [] };

  const resp = UrlFetchApp.fetch(cfg.URL_CUOTAS, { muteHttpExceptions: true });
  if (resp.getResponseCode() !== 200) {
    if (typeof registrarLog_ === "function") {
      registrarLog_("CLV_Fetch", "Error leyendo cuotas-24h.json: HTTP " + resp.getResponseCode());
    }
    return { actualizados: 0, alertas: [] };
  }

  let eventos = [];
  try {
    eventos = (JSON.parse(resp.getContentText()).eventos || []);
  } catch (e) {
    if (typeof registrarLog_ === "function") registrarLog_("CLV_JSON", e.message);
    return { actualizados: 0, alertas: [] };
  }

  const ultimaFila = hoja.getLastRow();
  if (ultimaFila < 2) return { actualizados: 0, alertas: [] };

  const lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    if (typeof registrarLog_ === "function") registrarLog_("CLV_Lock", "No se pudo obtener LockService.");
    return { actualizados: 0, alertas: [] };
  }

  let actualizados = 0;
  const alertas = [];

  try {
    const datos = hoja.getRange(2, 1, ultimaFila - 1, 16).getValues();
    const ahoraMs = Date.now();

    for (let i = 0; i < datos.length; i++) {
      const fila = i + 2;
      const estado = String(datos[i][6] || "").trim();
      if (!/^Pendiente$/i.test(estado)) continue;

      const partido = String(datos[i][2] || "").trim();
      const mercado = String(datos[i][3] || "").trim();
      const cuotaTomada = Number(String(datos[i][4] || "0").replace(",", "."));
      const cuotaCierreActual = datos[i][13];

      const ev = buscarEventoEnJson_(partido, eventos);
      if (!ev) continue;

      const inicioMs = ev.inicio_utc ? new Date(ev.inicio_utc).getTime() : 0;
      // Si ya inició y ya tenemos cuota de cierre, congelarla para no contaminar con cuotas en vivo
      if (inicioMs > 0 && inicioMs <= ahoraMs && cuotaCierreActual !== "" && Number(cuotaCierreActual) > 0) {
        continue;
      }

      const cuotaCierre = extraerCuotaMercadoJson_(ev, mercado, partido);
      if (!cuotaCierre || cuotaCierre <= 1.01) continue;

      // Escribir Cuota_Cierre (col N = 14) y asegurar fórmulas CLV_% (O) y Beat_Closing (P)
      hoja.getRange(fila, 14).setValue(cuotaCierre);
      if (!hoja.getRange(fila, 15).getFormula() && hoja.getRange("O2").getFormula()) {
        hoja.getRange("O2:P2").copyTo(hoja.getRange(fila, 15, 1, 2), SpreadsheetApp.CopyPasteType.PASTE_FORMULA, false);
      }

      actualizados++;
      if (cuotaTomada > 1) {
        const clvPct = ((cuotaTomada / cuotaCierre) - 1) * 100;
        const minutosFaltantes = inicioMs > ahoraMs ? Math.round((inicioMs - ahoraMs) / 60000) : 0;
        if (minutosFaltantes <= 25 && (clvPct >= 3 || clvPct <= -5)) {
          const icono = clvPct >= 0 ? "📈" : "⚠️";
          alertas.push(
            `${icono} <b>${escF8_(partido)}</b>: Tomada <b>${cuotaTomada.toFixed(2)}</b> vs. ` +
            `Cierre <b>${cuotaCierre.toFixed(2)}</b> (CLV: <b>${clvPct >= 0 ? "+" : ""}${clvPct.toFixed(1)}%</b>)`
          );
        }
      }
    }

    if (actualizados > 0) {
      SpreadsheetApp.flush();
    }
  } finally {
    lock.releaseLock();
  }

  if (alertas.length > 0) {
    enviarTelegramFase8_(
      `🎯 <b>PickGenius Fase 8 — Alerta CLV Pre-Cierre</b>\n\n${alertas.join("\n")}\n\n✅ Columna <b>Cuota_Cierre</b> actualizada en <code>Boletos_Auditados</code>.`
    );
  }
  return { actualizados, alertas };
}

function buscarEventoEnJson_(partidoSheet, eventos) {
  const norm = normalizarTexto_(partidoSheet);
  const equipos = norm.split(/\s+(?:vs\.?|-)\s+/).map(s => s.trim()).filter(s => s.length >= 3);
  if (equipos.length < 2) return null;

  const clave1 = equipos[0].split(" ").find(w => w.length >= 4) || equipos[0];
  const clave2 = equipos[1].split(" ").find(w => w.length >= 4) || equipos[1];

  return eventos.find(ev => {
    const p = normalizarTexto_(ev.partido || "");
    return p.includes(clave1) && p.includes(clave2);
  }) || null;
}

function extraerCuotaMercadoJson_(ev, mercado, partido) {
  const mercados = ev.mercados || [];
  if (mercados.length === 0) return null;

  const mNorm = normalizarTexto_(mercado);
  const equipos = normalizarTexto_(partido).split(/\s+(?:vs\.?|-)\s+/).map(s => s.trim());

  // 1. Buscar Over / Under con línea numérica
  const matchLinea = mNorm.match(/(mas de|over|\+|menos de|under)\s*(\d+(?:[.,]\d+)?)/i);
  if (matchLinea) {
    const esOver = /mas|over|\+/i.test(matchLinea[1]);
    const lineaBuscada = parseFloat(matchLinea[2].replace(",", "."));
    for (const m of mercados) {
      for (const o of (m.opciones || [])) {
        const lbl = normalizarTexto_(o.label || "");
        const lin = o.linea !== null && o.linea !== undefined ? Number(o.linea) : null;
        if (lin === lineaBuscada && ((esOver && /mas|over/i.test(lbl)) || (!esOver && /menos|under/i.test(lbl)))) {
          return Number(o.cuota) || null;
        }
      }
    }
  }

  // 2. Buscar Ganador / Resultado Final (1, X, 2 o nombre de equipo)
  const m0 = mercados[0];
  const opciones = m0.opciones || [];
  if (/(resultado final\s*-\s*1|\(1\)|ganador\s*\(1\))/i.test(mNorm) && opciones[0]) {
    return Number(opciones[0].cuota) || null;
  }
  if (/(resultado final\s*-\s*2|\(2\)|ganador\s*\(2\))/i.test(mNorm) && opciones[opciones.length - 1]) {
    return Number(opciones[opciones.length - 1].cuota) || null;
  }
  if (equipos.length >= 1) {
    const localKey = (equipos[0].split(" ").find(w => w.length >= 4) || equipos[0]);
    const visitaKey = equipos[1] ? (equipos[1].split(" ").find(w => w.length >= 4) || equipos[1]) : "";
    for (const o of opciones) {
      const lbl = normalizarTexto_(o.label || "");
      if (mNorm.includes(localKey) && (lbl === "1" || lbl.includes(localKey))) return Number(o.cuota) || null;
      if (visitaKey && mNorm.includes(visitaKey) && (lbl === "2" || lbl.includes(visitaKey))) return Number(o.cuota) || null;
    }
  }
  return null;
}

// ----------------------------------------------------------------------------
// MÓDULO 2: WEBHOOK TELEGRAM (BOTONES INLINE + /banca /activos /saldo /clv)
// ----------------------------------------------------------------------------
function procesarWebhookFase8_(e) {
  if (!e || !e.postData || !e.postData.contents) return false;
  const update = JSON.parse(e.postData.contents);
  const cfg = obtenerConfigFase8_();
  if (!cfg.CHAT_ID) return false;

  // A. Clic en botón inline (✅ 1.0u / 🟡 0.5u / ❌ Descartar)
  if (update.callback_query) {
    const cb = update.callback_query;
    const chatId = String(cb.message && cb.message.chat ? cb.message.chat.id : "");
    if (chatId !== cfg.CHAT_ID) return true;

    manejarBotonBoletoFase8_(cb);
    return true;
  }

  // B. Comandos escritos en @SaluNet_bot
  if (update.message && update.message.text) {
    const chatId = String(update.message.chat.id);
    if (chatId !== cfg.CHAT_ID) return true;

    const texto = String(update.message.text || "").trim();
    if (/^\/banca\b/i.test(texto)) {
      responderEstadoBancaFase8_();
      return true;
    }
    if (/^\/activos\b/i.test(texto)) {
      responderBoletosActivosFase8_();
      return true;
    }
    if (/^\/clv\b/i.test(texto)) {
      const res = capturarCuotasCierreCLV();
      enviarTelegramFase8_(`🎯 <b>Barrido CLV completado:</b> ${res.actualizados} boleto(s) actualizado(s) con <code>Cuota_Cierre</code>.`);
      return true;
    }
    const matchSaldo = texto.match(/^\/saldo(?:@\w+)?\s+([\d.,]+)/i);
    if (matchSaldo) {
      const saldoReal = parseFloat(matchSaldo[1].replace(/\./g, "").replace(",", "."));
      reconciliarSaldoDesdeTelegram_(saldoReal);
      return true;
    }
  }
  return false;
}

function manejarBotonBoletoFase8_(cb) {
  const partes = String(cb.data || "").split("|");
  const accion = partes[0];
  const factorUnidad = parseFloat(partes[1] || "0");
  const filaIA = parseInt(partes[2] || "0", 10);

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hojaIA = ss.getSheetByName("Boletos_IA_24h");
  if (!hojaIA || isNaN(filaIA) || filaIA < 8 || filaIA > hojaIA.getLastRow()) {
    responderCallbackFase8_(cb.id, "Fila no válida.");
    return;
  }

  const row = hojaIA.getRange(filaIA, 1, 1, 12).getValues()[0];
  const tipo = String(row[1] || "Simple");
  const horaCot = String(row[2] || "");
  const liga = String(row[3] || "Otras");
  const partido = String(row[4] || "");
  const seleccion = String(row[5] || "");
  const cuota = Number(row[6]) || 0;
  const decisionActual = String(row[11] || "");

  if (!partido || /^(Enviado a Auditados|Aprobado Betano|Descartar)/i.test(decisionActual)) {
    responderCallbackFase8_(cb.id, "Este boleto ya fue procesado.");
    return;
  }

  const textoOriginalSeguro = escF8_(cb.message && cb.message.text ? cb.message.text : partido);

  if (accion === "PG_DROP") {
    const lock = LockService.getScriptLock();
    if (lock.tryLock(10000)) {
      try {
        hojaIA.getRange(filaIA, 8).setValue(0);
        hojaIA.getRange(filaIA, 12).setValue("Descartar");
        SpreadsheetApp.flush();
      } finally {
        lock.releaseLock();
      }
    }
    responderCallbackFase8_(cb.id, "Boleto descartado.");
    editarMensajeFase8_(cb.message.message_id, `${textoOriginalSeguro}\n\n❌ <b>DESCARTADO</b> (sin riesgo asignado)`);
    return;
  }

  if (accion === "PG_PLAY") {
    let banca;
    try {
      banca = leerResumenBancaFase8_(ss);
    } catch (err) {
      responderCallbackFase8_(cb.id, "Error leyendo banca.");
      enviarTelegramFase8_(`🚨 <b>ERROR CRÍTICO DE BANCA:</b>\n${escF8_(err.message)}`);
      return;
    }

    const stake = factorUnidad >= 1 ? banca.unidad1u : (factorUnidad >= 0.5 ? banca.unidad05u : banca.unidad025u);
    const veredicto = `Aprobado desde Telegram Fase 8 [${tipo} ${horaCot} COT • ${factorUnidad}u]`;

    // Delega LockService, Stop-Loss -15%, NHL whitelist, Premier Under 2.5 y 17 cols a Code.gs v4
    const res = registrarBoletoConLock_({
      liga: normalizarLigaFase8_(liga),
      partido: partido,
      mercado: seleccion,
      cuota: cuota,
      stake: stake,
      origen: "PickGenius (Betano)",
      casa: "Betano",
      veredicto: veredicto
    });

    if (!res.ok) {
      responderCallbackFase8_(cb.id, "Bloqueado por reglas v4.");
      enviarTelegramFase8_(res.mensaje);
      return;
    }

    hojaIA.getRange(filaIA, 8).setValue(stake);
    hojaIA.getRange(filaIA, 12).setValue("Enviado a Auditados");
    SpreadsheetApp.flush();

    const cupoRestante = Math.max(0, banca.techo20 - (banca.stakeActivo + stake));
    responderCallbackFase8_(cb.id, `Registrado: $${stake.toLocaleString("es-CO")} COP`);
    editarMensajeFase8_(
      cb.message.message_id,
      `${textoOriginalSeguro}\n\n✅ <b>APROBADO (${factorUnidad}u = $${stake.toLocaleString("es-CO")} COP)</b>\n` +
      `📌 Cargado en <b>Boletos_Auditados</b> (fila ${res.fila})\n` +
      `🛡️ Cupo libre techo 20%: <b>$${cupoRestante.toLocaleString("es-CO")} COP</b>`
    );
  }
}

function responderEstadoBancaFase8_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let b;
  try {
    b = leerResumenBancaFase8_(ss);
  } catch (err) {
    enviarTelegramFase8_(`🚨 <b>ERROR CRÍTICO DE BANCA:</b>\n${escF8_(err.message)}`);
    return;
  }

  const cupoLibre = Math.max(0, b.techo20 - b.stakeActivo);
  const saldoLibre = Math.round(b.bancaTotal - b.stakeActivo);
  const semaforo = b.stopLossActivo ? "🔴 STOP-LOSS ACTIVO (-15%)" : "🟢 OPERATIVO";

  const msg =
    `🏦 <b>PickGenius v4 — Estado Banca 40 / 60</b>\n\n` +
    `🚦 <b>Estado:</b> ${semaforo}\n` +
    `💰 <b>Patrimonio Total:</b> $${Math.round(b.bancaTotal).toLocaleString("es-CO")} COP\n` +
    `🔒 <b>Bóveda Blindada (40%):</b> $${Math.round(b.boveda40).toLocaleString("es-CO")} COP\n` +
    `⚡ <b>Rotación Activa (60%):</b> $${Math.round(b.rotacion60).toLocaleString("es-CO")} COP\n` +
    `📉 <b>Drawdown vs. Pico:</b> ${escF8_(b.drawdownTxt)}\n\n` +
    `🎯 <b>Unidades hoy:</b> 1.0u = $${b.unidad1u.toLocaleString("es-CO")} | 0.5u = $${b.unidad05u.toLocaleString("es-CO")} | 0.25u = $${b.unidad025u.toLocaleString("es-CO")}\n` +
    `🔥 <b>En Juego (${b.boletosAbiertos} boletos):</b> $${b.stakeActivo.toLocaleString("es-CO")} COP\n` +
    `🛡️ <b>Cupo Libre Techo 20%:</b> $${cupoLibre.toLocaleString("es-CO")} de $${b.techo20.toLocaleString("es-CO")} COP\n` +
    `💵 <b>Saldo Libre Betano:</b> $${saldoLibre.toLocaleString("es-CO")} COP`;
  enviarTelegramFase8_(msg);
}

function responderBoletosActivosFase8_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const nombreHoja = (typeof CONFIG !== "undefined" && CONFIG.HOJA_BOLETOS) ? CONFIG.HOJA_BOLETOS : "Boletos_Auditados";
  const hoja = ss.getSheetByName(nombreHoja);
  if (!hoja || hoja.getLastRow() < 2) {
    enviarTelegramFase8_("📋 <b>Boletos Activos (0)</b>\n\n<i>0 boletos pendientes en este momento.</i>");
    return;
  }

  const datos = hoja.getRange(2, 1, hoja.getLastRow() - 1, 15).getValues();
  const activos = [];
  let sumaStake = 0;

  for (let i = 0; i < datos.length; i++) {
    if (!/^Pendiente$/i.test(String(datos[i][6] || "").trim())) continue;
    const fila = i + 2;
    const cuota = Number(String(datos[i][4] || "0").replace(",", "."));
    const stake = Number(datos[i][5]) || 0;
    const cierre = datos[i][13] ? ` | Cierre: ${Number(datos[i][13]).toFixed(2)}` : "";
    sumaStake += stake;
    activos.push(
      `• <b>[#${fila}] ${escF8_(datos[i][2])}</b>\n` +
      `  🎯 ${escF8_(datos[i][3])} @ <b>${cuota.toFixed(2)}</b> | $${stake.toLocaleString("es-CO")} COP${cierre}`
    );
  }

  const cuerpo = activos.length > 0
    ? `${activos.join("\n\n")}\n\n📱 <i>Usa</i> <code>/pendientes</code> <i>o</i> <code>/cerrar Fila | Ganado</code> <i>para liquidar.</i>`
    : "<i>0 boletos pendientes en este momento.</i>";
  enviarTelegramFase8_(`📋 <b>Boletos Activos (${activos.length}) — $${sumaStake.toLocaleString("es-CO")} COP</b>\n\n${cuerpo}`);
}

function reconciliarSaldoDesdeTelegram_(saldoReal) {
  if (isNaN(saldoReal) || saldoReal <= 0) {
    enviarTelegramFase8_("❌ Usa el formato: <code>/saldo 225720</code>");
    return;
  }

  const lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    enviarTelegramFase8_("⏳ Sistema ocupado. Reintenta <code>/saldo</code> en 5 segundos.");
    return;
  }

  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const hoja = ss.getSheetByName(CONFIG.HOJA_BANCA);
    if (!hoja) return;

    const b = leerResumenBancaFase8_(ss);
    const diff = Math.round((saldoReal - b.bancaTotal) * 100) / 100;
    if (Math.abs(diff) < 1) {
      enviarTelegramFase8_(`✅ Tu banca ya está cuadrada al peso exacto en <b>$${Math.round(b.bancaTotal).toLocaleString("es-CO")} COP</b>.`);
      return;
    }

    const valores = hoja.getRange("A1:E70").getValues();
    let filaHeaderMov = -1;
    let filaUltMov = -1;
    let filaAjusteResumen = -1;

    for (let i = 0; i < valores.length; i++) {
      const colA = String(valores[i][0] || "").trim();
      if (/Ajustes T[eé]cnicos de Conciliaci[oó]n/i.test(colA)) filaAjusteResumen = i + 1;
      if (colA === "Fecha" && String(valores[i][1] || "").trim() === "Concepto") {
        filaHeaderMov = i + 1;
        continue;
      }
      if (filaHeaderMov > 0) {
        if (/^M[eé]trica/i.test(colA) || colA === "") {
          filaUltMov = i;
          break;
        }
        filaUltMov = i + 1;
      }
    }

    const hoyStr = Utilities.formatDate(new Date(), "America/Bogota", "yyyy-MM-dd");
    if (filaUltMov > filaHeaderMov) {
      hoja.insertRowAfter(filaUltMov);
      hoja.getRange(filaUltMov + 1, 1, 1, 5).setValues([[
        hoyStr,
        "Ajuste de reconciliación saldo real Betano (Telegram)",
        "Ajuste",
        diff,
        `Cuadre rápido /saldo desde Telegram — Saldo real $${Math.round(saldoReal).toLocaleString("es-CO")} COP`
      ]]);
    }

    if (filaAjusteResumen > 0 && !hoja.getRange(filaAjusteResumen, 2).getFormula()) {
      const actual = Number(hoja.getRange(filaAjusteResumen, 2).getValue()) || 0;
      hoja.getRange(filaAjusteResumen, 2).setValue(Math.round((actual + diff) * 100) / 100);
    }

    SpreadsheetApp.flush();
    const nuevo = leerResumenBancaFase8_(ss);
    enviarTelegramFase8_(
      `✅ <b>Conciliación /saldo Aplicada</b>\n` +
      `• Ajuste registrado: <b>${diff >= 0 ? "+" : ""}$${diff.toLocaleString("es-CO")} COP</b>\n` +
      `• Nuevo Patrimonio Total: <b>$${Math.round(nuevo.bancaTotal).toLocaleString("es-CO")} COP</b>\n` +
      `• Unidades: <b>1.0u = $${nuevo.unidad1u.toLocaleString("es-CO")}</b> | <b>0.5u = $${nuevo.unidad05u.toLocaleString("es-CO")}</b>`
    );
  } catch (err) {
    if (typeof registrarLog_ === "function") registrarLog_("ReconciliarSaldo", err.message);
    enviarTelegramFase8_(`🚨 <b>Error en /saldo:</b> ${escF8_(err.message)}`);
  } finally {
    lock.releaseLock();
  }
}

// ----------------------------------------------------------------------------
// MÓDULO 3: LECTOR DINÁMICO DE MATRIZ_EDGE PARA EL PROMPT DE GEMINI
// ----------------------------------------------------------------------------
function leerReglasMatrizEdge_(ss) {
  const hoja = ss.getSheetByName("Matriz_Edge");
  if (!hoja) return "";
  const datos = hoja.getRange("A1:I60").getValues();
  const positivas = [];
  const fugas = [];

  for (let i = 0; i < datos.length; i++) {
    const nombre = String(datos[i][0] || "").trim();
    const diag = String(datos[i][8] || "").trim();
    const roi = datos[i][7];
    if (!nombre || !diag) continue;
    const roiTxt = typeof roi === "number" ? `${(roi * 100).toFixed(1)}%` : String(roi);

    if (/EDGE POSITIVO/i.test(diag)) positivas.push(`${nombre} (${roiTxt})`);
    if (/FUGA DE CAPITAL/i.test(diag)) fugas.push(`${nombre} (${roiTxt})`);
  }

  return (
    `\n- REGLAS EN VIVO DE MATRIZ_EDGE DEL USUARIO:\n` +
    `  * PRIORIZAR (Edge Positivo): ${positivas.join(", ") || "Tiros de Esquina, Remates Totales Tier-1, NBA Rebotes"}.\n` +
    `  * LIMITAR (Fuga de Capital): ${fugas.join(", ") || "LaLiga (0.25u), Curazao (0.25u), NHL (0.5u whitelist)"}.\n`
  );
}

// ----------------------------------------------------------------------------
// UTILIDADES DE BANCA ESTRICTA (SIN FALLBACKS), TELEGRAM E INSTALADORES
// ----------------------------------------------------------------------------
function leerResumenBancaFase8_(ss) {
  // Delega lectura estricta a Code.gs v4 (lanza error si falla Banca_40_60)
  const payload = construirPayloadPanel_();
  const b = payload.banca;
  const u1 = Math.round(b.unidad1u);

  let drawdownTxt = "0,0%";
  const hoja = ss.getSheetByName(CONFIG.HOJA_BANCA);
  if (hoja) {
    const datos = hoja.getRange("A1:B70").getValues();
    for (let i = 0; i < datos.length; i++) {
      if (/Drawdown Actual vs\. Pico/i.test(String(datos[i][0] || ""))) {
        drawdownTxt = typeof datos[i][1] === "number"
          ? `${(datos[i][1] * 100).toFixed(1)}%`
          : String(datos[i][1] || "0,0%");
        break;
      }
    }
  }

  return {
    bancaTotal: b.bancaTotal,
    boveda40: b.boveda40,
    rotacion60: b.rotacion60,
    techo20: payload.exposicion.techo20,
    stopLoss: Math.abs(payload.riesgo.limiteStopLossCop),
    stopLossActivo: payload.riesgo.stopLossActivo,
    stakeActivo: payload.exposicion.stakeActivo,
    boletosAbiertos: payload.exposicion.boletosAbiertos,
    unidad1u: u1,
    unidad05u: Math.floor(u1 / 2),
    unidad025u: Math.round(u1 * 0.25),
    drawdownTxt: drawdownTxt,
    netoHoy: payload.riesgo.pnlHoy
  };
}

function normalizarLigaFase8_(liga) {
  if (/betplay/i.test(liga)) return "Liga BetPlay";
  if (/champions/i.test(liga)) return "UEFA Champions League";
  if (/nba/i.test(liga)) return "NBA";
  if (/nhl/i.test(liga)) return "NHL";
  if (/liga mx/i.test(liga)) return "Liga MX";
  if (/premier/i.test(liga)) return "Premier League";
  if (/la\s*liga/i.test(liga)) return "LaLiga";
  if (/atp|wta|itf|tenis|trnava|fort worth|singapore/i.test(liga)) return "Tenis";
  return liga || "Otras";
}

function escF8_(s) {
  return (typeof escapeHtml_ === "function")
    ? escapeHtml_(s)
    : String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function enviarTelegramFase8_(textoHtml, replyMarkup) {
  const cfg = obtenerConfigFase8_();
  if (!cfg.BOT_TOKEN || !cfg.CHAT_ID) return;
  const payload = { chat_id: cfg.CHAT_ID, text: textoHtml, parse_mode: "HTML" };
  if (replyMarkup) payload.reply_markup = replyMarkup;

  const resp = UrlFetchApp.fetch(`https://api.telegram.org/bot${cfg.BOT_TOKEN}/sendMessage`, {
    method: "post", contentType: "application/json",
    payload: JSON.stringify(payload), muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === "function") {
    registrarLog_("Fase8_TG_Send", `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function responderCallbackFase8_(callbackId, texto) {
  const cfg = obtenerConfigFase8_();
  if (!cfg.BOT_TOKEN || !callbackId) return;
  const resp = UrlFetchApp.fetch(`https://api.telegram.org/bot${cfg.BOT_TOKEN}/answerCallbackQuery`, {
    method: "post", contentType: "application/json",
    payload: JSON.stringify({ callback_query_id: callbackId, text: String(texto || "").substring(0, 190) }),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === "function") {
    registrarLog_("Fase8_TG_Callback", `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function editarMensajeFase8_(messageId, nuevoTextoHtml) {
  const cfg = obtenerConfigFase8_();
  if (!cfg.BOT_TOKEN || !cfg.CHAT_ID || !messageId) return;
  const resp = UrlFetchApp.fetch(`https://api.telegram.org/bot${cfg.BOT_TOKEN}/editMessageText`, {
    method: "post", contentType: "application/json",
    payload: JSON.stringify({
      chat_id: cfg.CHAT_ID, message_id: messageId,
      text: nuevoTextoHtml, parse_mode: "HTML"
    }),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === "function") {
    registrarLog_("Fase8_TG_Edit", `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function configurarWebhookFase8() {
  if (typeof activarWebhookTelegram === "function") {
    activarWebhookTelegram();
    return;
  }
  const cfg = obtenerConfigFase8_();
  const webAppUrl = ScriptApp.getService().getUrl();
  if (!cfg.BOT_TOKEN || !webAppUrl) {
    Logger.log("Configura TELEGRAM_BOT_TOKEN e implementa el proyecto como Aplicación Web.");
    return;
  }
  const res = UrlFetchApp.fetch(`https://api.telegram.org/bot${cfg.BOT_TOKEN}/setWebhook`, {
    method: "post", contentType: "application/json",
    payload: JSON.stringify({ url: webAppUrl }), muteHttpExceptions: true
  });
  Logger.log("Webhook Fase 8: " + res.getContentText());
}

function instalarActivadoresFase8() {
  const triggers = ScriptApp.getProjectTriggers();
  const yaExiste = triggers.some(t => t.getHandlerFunction() === "capturarCuotasCierreCLV");
  if (!yaExiste) {
    ScriptApp.newTrigger("capturarCuotasCierreCLV").timeBased().everyMinutes(15).create();
    Logger.log("Activador CLV% cada 15 minutos creado.");
  } else {
    Logger.log("El activador CLV% ya existía.");
  }
}

/**
 * Separa los boletos en estado "Pendiente" entre:
 * - vigentesHoyManana: juegan en las próximas 36 horas (sí cuentan para el tope diario)
 * - futurosLejanos: juegan después (24 dic, 31 dic, etc.; NO bloquean picks de hoy)
 */
function calcularExposicionPorFecha_(sheetBets) {
  const data = sheetBets.getDataRange().getValues();
  if (data.length < 2) return { exposicionHoy: 0, exposicionFutura: 0, countHoy: 0, countFutura: 0 };

  const headers = data[0].map(h => String(h).trim().toLowerCase());
  const idxEstado = headers.indexOf('estado');
  const idxStake = headers.indexOf('stake');
  const idxFecha = headers.findIndex(h => h.includes('fecha') || h.includes('partido') || h.includes('evento'));

  const ahora = new Date();
  const limiteManana = new Date(ahora.getTime() + (36 * 60 * 60 * 1000)); // +36h desde hoy

  let exposicionHoy = 0;
  let exposicionFutura = 0;
  let countHoy = 0;
  let countFutura = 0;

  for (let i = 1; i < data.length; i++) {
    const row = data[i];
    const estado = idxEstado >= 0 ? String(row[idxEstado]).trim().toLowerCase() : '';
    if (estado !== 'pendiente') continue;

    const stake = idxStake >= 0 ? (Number(row[idxStake]) || 0) : 0;
    const fechaRaw = idxFecha >= 0 ? row[idxFecha] : null;
    const fechaEvento = fechaRaw instanceof Date ? fechaRaw : new Date(fechaRaw);

    if (!isNaN(fechaEvento.getTime()) && fechaEvento > limiteManana) {
      exposicionFutura += stake;
      countFutura++;
    } else {
      exposicionHoy += stake;
      countHoy++;
    }
  }

  return { exposicionHoy, exposicionFutura, countHoy, countFutura };
}
