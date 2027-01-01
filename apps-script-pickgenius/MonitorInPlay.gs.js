/**
 * ============================================================================
 * PICKGENIUS FASE 13 — MONITOR IN-PLAY (EN VIVO)
 * Archivo: MonitorInPlay.gs
 *
 * - Escanea fútbol en vivo (Europa Tier-1, Championship, Eredivisie, MLS,
 *   Brasil, Argentina, México y UEFA) vía ESPN Scoreboard.
 * - Detecta: Tarjeta Roja, Asedio (Remates/Córners) y Ventana de Cash Out
 *   sobre tus boletos Pendientes.
 * - Escanea baloncesto al descanso (NBA, NCAA, WNBA) para Team Totals en vivo.
 * - Deduplica alertas con CacheService (2 horas) para evitar spam en Telegram.
 * ============================================================================
 */

const INPLAY_CONFIG = {
  HORA_INICIO_COT: 7,
  HORA_FIN_COT: 23, // Extendido hasta las 23:59 COT para NBA / NCAA / WNBA
  MIN_MINUTO_ASEDIO: 55,
  MAX_MINUTO_ASEDIO: 78,
  MIN_REMATES_ASEDIO: 16,
  MIN_CORNERS_ASEDIO: 8,
  MAX_MINUTO_ROJA: 78,
  CACHE_SEGUNDOS: 7200, // 2 horas sin repetir la misma alerta
  LIGAS: [
    { slug: 'eng.1', nombre: 'Premier League' },
    { slug: 'eng.2', nombre: 'Championship' },
    { slug: 'esp.1', nombre: 'LaLiga' },
    { slug: 'ita.1', nombre: 'Serie A' },
    { slug: 'ger.1', nombre: 'Bundesliga' },
    { slug: 'fra.1', nombre: 'Ligue 1' },
    { slug: 'ned.1', nombre: 'Eredivisie' },
    { slug: 'usa.1', nombre: 'MLS' },
    { slug: 'bra.1', nombre: 'Brasileirão' },
    { slug: 'arg.1', nombre: 'Liga Argentina' },
    { slug: 'mex.1', nombre: 'Liga MX' },
    { slug: 'uefa.champions', nombre: 'Champions League' },
    { slug: 'uefa.europa', nombre: 'Europa League' },
    { slug: 'uefa.europa.conf', nombre: 'Conference League' }
  ],
  LIGAS_BASKET: [
    { ruta: 'basketball/nba', nombre: 'NBA', lineaFallback: 112.5 },
    { ruta: 'basketball/mens-college-basketball', nombre: 'NCAA', lineaFallback: 72.5 },
    { ruta: 'basketball/wnba', nombre: 'WNBA', lineaFallback: 81.5 }
  ]
};

/**
 * Función principal ejecutada por el trigger cada 10 minutos.
 */
