"""
Liquidador automático PickGenius:
Cruza marcadores.json contra data/auditoria_masiva.jsonl,
marca GANADO / PERDIDO / NULO / PENDIENTE y calcula el ROI real por deporte.
"""
import json
import os
import requests
import re
import unicodedata
from pathlib import Path

MARCADORES_PATH = Path("marcadores.json")
AUDITORIA_PATH = Path("data/auditoria_masiva.jsonl")
RESUMEN_PATH = Path("data/resumen_roi.json")

ESTADOS_FINALES = {"ft", "final", "finished", "ended", "terminado", "finalizado", "aot", "ap", "post"}


def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def _extraer_marcadores(data) -> list[dict]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for k in ("eventos", "marcadores", "partidos", "matches", "games", "data"):
            if isinstance(data.get(k), list):
                return [x for x in data[k] if isinstance(x, dict)]
    return []


def _parsear_marcador(item: dict) -> dict | None:
    estado = str(item.get("estado") or item.get("status") or item.get("state") or "").strip().lower()
    if estado and not any(e in estado for e in ESTADOS_FINALES):
        return None

    local = item.get("local") or item.get("home") or item.get("equipo_local") or item.get("home_team") or ""
    visita = item.get("visitante") or item.get("away") or item.get("equipo_visitante") or item.get("away_team") or ""
    partido = item.get("partido") or item.get("evento") or item.get("match") or (f"{local} vs {visita}" if local and visita else "")

    gl = item.get("goles_local", item.get("score_home", item.get("home_score", item.get("puntos_local"))))
    gv = item.get("goles_visitante", item.get("score_away", item.get("away_score", item.get("puntos_visitante"))))

    if gl is None or gv is None:
        marcador_str = str(item.get("marcador") or item.get("score") or "")
        m = re.search(r"(\d+)\s*[-:]\s*(\d+)", marcador_str)
        if m:
            gl, gv = int(m.group(1)), int(m.group(2))
        else:
            return None

    try:
        gl, gv = float(gl), float(gv)
    except (TypeError, ValueError):
        return None

    return {
        "clave": _norm(partido),
        "local": _norm(local),
        "visita": _norm(visita),
        "gl": gl,
        "gv": gv,
        "total": gl + gv,
    }


def _buscar_marcador(pick: dict, marcadores: list[dict]) -> dict | None:
    p_norm = _norm(pick.get("partido") or pick.get("evento") or "")
    if not p_norm:
        return None
    for m in marcadores:
        if m["clave"] and (p_norm == m["clave"] or p_norm in m["clave"] or m["clave"] in p_norm):
            return m
        if m["local"] and m["visita"] and m["local"] in p_norm and m["visita"] in p_norm:
            return m
    return None


def _evaluar_pick(mercado: str, m: dict) -> str:
    mer = _norm(mercado)
    gl, gv, total = m["gl"], m["gv"], m["total"]

    # 1. Totales (Over / Under)
    m_over = re.search(r"(?:mas de|over)\s*(\d+(?:\.\d+)?)", mer)
    if m_over:
        linea = float(m_over.group(1))
        if total > linea:
            return "GANADO"
        return "NULO" if total == linea else "PERDIDO"

    m_under = re.search(r"(?:menos de|under)\s*(\d+(?:\.\d+)?)", mer)
    if m_under:
        linea = float(m_under.group(1))
        if total < linea:
            return "GANADO"
        return "NULO" if total == linea else "PERDIDO"

    # 2. Ambos anotan (BTTS)
    if "ambos anotan" in mer or "btts" in mer:
        anotaron = gl > 0 and gv > 0
        if "no" in mer.split():
            return "GANADO" if not anotaron else "PERDIDO"
        return "GANADO" if anotaron else "PERDIDO"

    # 3. Doble oportunidad
    if "1x" in mer.split():
        return "GANADO" if gl >= gv else "PERDIDO"
    if "x2" in mer.split():
        return "GANADO" if gv >= gl else "PERDIDO"

    # 4. Sin empate (DNB)
    if "sin empate" in mer or "dnb" in mer:
        if gl == gv:
            return "NULO"
        if "local" in mer or (m["local"] and m["local"] in mer):
            return "GANADO" if gl > gv else "PERDIDO"
        if "visitante" in mer or (m["visita"] and m["visita"] in mer):
            return "GANADO" if gv > gl else "PERDIDO"

    # 5. Ganador directo / Moneyline
    if any(k in mer for k in ("ganador", "moneyline", "local", "visitante", "empate")):
        if "empate" in mer:
            return "GANADO" if gl == gv else "PERDIDO"
        if "local" in mer or (m["local"] and m["local"] in mer):
            return "GANADO" if gl > gv else "PERDIDO"
        if "visitante" in mer or (m["visita"] and m["visita"] in mer):
            return "GANADO" if gv > gl else "PERDIDO"

    # Mercados de props/estadísticas sin boxscore detallado quedan pendientes
    return "PENDIENTE"


