export default async function handler(req, res) {
  if (req.method !== "POST") {
    return res.status(200).json({ ok: true, msg: "Webhook PickGenius activo" });
  }

  const {
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    APPS_SCRIPT_WEBHOOK,
    SYNC_API_KEY,
    GEMINI_API_KEY,
  } = process.env;

  const message = req.body?.message;
  if (!message) return res.status(200).json({ ok: true });

  const chatId = String(message.chat?.id || "");
  if (TELEGRAM_CHAT_ID && chatId !== String(TELEGRAM_CHAT_ID)) {
    return res.status(200).json({ ok: true });
  }

  const sendTelegram = async (text) => {
    await fetch(`https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chatId, text, parse_mode: "HTML" }),
    });
  };

  try {
    let texto = (message.text || "").trim();

    if (message.voice?.file_id) {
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
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${GEMINI_API_KEY}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            contents: [
              {
                parts: [
                  {
                    text: "Transcribe este audio en español y devuelve SOLO el comando que corresponde si aplica: /banca (si pregunta por saldo, banca, bóveda o rotación), /pendientes (si pregunta por boletos abiertos o pendientes), /top (si pregunta por top eventos o partidos de hoy). Si no corresponde a ninguno, devuelve solo la transcripción exacta.",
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
      texto =
        geminiData?.candidates?.[0]?.content?.parts?.[0]?.text?.trim() || "";
    }

    const cmd = texto.toLowerCase().split(/\s+/)[0];

    const cargarDashboard = async () => {
      const url = `${APPS_SCRIPT_WEBHOOK}?key=${encodeURIComponent(
        SYNC_API_KEY || ""
      )}&action=dashboard`;
      const r = await fetch(url);
      return await r.json();
    };

    if (cmd === "/banca") {
      const d = await cargarDashboard();
      const b = d.banca || {};
      const e = d.exposicion || {};
      await sendTelegram(
        `💰 <b>ESTADO DE BANCA PICKGENIUS (COP)</b>\n\n` +
          `• Bóveda (40%): <b>$${Math.round(b.boveda40 || 0).toLocaleString("es-CO")} COP</b>\n` +
          `• Rotación (60%): <b>$${Math.round(b.rotacion60 || 0).toLocaleString("es-CO")} COP</b>\n` +
          `• Unidad 1u: <b>$${Math.round(b.unidad1u || 0).toLocaleString("es-CO")} COP</b>\n` +
          `• Cupo Libre: <b>$${Math.round(e.cupoLibre || 0).toLocaleString("es-CO")} COP</b>`
      );
    } else if (cmd === "/pendientes") {
      const d = await cargarDashboard();
      const pends = (d.recientes || []).filter(
        (x) => String(x.estado || "").toLowerCase() === "pendiente"
      );
      if (!pends.length) {
        await sendTelegram("✅ No tienes boletos pendientes ahora mismo.");
      } else {
        const lineas = ["📋 <b>BOLETOS ABIERTOS (PENDIENTES)</b>\n"];
        for (const p of pends.slice(0, 10)) {
          const stake = Math.round(Number(p.stake || 0)).toLocaleString("es-CO");
          lineas.push(
            `• <b>${p.partido}</b> | <code>${p.mercado}</code> @ ${p.cuota} ($${stake} COP)`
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
          lineas.push(`• <b>${ev.name}</b> (${ev.league || "Tier-1"})`);
        }
        await sendTelegram(lineas.join("\n"));
      }
    } else {
      await sendTelegram(
        `🎙️ Escuché: <i>"${texto || "sin texto"}"</i>\n\nComandos disponibles: /banca, /pendientes, /top`
      );
    }
  } catch (err) {
    await sendTelegram(`❌ Error interno: ${err.message}`);
  }

  return res.status(200).json({ ok: true });
}
