import json, os, re, unicodedata, requests
from pathlib import Path

MARC_P, AUD_P, RES_P = Path("marcadores.json"), Path("data/auditoria_masiva.jsonl"), Path("data/resumen_roi.json")
FIN = {"ft", "final", "finished", "ended", "terminado", "finalizado", "aot", "ap", "post"}

def _n(t):
    return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode()).strip().lower()

def _cargar_marc():
    if not MARC_P.exists(): return []
    d = json.loads(MARC_P.read_text(encoding="utf-8"))
    raw = d if isinstance(d, list) else next((d[k] for k in ("eventos","marcadores","partidos","matches","games","data") if isinstance(d.get(k), list)), [])
    out = []
    for x in raw:
        if not isinstance(x, dict): continue
        st = str(x.get("estado") or x.get("status") or x.get("state") or "").lower()
        if st and not any(e in st for e in FIN): continue
        loc = x.get("local") or x.get("home") or x.get("equipo_local") or x.get("home_team") or ""
        vis = x.get("visitante") or x.get("away") or x.get("equipo_visitante") or x.get("away_team") or ""
        evt = x.get("partido") or x.get("evento") or x.get("match") or (f"{loc} vs {vis}" if loc and vis else "")
        gl = x.get("goles_local", x.get("score_home", x.get("home_score", x.get("puntos_local"))))
        gv = x.get("goles_visitante", x.get("score_away", x.get("away_score", x.get("puntos_visitante"))))
        if gl is None or gv is None:
            m = re.search(r"(\d+)\s*[-:]\s*(\d+)", str(x.get("marcador") or x.get("score") or ""))
            if not m: continue
            gl, gv = int(m.group(1)), int(m.group(2))
        try: gl, gv = float(gl), float(gv)
        except Exception: continue
        out.append({"k": _n(evt), "l": _n(loc), "v": _n(vis), "gl": gl, "gv": gv, "tot": gl + gv})
    return out

def _eval(mer, m):
    s, gl, gv, tot = _n(mer), m["gl"], m["gv"], m["tot"]
    mo = re.search(r"(?:mas de|over)\s*(\d+(?:\.\d+)?)", s)
    if mo: l = float(mo.group(1)); return "GANADO" if tot > l else ("NULO" if tot == l else "PERDIDO")
    mu = re.search(r"(?:menos de|under)\s*(\d+(?:\.\d+)?)", s)
    if mu: l = float(mu.group(1)); return "GANADO" if tot < l else ("NULO" if tot == l else "PERDIDO")
    if "ambos anotan" in s or "btts" in s:
        ok = gl > 0 and gv > 0
        return ("GANADO" if not ok else "PERDIDO") if "no" in s.split() else ("GANADO" if ok else "PERDIDO")
    if "1x" in s.split(): return "GANADO" if gl >= gv else "PERDIDO"
    if "x2" in s.split(): return "GANADO" if gv >= gl else "PERDIDO"
    if "sin empate" in s or "dnb" in s:
        if gl == gv: return "NULO"
        if "local" in s or (m["l"] and m["l"] in s): return "GANADO" if gl > gv else "PERDIDO"
        if "visitante" in s or (m["v"] and m["v"] in s): return "GANADO" if gv > gl else "PERDIDO"
    if any(k in s for k in ("ganador", "moneyline", "local", "visitante", "empate")):
        if "empate" in s: return "GANADO" if gl == gv else "PERDIDO"
        if "local" in s or (m["l"] and m["l"] in s): return "GANADO" if gl > gv else "PERDIDO"
        if "visitante" in s or (m["v"] and m["v"] in s): return "GANADO" if gv > gl else "PERDIDO"
    return "PENDIENTE"

def enviar_tg(res):
    tk, cid = os.getenv("TELEGRAM_BOT_TOKEN", "").strip(), os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not tk or not cid or not res.get("total_picks"): return
    lns = [f"📊 <b>ROI PICKGENIUS</b> | Picks: <b>{res['total_picks']}</b> (✅{res['ganados']} ❌{res['perdidos']} ⏳{res['pendientes']})",
           f"💰 Neto: <b>{res['beneficio_neto']:+.2f}u</b> | 📈 ROI: <b>{res['roi_global_pct']:+.2f}%</b>"]
    for d, v in sorted(res["por_deporte"].items(), key=lambda x: x[1]["roi_pct"], reverse=True):
        ic = "🟢" if v["roi_pct"] > 0 else ("🔴" if v["roi_pct"] < 0 else "⚪")
        lns.append(f"{ic} <b>{d}:</b> {v['ganados']}G-{v['perdidos']}P | ROI <b>{v['roi_pct']:+.1f}%</b>")
    try: requests.post(f"https://api.telegram.org/bot{tk}/sendMessage", data={"chat_id": cid, "parse_mode": "HTML", "text": "\n".join(lns)}, timeout=15)
    except Exception as e: print(f"⚠️ TG: {e}")