def liquidar() -> dict:
    if not AUDITORIA_PATH.exists():
        print("⚠️ No existe data/auditoria_masiva.jsonl todavía.")
        return {}

    marcadores_raw = []
    if MARCADORES_PATH.exists():
        try:
            marcadores_raw = _extraer_marcadores(json.loads(MARCADORES_PATH.read_text(encoding="utf-8")))
        except Exception as exc:
            print(f"⚠️ Error leyendo marcadores.json: {exc}")

    marcadores = [p for x in marcadores_raw if (p := _parsear_marcador(x))]

    lineas = [ln for ln in AUDITORIA_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
    registros = []
    por_deporte: dict[str, dict] = {}

    for ln in lineas:
        try:
            reg = json.loads(ln)
        except json.JSONDecodeError:
            continue

        estado_actual = str(reg.get("resultado") or "PENDIENTE").upper()
        if estado_actual == "PENDIENTE":
            m = _buscar_marcador(reg, marcadores)
            if m:
                estado_actual = _evaluar_pick(reg.get("mercado", ""), m)
                reg["resultado"] = estado_actual
                reg["marcador_final"] = f"{int(m['gl'])}-{int(m['gv'])}"

        cuota = float(reg.get("cuota") or 0.0)
        stake = float(reg.get("stake") or 1.0)

        if estado_actual == "GANADO":
            beneficio = round(stake * (cuota - 1.0), 4)
        elif estado_actual == "PERDIDO":
            beneficio = round(-stake, 4)
        else:
            beneficio = 0.0

        reg["resultado"] = estado_actual
        reg["beneficio"] = beneficio
        registros.append(reg)

        dep = str(reg.get("deporte") or "Otros").strip()
        st = por_deporte.setdefault(dep, {"total": 0, "ganados": 0, "perdidos": 0, "nulos": 0, "pendientes": 0, "staked": 0.0, "beneficio": 0.0})
        st["total"] += 1
        if estado_actual == "GANADO":
            st["ganados"] += 1
            st["staked"] += stake
            st["beneficio"] += beneficio
        elif estado_actual == "PERDIDO":
            st["perdidos"] += 1
            st["staked"] += stake
            st["beneficio"] += beneficio
        elif estado_actual == "NULO":
            st["nulos"] += 1
        else:
            st["pendientes"] += 1

    # Guardar jsonl actualizado
    AUDITORIA_PATH.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in registros) + ("\n" if registros else ""),
        encoding="utf-8",
    )

    # Calcular ROI por deporte y global
    tot_staked = sum(v["staked"] for v in por_deporte.values())
    tot_ben = sum(v["beneficio"] for v in por_deporte.values())
    tot_g = sum(v["ganados"] for v in por_deporte.values())
    tot_p = sum(v["perdidos"] for v in por_deporte.values())

    for v in por_deporte.values():
        v["staked"] = round(v["staked"], 2)
        v["beneficio"] = round(v["beneficio"], 2)
        v["roi_pct"] = round((v["beneficio"] / v["staked"]) * 100.0, 2) if v["staked"] > 0 else 0.0
        decididos = v["ganados"] + v["perdidos"]
        v["winrate_pct"] = round((v["ganados"] / decididos) * 100.0, 2) if decididos > 0 else 0.0

    resumen = {
        "total_picks": len(registros),
        "ganados": tot_g,
        "perdidos": tot_p,
        "pendientes": sum(v["pendientes"] for v in por_deporte.values()),
        "staked_total": round(tot_staked, 2),
        "beneficio_neto": round(tot_ben, 2),
        "roi_global_pct": round((tot_ben / tot_staked) * 100.0, 2) if tot_staked > 0 else 0.0,
        "por_deporte": por_deporte,
    }

    RESUMEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESUMEN_PATH.write_text(json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"📊 Liquidación lista | Picks: {resumen['total_picks']} | G: {tot_g} | P: {tot_p} | Pend: {resumen['pendientes']} | ROI Global: {resumen['roi_global_pct']}%")
    for dep, v in sorted(por_deporte.items(), key=lambda x: x[1]["roi_pct"], reverse=True):
        print(f"   • {dep}: G:{v['ganados']} P:{v['perdidos']} Pend:{v['pendientes']} | Beneficio: {v['beneficio']} | ROI: {v['roi_pct']}%")
    enviar_resumen_telegram(resumen)
    return resumen



def enviar_resumen_telegram(resumen: dict) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("ℹ️ Telegram omitido (faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID).")
        return
    if not resumen or resumen.get("total_picks", 0) == 0:
        print("ℹ️ Sin picks para reportar en Telegram.")
        return

    lineas = [
        "📊 <b>RESUMEN ROI PICKGENIUS</b>",
        f"🎯 Picks: <b>{resumen['total_picks']}</b> (✅ {resumen['ganados']} | ❌ {resumen['perdidos']} | ⏳ {resumen['pendientes']})",
        f"💰 Beneficio neto: <b>{resumen['beneficio_neto']:+.2f} u</b>",
        f"📈 ROI Global: <b>{resumen['roi_global_pct']:+.2f}%</b>",
        "",
        "<b>Por deporte:</b>",
    ]
    for dep, v in sorted(resumen.get("por_deporte", {}).items(), key=lambda x: x[1]["roi_pct"], reverse=True):
        emoji = "🟢" if v["roi_pct"] > 0 else ("🔴" if v["roi_pct"] < 0 else "⚪")
        lineas.append(f"{emoji} <b>{dep}:</b> {v['ganados']}G-{v['perdidos']}P | ROI <b>{v['roi_pct']:+.1f}%</b> ({v['beneficio']:+.2f}u)")

    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "parse_mode": "HTML", "text": "\n".join(lineas)},
            timeout=15,
        )
        if resp.ok:
            print("📨 Resumen de ROI enviado a Telegram.")
        else:
            print(f"⚠️ Telegram respondió {resp.status_code}: {resp.text[:120]}")
    except Exception as exc:
        print(f"⚠️ Error enviando resumen a Telegram: {exc}")


if __name__ == "__main__":
    liquidar()
