/**
 * ============================================================================
 * PICKGENIUS FASE 10 (v6.0 - BETANO CO REAL) — MOTOR UNIFICADO 24H
 * Archivo: SincronizadorCuotas24h.gs
 *
 * - Lee cuotas reales desde cuotas-24h.json (source: betano_co, campo `events`)
 * - Escribe Propuestas_24h completo (cols 1-11) sin depender de fórmulas rotas
 * - Balancea candidatos entre los 6 deportes (Fútbol, Baloncesto, NHL, NFL, Tenis, Béisbol)
 * - Respeta Stop-Loss diario (-15%), REGLAS_MAESTRAS, NHL Whitelist y LockService
 * ============================================================================
 */

const URL_BASE_TARJETA_VERCEL = "https://pickgenius-panel.vercel.app/api/tarjeta";

function sincronizarCuotasBetPlay24h() {
  const URL_CUOTAS = "https://ingluisvasquez1311-droid.github.io/pickgenius-panel/cuotas-24h.json?t=" + Date.now();
  const props = PropertiesService.getScriptProperties();
  const GEMINI_KEY = String(props.getProperty("GEMINI_API_KEY") || "").trim();
  const GEMINI_MODEL = String(props.getProperty("GEMINI_MODEL") || "gemini-3.5-flash-lite").trim();

  if (!GEMINI_KEY) {
    if (typeof registrarLog_ === "function") {
      registrarLog_("Sync24h_Config", "Falta ScriptProperty GEMINI_API_KEY. Sincronización detenida.");
    }
    return { ok: false, error: "Falta GEMINI_API_KEY", eventos: 0, propuestas: 0 };
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();

  // 1. Lectura estricta de banca, unidades y Stop-Loss (sin fallbacks)
  let payload;
  try {
    payload = construirPayloadPanel_();
  } catch (err) {
    if (typeof registrarLog_ === "function") registrarLog_("Sync24h_Banca", err.message);
    enviarMensajeSync_(`🚨 <b>ERROR CRÍTICO DE BANCA (Sync 24h)</b>\n${escHtml_(err.message)}`, null);
    return { ok: false, error: err.message, eventos: 0, propuestas: 0 };
  }

  const unidad1u = Math.round(payload.banca.unidad1u);
  const unidad05u = Math.floor(unidad1u / 2);
  const unidad025u = Math.round(unidad1u * 0.25);

  const resp = UrlFetchApp.fetch(URL_CUOTAS, { muteHttpExceptions: true });
  if (resp.getResponseCode() !== 200) {
    const errMsg = "Error leyendo cuotas-24h.json: HTTP " + resp.getResponseCode();
    if (typeof registrarLog_ === "function") registrarLog_("Sync24h_Fetch", errMsg);
    return { ok: false, eventos: 0, propuestas: 0 };
  }

  let data;
  try {
    data = JSON.parse(resp.getContentText());
  } catch (e) {
    if (typeof registrarLog_ === "function") registrarLog_("Sync24h_JSON", e.message);
    return { ok: false, eventos: 0, propuestas: 0 };
  }

  // Adaptar formato Betano CO (`events`) o legacy (`eventos`)
  const eventos = normalizarEventosBetano_(data);
  const actualizadoUtc = data.updated_at || data.actualizado_utc || new Date().toISOString();
  const resumenPorDeporte = data.by_sport || data.resumen_por_deporte || {};

  // Índice rápido de métricas F9, lesiones y recursos visuales por partido
  const mapaEventosF9 = {};
  eventos.forEach(ev => {
    const clave = normalizarTexto_(ev.partido || "");
    if (clave) {
      mapaEventosF9[clave] = {
        metricas_f9: ev.metricas_f9 || null,
        lesiones: ev.lesiones || null,
        visual: ev.visual || null
      };
    }
  });

  // 2. Actualizar Propuestas_24h desde la FILA 8 (cols 1-11 completas, sin fórmulas rotas)
  const hoja = ss.getSheetByName("Propuestas_24h");
  if (hoja && eventos.length > 0) {
    const limiteLimpiar = Math.max(1000, hoja.getLastRow());
    hoja.getRange(8, 1, limiteLimpiar - 7, 11).clearContent();

    const filasCompletas = [];
    const maxFilas = 990;

    for (let i = 0; i < eventos.length && filasCompletas.length < maxFilas; i++) {
      const ev = eventos[i];
      const horaCot = ev.inicio_utc
        ? Utilities.formatDate(new Date(ev.inicio_utc), "America/Bogota", "dd/MM/yyyy HH:mm")
        : "";
      const mercadosOrdenados = ordenarMercadosPrioritarios_(ev.mercados, ev.deporte, ev.liga);
      const mercadosEv = mercadosOrdenados.length > 0
        ? mercadosOrdenados.slice(0, 4)
        : [null];

      for (let m = 0; m < mercadosEv.length && filasCompletas.length < maxFilas; m++) {
        const merc = mercadosEv[m];
        const opciones = merc && Array.isArray(merc.opciones) ? merc.opciones : [];
        const textoCuotas = opciones
          .map(o => `${o.label}${o.linea !== null && o.linea !== undefined && o.linea !== "" ? " (" + o.linea + ")" : ""}: ${o.cuota}`)
          .join(" | ");

        const enZonaValor = opciones.some(o => {
          const c = Number(o.cuota);
          return !isNaN(c) && c >= 1.40 && c <= 1.99;
        });

        const oportunidad = enZonaValor ? "🎯 Zona Valor (1.40-1.99)" : "⚖️ Fuera de Rango";
        const visible = "✅ Visible";
        const estadoF9 = enZonaValor ? "" : "Fuera_Rango";
        const motivoF9 = enZonaValor ? "" : "Fuera de Zona Valor (1.40-1.99)";

        filasCompletas.push([
          horaCot,
          ev.deporte || "",
          ev.liga || "",
          ev.partido || "",
          merc ? merc.tipo : "",
          textoCuotas,
          oportunidad,
          visible,
          actualizadoUtc,
          estadoF9,
          motivoF9
        ]);
      }
    }

    if (filasCompletas.length > 0) {
      hoja.getRange(8, 1, filasCompletas.length, 11).setValues(filasCompletas);
    }
  }

  // Si el Stop-Loss diario (-15%) está activo, no se generan ni envían nuevos picks
  if (payload.riesgo.stopLossActivo) {
    SpreadsheetApp.flush();
    enviarMensajeSync_(
      `🛑 <b>STOP-LOSS DIARIO ACTIVO (-15%) — SYNC 24H EN PAUSA</b>\n` +
      `• Cartelera Betano CO actualizada (${eventos.length} eventos en <code>Propuestas_24h</code>).\n` +
      `• P&amp;L hoy: <b>$${payload.riesgo.pnlHoy.toLocaleString("es-CO")} COP</b> (Límite: $${payload.riesgo.limiteStopLossCop.toLocaleString("es-CO")}).\n` +
      `⛔ No se emiten nuevas propuestas hasta mañana.`,
      null
    );
    return { ok: true, eventos: eventos.length, propuestas: 0, stopLossActivo: true };
  }

  // 3. Filtrar eventos próximos (>10 min) balanceados entre los 6 deportes
  const partidosExcluidos = obtenerPartidosActivosHoy_(ss);
  const limiteInicioMs = Date.now() + 10 * 60 * 1000;

  const eventosElegibles = eventos
    .filter(ev => {
      if (!ev.inicio_utc) return false;
      const inicioMs = new Date(ev.inicio_utc).getTime();
      return !isNaN(inicioMs) && inicioMs > limiteInicioMs;
    })
    .filter(ev => !yaFueApostado_(ev.partido || "", partidosExcluidos))
    .filter(ev => Array.isArray(ev.mercados) && ev.mercados.length > 0);

  const candidatos = seleccionarCandidatosBalanceados_(eventosElegibles, 36).map(ev => ({
    hora_cot: Utilities.formatDate(new Date(ev.inicio_utc), "America/Bogota", "HH:mm"),
    deporte: ev.deporte,
    liga: ev.liga,
    tier: ev.tier || "general",
    market_focus: ev.market_focus || "estadistico",
    partido: ev.partido,
    contexto_torneo: ev.contexto_torneo || "Temporada regular",
    stats: ev.stats || null,
    metricas_f9: ev.metricas_f9 || null,
    lesiones: ev.lesiones || null,
    mercados: ordenarMercadosPrioritarios_(ev.mercados, ev.deporte, ev.liga).slice(0, 5)
  }));

  const reglasEdge = typeof leerReglasMatrizEdge_ === "function" ? leerReglasMatrizEdge_(ss) : "";
  const propuestasRaw = generarBoletosConGemini_(candidatos, GEMINI_KEY, GEMINI_MODEL, unidad1u, unidad05u, unidad025u, reglasEdge);
  const boletosValidados = depurarBoletosPickGenius_(propuestasRaw, unidad1u, unidad05u, unidad025u, candidatos);

  // 4. Escribir en Boletos_IA_24h protegido con LockService
  const hojaIA = ss.getSheetByName("Boletos_IA_24h");
  const ahoraCot = Utilities.formatDate(new Date(), "America/Bogota", "dd/MM/yyyy HH:mm");
  let filaInicioBotones = 20;

  if (hojaIA) {
    const lock = LockService.getScriptLock();
    if (lock.tryLock(15000)) {
      try {
        filaInicioBotones = obtenerFilaInicioPendientes_(hojaIA);
        const ultimaFilaLimpiar = Math.max(50, filaInicioBotones + Math.max(boletosValidados.length, 10));

        hojaIA.getRange(filaInicioBotones, 1, ultimaFilaLimpiar - filaInicioBotones + 1, 8).clearContent();
        hojaIA.getRange(filaInicioBotones, 11, ultimaFilaLimpiar - filaInicioBotones + 1, 2).clearContent();

        hojaIA.getRange("I8:J8").copyTo(
          hojaIA.getRange(filaInicioBotones, 9, ultimaFilaLimpiar - filaInicioBotones + 1, 2),
          SpreadsheetApp.CopyPasteType.PASTE_FORMULA,
          false
        );

        if (boletosValidados.length > 0) {
          const filasIzq = boletosValidados.map(b => [
            ahoraCot, b.tipo, b.hora_cot, b.liga, b.partido, b.seleccion, b.cuota, b.stake_cop
          ]);
          const filasDer = boletosValidados.map(b => [
            `[${b.categoria_mercado}] ${b.argumento}`, "Pendiente Auditoría Betano"
          ]);
          hojaIA.getRange(filaInicioBotones, 1, filasIzq.length, 8).setValues(filasIzq);
          hojaIA.getRange(filaInicioBotones, 11, filasDer.length, 2).setValues(filasDer);
        }
        SpreadsheetApp.flush();
      } finally {
        lock.releaseLock();
      }
    } else if (typeof registrarLog_ === "function") {
      registrarLog_("Sync24h_Lock", "No se obtuvo LockService para escribir Boletos_IA_24h.");
    }
  }

  // 5. Enviar resumen + tarjetas gráficas interactivas
  const resumenDep = Object.entries(resumenPorDeporte)
    .map(([d, c]) => `• <b>${escHtml_(d.toUpperCase())}:</b> ${c}`)
    .join("\n");

  const pieResumen = boletosValidados.length > 0
    ? `👇 <b>Auditoría Betano CO completada (6 deportes — toca "Auditar para Betano" antes de confirmar):</b>`
    : `ℹ️ <i>Sin selecciones que superen las reglas v6.0 (cuota &ge; ${REGLAS_MAESTRAS.cuota_minima}) en esta ventana.</i>`;

  const mensajeResumen =
    `⚡ <b>PickGenius 24h (v6.0 - Betano CO Real)</b>\n` +
    `📅 Actualizado: ${ahoraCot} COT (${eventos.length} eventos reales)\n` +
    `💵 Unidades: <b>1.0u = $${unidad1u.toLocaleString("es-CO")}</b> | <b>0.5u = $${unidad05u.toLocaleString("es-CO")}</b> | <b>0.25u = $${unidad025u.toLocaleString("es-CO")}</b>\n` +
    `${resumenDep}\n\n` +
    `${pieResumen}`;

  enviarMensajeSync_(mensajeResumen, null);

  boletosValidados.forEach((b, idx) => {
    const filaReal = filaInicioBotones + idx;
    const ratioU = unidad1u > 0 ? (b.stake_cop / unidad1u) : 0.5;
    const etiquetaUnidad = `${ratioU.toFixed(2).replace(/\.00$/, ".0")}u`;
    const esPolla = /polla|combinada/i.test(b.tipo);
    const badgeNivel = esPolla ? "🎟️ POLLA CORTA (0.5u)" : "🔥 PICK BETANO CO";

    const patas = String(b.partido || "").split("+").map(p => normalizarTexto_(p)).filter(Boolean);
    const extraF9 = mapaEventosF9[normalizarTexto_(b.partido)] || mapaEventosF9[patas[0]] || mapaEventosF9[patas[1]] || {};
    let lineaF9 = "";
    let proyCorta = "";
    if (extraF9.metricas_f9) {
      const m = extraF9.metricas_f9;
      const signo = Number(m.margen_esperado_local) > 0 ? "+" : "";
      lineaF9 = `\n📊 <b>Proy. F9:</b> Total ${m.proyeccion_total} | Margen L: ${signo}${m.margen_esperado_local}`;
      proyCorta = `Tot ${m.proyeccion_total} | L ${signo}${m.margen_esperado_local}`;
    }

    let lineaBajas = "";
    if (extraF9.lesiones) {
      const partes = [];
      if (Array.isArray(extraF9.lesiones.local) && extraF9.lesiones.local.length > 0) {
        partes.push("L: " + extraF9.lesiones.local.slice(0, 2).join(", "));
      }
      if (Array.isArray(extraF9.lesiones.visita) && extraF9.lesiones.visita.length > 0) {
        partes.push("V: " + extraF9.lesiones.visita.slice(0, 2).join(", "));
      }
      if (partes.length > 0) {
        lineaBajas = `\n🏥 <b>Bajas:</b> <i>${escHtml_(partes.join(" | "))}</i>`;
      }
    }

    const fechaHoraCot = extraF9.inicio_utc
      ? Utilities.formatDate(new Date(extraF9.inicio_utc), "America/Bogota", "dd/MM HH:mm")
      : String(b.hora_cot || "");

    const textoPick =
      `${badgeNivel} <b>#${idx + 1}</b> (${escHtml_(fechaHoraCot)} COT)\n` +
      `🏟️ <b>${escHtml_(b.partido)}</b>\n` +
      `🏆 ${escHtml_(b.liga)} | 🏷️ <code>${escHtml_(b.categoria_mercado)}</code>\n` +
      `🎯 <b>Pick:</b> ${escHtml_(b.seleccion)} (Cuota Betano CO: <b>${escHtml_(String(b.cuota))}</b>)\n` +
      `💰 <b>Base Sugerida:</b> ${etiquetaUnidad} ($${Number(b.stake_cop).toLocaleString("es-CO")} COP)` +
      `${lineaF9}${lineaBajas}\n` +
      `💡 <i>${escHtml_(b.argumento)}</i>`;

    const marca = marcaPartido_(b.partido);
    const botones = {
      inline_keyboard: [[
        { text: "🔍 Auditar para Betano", callback_data: `auditar:${filaReal}:${marca}` },
        { text: "❌ Descartar", callback_data: `descartar_pick:${filaReal}:${marca}` }
      ]]
    };

    const urlTarjeta = construirUrlTarjeta_(b, etiquetaUnidad, proyCorta, extraF9.visual);
    enviarFotoSync_(urlTarjeta, textoPick, botones);
  });

  return { ok: true, eventos: eventos.length, propuestas: boletosValidados.length };
}

/**
 * Convierte el JSON real de Betano CO (`events`) al formato interno unificado.
 */
function normalizarEventosBetano_(data) {
  if (Array.isArray(data.events) && data.events.length > 0) {
    const mapaDeporte = {
      futbol: "Fútbol",
      baloncesto: "Baloncesto",
      nhl: "Hockey",
      nfl: "Fútbol Americano",
      tenis: "Tenis",
      beisbol: "Béisbol"
    };

    return data.events.map(ev => {
      const sportKey = String(ev.sport || "").toLowerCase();
      const mercadosObj = ev.markets || {};
      const mercadosArr = Object.keys(mercadosObj).map(mName => ({
        tipo: mName,
        opciones: (mercadosObj[mName] || []).map(sel => ({
          label: sel.name || "",
          linea: sel.handicap !== undefined ? sel.handicap : null,
          cuota: Number(sel.price) || 0
        })).filter(o => o.cuota > 1.0)
      })).filter(m => m.opciones.length > 0);

      let inicioIso = "";
      if (ev.start_time) {
        const d = typeof ev.start_time === "number"
          ? new Date(ev.start_time > 1e12 ? ev.start_time : ev.start_time * 1000)
          : new Date(ev.start_time);
        if (!isNaN(d.getTime())) inicioIso = d.toISOString();
      }

      return {
        id: ev.id || "",
        deporte: mapaDeporte[sportKey] || ev.sport || "",
        liga: ev.league || "",
        tier: ev.tier || "general",
        market_focus: ev.market_focus || "estadistico",
        partido: String(ev.name || "").replace(/\s+-\s+/g, " vs "),
        inicio_utc: inicioIso,
        url: ev.url || "",
        mercados: mercadosArr,
        stats: ev.stats || null,
        metricas_f9: ev.metricas_f9 || null,
        lesiones: ev.lesiones || null,
        visual: ev.visual || null
      };
    });
  }
  return Array.isArray(data.eventos) ? data.eventos : [];
}

/**
 * Reparte cupos entre los 6 deportes para que Fútbol no acapare los 36 candidatos de Gemini.
 */
function seleccionarCandidatosBalanceados_(eventosElegibles, maxTotal) {
  const porDeporte = {};
  eventosElegibles.forEach(ev => {
    const dep = normalizarTexto_(ev.deporte || "otros");
    if (!porDeporte[dep]) porDeporte[dep] = [];
    porDeporte[dep].push(ev);
  });

  const cupos = {
    "futbol": 12,
    "baloncesto": 8,
    "hockey": 5,
    "futbol americano": 5,
    "tenis": 4,
    "beisbol": 2
  };

  const resultado = [];
  const usados = new Set();

  Object.keys(cupos).forEach(dep => {
    const lista = porDeporte[dep] || [];
    lista.slice(0, cupos[dep]).forEach(ev => {
      if (resultado.length < maxTotal && !usados.has(ev.id || ev.partido)) {
        resultado.push(ev);
        usados.add(ev.id || ev.partido);
      }
    });
  });

  // Rellenar si sobró cupo
  for (let i = 0; i < eventosElegibles.length && resultado.length < maxTotal; i++) {
    const ev = eventosElegibles[i];
    if (!usados.has(ev.id || ev.partido)) {
      resultado.push(ev);
      usados.add(ev.id || ev.partido);
    }
  }
  return resultado;
}

function construirUrlTarjeta_(b, etiquetaUnidad, proyCorta, visual) {
  const vis = visual || {};
  const stakeTexto = `${etiquetaUnidad} ($${Number(b.stake_cop).toLocaleString("es-CO")})`;
  const params = [
    `modo=partido`,
    `liga=${encodeURIComponent(b.liga || "PICKGENIUS F10")}`,
    `hora=${encodeURIComponent(b.hora_cot || "")}`,
    `partido=${encodeURIComponent(b.partido || "")}`,
    `pick=${encodeURIComponent(b.seleccion || "")}`,
    `cuota=${encodeURIComponent(String(b.cuota || ""))}`,
    `stake=${encodeURIComponent(stakeTexto)}`,
    `proy=${encodeURIComponent(proyCorta || "")}`,
    `logo1=${encodeURIComponent(vis.logo_local || "")}`,
    `logo2=${encodeURIComponent(vis.logo_visita || "")}`,
    `color1=${encodeURIComponent(vis.color_local || "#1d4ed8")}`,
    `color2=${encodeURIComponent(vis.color_visita || "#0f172a")}`
  ];
  return `${URL_BASE_TARJETA_VERCEL}?${params.join("&")}`;
}

function enviarFotoSync_(photoUrl, captionHtml, replyMarkup) {
  const token = (typeof getTelegramToken_ === "function") ? getTelegramToken_() : "";
  const chatId = (typeof getTelegramChatIdObligatorio_ === "function") ? getTelegramChatIdObligatorio_() : "";
  if (!token || !chatId || !photoUrl) {
    enviarMensajeSync_(captionHtml, replyMarkup);
    return;
  }

  const captionFinal = captionHtml.length > 1000 ? captionHtml.substring(0, 995) + "..." : captionHtml;
  const payload = {
    chat_id: String(chatId),
    photo: photoUrl,
    caption: captionFinal,
    parse_mode: "HTML"
  };
  if (replyMarkup) payload.reply_markup = replyMarkup;

  try {
    const resp = UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/sendPhoto`, {
      method: "post",
      contentType: "application/json",
      payload: JSON.stringify(payload),
      muteHttpExceptions: true
    });
    if (resp.getResponseCode() === 200) return;

    if (typeof registrarLog_ === "function") {
      registrarLog_("Sync24h_PhotoFallback", `HTTP ${resp.getResponseCode()}: ${resp.getContentText().substring(0, 250)}`);
    }
  } catch (err) {
    if (typeof registrarLog_ === "function") {
      registrarLog_("Sync24h_PhotoFallback", err.message);
    }
  }

  enviarMensajeSync_(captionHtml, replyMarkup);
}

function enviarMensajeSync_(textoHtml, replyMarkup) {
  if (typeof enviarTelegramFase8_ === "function") {
    enviarTelegramFase8_(textoHtml, replyMarkup);
    return;
  }
  const token = (typeof getTelegramToken_ === "function") ? getTelegramToken_() : "";
  const chatId = (typeof getTelegramChatIdObligatorio_ === "function") ? getTelegramChatIdObligatorio_() : "";
  if (!token || !chatId) return;

  const payload = { chat_id: String(chatId), text: textoHtml, parse_mode: "HTML" };
  if (replyMarkup) payload.reply_markup = replyMarkup;
  const resp = UrlFetchApp.fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: "post",
    contentType: "application/json",
    payload: JSON.stringify(payload),
    muteHttpExceptions: true
  });
  if (resp.getResponseCode() !== 200 && typeof registrarLog_ === "function") {
    registrarLog_("Sync24h_TG_Error", `HTTP ${resp.getResponseCode()}: ${resp.getContentText()}`);
  }
}

function obtenerFilaInicioPendientes_(hojaIA) {
  const maxFila = Math.min(hojaIA.getMaxRows(), 200);
  const decisiones = hojaIA.getRange(8, 12, maxFila - 7, 1).getValues();
  const partidos = hojaIA.getRange(8, 5, maxFila - 7, 1).getValues();
  let ultimaDecidida = 7;

  for (let i = 0; i < decisiones.length; i++) {
    const dec = String(decisiones[i][0] || "").trim();
    const part = String(partidos[i][0] || "").trim();
    if (part && /^(Aprobado Betano|Enviado a Auditados|Apostar|Descartar)/i.test(dec)) {
      ultimaDecidida = 8 + i;
    }
  }
  return ultimaDecidida + 1;
}

function obtenerPartidosActivosHoy_(ss) {
  const hojaAudit = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  if (!hojaAudit) return [];
  const hoyStr = Utilities.formatDate(new Date(), "America/Bogota", "yyyy-MM-dd");
  const ultima = Math.min(hojaAudit.getLastRow(), 500);
  if (ultima < 2) return [];

  const datos = hojaAudit.getRange(2, 1, ultima - 1, 7).getValues();
  const lista = [];

  for (let i = 0; i < datos.length; i++) {
    const fechaStr = normalizarFechaIsoSync_(datos[i][0]);
    const partido = String(datos[i][2] || "").trim();
    const estado = String(datos[i][6] || "").trim();

    if (partido && (/^Pendiente$/i.test(estado) || fechaStr === hoyStr)) {
      lista.push(normalizarTexto_(partido));
    }
  }
  return lista;
}

function normalizarFechaIsoSync_(fechaVal) {
  if (!fechaVal) return "";
  if (fechaVal instanceof Date && !isNaN(fechaVal.getTime())) {
    return Utilities.formatDate(fechaVal, "America/Bogota", "yyyy-MM-dd");
  }
  const s = String(fechaVal).trim();
  const mDMY = s.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
  if (mDMY) return `${mDMY[3]}-${mDMY[2]}-${mDMY[1]}`;
  return s.slice(0, 10);
}

function yaFueApostado_(partidoCandidato, partidosExcluidos) {
  if (!partidosExcluidos || partidosExcluidos.length === 0) return false;
  const norm = normalizarTexto_(partidoCandidato);
  const equipos = norm.split(/\s+(?:vs\.?|-)\s+/).map(s => s.trim()).filter(s => s.length >= 4);

  return partidosExcluidos.some(ex => {
    if (ex.includes(norm) || norm.includes(ex)) return true;
    return equipos.length >= 2 && equipos.every(eq => ex.includes(eq.split(" ")[0]));
  });
}

function clasificarTipoMercado_(seleccion, tipo) {
  if (/(polla|combinada)/i.test(tipo || "")) return "Combinada";
  const s = normalizarTexto_(seleccion);
  if (/handicap|spread|run line|\([+-]\d/.test(s)) return "Hándicap";
  if (/rebote|asistencia|pra|r\+a|triple|yarda|ponche|hit|rbi|touchdown|td|remate|tiro|corner|esquina|tarjeta|puntos 1\+/.test(s)) return "Props";
  if (/mas de|menos de|over|under|total|ambos|btts|mitad|f5|1\.?er/.test(s)) return "Totales";
  return "1X2 / ML";
}

function esTrampaUnderGoles_(liga, seleccion) {
  const l = normalizarTexto_(liga);
  const s = normalizarTexto_(seleccion);

  const esUnder45 = /(menos de 4\.5|under 4\.5|menos 4\.5|-4\.5)/i.test(s) &&
    /(gol|alternativo|total)/i.test(s);
  if (esUnder45) return true;

  const esCopa = /cup|copa|beker|pokal|round|ronda|conference|trofeo|taca/i.test(l);
  const esUnder35 = /(menos de 3\.5|under 3\.5|menos 3\.5|-3\.5)/i.test(s) &&
    /(gol|alternativo|total)/i.test(s);
  return esCopa && esUnder35;
}

function ordenarMercadosPrioritarios_(mercados, deporte, liga) {
  if (!Array.isArray(mercados) || mercados.length === 0) return [];
  const dep = normalizarTexto_(deporte);
  const lig = normalizarTexto_(liga);
  const esNba = /\bnba\b/.test(lig) && !/ncaa|2k/.test(lig);
  const esBaloncestoNoNba = !esNba && (
    dep.includes("baloncesto") || dep.includes("basquet") || dep.includes("basketball") ||
    /ncaa|euroliga|euroleague|acb|espana|turquia|bsl|grecia|heba|fiba/.test(lig)
  );
  const esFutbol = dep.includes("futbol") && !dep.includes("americano");
  const esNhl = /\bnhl\b|hockey/.test(lig) || dep.includes("hockey");
  const esTenis = dep.includes("tenis") || /\batp\b|\bwta\b|challenger|\bitf\b/.test(lig);
  const esBeisbol = dep.includes("beisbol") || /\bmlb\b|lidom|lvbp|lmp|lpb/.test(lig);
  const esNfl = dep.includes("americano") || /\bnfl\b/.test(lig);

  const puntaje = (m) => {
    const t = normalizarTexto_(m && m.tipo ? m.tipo : "");
    if (esFutbol) {
      if (/remate|tiro/.test(t)) return 100;
      if (/corner|esquina/.test(t)) return 95;
      if (/ambos|btts/.test(t)) return 82;
      if (/gol|mitad|tarjeta|mas de|menos de/.test(t)) return 78;
      if (/resultado|1x2|ganador|moneyline|doble oportunidad/.test(t)) return 75;
      return 30;
    }
    if (esNba) {
      if (/rebote|asistencia|pra|r\+a|triple|jugador|player|puntos\s+de\s+equipo/.test(t)) return 100;
      if (/total|mas de|menos de|over|under|cuarto|mitad/.test(t)) return 90;
      if (/handicap|spread/.test(t)) return 5;
      return 40;
    }
    if (esBaloncestoNoNba) {
      if (/handicap|spread|total|mas de|menos de|over|under/.test(t)) return 100;
      if (/rebote|asistencia|mitad|cuarto/.test(t)) return 85;
      return 40;
    }
    if (esNhl) {
      if (/puntos 1\+/.test(t)) return 100;
      if (/total.*gol|goles/.test(t)) return 90;
      return 10;
    }
    if (esTenis) {
      if (/juegos|handicap/.test(t)) return 100;
      if (/set|1\.?er/.test(t)) return 90;
      return 70;
    }
    if (esBeisbol) {
      if (/f5|mitad|carrera|total/.test(t)) return 100;
      if (/ponche|hit|rbi/.test(t)) return 90;
      return 75;
    }
    if (esNfl) {
      if (/yarda|recepcion|touchdown|td/.test(t)) return 100;
      if (/total|mas de|menos de/.test(t)) return 90;
      return 75;
    }
    return 50;
  };

  return mercados.slice().sort((a, b) => puntaje(b) - puntaje(a));
}

function esCombinadaValida_(partido, seleccion) {
  const patasPartido = String(partido || "").split("+").map(p => normalizarTexto_(p)).filter(Boolean);
  const patasSel = String(seleccion || "").split("+").map(s => s.trim()).filter(Boolean);
  if (patasPartido.length !== 2 || patasSel.length !== 2) return false;
  if (patasPartido[0] === patasPartido[1]) return false;

  const equiposPata1 = patasPartido[0].split(/\s+(?:vs\.?|-)\s+/).map(e => e.trim()).filter(e => e.length >= 3);
  const equiposPata2 = patasPartido[1].split(/\s+(?:vs\.?|-)\s+/).map(e => e.trim()).filter(e => e.length >= 3);
  if (equiposPata1.length < 2 || equiposPata2.length < 2) return false;

  for (const eq1 of equiposPata1) {
    if (equiposPata2.some(eq2 => eq2 === eq1 || eq2.includes(eq1) || eq1.includes(eq2))) {
      return false;
    }
  }
  return true;
}

function _cuotasRealesDePartido_(partidoNorm, candidatos) {
  if (!Array.isArray(candidatos)) return null;
  const ev = candidatos.find(c => normalizarTexto_(c.partido) === partidoNorm);
  if (!ev || !Array.isArray(ev.mercados)) return null;
  const cuotas = [];
  ev.mercados.forEach(m => {
    (m.opciones || []).forEach(o => {
      const val = Number(o.cuota);
      if (!isNaN(val) && val > 1.0) cuotas.push(val);
    });
  });
  return cuotas;
}

function depurarBoletosPickGenius_(propuestasRaw, u1, u05, u025, candidatos) {
  if (!propuestasRaw || !Array.isArray(propuestasRaw.boletos)) return [];
  const cuotaMin = (typeof REGLAS_MAESTRAS !== "undefined") ? REGLAS_MAESTRAS.cuota_minima : 1.40;
  const salida = [];
  const partidosUsados = new Set();
  let conteoNhl = 0;

  for (const b of propuestasRaw.boletos) {
    const liga = String(b.liga || "").trim();
    const ligaLow = liga.toLowerCase();
    const partido = String(b.partido || "").trim();
    const partidoNorm = normalizarTexto_(partido);
    const seleccion = String(b.seleccion || "").trim();
    const selLow = seleccion.toLowerCase();
    const cuota = Number(b.cuota) || 0;
    const argumento = String(b.argumento || "").trim();
    const hora_cot = String(b.hora_cot || "").trim();

    if (!partido || !seleccion || !argumento || cuota < cuotaMin || cuota > 2.65) continue;

    // Bloqueo de alucinaciones / parches de la IA
    if (/no cumple|fuera de rango|se ajusta a la cuota/i.test(seleccion + " " + argumento)) continue;

    const patasNorm = partidoNorm.split("+").map(p => p.trim()).filter(Boolean);
    if (patasNorm.some(p => partidosUsados.has(p))) continue;
    if (/sin fundamento/i.test(argumento)) continue;
    if (esTrampaUnderGoles_(liga, seleccion)) continue;

    if (
      (ligaLow.includes("premier") || ligaLow.includes("inglaterra") || ligaLow.includes("epl") || ligaLow.includes("england")) &&
      (selLow.includes("menos de 2.5") || selLow.includes("under 2.5") || selLow.includes("menos 2.5"))
    ) {
      continue;
    }

    const esNbaPura = /\bnba\b/i.test(liga) && !/ncaa|2k/i.test(liga);
    if (esNbaPura && /h[aá]ndicap|spread|\([+-]\d/i.test(seleccion)) continue;

    const esNhl = /\bnhl\b/i.test(liga) || /\bnhl\b/i.test(seleccion) || ligaLow.includes("hockey");
    if (esNhl) {
      const esPuntos = selLow.includes("puntos 1+") || selLow.includes("1+ punto") || selLow.includes("1+ pts");
      const esTotalGoles = (selLow.includes("más de 5.5") || selLow.includes("mas de 5.5") || selLow.includes("over 5.5") || selLow.includes("+5.5")) && selLow.includes("gol");
      if (!esPuntos && !esTotalGoles) continue;
      if (conteoNhl >= 1) continue;
      conteoNhl++;
    }

    const esRemateFutbol = !esNhl && /(remates?|tiros?\s+totales|tiros?\s+al\s+arco)/i.test(seleccion);

    let tipo = String(b.tipo || "Simple").trim();
    const tieneDosEventos = partido.includes("+") || seleccion.includes("+");
    if (/(polla|combinada)/i.test(tipo) || tieneDosEventos) {
      if (!esCombinadaValida_(partido, seleccion)) continue;
      // Validación matemática real de las 2 patas contra cuotas-24h.json
      if (Array.isArray(candidatos) && candidatos.length > 0) {
        const c1 = _cuotasRealesDePartido_(patasNorm[0], candidatos);
        const c2 = _cuotasRealesDePartido_(patasNorm[1], candidatos);
        if (!c1 || !c2) continue;
        const productoValido = c1.some(a => c2.some(b2 => Math.abs((a * b2) - cuota) <= 0.06));
        if (!productoValido) continue;
      }
      tipo = "Polla Corta 2x";
    } else {
      // Validación exacta de que la cuota pertenece a ESTE partido
      if (Array.isArray(candidatos) && candidatos.length > 0) {
        const cuotasReales = _cuotasRealesDePartido_(partidoNorm, candidatos);
        if (!cuotasReales || !cuotasReales.some(c => Math.abs(c - cuota) <= 0.03)) continue;
      }
      tipo = "Simple";
    }

    const esLaLigaOCurazao = /la\s*liga|curazao|aruba/i.test(liga);
    const esEsports = /esports|esoccer|ebasketball|cyber|battle|batalla|virtual|fifa|ea\s*fc|nba\s*2k|gt\s*leagues|2x4|2x6/i.test(liga) ||
      /esports|esoccer|ebasketball/i.test(partido);
    const esBaloncesto = /\bnba\b|ncaa|euroliga|euroleague|acb|espa[nñ]a|turqu[ií]a|bsl|grecia|heba|fiba|baloncesto|b[aá]squet|basketball/i.test(liga);
    const esTenis = /\batp\b|\bwta\b|\bitf\b|challenger|tenis|tennis/i.test(liga);
    const esBeisbol = /\bmlb\b|lidom|lvbp|lmp|lpb|b[eé]isbol|baseball/i.test(liga);
    const esNfl = /\bnfl\b|f[uú]tbol americano|american football/i.test(liga);

    let stake = Number(b.stake_cop) >= u1 ? u1 : u05;
    if (esLaLigaOCurazao || esEsports) {
      stake = u025;
    } else if (esNhl || esBaloncesto || esTenis || esBeisbol || esNfl || esRemateFutbol || /(polla|combinada)/i.test(tipo)) {
      stake = Math.min(stake, u05);
    }

    let argumentoFinal = argumento;
    if (typeof calcularStakeDinamicoConEdge_ === 'function') {
      const unidadesEst = (typeof u1 !== 'undefined' && u1 > 0) ? (stake / u1) : 0.5;
      const ajuste = calcularStakeDinamicoConEdge_(seleccion, unidadesEst);
      if (ajuste.stake_cop <= 0) {
        registrarLog_('Fase14_Freno', `${partido} omitido — ${ajuste.motivo}`);
        continue;
      }
      stake = ajuste.stake_cop;
      argumentoFinal = `${argumento} | 🛡️ ${ajuste.motivo}`;
    }

    patasNorm.forEach(p => partidosUsados.add(p));
    salida.push({
      tipo,
      hora_cot,
      liga,
      partido,
      seleccion,
      categoria_mercado: clasificarTipoMercado_(seleccion, tipo),
      cuota,
      stake_cop: stake,
      argumento: argumentoFinal
    });
  }
  return salida;
}

function normalizarTexto_(txt) {
  return String(txt || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function generarBoletosConGemini_(candidatos, apiKey, model, u1, u05, u025, reglasEdge) {
  if (!candidatos || candidatos.length === 0) return null;
  const cuotaMin = (typeof REGLAS_MAESTRAS !== "undefined") ? REGLAS_MAESTRAS.cuota_minima : 1.40;
  const props = PropertiesService.getScriptProperties();
  const fallbackModel = String(props.getProperty("GEMINI_MODEL_FALLBACK") || "gemini-3.6-flash").trim();

  const reglasRetroIA = (typeof leerReglasRetroalimentacionIA_ === 'function')
    ? leerReglasRetroalimentacionIA_()
    : '';

  const prompt =
    "Eres el auditor cuantitativo estricto de PickGenius v6.0 (Betano CO Real). Analiza los 6 deportes disponibles en el JSON con cuotas REALES de Betano Colombia:\n\n" +
    "REGLAS OBLIGATORIAS (v6.0 - BETANO CO):\n" + (reglasRetroIA ? reglasRetroIA + "\n\n" : "") +
    `1. CUOTA REAL BETANO CO: Mínima ${cuotaMin}, máxima 2.50. Usa EXACTAMENTE las cuotas y líneas del JSON. PROHIBIDO 'Menos de 4.5 goles' global y 'Menos de 3.5 goles' en copas.\n` +
    "2. DIVERSIFICACIÓN: Equilibra entre los deportes disponibles (Fútbol, Baloncesto, NHL, NFL, Tenis, Béisbol). Máximo 2 picks de Baloncesto si hay Fútbol disponible.\n" +
    "3. FÚTBOL:\n" +
    "   • tier='primaria': prioriza Remates, Córners, Ambos Marcan o Total de Goles (PROHIBIDO Menos de 2.5 en Premier League).\n" +
    "   • tier='secundaria' (incluye Aruba/Curazao): enfócate SOLO en mercado de Goles (Over/BTTS).\n" +
    "4. BALONCESTO (Stake máx 0.5u = " + u05 + "): En NBA PROHIBIDO Hándicap/Spread.\n" +
    "5. HOCKEY NHL (Máx 1 pick, stake máx 0.5u = " + u05 + "): SOLO 'Puntos 1+' o 'Total de Goles: Más de 5.5'.\n" +
    "6. TENIS / BÉISBOL / NFL: Stake máx 0.5u (" + u05 + ").\n" +
    "7. LALIGA / CURAZAO / ARUBA / ESPORTS: Stake máx ESTRICTO 0.25u (" + u025 + ").\n" +
    (reglasEdge || "") + "\n" +
    "JERARQUÍA DE SELECCIÓN:\n" +
    `- Hasta 4 'Simple' repartidos entre los deportes disponibles (cuotas ${cuotaMin} a 2.40; stake_cop: ${u1}, ${u05} o ${u025}).\n` +
    `- Hasta 1 'Polla Corta 2x' (2 partidos DISTINTOS entre sí y no usados en 'Simple', separados por ' + ', cuota combinada ${cuotaMin} a 2.35, stake_cop SIEMPRE ${u05}).\n` +
    "- Devuelve ÚNICAMENTE JSON válido sin texto adicional ni bloques markdown:\n" +
    `{"boletos":[{"tipo":"Simple","hora_cot":"HH:mm","liga":"Liga","partido":"Equipo A vs Equipo B","seleccion":"Mercado exacto y línea","cuota":1.65,"stake_cop":${u05},"argumento":"Justificación táctica y de valor sobre la cuota real de Betano CO"}]}` +
    "\n\nCartelera real Betano CO a auditar:\n" + JSON.stringify(candidatos);

  const modelosAProbar = [model];
  if (fallbackModel && fallbackModel !== model) {
    modelosAProbar.push(fallbackModel);
  }

  const payloadStr = JSON.stringify({
    contents: [{ parts: [{ text: prompt }] }],
    generationConfig: { temperature: 0.15 }
  });

  for (let mIdx = 0; mIdx < modelosAProbar.length; mIdx++) {
    const modeloActual = modelosAProbar[mIdx];
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${modeloActual}:generateContent?key=${apiKey}`;

    for (let intento = 1; intento <= 3; intento++) {
      const res = UrlFetchApp.fetch(url, {
        method: "post",
        contentType: "application/json",
        payload: payloadStr,
        muteHttpExceptions: true
      });

      const code = res.getResponseCode();
      if (code === 200) {
        try {
          const body = JSON.parse(res.getContentText());
          const rawText = body.candidates?.[0]?.content?.parts?.map(p => p.text || "").join("") || "";
          const match = rawText.match(/\{[\s\S]*\}/);
          if (match) return JSON.parse(match[0]);
        } catch (e) {
          if (typeof registrarLog_ === "function") {
            registrarLog_("Sync24h_GeminiParse", `${modeloActual}: ${e.message}`);
          }
          return null;
        }
      }

      if (typeof registrarLog_ === "function") {
        registrarLog_(
          "Sync24h_GeminiHTTP",
          `${modeloActual} (intento ${intento}) HTTP ${code}: ${res.getContentText().substring(0, 300)}`
        );
      }

      if (code === 503 || code === 429) {
        Utilities.sleep(4000 * intento);
        continue;
      }

      break;
    }
  }

  return null;
}

function escHtml_(str) {
  return (typeof escapeHtml_ === "function")
    ? escapeHtml_(str)
    : String(str || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
