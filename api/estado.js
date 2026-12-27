export default async function handler(req, res) {
  const webhook = process.env.APPS_SCRIPT_WEBHOOK;
  const panelPass = process.env.PANEL_PASS;

  if (panelPass && req.headers['x-panel-pass'] !== panelPass) {
    return res.status(401).json({ ok: false, error: 'Clave del panel incorrecta' });
  }

  if (!webhook) {
    return res.status(500).json({ ok: false, error: 'Falta la variable APPS_SCRIPT_WEBHOOK en Vercel' });
  }

  try {
    const response = await fetch(webhook, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'estado' }),
      redirect: 'follow'
    });

    const text = await response.text();
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      return res.status(502).json({
        ok: false,
        error: 'Apps Script no devolvió JSON válido',
        preview: text.slice(0, 200)
      });
    }

    return res.status(200).json(data);
  } catch (err) {
    return res.status(500).json({ ok: false, error: err.message });
  }
}
