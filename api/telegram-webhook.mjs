const APPS_SCRIPT_URL =
  process.env.APPS_SCRIPT_WEBHOOK ||
  "https://script.google.com/macros/s/AKfycbxCiL5UD_82iR2kx2WAe-H64w9sy5vf0Vnefzr-kkYYCC51Waj_AwAywLRJkJSU3VEA/exec";

export default async function handler(req, res) {
  if (req.method !== "POST") {
    return res.status(200).json({ ok: true, service: "pickgenius-telegram-bridge" });
  }

  try {
    const payload = typeof req.body === "string" ? req.body : JSON.stringify(req.body || {});
    await fetch(APPS_SCRIPT_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: payload,
      redirect: "follow",
    });
  } catch (err) {
    console.error("Error reenviando a Apps Script:", err);
  }

  return res.status(200).json({ ok: true });
}