function escanearPartidosInPlay() {
  const horaActual = Number(Utilities.formatDate(new Date(), CONFIG.ZONA_HORARIA, 'H'));
  if (horaActual < INPLAY_CONFIG.HORA_INICIO_COT || horaActual > INPLAY_CONFIG.HORA_FIN_COT) {
    return;
  }

  const cache = CacheService.getScriptCache();
  const pendientes = obtenerBoletosPendientesInPlay_();
  let alertasEnviadas = 0;

  // ── A. ESCÁNER DE FÚTBOL EN VIVO ──
  INPLAY_CONFIG.LIGAS.forEach(liga => {
    try {
      const url = `https://site.api.espn.com/apis/site/v2/sports/soccer/${liga.slug}/scoreboard`;
      const resp = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
      if (resp.getResponseCode() !== 200) return;

      const data = JSON.parse(resp.getContentText());
      const events = data.events || [];

      events.forEach(ev => {
        const comp = ev.competitions && ev.competitions[0];
        if (!comp) return;

        const estado = comp.status && comp.status.type && comp.status.type.state;
        if (estado !== 'in') return; // Solo partidos EN VIVO

        const relojStr = String((comp.status && comp.status.displayClock) || '0');
        const minuto = parseInt(relojStr.replace(/[^0-9]/g, ''), 10) || 0;
        if (minuto <= 0) return;

        const home = comp.competitors.find(c => c.homeAway === 'home');
        const away = comp.competitors.find(c => c.homeAway === 'away');
        if (!home || !away) return;

        const nombreLocal = home.team.displayName;
        const nombreVisita = away.team.displayName;
        const golesLocal = Number(home.score || 0);
        const golesVisita = Number(away.score || 0);
        const diffGoles = Math.abs(golesLocal - golesVisita);

        const statsLocal = extraerStatsInPlay_(home.statistics || []);
        const statsVisita = extraerStatsInPlay_(away.statistics || []);
        const totalRemates = statsLocal.remates + statsVisita.remates;
        const totalCorners = statsLocal.corners + statsVisita.corners;

        // 1. DETECTOR DE TARJETA ROJA
        const detalles = comp.details || [];
        const rojas = detalles.filter(d => d.redCard === true);
        if (rojas.length > 0 && minuto <= INPLAY_CONFIG.MAX_MINUTO_ROJA) {
          const claveRoja = `inplay_roja_${ev.id}_${rojas.length}`;
          if (!cache.get(claveRoja)) {
            const msg =
              `🟥 <b>ALERTA IN-PLAY: TARJETA ROJA</b>\n\n` +
              `🏟️ <b>${escapeHtml_(nombreLocal)} ${golesLocal}–${golesVisita} ${escapeHtml_(nombreVisita)}</b>\n` +
              `🏆 ${escapeHtml_(liga.nombre)} | ⏱️ Min ${minuto}'\n` +
              `📊 Remates: <b>${totalRemates}</b> (${statsLocal.remates}-${statsVisita.remates}) | Córners: <b>${totalCorners}</b>\n\n` +
              `⚡ <i>Acción:</i> Revisa en Betano ventaja numérica, remates del equipo con 11 o cubre exposición pre-partido. Stake máx. en vivo: <b>0.25u–0.5u</b>.`;

            enviarTelegram_(msg);
            cache.put(claveRoja, '1', INPLAY_CONFIG.CACHE_SEGUNDOS);
            alertasEnviadas++;
          }
        }

        // 2. DETECTOR DE ASEDIO / PRESIÓN TARDÍA
        const enVentanaAsedio = minuto >= INPLAY_CONFIG.MIN_MINUTO_ASEDIO && minuto <= INPLAY_CONFIG.MAX_MINUTO_ASEDIO;
        const cumpleVolumen = totalRemates >= INPLAY_CONFIG.MIN_REMATES_ASEDIO || totalCorners >= INPLAY_CONFIG.MIN_CORNERS_ASEDIO;

        if (enVentanaAsedio && diffGoles <= 1 && cumpleVolumen) {
          const claveAsedio = `inplay_asedio_${ev.id}`;
          if (!cache.get(claveAsedio)) {
            const msg =
              `🔥 <b>ALERTA IN-PLAY: ASEDIO EN VIVO</b>\n\n` +
              `🏟️ <b>${escapeHtml_(nombreLocal)} ${golesLocal}–${golesVisita} ${escapeHtml_(nombreVisita)}</b>\n` +
              `🏆 ${escapeHtml_(liga.nombre)} | ⏱️ Min ${minuto}'\n` +
              `📊 Remates: <b>${totalRemates}</b> (${statsLocal.remates}-${statsVisita.remates})\n` +
              `🚩 Córners: <b>${totalCorners}</b> (${statsLocal.corners}-${statsVisita.corners})\n\n` +
              `🎯 <i>Lectura:</i> Marcador cerrado con alto volumen real. Audita línea <b>.5</b> de Córners o Remates en Betano (stake <b>0.25u–0.5u</b>).`;

            enviarTelegram_(msg);
            cache.put(claveAsedio, '1', INPLAY_CONFIG.CACHE_SEGUNDOS);
            alertasEnviadas++;
          }
        }

        // 3. DETECTOR DE VENTANA DE CASH OUT SOBRE BOLETOS PENDIENTES
        if (pendientes.length > 0 && minuto >= 45) {
          alertasEnviadas += verificarCashOutPartido_(
            ev.id, nombreLocal, nombreVisita, statsLocal, statsVisita, pendientes, cache
          );
        }
      });
    } catch (err) {
      registrarLog_('MonitorInPlay', `${liga.slug}: ${err.message}`);
    }
  });

  // ── B. ESCÁNER DE BALONCESTO AL DESCANSO (TEAM TOTALS) ──
  alertasEnviadas += escanearBaloncestoDescanso_(cache);

  if (alertasEnviadas > 0) {
    registrarLog_('MonitorInPlay', `Alertas In-Play enviadas: ${alertasEnviadas}`);
  }
}

/**
 * Escanea NBA, NCAA y WNBA al medio tiempo para detectar Team Totals disparados.
 */
