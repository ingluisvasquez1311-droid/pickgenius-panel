/**
 * ============================================================================
 * PICKGENIUS FASE 8 (v4.0) — AGENTE LIQUIDADOR TRIPLE ENDPOINT
 * Archivo: AgenteLiquidador.gs
 *
 * - Lee marcadores.json desde GitHub Pages (ESPN + LiveScore + 365Scores).
 * - Filtra marcadores relevantes para cada boleto Pendiente (incl. ligas menores).
 * - Usa GEMINI_API_KEY estrictamente desde ScriptProperties (sin clave quemada).
 * - Aplica LockService y re-verifica estado "Pendiente" antes de liquidar.
 * - Normaliza "Reembolso" -> "Nulo" para alinear con REGLAS_MAESTRAS.
 * - Notifica vía enviarTelegram_() (HTML seguro) y registra fallos en Logs_Errores.
 * - Fase 10: Verificación estricta de marcador en fuente (verificarMarcadorEnFuente_)
 *   con caché de 6 horas y aviso de boletos no verificados.
 * ============================================================================
 */

function ejecutarLiquidadorAutomatico() {
  const URL_MARCADORES = "https://ingluisvasquez1311-droid.github.io/pickgenius-panel/marcadores.json?t=" + Date.now();
  const props = PropertiesService.getScriptProperties();
  const GEMINI_KEY = String(props.getProperty("GEMINI_API_KEY") || "").trim();
  const GEMINI_MODEL = String(props.getProperty("GEMINI_MODEL") || "gemini-3.5-flash-lite").trim();

  if (!GEMINI_KEY) {
    if (typeof registrarLog_ === "function") {
      registrarLog_("AgenteLiquidador_Config", "Falta ScriptProperty GEMINI_API_KEY. Liquidación detenida.");
    }
    return { ok: false, error: "Falta GEMINI_API_KEY", pendientes: 0, liquidados: 0 };
  }

  const resp = UrlFetchApp.fetch(URL_MARCADORES, { muteHttpExceptions: true });
  if (resp.getResponseCode() !== 200) {
    const errMsg = "Error leyendo marcadores.json: HTTP " + resp.getResponseCode();
    if (typeof registrarLog_ === "function") registrarLog_("AgenteLiquidador_Fetch", errMsg);
    else Logger.log(errMsg);
    return { ok: false, pendientes: 0, liquidados: 0 };
  }

  let data;
  try {
    data = JSON.parse(resp.getContentText());
  } catch (e) {
    if (typeof registrarLog_ === "function") registrarLog_("AgenteLiquidador_JSON", e.message);
    return { ok: false, pendientes: 0, liquidados: 0 };
  }

  const partidosJson = Array.isArray(data.partidos) ? data.partidos : [];
  const boxscoresNba = Array.isArray(data.boxscores_nba) ? data.boxscores_nba : [];

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const nombreHoja = (typeof CONFIG !== "undefined" && CONFIG.HOJA_BOLETOS) ? CONFIG.HOJA_BOLETOS : "Boletos_Auditados";
  const hoja = ss.getSheetByName(nombreHoja);
  if (!hoja || hoja.getLastRow() < 2) {
    return { ok: true, pendientes: 0, liquidados: 0 };
  }

  // Limpiar celdas sueltas con formato residual en Rotacion_24h (columnas I:J)
  limpiarFormatoResidualRotacion_(ss);

  const ultimaFila = hoja.getLastRow();
  const datos = hoja.getRange(2, 1, ultimaFila - 1, 12).getValues();
  const pendientes = [];

  for (let i = 0; i < datos.length; i++) {
    const estado = String(datos[i][6] || "").trim();
    const partido = String(datos[i][2] || "").trim();
    const mercado = String(datos[i][3] || "").trim();
    if (!partido || !/^Pendiente$/i.test(estado)) continue;

    // Excluir mercados que requieren stats individuales de equipo no publicadas en marcadores.json
    if (/(c[oó]rners?|tiros?\s+de\s+esquina|remates?\s+totales|tiros?\s+totales)/i.test(mercado)) {
      continue;
    }

    pendientes.push({
      fila: i + 2,
      fecha: datos[i][0],
      partido: partido,
      mercado: mercado,
      cuota: Number(String(datos[i][4] || "0").replace(",", ".")) || 0,
      stake: Number(datos[i][5]) || 0,
      liga: String(datos[i][11] || "").trim()
    });
  }

  if (pendientes.length === 0) {
    SpreadsheetApp.flush();
    return { ok: true, pendientes: 0, liquidados: 0 };
  }

  // Seleccionar líneas relevantes de marcadores.json para no truncar ligas menores
  const marcadoresRelevantes = filtrarMarcadoresParaPendientes_(partidosJson, pendientes);
  if (marcadoresRelevantes.length === 0) {
    Logger.log("Sin coincidencias todavía en marcadores.json para los " + pendientes.length + " pendientes.");
    return { ok: true, pendientes: pendientes.length, liquidados: 0 };
  }

  const veredictos = evaluarPendientesConGemini_(
    pendientes,
    marcadoresRelevantes,
    boxscoresNba,
    GEMINI_KEY,
    GEMINI_MODEL
  );

  if (veredictos.length === 0) {
    return { ok: true, pendientes: pendientes.length, liquidados: 0 };
  }

  let liquidados = 0;
  const resumenTelegram = [];
  const noVerificados = [];

  // Escritura protegida con LockService + re-verificación de estado Pendiente
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) {
    if (typeof registrarLog_ === "function") {
      registrarLog_("AgenteLiquidador_Lock", "No se pudo obtener LockService para liquidar.");
    }
    return { ok: false, pendientes: pendientes.length, liquidados: 0 };
  }

  try {
    for (const v of veredictos) {
      const item = pendientes.find(p => p.fila === Number(v.fila));
      if (!item || item.fila < 2 || item.fila > hoja.getLastRow()) continue;

      const resEstado = String(v.estado || "").trim();
      if (!/^(Ganado|Perdido|Reembolso|Nulo)$/i.test(resEstado)) continue;

      // Re-verificar que siga Pendiente (evita pisar cierres manuales concurrentes)
      const estadoActual = String(hoja.getRange(item.fila, 7).getValue() || "").trim();
      if (!/^Pendiente$/i.test(estadoActual)) continue;

      if (!verificarMarcadorEnFuente_(v.detalle, item.partido, marcadoresRelevantes)) {
        const cache = CacheService.getScriptCache();
        const kNv = "liq_nv_" + item.fila + "_" + resEstado;
        if (!cache.get(kNv)) {
          cache.put(kNv, "1", 21600);
          noVerificados.push(
            `• Fila ${item.fila}: ${escLiqHtml_(item.partido)} → la IA propuso <b>${escLiqHtml_(resEstado)}</b> ` +
            `pero el marcador no se pudo verificar en la fuente. Ciérralo a mano.`
          );
        }
        continue;
      }

      // Alinear con REGLAS_MAESTRAS: "Reembolso" -> "Nulo"
      let estadoFinal = resEstado.charAt(0).toUpperCase() + resEstado.slice(1).toLowerCase();
      if (estadoFinal === "Reembolso") estadoFinal = "Nulo";

      let retorno = 0;
      if (estadoFinal === "Ganado") {
        retorno = Math.round(item.stake * item.cuota);
      } else if (estadoFinal === "Nulo") {
        retorno = Math.round(item.stake);
      }
      const gananciaNeta = retorno - Math.round(item.stake);

      const veredictoPrevio = String(hoja.getRange(item.fila, 10).getValue() || "").trim();
      const notaDetalle = String(v.detalle || "").trim();
      const nuevoVeredicto = veredictoPrevio
        ? `${veredictoPrevio} | ${notaDetalle}`
        : notaDetalle;

      hoja.getRange(item.fila, 7, 1, 4).setValues([[
        estadoFinal,
        retorno,
        gananciaNeta,
        nuevoVeredicto
      ]]);

      liquidados++;
      const icono = estadoFinal === "Ganado" ? "✅" : (estadoFinal === "Nulo" ? "♻️" : "❌");
      const signo = gananciaNeta >= 0 ? "+" : "";
      resumenTelegram.push(
        `${icono} <b>${escLiqHtml_(item.partido)}</b> (Fila ${item.fila})\n` +
        `   • Mercado: ${escLiqHtml_(item.mercado)} @ <code>${item.cuota}</code>\n` +
        `   • Resultado: <b>${estadoFinal}</b> (${signo}$${gananciaNeta.toLocaleString("es-CO")} COP)\n` +
        `   • <i>${escLiqHtml_(notaDetalle)}</i>`
      );
    }

    if (liquidados > 0 && typeof sincronizarCalibracionConAuditados_ === "function") {
      try {
        sincronizarCalibracionConAuditados_(ss);
      } catch (e) {
        if (typeof registrarLog_ === "function") registrarLog_("AgenteLiquidador_Calib", e.message);
      }
    }

    SpreadsheetApp.flush();
  } finally {
    lock.releaseLock();
  }

  if (resumenTelegram.length > 0) {
    const msg =
      `🤖 <b>PickGenius Liquidador Automático (Triple Fuente)</b>\n` +
      `Se cerraron <b>${liquidados}</b> boleto(s) verificados en ESPN / LiveScore / 365Scores:\n\n` +
      resumenTelegram.join("\n\n");
    enviarNotificacionLiquidador_(msg);
  }

  if (noVerificados.length > 0) {
    enviarNotificacionLiquidador_(
      `⚠️ <b>Liquidador: ${noVerificados.length} boleto(s) sin verificar</b>\n\n` + noVerificados.join("\n")
    );
  }

  return { ok: true, pendientes: pendientes.length, liquidados: liquidados };
}

