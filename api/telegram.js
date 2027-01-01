export default async function handler(req, res) {
  if (req.method !== "POST") {
    return res.status(200).json({ ok: true, msg: "Webhook PickGenius activo" });
  }

  const {
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    APPS_SCRIPT_WEBHOOK,
    GEMINI_API_KEY,
  } = process.env;

  const forwardToAppsScript = async (updateObj) => {
    const targetUrl =
      APPS_SCRIPT_WEBHOOK ||
      "https://script.google.com/macros/s/AKfycbxCiL5UD_82iR2kx2WAe-H64w9sy5vf0Vnefzr-kkYYCC51Waj_AwAywLRJkJSU3VEA/exec";
    await fetch(targetUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updateObj),
      redirect: "follow",
    });
  };

  // Reenviar TODOS los botones inline (Auditar Betano, /panel, cierres, GitHub) a Apps Script
  if (req.body?.callback_query) {
    try {
      await forwardToAppsScript(req.body);
    } catch (err) {
      console.error("[telegram.js] Error reenviando callback_query:", err);
    }
    return res.status(200).json({ ok: true });
  }

  const message = req.body?.message;
  if (!message) return res.status(200).json({ ok: true });

  const chatId = String(message.chat?.id || "");
  if (TELEGRAM_CHAT_ID && chatId !== String(TELEGRAM_CHAT_ID).trim()) {
    return res.status(200).json({ ok: true });
  }

  const escHtml = (s) =>
    String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");

  const fmtCop = (n) => Math.round(Number(n || 0)).toLocaleString("es-CO");

  const sendTelegram = async (text) => {
    await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chatId, text, parse_mode: "HTML" }),
    });
  };

  const cargarEstado = async () => {
    if (!APPS_SCRIPT_WEBHOOK) {
      throw new Error("Falta APPS_SCRIPT_WEBHOOK en Vercel");
    }
    const r = await fetch(APPS_SCRIPT_WEBHOOK, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "estado" }),
      redirect: "follow",
    });
    const text = await r.text();
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      throw new Error(`Apps Script no devolvió JSON: ${text.slice(0, 120)}`);
    }
    if (!data?.ok || !data?.banca) {
      throw new Error(`Respuesta inesperada: ${text.slice(0, 120)}`);
    }
    return data;
  };

  try {
    let texto = (message.text || "").trim();

    if (message.voice?.file_id) {
      if (!GEMINI_API_KEY) {
        await sendTelegram("⚠️ Falta la variable GEMINI_API_KEY en Vercel.");
        return res.status(200).json({ ok: true });
      }

      const fileInfoRes = await fetch(
        `https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/getFile?file_id=${message.voice.file_id}`
      );
      const fileInfo = await fileInfoRes.json();
      const filePath = fileInfo?.result?.file_path;

      if (!filePath) {
        await sendTelegram("⚠️ No pude descargar la nota de voz.");
        return res.status(200).json({ ok: true });
      }

      const audioRes = await fetch(
        `https://api.telegram.org/file/bot${TELEGRAM_BOT_TOKEN}/${filePath}`
      );
      const audioBuffer = Buffer.from(await audioRes.arrayBuffer());
      const base64Audio = audioBuffer.toString("base64");

      const geminiRes = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key=${GEMINI_API_KEY}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            contents: [
              {
                parts: [
                  {
                    text: "Transcribe este audio en español y devuelve SOLO el comando que corresponde si aplica: /banca (si pregunta por saldo, banca, bóveda, rotación o unidad), /pendientes (si pregunta por boletos abiertos, activos o pendientes), /top (si pregunta por top eventos o partidos de hoy). Si no corresponde a ninguno, devuelve solo la transcripción exacta.",
                  },
                  {
                    inline_data: {
                      mime_type: "audio/ogg",
                      data: base64Audio,
                    },
                  },
                ],
              },
            ],
          }),
        }
      );

      const geminiData = await geminiRes.json();
      if (!geminiRes.ok || geminiData?.error) {
        await sendTelegram(
          `⚠️ Error de Gemini: ${escHtml(geminiData?.error?.message || geminiRes.status)}`
        );
        return res.status(200).json({ ok: true });
      }

      texto =
        geminiData?.candidates?.[0]?.content?.parts?.[0]?.text?.trim() || "";
    }

    const cmd = texto.toLowerCase().split(/\s+/)[0].split("@")[0];

    if (cmd === "/banca") {
      const d = await cargarEstado();
      const b = d.banca || {};
      const e = d.exposicion || {};
      const rg = d.riesgo || {};
      const stopTxt = rg.stopLossActivo ? "ACTIVO" : "Inactivo";
      await sendTelegram(
        `💰 <b>ESTADO DE BANCA PICKGENIUS (COP)</b>\n\n` +
          `• Banca Total: <b>$${fmtCop(b.bancaTotal)} COP</b>\n` +
          `• Bóveda (40%): <b>$${fmtCop(b.boveda40)} COP</b>\n` +
          `• Rotación (60%): <b>$${fmtCop(b.rotacion60)} COP</b>\n` +
          `• Unidad 1u: <b>$${fmtCop(b.unidad1u)} COP</b>\n` +
          `• En Juego (${e.boletosAbiertos || 0}): <b>$${fmtCop(e.stakeActivo)} COP</b> (${e.exposicionPct || 0}%)\n` +
          `• Cupo Libre: <b>$${fmtCop(e.cupoLibre)} COP</b>\n` +
          `• Stop-Loss Diario: <b>${stopTxt}</b> ($${fmtCop(rg.limiteStopLossCop)} COP)\n\n` +
          `<i>Actualizado: ${escHtml(d.updatedAt || "")}</i>`
      );
    } else if (cmd === "/pendientes") {
      const d = await cargarEstado();
      const pends =
        Array.isArray(d.activos) && d.activos.length
          ? d.activos
          : (d.recientes || []).filter(
              (x) => String(x.estado || "").toLowerCase() === "pendiente"
            );
      if (!pends.length) {
        await sendTelegram("✅ No tienes boletos pendientes ahora mismo.");
      } else {
        const lineas = [`📋 <b>BOLETOS ABIERTOS (${pends.length})</b>\n`];
        for (const p of pends.slice(0, 10)) {
          lineas.push(
            `• <b>${escHtml(p.partido)}</b> (${escHtml(p.fecha || "")})\n  <code>${escHtml(p.mercado)}</code> @ ${p.cuota} — $${fmtCop(p.stake)} COP`
          );
        }
        await sendTelegram(lineas.join("\n"));
      }
    } else if (cmd === "/top") {
      const r = await fetch("https://pickgenius-panel.vercel.app/cuotas-24h.json");
      if (!r.ok) {
        await sendTelegram("⚠️ No hay cuotas-24h.json disponible ahora mismo.");
      } else {
        const data = await r.json();
        const evs = (data.events || []).slice(0, 6);
        const lineas = ["🔥 <b>TOP EVENTOS BETANO CO (PRÓXIMAS HORAS)</b>\n"];
        for (const ev of evs) {
          lineas.push(`• <b>${escHtml(ev.name)}</b> (${escHtml(ev.league || "Tier-1")})`);
        }
        await sendTelegram(lineas.join("\n"));
      }
    } else if (texto.startsWith("/")) {
      // Reenviar comandos de Apps Script (/panel, /menu, /auditar, /saldo, /run, etc.)
      await forwardToAppsScript(req.body);
    } else {
      await sendTelegram(
        `🎙️ Escuché: <i>"${escHtml(texto || "sin texto")}"</i>\n\nComandos disponibles: /panel, /banca, /pendientes, /top`
      );
    }
  } catch (err) {
    await sendTelegram(`❌ Error interno: ${escHtml(err.message)}`);
  }

  return res.status(200).json({ ok: true });
}