function escanearBaloncestoDescanso_(cache) {
  let enviadas = 0;

  INPLAY_CONFIG.LIGAS_BASKET.forEach(liga => {
    try {
      const url = `https://site.api.espn.com/apis/site/v2/sports/${liga.ruta}/scoreboard`;
      const resp = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
      if (resp.getResponseCode() !== 200) return;

      const data = JSON.parse(resp.getContentText());
      const events = data.events || [];

      events.forEach(ev => {
        const comp = ev.competitions && ev.competitions[0];
        if (!comp) return;

        const tipoEstado = comp.status && comp.status.type && comp.status.type.name;
        if (tipoEstado !== 'STATUS_HALFTIME') return; // Solo al medio tiempo

        const home = comp.competitors.find(c => c.homeAway === 'home');
        const away = comp.competitors.find(c => c.homeAway === 'away');
        if (!home || !away) return;

        const partido = `${away.team.displayName} @ ${home.team.displayName}`;
        const overUnder = comp.odds && comp.odds[0] && Number(comp.odds[0].overUnder);
        const lineaEquipo = overUnder > 0 ? (overUnder / 2) : liga.lineaFallback;

        [home, away].forEach(c => {
          const ptsMT = Number(c.score || 0);
          const clave = `inplay_tt_${ev.id}_${c.team.id}`;
          if (cache.get(clave)) return;

          const msg = evaluarTeamTotalDescanso_(partido, liga.nombre, c.team.displayName, ptsMT, lineaEquipo);
          if (msg) {
            enviarTelegram_(msg);
            cache.put(clave, '1', INPLAY_CONFIG.CACHE_SEGUNDOS);
            enviadas++;
          }
        });
      });
    } catch (err) {
      registrarLog_('MonitorInPlay', `${liga.ruta}: ${err.message}`);
    }
  });

  return enviadas;
}

/**
 * Cruza boletos Pendientes contra las estadísticas en vivo de un partido.
 */
function verificarCashOutPartido_(eventId, nombreLocal, nombreVisita, statsLocal, statsVisita, pendientes, cache) {
  let enviadas = 0;
  const norm = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const locNorm = norm(nombreLocal);
  const visNorm = norm(nombreVisita);

  pendientes.forEach(b => {
    const partNorm = norm(b.partido);
    const coincide = partNorm.includes(locNorm.split(' ')[0]) || partNorm.includes(visNorm.split(' ')[0]);
    if (!coincide) return;

    const mercNorm = norm(b.mercado);
    const matchLinea = mercNorm.match(/(\d+(?:[.,]\d+)?)/);
    if (!matchLinea) return;
    const linea = parseFloat(matchLinea[1].replace(',', '.'));
    if (!linea || linea <= 0) return;

    let actual = 0;
    if (mercNorm.includes('remate') || mercNorm.includes('tiros totales')) {
      if (mercNorm.includes(locNorm.split(' ')[0])) actual = statsLocal.remates;
      else if (mercNorm.includes(visNorm.split(' ')[0])) actual = statsVisita.remates;
      else actual = statsLocal.remates + statsVisita.remates;
    } else if (mercNorm.includes('esquina') || mercNorm.includes('corner')) {
      if (mercNorm.includes(locNorm.split(' ')[0])) actual = statsLocal.corners;
      else if (mercNorm.includes(visNorm.split(' ')[0])) actual = statsVisita.corners;
      else actual = statsLocal.corners + statsVisita.corners;
    } else {
      return;
    }

    const progresoPct = Math.min(0.98, actual / linea);
    if (progresoPct >= 0.90) {
      const clave = `inplay_cashout_${eventId}_${b.fila}`;
      if (!cache.get(clave)) {
        const msg = evaluarVentanaCashOut_(b, progresoPct);
        if (msg) {
          enviarTelegram_(msg);
          cache.put(clave, '1', INPLAY_CONFIG.CACHE_SEGUNDOS);
          enviadas++;
        }
      }
    }
  });

  return enviadas;
}

/**
 * Lee los boletos actualmente en estado Pendiente desde la hoja de cálculo.
 */