function verificarMarcadorEnFuente_(detalle, partido, marcadores) {
  const pares = [];
  const re = /(\d{1,3})\s*[-–]\s*(\d{1,3})/g;
  let m;
  while ((m = re.exec(String(detalle || ""))) !== null) pares.push([m[1], m[2]]);
  if (pares.length === 0) return false;

  const patas = String(partido || "").split("+").map(s => s.trim()).filter(Boolean);
  const verificaPata = (pata) => {
    const equipos = pata.split(/\s+(?:vs\.?|-)\s+/).map(e => normalizarTextoLiq_(e)).filter(Boolean);
    if (equipos.length < 2) return false;
    const palabrasPorEquipo = equipos.map(e => e.split(/[^a-z0-9]+/).filter(w => w.length >= 3));
    if (palabrasPorEquipo.some(ws => ws.length === 0)) return false;

    return marcadores.some(linea => {
      if (!/Terminado:\s*SI/i.test(linea)) return false;
      const mLin = String(linea).match(/Marcador:\s*(\d{1,3})\s*[-–]\s*(\d{1,3})/i);
      if (!mLin) return false;
      const coincide = pares.some(p =>
        (p[0] === mLin[1] && p[1] === mLin[2]) || (p[0] === mLin[2] && p[1] === mLin[1]));
      if (!coincide) return false;
      const n = normalizarTextoLiq_(linea);
      return palabrasPorEquipo.every(ws => ws.some(w => n.includes(w)));
    });
  };
  return patas.every(verificaPata);
}