def liquidar():
    if not AUD_P.exists(): print("⚠️ Sin data/auditoria_masiva.jsonl todavía."); return {}
    marcs = _cargar_marc()
    regs, por_dep = [], {}
    for ln in AUD_P.read_text(encoding="utf-8").splitlines():
        if not ln.strip(): continue
        try: r = json.loads(ln)
        except Exception: continue
        est = str(r.get("resultado") or "PENDIENTE").upper()
        if est == "PENDIENTE":
            pn = _n(r.get("partido") or r.get("evento"))
            m = next((x for x in marcs if pn and ((x["k"] and (pn in x["k"] or x["k"] in pn)) or (x["l"] and x["v"] and x["l"] in pn and x["v"] in pn))), None)
            if m: est = _eval(r.get("mercado", ""), m); r["marcador_final"] = f"{int(m['gl'])}-{int(m['gv'])}"
        c, sk = float(r.get("cuota") or 0), float(r.get("stake") or 1)
        ben = round(sk * (c - 1), 4) if est == "GANADO" else (round(-sk, 4) if est == "PERDIDO" else 0.0)
        r["resultado"], r["beneficio"] = est, ben
        regs.append(r)
        st = por_dep.setdefault(str(r.get("deporte") or "Otros"), {"total":0,"ganados":0,"perdidos":0,"nulos":0,"pendientes":0,"staked":0.0,"beneficio":0.0})
        st["total"] += 1
        if est == "GANADO": st["ganados"] += 1; st["staked"] += sk; st["beneficio"] += ben
        elif est == "PERDIDO": st["perdidos"] += 1; st["staked"] += sk; st["beneficio"] += ben
        elif est == "NULO": st["nulos"] += 1
        else: st["pendientes"] += 1
    AUD_P.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in regs) + ("\n" if regs else ""), encoding="utf-8")
    ts, tb = sum(v["staked"] for v in por_dep.values()), sum(v["beneficio"] for v in por_dep.values())
    for v in por_dep.values():
        v["staked"], v["beneficio"] = round(v["staked"], 2), round(v["beneficio"], 2)
        v["roi_pct"] = round((v["beneficio"] / v["staked"]) * 100, 2) if v["staked"] > 0 else 0.0
    res = {"total_picks": len(regs), "ganados": sum(v["ganados"] for v in por_dep.values()), "perdidos": sum(v["perdidos"] for v in por_dep.values()),
           "pendientes": sum(v["pendientes"] for v in por_dep.values()), "staked_total": round(ts, 2), "beneficio_neto": round(tb, 2),
           "roi_global_pct": round((tb / ts) * 100, 2) if ts > 0 else 0.0, "por_deporte": por_dep}
    RES_P.parent.mkdir(parents=True, exist_ok=True)
    RES_P.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"📊 Liquidación OK | Picks:{res['total_picks']} G:{res['ganados']} P:{res['perdidos']} Pend:{res['pendientes']} | ROI:{res['roi_global_pct']}%")
    enviar_tg(res)
    sincronizar_roi_sheet(res)
    return res

def sincronizar_roi_sheet(res: dict) -> None:
    import os, urllib.request
    from datetime import datetime, timezone
    url = (
        os.getenv("WEBAPP_URL")
        or os.getenv("GOOGLE_SCRIPT_URL")
        or os.getenv("APPS_SCRIPT_URL")
        or "https://script.google.com/macros/s/AKfycbxCiL5UD_82iR2kx2WAe-H64w9sy5vf0Vnefzr-kkYYCC51Waj_AwAywLRJkJSU3VEA/exec"
    )
    por_dep_out = {}
    for dep, d in (res.get("por_deporte") or {}).items():
        por_dep_out[dep] = {
            "total": d.get("total", 0),
            "ganados": d.get("ganados", 0),
            "perdidos": d.get("perdidos", 0),
            "pendientes": d.get("pendientes", 0),
            "neto": d.get("beneficio", d.get("neto", 0.0)),
            "roi_pct": d.get("roi_pct", 0.0),
        }
    payload = {
        "action": "sync_roi",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_picks": res.get("total_picks", 0),
        "ganados": res.get("ganados", 0),
        "perdidos": res.get("perdidos", 0),
        "pendientes": res.get("pendientes", 0),
        "beneficio_neto": res.get("beneficio_neto", 0.0),
        "roi_global_pct": res.get("roi_global_pct", 0.0),
        "por_deporte": por_dep_out,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print("[sync_roi] Sheet:", resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"[sync_roi] Error enviando a Sheet: {exc}")

if __name__ == "__main__":
    liquidar()