function obtenerBoletosPendientesInPlay_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const hoja = ss.getSheetByName(CONFIG.HOJA_BOLETOS);
  if (!hoja || hoja.getLastRow() < 2) return [];

  const datos = hoja.getDataRange().getValues();
  const h = datos[0].map(x => String(x || '').trim().toLowerCase());
  const iPart = h.indexOf('partido');
  const iMerc = h.indexOf('mercado');
  const iCuota = h.indexOf('cuota');
  const iStk = h.indexOf('stake_cop') !== -1 ? h.indexOf('stake_cop') : h.indexOf('stake');
  const iEst = h.indexOf('estado');

  const res = [];
  for (let i = 1; i < datos.length; i++) {
    if (String(datos[i][iEst] || '').trim().toLowerCase() === 'pendiente') {
      res.push({
        fila: i + 1,
        partido: datos[i][iPart],
        mercado: datos[i][iMerc],
        cuota: datos[i][iCuota],
        stake_cop: datos[i][iStk]
      });
    }
  }
  return res;
}

/**
 * Extrae remates totales y córners desde el arreglo de estadísticas de ESPN.
 */
function extraerStatsInPlay_(statsArr) {
  let remates = 0;
  let corners = 0;
  statsArr.forEach(s => {
    const n = String(s.name || '').toLowerCase();
    const val = Number(s.displayValue || 0);
    if (n === 'totalshots' || n === 'shots') remates = val;
    if (n === 'woncorners' || n === 'corners') corners = val;
  });
  return { remates, corners };
}

/**
 * Activa el escáner automático cada 10 minutos.
 */
function activarTriggerInPlay() {
  desactivarTriggerInPlay();
  ScriptApp.newTrigger('escanearPartidosInPlay')
    .timeBased()
    .everyMinutes(10)
    .create();
  registrarLog_('MonitorInPlay', 'Trigger In-Play activado (cada 10 min, 07:00-23:59 COT).');
}

/**
 * Apaga el escáner automático cuando no quieras recibir alertas en vivo.
 */
function desactivarTriggerInPlay() {
  ScriptApp.getProjectTriggers().forEach(t => {
    if (t.getHandlerFunction() === 'escanearPartidosInPlay') {
      ScriptApp.deleteTrigger(t);
    }
  });
}

/**
 * 1. ALERTA EN VIVO DE TEAM TOTALS AL DESCANSO (NBA / NCAA / WNBA)
 * Dispara si un equipo al medio tiempo proyecta >= +6.5 pts sobre su línea.
 */
function evaluarTeamTotalDescanso_(partido, liga, equipo, puntosMT, lineaEquipo) {
  if (!puntosMT || !lineaEquipo) return null;

  const proyeccionFinal = puntosMT * 2;
  const margen = proyeccionFinal - lineaEquipo;

  if (margen >= 6.5) {
    return (
      `🏀 <b>ALERTA IN-PLAY: TEAM TOTAL (${escapeHtml_(liga)})</b>\n` +
      `🏟️ ${escapeHtml_(partido)}\n` +
      `🔥 <b>${escapeHtml_(equipo)}</b> lleva <b>${puntosMT} pts</b> al descanso\n` +
      `📈 Proyección: <b>${proyeccionFinal.toFixed(1)} pts</b> vs Línea <b>${lineaEquipo}</b> (Margen: <b>+${margen.toFixed(1)}</b>)\n` +
      `⚡ Revisar Over Team Total en Betano en vivo.`
    );
  }
  return null;
}

/**
 * 2. ALERTA DE VENTANA DE CASH OUT ALTO (>= 90% del retorno potencial)
 * Ideal para cerrar boletos como Remates/Esquinas cuando el rival ya baja ritmo.
 */
function evaluarVentanaCashOut_(boleto, progresoPct) {
  if (progresoPct < 0.90) return null;

  const stake = Number(boleto.stake_cop || 0);
  const potencial = Math.round(stake * Number(boleto.cuota || 0));
  const cashoutEst = Math.round(potencial * progresoPct);
  const netoEst = cashoutEst - stake;

  return (
    `💵 <b>VENTANA DE CASH OUT ALTO (${Math.round(progresoPct * 100)}%)</b>\n` +
    `🏟️ <b>${escapeHtml_(boleto.partido)}</b>\n` +
    `🎯 ${escapeHtml_(boleto.mercado)} @<b>${boleto.cuota}</b>\n` +
    `💰 Cash Out est.: <b>$${cashoutEst.toLocaleString('es-CO')} COP</b> (Potencial: $${potencial.toLocaleString('es-CO')})\n` +
    `✅ Ganancia neta asegurada: <b>+$${netoEst.toLocaleString('es-CO')} COP</b>\n` +
    `⚡ Considera cerrar para rotar capital.`
  );
}