function filtrarMarcadoresParaPendientes_(partidosJson, pendientes) {
  const tokensBusqueda = new Set();
  const stop = new Set([
    "club", "deportivo", "atletico", "real", "sporting", "inter",
    "fc", "cf", "cd", "ac", "sc", "ca", "cs", "sd", "ud",
    "femenil", "femenino", "women", "vs", "basquetebol", "clube"
  ]);

  for (const p of pendientes) {
    const norm = normalizarTextoLiq_(p.partido);
    const palabras = norm.split(/[^a-z0-9]+/).filter(w => w.length >= 4 && !stop.has(w));
    palabras.forEach(w => tokensBusqueda.add(w));
  }

  if (tokensBusqueda.size === 0) return partidosJson.slice(0, 120);

  const coincidencias = [];
  for (const linea of partidosJson) {
    const normLinea = normalizarTextoLiq_(linea);
    for (const tok of tokensBusqueda) {
      if (normLinea.includes(tok)) {
        coincidencias.push(linea);
        break;
      }
    }
  }
  return coincidencias.slice(0, 180);
}

function evaluarPendientesConGemini_(pendientes, marcadoresRelevantes, boxscoresNba, apiKey, model) {
  const payloadPendientes = pendientes.map(p => ({
    fila: p.fila,
    partido: p.partido,
    mercado: p.mercado,
    liga: p.liga
  }));

  const prompt =
    "Eres el auditor oficial de resultados de PickGenius. Cruza cada boleto pendiente contra la lista de marcadores verificados (ESPN, LiveScore, 365Scores) y Box Scores NBA:\n" +
    "REGLAS ESTRICTAS:\n" +
    "1. SOLO liquida un boleto si el partido aparece en los marcadores verificados Y dice explícitamente 'Terminado: SI'. Si dice 'Terminado: NO' o no aparece, NO lo incluyas en el JSON.\n" +
    "2. Reconoce variantes de nombres en ligas menores: ej. 'Guadalajara Chivas (F) vs. CF Monterrey (F)' coincide con 'Guadalajara Femenil vs Monterrey Femenil' o 'Chivas Guadalajara (W) vs Monterrey (W)'; 'Sasikumar Mukund vs. Chan' coincide con 'Mukund S. vs Oh C.' o 'Sasikumar Mukund vs Chan-Yeong Oh'; 'Quimsa vs. Franca Basquetebol Clube' coincide con 'Quimsa vs Franca'.\n" +
    "3. En Combinadas 2x (separadas por '+'): TODAS las patas deben estar terminadas; si una falla, el boleto es 'Perdido'.\n" +
    "4. En NHL 'Tiempo Reg': evalúa el marcador de 60 minutos si aparece 'Tiempo Reg (60m): X - Y'.\n" +
    "5. Usa SOLO los estados 'Ganado', 'Perdido' o 'Nulo'. Devuelve ÚNICAMENTE un JSON válido:\n" +
    '{"liquidaciones":[{"fila":12,"estado":"Ganado","detalle":"[Auto-365Scores] Equipo A 3 - 1 Equipo B (Finalizado, +2.5 goles acertado)"}]}' +
    "\n\nBoletos pendientes:\n" + JSON.stringify(payloadPendientes) +
    "\n\nMarcadores verificados relevantes:\n" + marcadoresRelevantes.join("\n") +
    (boxscoresNba.length > 0 ? "\n\nBox Scores NBA:\n" + boxscoresNba.slice(0, 15).join("\n") : "");

  const url = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${apiKey}`;
  const res = UrlFetchApp.fetch(url, {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify({
      contents: [{ parts: [{ text: prompt }] }],
      generationConfig: { responseMimeType: "application/json", temperature: 0.1 }
    }),
    muteHttpExceptions: true
  });

  if (res.getResponseCode() !== 200) {
    if (typeof registrarLog_ === "function") {
      registrarLog_("AgenteLiquidador_GeminiHTTP", `HTTP ${res.getResponseCode()}: ${res.getContentText().substring(0, 400)}`);
    }
    return [];
  }

  try {
    const body = JSON.parse(res.getContentText());
    const raw = body.candidates?.[0]?.content?.parts?.map(p => p.text || "").join("") || "";
    const match = raw.match(/\{[\s\S]*\}/);
    const parsed = match ? JSON.parse(match[0]) : null;
    return (parsed && Array.isArray(parsed.liquidaciones)) ? parsed.liquidaciones : [];
  } catch (e) {
    if (typeof registrarLog_ === "function") {
      registrarLog_("AgenteLiquidador_GeminiParse", e.message);
    }
    return [];
  }
}

function limpiarFormatoResidualRotacion_(ss) {
  const hojaRot = ss.getSheetByName("Rotacion_24h");
  if (!hojaRot) return;
  try {
    hojaRot.getRange("I8:J50").clearFormat().clearContent();
    const celdaFecha = hojaRot.getRange("A5");
    if (!celdaFecha.getFormula() && !celdaFecha.getValue()) {
      celdaFecha.setFormula("=TODAY()");
      celdaFecha.setNumberFormat("dd/MM/yyyy");
    }
  } catch (e) {
    Logger.log("Aviso limpiando formato residual en Rotacion_24h: " + e.message);
  }
}

function normalizarTextoLiq_(txt) {
  return String(txt || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function enviarNotificacionLiquidador_(textoHtml) {
  if (typeof enviarTelegram_ === "function") {
    enviarTelegram_(textoHtml);
    return;
  }
  if (typeof enviarTelegramFase8_ === "function") {
    enviarTelegramFase8_(textoHtml, null);
    return;
  }
  const token = (typeof getTelegramToken_ === "function") ? getTelegramToken_() : "";
  const chatId = (typeof getTelegramChatIdObligatorio_ === "function") ? getTelegramChatIdObligatorio_() : "";
  if (!token || !chatId) return;

  const resp = UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify({ chat_id: String(chatId), text: textoHtml, parse_mode: "HTML" }),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === "function") {
    registrarLog_("AgenteLiquidador_TG", `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function escLiqHtml_(s) {
  return (typeof escapeHtml_ === "function")
    ? escapeHtml_(s)
    : String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
