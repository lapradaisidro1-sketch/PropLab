#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab Quant Engine · Paso 3
Califica historial y construye vistas HTML mobile-first (MST / Hermosillo):
  - sitio/picks.html   (Dashboard Principal: Top 10 Edge, Juegos Hoy, Historial)
  - sitio/index.html   (Props Hoy + Mi Boleto / Parlay Builder)
  - sitio/equipos.html (Equipos Hoy: Pace, Bajas, Usage Rate, FGA, Potential Assists)
"""

import json
import os
from datetime import datetime, timezone, timedelta

try:
    from zoneinfo import ZoneInfo
    TZ_MST = ZoneInfo("America/Hermosillo")
except Exception:
    TZ_MST = timezone(timedelta(hours=-7))

SITIO_DIR = "sitio"
DATA_PATH = os.path.join(SITIO_DIR, "data.json")
EQUIPOS_PATH = os.path.join(SITIO_DIR, "equipos.json")
HISTORIAL_PATH = os.path.join(SITIO_DIR, "historial.json")
CACHE_PATH = os.path.join(SITIO_DIR, ".cache_odds_us.json")


def asegurar_archivos_base():
    os.makedirs(SITIO_DIR, exist_ok=True)
    if not os.path.exists(HISTORIAL_PATH):
        with open(HISTORIAL_PATH, "w", encoding="utf-8") as f:
            json.dump([], f, ensure_ascii=False, indent=2)
    if not os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump({}, f, ensure_ascii=False)


def leer_json(ruta, default):
    if not os.path.exists(ruta):
        return default
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def guardar_json(ruta, data):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def to_float(val, default=0.0):
    try:
        if val is None or val == "":
            return default
        if isinstance(val, str):
            val = val.replace("%", "").replace("+", "").strip()
        return float(val)
    except Exception:
        return default


def to_int(val, default=0):
    try:
        if val is None or val == "":
            return default
        return int(round(float(val)))
    except Exception:
        return default


def normalizar_partido(g, idx):
    local = g.get("local") or g.get("home") or g.get("home_team") or g.get("equipo_local") or "Local"
    visita = g.get("visitante") or g.get("away") or g.get("away_team") or g.get("equipo_visitante") or "Visitante"
    liga = str(g.get("liga") or g.get("league") or g.get("sport") or "NBA").upper()
    hora = g.get("hora_mst") or g.get("hora") or g.get("time_mst") or g.get("time") or "HOY MST"

    pred_l = to_int(
        g.get("marcador_local")
        or g.get("pred_local")
        or g.get("score_home")
        or g.get("proy_local"),
        0,
    )
    pred_v = to_int(
        g.get("marcador_visitante")
        or g.get("pred_visitante")
        or g.get("score_away")
        or g.get("proy_visitante"),
        0,
    )

    prob_l = to_float(g.get("prob_local") or g.get("win_prob_home"), 50.0)
    if 0 < prob_l <= 1.0:
        prob_l = round(prob_l * 100, 1)
    prob_v = to_float(g.get("prob_visitante") or g.get("win_prob_away"), round(100.0 - prob_l, 1))
    if 0 < prob_v <= 1.0:
        prob_v = round(prob_v * 100, 1)

    pace = to_float(g.get("pace") or g.get("ritmo") or g.get("posesiones"), 0.0)
    total_proy = to_float(g.get("total_proyectado") or g.get("total_proj"), pred_l + pred_v)
    total_linea = to_float(g.get("total_linea") or g.get("over_under") or g.get("total"), 0.0)
    spread = g.get("spread") or g.get("handicap") or "N/D"

    bajas_raw = g.get("bajas") or g.get("injuries") or g.get("ausencias") or []
    bajas = []
    if isinstance(bajas_raw, list):
        for b in bajas_raw:
            if isinstance(b, dict):
                nombre = b.get("jugador") or b.get("player") or b.get("nombre") or "Jugador"
                est = b.get("estado") or b.get("status") or "OUT"
                eq = b.get("equipo") or b.get("team") or ""
                bajas.append({"jugador": nombre, "estado": est, "equipo": eq})
            elif isinstance(b, str):
                bajas.append({"jugador": b, "estado": "OUT", "equipo": ""})

    impacto = (
        g.get("impacto_bajas")
        or g.get("analisis")
        or g.get("resumen")
        or g.get("notes")
        or "Simulación ajustada por rotación activa, ritmo proyectado (Pace) y eficiencia reciente."
    )

    return {
        "id": str(g.get("id") or g.get("game_id") or f"game_{idx}"),
        "liga": liga,
        "hora_mst": str(hora),
        "local": str(local),
        "visitante": str(visita),
        "marcador_local": pred_l,
        "marcador_visitante": pred_v,
        "prob_local": round(prob_l, 1),
        "prob_visitante": round(prob_v, 1),
        "pace": round(pace, 1),
        "total_proyectado": round(total_proy, 1),
        "total_linea": round(total_linea, 1),
        "spread": str(spread),
        "bajas": bajas,
        "impacto": str(impacto),
    }


def normalizar_prop(p, idx):
    liga = str(p.get("liga") or p.get("league") or "NBA").upper()
    jugador = str(p.get("jugador") or p.get("player") or p.get("nombre") or f"Jugador {idx+1}")
    equipo = str(p.get("equipo") or p.get("team") or "")
    rival = str(p.get("rival") or p.get("opponent") or "")
    partido = str(p.get("partido") or p.get("matchup") or (f"{rival} @ {equipo}" if equipo and rival else equipo))
    mercado = str(p.get("mercado") or p.get("stat") or p.get("market") or p.get("tipo") or "Puntos")

    linea = to_float(p.get("linea") or p.get("line"), 0.0)
    proy = to_float(p.get("proyeccion") or p.get("proj") or p.get("media_sim") or p.get("projection"), linea)

    prob_over = to_float(p.get("prob_over") or p.get("probabilidad_over"), 0.0)
    prob_under = to_float(p.get("prob_under") or p.get("probabilidad_under"), 0.0)
    prob_directa = to_float(p.get("probabilidad") or p.get("prob") or p.get("win_prob"), 0.0)

    if 0 < prob_over <= 1.0:
        prob_over *= 100.0
    if 0 < prob_under <= 1.0:
        prob_under *= 100.0
    if 0 < prob_directa <= 1.0:
        prob_directa *= 100.0

    lado_raw = str(p.get("lado") or p.get("pick") or p.get("side") or "").upper()
    if lado_raw in ("OVER", "ALTA", "MAS", "MÁS"):
        lado = "OVER"
    elif lado_raw in ("UNDER", "BAJA", "MENOS"):
        lado = "UNDER"
    else:
        if prob_over > 0 or prob_under > 0:
            lado = "OVER" if prob_over >= prob_under else "UNDER"
        else:
            lado = "OVER" if proy >= linea else "UNDER"

    if prob_directa > 0:
        prob = prob_directa
    elif lado == "OVER" and prob_over > 0:
        prob = prob_over
    elif lado == "UNDER" and prob_under > 0:
        prob = prob_under
    else:
        diff = abs(proy - linea)
        base = max(linea, 1.0)
        prob = min(78.0, max(51.0, 52.0 + (diff / base) * 45.0))

    momio = to_int(p.get("momio") or p.get("odds") or p.get("american_odds"), -110)
    if momio == 0:
        momio = -110

    if momio < 0:
        imp_prob = (abs(momio) / (abs(momio) + 100.0)) * 100.0
    else:
        imp_prob = (100.0 / (momio + 100.0)) * 100.0

    edge = to_float(p.get("edge") or p.get("ev"), prob - imp_prob)
    kelly = to_float(p.get("kelly"), max(0.0, round(edge * 0.25, 2)))

    minutos = to_float(p.get("minutos_proy") or p.get("minutos") or p.get("minutes"), 0.0)
    usage_delta = to_float(p.get("uso_delta") or p.get("usage_boost") or p.get("usage_delta"), 0.0)
    fga_proy = to_float(p.get("fga_proy") or p.get("fga"), 0.0)
    pot_ast = to_float(p.get("potential_assists") or p.get("pot_ast"), 0.0)

    razon = str(
        p.get("razon")
        or p.get("notas")
        or p.get("baja_relacionada")
        or p.get("analysis")
        or f"Proy. {proy:.1f} vs línea {linea:.1f} ({lado})"
    )

    return {
        "id": str(p.get("id") or f"prop_{idx}_{jugador}_{mercado}"),
        "liga": liga,
        "jugador": jugador,
        "equipo": equipo,
        "rival": rival,
        "partido": partido,
        "mercado": mercado,
        "linea": round(linea, 2),
        "proyeccion": round(proy, 2),
        "lado": lado,
        "probabilidad": round(prob, 1),
        "momio": momio,
        "edge": round(edge, 2),
        "kelly": round(kelly, 2),
        "minutos": round(minutos, 1),
        "usage_delta": round(usage_delta, 1),
        "fga_proy": round(fga_proy, 1),
        "pot_ast": round(pot_ast, 1),
        "razon": razon,
    }


def normalizar_equipos(equipos_raw, partidos, props):
    lista = []
    if isinstance(equipos_raw, dict):
        if "equipos" in equipos_raw and isinstance(equipos_raw["equipos"], list):
            lista = equipos_raw["equipos"]
        elif "teams" in equipos_raw and isinstance(equipos_raw["teams"], list):
            lista = equipos_raw["teams"]
        else:
            for k, v in equipos_raw.items():
                if isinstance(v, dict):
                    item = dict(v)
                    item.setdefault("equipo", k)
                    lista.append(item)
    elif isinstance(equipos_raw, list):
        lista = equipos_raw

    normalizados = []
    for idx, eq in enumerate(lista):
        if not isinstance(eq, dict):
            continue
        nombre = str(eq.get("equipo") or eq.get("team") or eq.get("nombre") or f"Equipo {idx+1}")
        liga = str(eq.get("liga") or eq.get("league") or "NBA").upper()
        rival = str(eq.get("rival") or eq.get("opponent") or "")
        condicion = str(eq.get("condicion") or eq.get("home_away") or "HOY")
        pace = to_float(eq.get("pace") or eq.get("ritmo"), 0.0)
        pts_proy = to_float(eq.get("puntos_proy") or eq.get("score_proj") or eq.get("proy_pts"), 0.0)
        off_rtg = to_float(eq.get("off_rtg") or eq.get("ortg"), 0.0)
        def_rtg = to_float(eq.get("def_rtg") or eq.get("drtg"), 0.0)
        bajas = eq.get("bajas") or eq.get("injuries") or []
        beneficiados = eq.get("beneficiados") or eq.get("jugadores_clave") or eq.get("players") or []

        normalizados.append({
            "equipo": nombre,
            "liga": liga,
            "rival": rival,
            "condicion": condicion,
            "pace": round(pace, 1),
            "puntos_proy": round(pts_proy, 1),
            "off_rtg": round(off_rtg, 1),
            "def_rtg": round(def_rtg, 1),
            "bajas": bajas if isinstance(bajas, list) else [],
            "beneficiados": beneficiados if isinstance(beneficiados, list) else [],
        })

    if not normalizados and partidos:
        for p in partidos:
            for side, eq_name, opp_name, pts in [
                ("LOCAL", p["local"], p["visitante"], p["marcador_local"]),
                ("VISITA", p["visitante"], p["local"], p["marcador_visitante"]),
            ]:
                eq_props = [pr for pr in props if pr["equipo"].lower() == eq_name.lower()][:4]
                benef = [
                    {
                        "jugador": pr["jugador"],
                        "mercado": pr["mercado"],
                        "proyeccion": pr["proyeccion"],
                        "linea": pr["linea"],
                        "minutos": pr["minutos"],
                        "usage_delta": pr["usage_delta"],
                        "fga": pr["fga_proy"],
                        "pot_ast": pr["pot_ast"],
                    }
                    for pr in eq_props
                ]
                eq_bajas = [
                    b for b in p["bajas"]
                    if not b.get("equipo") or b.get("equipo", "").lower() == eq_name.lower()
                ]
                normalizados.append({
                    "equipo": eq_name,
                    "liga": p["liga"],
                    "rival": opp_name,
                    "condicion": side,
                    "pace": p["pace"],
                    "puntos_proy": pts,
                    "off_rtg": 0.0,
                    "def_rtg": 0.0,
                    "bajas": eq_bajas,
                    "beneficiados": benef,
                })

    return normalizados


def actualizar_historial(historial_raw, top10_hoy, fecha_mst_str, data_raw):
    if isinstance(historial_raw, dict):
        registros = historial_raw.get("picks", [])
    elif isinstance(historial_raw, list):
        registros = historial_raw
    else:
        registros = []

    box_scores = data_raw.get("box_scores") or data_raw.get("resultados") or {}
    existentes_ids = set()

    for reg in registros:
        if not isinstance(reg, dict):
            continue
        rid = str(reg.get("id") or "")
        existentes_ids.add(rid)
        estado = str(reg.get("estado") or "PENDIENTE").upper()
        if estado == "PENDIENTE" and isinstance(box_scores, dict):
            jug = reg.get("jugador", "")
            merc = str(reg.get("mercado", "")).lower()
            stats_jug = box_scores.get(jug)
            if isinstance(stats_jug, dict):
                real_val = None
                for k, v in stats_jug.items():
                    if merc in str(k).lower():
                        real_val = to_float(v, None)
                        break
                if real_val is not None:
                    linea = to_float(reg.get("linea"), 0.0)
                    lado = str(reg.get("lado", "OVER")).upper()
                    reg["resultado_real"] = real_val
                    if real_val == linea:
                        reg["estado"] = "PUSH"
                    elif (lado == "OVER" and real_val > linea) or (lado == "UNDER" and real_val < linea):
                        reg["estado"] = "GANADO"
                    else:
                        reg["estado"] = "PERDIDO"

    for pick in top10_hoy[:5]:
        uid = f"{fecha_mst_str}_{pick['jugador']}_{pick['mercado']}_{pick['lado']}"
        if uid not in existentes_ids:
            registros.insert(0, {
                "id": uid,
                "fecha": fecha_mst_str,
                "liga": pick["liga"],
                "jugador": pick["jugador"],
                "partido": pick["partido"],
                "mercado": pick["mercado"],
                "lado": pick["lado"],
                "linea": pick["linea"],
                "proyeccion": pick["proyeccion"],
                "momio": pick["momio"],
                "edge": pick["edge"],
                "probabilidad": pick["probabilidad"],
                "resultado_real": None,
                "estado": "PENDIENTE",
            })
            existentes_ids.add(uid)

    registros = registros[:150]
    guardar_json(HISTORIAL_PATH, registros)
    return registros


BASE_CSS = r"""
:root {
  --bg: #0b0f17;
  --bg-card: #131a26;
  --bg-card-2: #192233;
  --border: #263248;
  --text: #f1f5f9;
  --text-muted: #94a3b8;
  --accent: #10b981;
  --accent-soft: rgba(16, 185, 129, 0.14);
  --blue: #3b82f6;
  --blue-soft: rgba(59, 130, 246, 0.14);
  --amber: #f59e0b;
  --amber-soft: rgba(245, 158, 11, 0.14);
  --red: #ef4444;
  --red-soft: rgba(239, 68, 68, 0.14);
  --shadow: 0 8px 24px rgba(0, 0, 0, 0.32);
}
body.light {
  --bg: #f4f6fa;
  --bg-card: #ffffff;
  --bg-card-2: #f8fafc;
  --border: #e2e8f0;
  --text: #0f172a;
  --text-muted: #475569;
  --accent: #059669;
  --accent-soft: rgba(5, 150, 105, 0.12);
  --blue: #2563eb;
  --blue-soft: rgba(37, 99, 235, 0.12);
  --amber: #d97706;
  --amber-soft: rgba(217, 119, 6, 0.12);
  --red: #dc2626;
  --red-soft: rgba(220, 38, 38, 0.12);
  --shadow: 0 4px 16px rgba(15, 23, 42, 0.08);
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.45;
  padding-bottom: 92px;
  transition: background 0.2s, color 0.2s;
}
.topbar {
  position: sticky;
  top: 0;
  z-index: 50;
  background: var(--bg-card);
  border-bottom: 1px solid var(--border);
  padding: 12px 16px;
}
.topbar-inner {
  max-width: 1180px;
  margin: 0 auto;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
}
.brand-logo {
  background: linear-gradient(135deg, #10b981, #3b82f6);
  color: #fff;
  font-weight: 800;
  font-size: 14px;
  padding: 6px 10px;
  border-radius: 8px;
  letter-spacing: 0.5px;
}
.brand-title { font-weight: 800; font-size: 17px; }
.brand-sub { font-size: 11px; color: var(--text-muted); }
.nav-links {
  display: flex;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
}
.nav-links a {
  text-decoration: none;
  color: var(--text-muted);
  font-weight: 600;
  font-size: 13px;
  padding: 7px 12px;
  border-radius: 8px;
  border: 1px solid transparent;
  white-space: nowrap;
}
.nav-links a.active {
  background: var(--accent-soft);
  color: var(--accent);
  border-color: rgba(16, 185, 129, 0.35);
}
.theme-btn {
  background: var(--bg-card-2);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 7px 10px;
  font-size: 13px;
  cursor: pointer;
}
.container {
  max-width: 1180px;
  margin: 0 auto;
  padding: 16px;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
  margin-bottom: 18px;
}
.kpi-card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px 14px;
  box-shadow: var(--shadow);
}
.kpi-label { font-size: 11px; text-transform: uppercase; color: var(--text-muted); letter-spacing: 0.5px; }
.kpi-val { font-size: 21px; font-weight: 800; margin-top: 2px; }
.kpi-sub { font-size: 11px; color: var(--accent); margin-top: 2px; }
.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 20px 0 12px;
}
.section-head h2 { font-size: 18px; font-weight: 800; }
.pill-group { display: flex; flex-wrap: wrap; gap: 6px; }
.pill {
  background: var(--bg-card);
  color: var(--text-muted);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}
.pill.active {
  background: var(--blue);
  color: #fff;
  border-color: var(--blue);
}
.grid-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(310px, 1fr));
  gap: 12px;
}
.card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px;
  box-shadow: var(--shadow);
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.badge {
  font-size: 11px;
  font-weight: 800;
  padding: 3px 8px;
  border-radius: 6px;
  letter-spacing: 0.3px;
}
.badge-nba { background: rgba(249, 115, 22, 0.16); color: #fb923c; }
.badge-nhl { background: rgba(56, 189, 248, 0.16); color: #38bdf8; }
.badge-nfl { background: rgba(168, 85, 247, 0.16); color: #c084fc; }
.badge-edge { background: var(--accent-soft); color: var(--accent); }
.badge-over { background: var(--accent-soft); color: var(--accent); }
.badge-under { background: var(--amber-soft); color: var(--amber); }
.badge-out { background: var(--red-soft); color: var(--red); }
.player-name { font-size: 16px; font-weight: 800; }
.matchup-txt { font-size: 12px; color: var(--text-muted); }
.metrics-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
  background: var(--bg-card-2);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 8px;
  text-align: center;
}
.m-lbl { font-size: 10px; color: var(--text-muted); text-transform: uppercase; }
.m-val { font-size: 14px; font-weight: 800; margin-top: 1px; }
.reason-box {
  font-size: 12px;
  color: var(--text-muted);
  background: var(--bg-card-2);
  border-left: 3px solid var(--accent);
  padding: 7px 10px;
  border-radius: 6px;
}
.btn-add {
  width: 100%;
  padding: 9px;
  border-radius: 9px;
  border: 1px solid var(--border);
  background: var(--bg-card-2);
  color: var(--text);
  font-weight: 700;
  font-size: 13px;
  cursor: pointer;
}
.btn-add.added {
  background: var(--accent);
  color: #fff;
  border-color: var(--accent);
}
.score-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--bg-card-2);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 14px;
}
.team-col { display: flex; flex-direction: column; gap: 2px; }
.team-name { font-weight: 800; font-size: 15px; }
.team-prob { font-size: 11px; color: var(--text-muted); }
.score-num { font-size: 22px; font-weight: 900; color: var(--accent); }
.filter-bar {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 8px;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px;
  margin-bottom: 14px;
}
.input-ctrl {
  width: 100%;
  background: var(--bg-card-2);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 13px;
}
.table-wrap {
  overflow-x: auto;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
}
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); }
th { font-size: 11px; text-transform: uppercase; color: var(--text-muted); background: var(--bg-card-2); }
.boleto-bar {
  position: fixed;
  bottom: 0;
  left: 0;
  right: 0;
  background: var(--bg-card);
  border-top: 2px solid var(--accent);
  padding: 10px 16px;
  z-index: 60;
  box-shadow: 0 -6px 20px rgba(0,0,0,0.35);
}
.boleto-inner {
  max-width: 1180px;
  margin: 0 auto;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.empty-msg {
  background: var(--bg-card);
  border: 1px dashed var(--border);
  border-radius: 12px;
  padding: 24px;
  text-align: center;
  color: var(--text-muted);
  font-size: 14px;
}
"""

COMMON_JS = r"""
function initTheme() {
  const saved = localStorage.getItem('proplab_theme');
  if (saved === 'light') document.body.classList.add('light');
  updateThemeBtn();
}
function toggleTheme() {
  document.body.classList.toggle('light');
  localStorage.setItem('proplab_theme', document.body.classList.contains('light') ? 'light' : 'dark');
  updateThemeBtn();
}
function updateThemeBtn() {
  const btn = document.getElementById('themeBtn');
  if (btn) btn.textContent = document.body.classList.contains('light') ? 'Modo Oscuro' : 'Modo Claro';
}
function getBoleto() {
  try {
    return JSON.parse(localStorage.getItem('proplab_boleto') || '[]');
  } catch (e) {
    return [];
  }
}
function saveBoleto(arr) {
  localStorage.setItem('proplab_boleto', JSON.stringify(arr));
  renderBoletoBar();
}
function togglePickBoleto(pickObj) {
  const list = getBoleto();
  const idx = list.findIndex(x => x.id === pickObj.id);
  if (idx >= 0) {
    list.splice(idx, 1);
  } else {
    list.push(pickObj);
  }
  saveBoleto(list);
  if (typeof renderAll === 'function') renderAll();
}
function americanToDecimal(odds) {
  const o = Number(odds) || -110;
  return o > 0 ? (o / 100) + 1 : (100 / Math.abs(o)) + 1;
}
function decimalToAmerican(dec) {
  if (dec <= 1.01) return -10000;
  if (dec >= 2.0) return '+' + Math.round((dec - 1) * 100);
  return Math.round(-100 / (dec - 1));
}
function renderBoletoBar() {
  const bar = document.getElementById('boletoBar');
  if (!bar) return;
  const list = getBoleto();
  if (list.length === 0) {
    bar.style.display = 'none';
    return;
  }
  bar.style.display = 'block';
  let decTotal = 1;
  let probTotal = 1;
  list.forEach(item => {
    decTotal *= americanToDecimal(item.momio);
    probTotal *= ((Number(item.probabilidad) || 55) / 100);
  });
  const amTotal = decimalToAmerican(decTotal);
  const stake = Number((document.getElementById('stakeInput') || {}).value || 200);
  const payout = (stake * decTotal).toFixed(2);
  const summaryEl = document.getElementById('boletoSummary');
  if (summaryEl) {
    summaryEl.innerHTML = '<strong>Mi Boleto (' + list.length + ' legs)</strong> · Momio Parlay: <span style="color:var(--accent);font-weight:800">' + amTotal + '</span> · Prob. Sim: <strong>' + (probTotal * 100).toFixed(1) + '%</strong> · Cobro est. ($' + stake + '): <strong style="color:var(--accent)">$' + payout + '</strong>';
  }
}
function leagueBadge(liga) {
  const l = (liga || 'NBA').toUpperCase();
  const cls = l === 'NHL' ? 'badge-nhl' : (l === 'NFL' ? 'badge-nfl' : 'badge-nba');
  return '<span class="badge ' + cls + '">' + l + '</span>';
}
function formatOdds(o) {
  const n = Number(o) || -110;
  return n > 0 ? '+' + n : '' + n;
}
"""

HTML_PICKS = r"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>PropLab · Top 10 Picks, Juegos Hoy e Historial (MST)</title>
  <style>__BASE_CSS__</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-logo">PROPLAB</span>
        <div>
          <div class="brand-title">Dashboard Cuantitativo</div>
          <div class="brand-sub">Fecha MST: __FECHA_MST__ · Act: __ACTUALIZADO_MST__ · 10,000 Sims</div>
        </div>
      </div>
      <nav class="nav-links">
        <a href="picks.html" class="active">Top 10 &amp; Juegos</a>
        <a href="index.html">Props &amp; Boleto</a>
        <a href="equipos.html">Equipos Hoy</a>
        <button id="themeBtn" class="theme-btn" onclick="toggleTheme()">Modo Claro</button>
      </nav>
    </div>
  </header>

  <main class="container">
    <section class="kpi-grid" id="kpiGrid"></section>

    <div class="section-head">
      <h2>Top 10 Mejores Apuestas Hoy (Por Edge %)</h2>
      <div class="pill-group" id="ligaPills">
        <button class="pill active" data-liga="TODOS" onclick="setLiga('TODOS')">TODOS</button>
        <button class="pill" data-liga="NBA" onclick="setLiga('NBA')">NBA</button>
        <button class="pill" data-liga="NHL" onclick="setLiga('NHL')">NHL</button>
        <button class="pill" data-liga="NFL" onclick="setLiga('NFL')">NFL</button>
      </div>
    </div>
    <section class="grid-cards" id="top10Grid"></section>

    <div class="section-head">
      <h2>Juegos Hoy (Horario MST · Marcador Pronosticado &amp; Bajas)</h2>
    </div>
    <section class="grid-cards" id="juegosGrid"></section>

    <div class="section-head">
      <h2>Historial Calificado</h2>
      <div class="pill-group" id="histPills">
        <button class="pill active" data-est="TODOS" onclick="setHistFilter('TODOS')">Todos</button>
        <button class="pill" data-est="GANADO" onclick="setHistFilter('GANADO')">Ganados</button>
        <button class="pill" data-est="PERDIDO" onclick="setHistFilter('PERDIDO')">Perdidos</button>
        <button class="pill" data-est="PENDIENTE" onclick="setHistFilter('PENDIENTE')">Pendientes</button>
      </div>
    </div>
    <section class="table-wrap" id="historialWrap"></section>
  </main>

  <div class="boleto-bar" id="boletoBar" style="display:none">
    <div class="boleto-inner">
      <div id="boletoSummary" style="font-size:13px"></div>
      <div style="display:flex;gap:8px">
        <a href="index.html" class="pill active" style="text-decoration:none">Ver / Armar Parlay</a>
        <button class="pill" onclick="saveBoleto([]);renderAll()">Limpiar</button>
      </div>
    </div>
  </div>

  <script id="proplab-data" type="application/json">__JSON_PAYLOAD__</script>
  <script>
    __COMMON_JS__
    const DB = JSON.parse(document.getElementById('proplab-data').textContent);
    let ligaFiltro = 'TODOS';
    let histFiltro = 'TODOS';

    function setLiga(l) {
      ligaFiltro = l;
      document.querySelectorAll('#ligaPills .pill').forEach(b => {
        b.classList.toggle('active', b.dataset.liga === l);
      });
      renderAll();
    }

    function setHistFilter(e) {
      histFiltro = e;
      document.querySelectorAll('#histPills .pill').forEach(b => {
        b.classList.toggle('active', b.dataset.est === e);
      });
      renderHistorial();
    }

    function renderKPIs() {
      const hist = DB.historial || [];
      const ganados = hist.filter(x => x.estado === 'GANADO').length;
      const perdidos = hist.filter(x => x.estado === 'PERDIDO').length;
      const totalDec = ganados + perdidos;
      const winRate = totalDec > 0 ? ((ganados / totalDec) * 100).toFixed(1) + '%' : 'N/D';
      const topEdge = (DB.top10 && DB.top10.length > 0) ? '+' + DB.top10[0].edge + '%' : '0.0%';

      document.getElementById('kpiGrid').innerHTML =
        '<div class="kpi-card"><div class="kpi-label">Juegos Hoy (MST)</div><div class="kpi-val">' + DB.partidos.length + '</div><div class="kpi-sub">NBA · NHL · NFL</div></div>' +
        '<div class="kpi-card"><div class="kpi-label">Props Simulados</div><div class="kpi-val">' + DB.props.length + '</div><div class="kpi-sub">10,000 escenarios c/u</div></div>' +
        '<div class="kpi-card"><div class="kpi-label">Mejor Edge Hoy</div><div class="kpi-val" style="color:var(--accent)">' + topEdge + '</div><div class="kpi-sub">Valor esperado +EV</div></div>' +
        '<div class="kpi-card"><div class="kpi-label">Récord Historial</div><div class="kpi-val">' + ganados + '-' + perdidos + '</div><div class="kpi-sub">Efectividad: ' + winRate + '</div></div>';
    }

    function renderTop10() {
      const grid = document.getElementById('top10Grid');
      const boleto = getBoleto();
      let items = (DB.props || []).slice();
      if (ligaFiltro !== 'TODOS') {
        items = items.filter(p => p.liga === ligaFiltro);
      }
      items.sort((a, b) => (b.edge - a.edge) || (b.probabilidad - a.probabilidad));
      items = items.slice(0, 10);

      if (items.length === 0) {
        grid.innerHTML = '<div class="empty-msg">No hay player props disponibles para este filtro en la cartelera de hoy (MST).</div>';
        return;
      }

      grid.innerHTML = items.map((p, idx) => {
        const added = boleto.some(x => x.id === p.id);
        const sideCls = p.lado === 'OVER' ? 'badge-over' : 'badge-under';
        const dataStr = encodeURIComponent(JSON.stringify(p));
        return '<article class="card">' +
          '<div class="card-top">' +
            '<div style="display:flex;align-items:center;gap:6px">' +
              '<span class="badge" style="background:var(--blue-soft);color:var(--blue)">#' + (idx + 1) + '</span>' +
              leagueBadge(p.liga) +
            '</div>' +
            '<span class="badge badge-edge">EDGE +' + p.edge + '% · Prob ' + p.probabilidad + '%</span>' +
          '</div>' +
          '<div>' +
            '<div class="player-name">' + p.jugador + '</div>' +
            '<div class="matchup-txt">' + p.partido + ' · <strong>' + p.mercado + '</strong></div>' +
          '</div>' +
          '<div class="metrics-row">' +
            '<div><div class="m-lbl">Pick &amp; Línea</div><div class="m-val"><span class="badge ' + sideCls + '">' + p.lado + ' ' + p.linea + '</span></div></div>' +
            '<div><div class="m-lbl">Proy. Sim</div><div class="m-val" style="color:var(--accent)">' + p.proyeccion + '</div></div>' +
            '<div><div class="m-lbl">Momio</div><div class="m-val">' + formatOdds(p.momio) + '</div></div>' +
          '</div>' +
          '<div class="reason-box">' + p.razon + '</div>' +
          '<button class="btn-add ' + (added ? 'added' : '') + '" onclick="togglePickBoleto(JSON.parse(decodeURIComponent(\'' + dataStr + '\')))">' +
            (added ? 'En Mi Boleto ✓' : '+ Agregar a Mi Boleto') +
          '</button>' +
        '</article>';
      }).join('');
    }

    function renderJuegos() {
      const grid = document.getElementById('juegosGrid');
      let games = DB.partidos || [];
      if (ligaFiltro !== 'TODOS') {
        games = games.filter(g => g.liga === ligaFiltro);
      }
      if (games.length === 0) {
        grid.innerHTML = '<div class="empty-msg">Sin partidos programados para hoy (MST) en esta liga.</div>';
        return;
      }

      grid.innerHTML = games.map(g => {
        const bajasHtml = (g.bajas && g.bajas.length > 0)
          ? g.bajas.map(b => '<span class="badge badge-out" style="margin:2px 4px 2px 0;display:inline-block">' + b.jugador + ' (' + b.estado + ')</span>').join('')
          : '<span style="font-size:12px;color:var(--text-muted)">Sin bajas mayores reportadas</span>';

        return '<article class="card">' +
          '<div class="card-top">' +
            leagueBadge(g.liga) +
            '<span class="matchup-txt"><strong>' + g.hora_mst + '</strong> · Total Proy: ' + g.total_proyectado + '</span>' +
          '</div>' +
          '<div class="score-box">' +
            '<div class="team-col"><span class="team-name">' + g.visitante + '</span><span class="team-prob">Prob: ' + g.prob_visitante + '%</span></div>' +
            '<div class="score-num">' + g.marcador_visitante + ' - ' + g.marcador_local + '</div>' +
            '<div class="team-col" style="text-align:right"><span class="team-name">' + g.local + '</span><span class="team-prob">Prob: ' + g.prob_local + '%</span></div>' +
          '</div>' +
          '<div><div class="m-lbl" style="margin-bottom:4px">Reporte de Bajas</div>' + bajasHtml + '</div>' +
          '<div class="reason-box">' + g.impacto + '</div>' +
        '</article>';
      }).join('');
    }

    function renderHistorial() {
      const wrap = document.getElementById('historialWrap');
      let hist = DB.historial || [];
      if (histFiltro !== 'TODOS') {
        hist = hist.filter(h => h.estado === histFiltro);
      }
      if (hist.length === 0) {
        wrap.innerHTML = '<div class="empty-msg">Aún no hay registros en esta categoría del historial.</div>';
        return;
      }
      const rows = hist.slice(0, 40).map(h => {
        const stCls = h.estado === 'GANADO' ? 'badge-over' : (h.estado === 'PERDIDO' ? 'badge-out' : 'badge-under');
        const realTxt = (h.resultado_real !== null && h.resultado_real !== undefined) ? h.resultado_real : '-';
        return '<tr>' +
          '<td>' + h.fecha + '</td>' +
          '<td>' + leagueBadge(h.liga) + '</td>' +
          '<td><strong>' + h.jugador + '</strong><br><span class="matchup-txt">' + h.partido + '</span></td>' +
          '<td>' + h.mercado + ' <strong>' + h.lado + ' ' + h.linea + '</strong></td>' +
          '<td>' + h.proyeccion + '</td>' +
          '<td>' + realTxt + '</td>' +
          '<td>+' + h.edge + '%</td>' +
          '<td><span class="badge ' + stCls + '">' + h.estado + '</span></td>' +
        '</tr>';
      }).join('');

      wrap.innerHTML = '<table><thead><tr><th>Fecha</th><th>Liga</th><th>Jugador</th><th>Pick</th><th>Proy</th><th>Real</th><th>Edge</th><th>Estado</th></tr></thead><tbody>' + rows + '</tbody></table>';
    }

    function renderAll() {
      renderKPIs();
      renderTop10();
      renderJuegos();
      renderHistorial();
      renderBoletoBar();
    }

    initTheme();
    renderAll();
  </script>
</body>
</html>
"""

HTML_INDEX = r"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>PropLab · Props Hoy y Constructor de Boleto (MST)</title>
  <style>__BASE_CSS__</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-logo">PROPLAB</span>
        <div>
          <div class="brand-title">Props Hoy + Mi Boleto</div>
          <div class="brand-sub">Fecha MST: __FECHA_MST__ · Act: __ACTUALIZADO_MST__</div>
        </div>
      </div>
      <nav class="nav-links">
        <a href="picks.html">Top 10 &amp; Juegos</a>
        <a href="index.html" class="active">Props &amp; Boleto</a>
        <a href="equipos.html">Equipos Hoy</a>
        <button id="themeBtn" class="theme-btn" onclick="toggleTheme()">Modo Claro</button>
      </nav>
    </div>
  </header>

  <main class="container">
    <div class="section-head">
      <h2>Mi Boleto / Parlay Builder</h2>
      <div style="display:flex;align-items:center;gap:8px">
        <label style="font-size:12px;color:var(--text-muted)">Apuesta ($):</label>
        <input id="stakeInput" type="number" value="200" min="10" step="10" class="input-ctrl" style="width:95px" oninput="renderBoletoPanel();renderBoletoBar()">
        <button class="pill" onclick="saveBoleto([]);renderAll()">Vaciar</button>
      </div>
    </div>
    <section class="card" id="boletoPanel" style="margin-bottom:18px"></section>

    <div class="section-head">
      <h2>Explorador de Player Props Hoy (<span id="countProps">0</span>)</h2>
    </div>
    <section class="filter-bar">
      <input id="searchInput" type="text" class="input-ctrl" placeholder="Buscar jugador, equipo o mercado..." oninput="renderProps()">
      <select id="ligaSelect" class="input-ctrl" onchange="renderProps()">
        <option value="TODOS">Todas las ligas (NBA/NHL/NFL)</option>
        <option value="NBA">NBA</option>
        <option value="NHL">NHL</option>
        <option value="NFL">NFL</option>
      </select>
      <select id="ladoSelect" class="input-ctrl" onchange="renderProps()">
        <option value="TODOS">Lado: OVER y UNDER</option>
        <option value="OVER">Solo OVER</option>
        <option value="UNDER">Solo UNDER</option>
      </select>
      <select id="edgeSelect" class="input-ctrl" onchange="renderProps()">
        <option value="0">Edge mínimo: Todos</option>
        <option value="2">Edge &ge; +2%</option>
        <option value="4">Edge &ge; +4%</option>
        <option value="6">Edge &ge; +6%</option>
      </select>
      <select id="sortSelect" class="input-ctrl" onchange="renderProps()">
        <option value="edge">Ordenar: Mayor Edge %</option>
        <option value="prob">Ordenar: Mayor Probabilidad %</option>
        <option value="player">Ordenar: Jugador A-Z</option>
      </select>
    </section>

    <section class="grid-cards" id="allPropsGrid"></section>
  </main>

  <script id="proplab-data" type="application/json">__JSON_PAYLOAD__</script>
  <script>
    __COMMON_JS__
    const DB = JSON.parse(document.getElementById('proplab-data').textContent);

    function renderBoletoPanel() {
      const panel = document.getElementById('boletoPanel');
      const list = getBoleto();
      if (list.length === 0) {
        panel.innerHTML = '<div class="matchup-txt">Tu boleto está vacío. Toca <strong>+ Agregar a Mi Boleto</strong> en cualquier prop para calcular momio combinado y probabilidad conjunta.</div>';
        return;
      }
      let decTotal = 1;
      let probTotal = 1;
      const legsHtml = list.map(item => {
        decTotal *= americanToDecimal(item.momio);
        probTotal *= ((Number(item.probabilidad) || 55) / 100);
        const dataStr = encodeURIComponent(JSON.stringify(item));
        return '<div style="display:flex;align-items:center;justify-content:space-between;padding:8px 10px;background:var(--bg-card-2);border:1px solid var(--border);border-radius:8px;gap:8px">' +
          '<div><strong>' + item.jugador + '</strong> · ' + item.mercado + ' <span class="badge ' + (item.lado === 'OVER' ? 'badge-over' : 'badge-under') + '">' + item.lado + ' ' + item.linea + '</span> <span class="matchup-txt">(' + formatOdds(item.momio) + ' · Prob ' + item.probabilidad + '%)</span></div>' +
          '<button class="pill" onclick="togglePickBoleto(JSON.parse(decodeURIComponent(\'' + dataStr + '\')))">Quitar</button>' +
        '</div>';
      }).join('');

      const amTotal = decimalToAmerican(decTotal);
      const stake = Number((document.getElementById('stakeInput') || {}).value || 200);
      const payout = (stake * decTotal).toFixed(2);
      const profit = (stake * (decTotal - 1)).toFixed(2);

      panel.innerHTML =
        '<div style="display:flex;flex-direction:column;gap:6px">' + legsHtml + '</div>' +
        '<div class="metrics-row" style="margin-top:8px">' +
          '<div><div class="m-lbl">Momio Parlay (' + list.length + ')</div><div class="m-val" style="color:var(--accent)">' + amTotal + '</div></div>' +
          '<div><div class="m-lbl">Prob. Simulada</div><div class="m-val">' + (probTotal * 100).toFixed(1) + '%</div></div>' +
          '<div><div class="m-lbl">Cobro / Ganancia</div><div class="m-val" style="color:var(--accent)">$' + payout + ' (+$' + profit + ')</div></div>' +
        '</div>';
    }

    function renderProps() {
      const q = (document.getElementById('searchInput').value || '').toLowerCase().trim();
      const liga = document.getElementById('ligaSelect').value;
      const lado = document.getElementById('ladoSelect').value;
      const minEdge = Number(document.getElementById('edgeSelect').value || 0);
      const sortBy = document.getElementById('sortSelect').value;
      const boleto = getBoleto();

      let list = (DB.props || []).filter(p => {
        if (liga !== 'TODOS' && p.liga !== liga) return false;
        if (lado !== 'TODOS' && p.lado !== lado) return false;
        if (Number(p.edge) < minEdge) return false;
        if (q) {
          const hay = (p.jugador + ' ' + p.equipo + ' ' + p.partido + ' ' + p.mercado).toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      if (sortBy === 'prob') {
        list.sort((a, b) => b.probabilidad - a.probabilidad);
      } else if (sortBy === 'player') {
        list.sort((a, b) => a.jugador.localeCompare(b.jugador));
      } else {
        list.sort((a, b) => (b.edge - a.edge) || (b.probabilidad - a.probabilidad));
      }

      document.getElementById('countProps').textContent = list.length;
      const grid = document.getElementById('allPropsGrid');

      if (list.length === 0) {
        grid.innerHTML = '<div class="empty-msg">Ningún player prop coincide con los filtros actuales.</div>';
        return;
      }

      grid.innerHTML = list.map(p => {
        const added = boleto.some(x => x.id === p.id);
        const sideCls = p.lado === 'OVER' ? 'badge-over' : 'badge-under';
        const dataStr = encodeURIComponent(JSON.stringify(p));
        return '<article class="card">' +
          '<div class="card-top">' +
            leagueBadge(p.liga) +
            '<span class="badge badge-edge">EDGE ' + (p.edge >= 0 ? '+' : '') + p.edge + '% · Prob ' + p.probabilidad + '%</span>' +
          '</div>' +
          '<div>' +
            '<div class="player-name">' + p.jugador + '</div>' +
            '<div class="matchup-txt">' + p.partido + ' · <strong>' + p.mercado + '</strong></div>' +
          '</div>' +
          '<div class="metrics-row">' +
            '<div><div class="m-lbl">Pick &amp; Línea</div><div class="m-val"><span class="badge ' + sideCls + '">' + p.lado + ' ' + p.linea + '</span></div></div>' +
            '<div><div class="m-lbl">Proy. Sim</div><div class="m-val" style="color:var(--accent)">' + p.proyeccion + '</div></div>' +
            '<div><div class="m-lbl">Momio</div><div class="m-val">' + formatOdds(p.momio) + '</div></div>' +
          '</div>' +
          '<div class="reason-box">' + p.razon + '</div>' +
          '<button class="btn-add ' + (added ? 'added' : '') + '" onclick="togglePickBoleto(JSON.parse(decodeURIComponent(\'' + dataStr + '\')))">' +
            (added ? 'En Mi Boleto ✓' : '+ Agregar a Mi Boleto') +
          '</button>' +
        '</article>';
      }).join('');
    }

    function renderAll() {
      renderBoletoPanel();
      renderProps();
    }

    initTheme();
    renderAll();
  </script>
</body>
</html>
"""

HTML_EQUIPOS = r"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>PropLab · Equipos Hoy, Pace, Bajas y Usage Rate (MST)</title>
  <style>__BASE_CSS__</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-logo">PROPLAB</span>
        <div>
          <div class="brand-title">Análisis de Equipos Hoy</div>
          <div class="brand-sub">Fecha MST: __FECHA_MST__ · Pace, Bajas, Usage Rate &amp; FGA</div>
        </div>
      </div>
      <nav class="nav-links">
        <a href="picks.html">Top 10 &amp; Juegos</a>
        <a href="index.html">Props &amp; Boleto</a>
        <a href="equipos.html" class="active">Equipos Hoy</a>
        <button id="themeBtn" class="theme-btn" onclick="toggleTheme()">Modo Claro</button>
      </nav>
    </div>
  </header>

  <main class="container">
    <div class="section-head">
      <h2>Equipos en Cartelera Hoy (MST)</h2>
      <div class="pill-group" id="eqLigaPills">
        <button class="pill active" data-liga="TODOS" onclick="setEqLiga('TODOS')">TODOS</button>
        <button class="pill" data-liga="NBA" onclick="setEqLiga('NBA')">NBA</button>
        <button class="pill" data-liga="NHL" onclick="setEqLiga('NHL')">NHL</button>
        <button class="pill" data-liga="NFL" onclick="setEqLiga('NFL')">NFL</button>
      </div>
    </div>
    <section class="grid-cards" id="equiposGrid"></section>
  </main>

  <script id="proplab-data" type="application/json">__JSON_PAYLOAD__</script>
  <script>
    __COMMON_JS__
    const DB = JSON.parse(document.getElementById('proplab-data').textContent);
    let eqLiga = 'TODOS';

    function setEqLiga(l) {
      eqLiga = l;
      document.querySelectorAll('#eqLigaPills .pill').forEach(b => {
        b.classList.toggle('active', b.dataset.liga === l);
      });
      renderEquipos();
    }

    function renderEquipos() {
      const grid = document.getElementById('equiposGrid');
      let teams = DB.equipos || [];
      if (eqLiga !== 'TODOS') {
        teams = teams.filter(t => t.liga === eqLiga);
      }
      if (teams.length === 0) {
        grid.innerHTML = '<div class="empty-msg">No hay datos de equipos disponibles para hoy (MST).</div>';
        return;
      }

      grid.innerHTML = teams.map(t => {
        const bajasHtml = (t.bajas && t.bajas.length > 0)
          ? t.bajas.map(b => {
              const nom = typeof b === 'string' ? b : (b.jugador || b.player || 'Baja');
              const est = typeof b === 'string' ? 'OUT' : (b.estado || b.status || 'OUT');
              return '<span class="badge badge-out" style="margin:2px 4px 2px 0;display:inline-block">' + nom + ' (' + est + ')</span>';
            }).join('')
          : '<span style="font-size:12px;color:var(--text-muted)">Plantilla completa / sin bajas clave</span>';

        const benefHtml = (t.beneficiados && t.beneficiados.length > 0)
          ? t.beneficiados.map(p => {
              const pName = p.jugador || p.player || 'Jugador';
              const pMerc = p.mercado || p.stat || 'Proy';
              const pProy = p.proyeccion || p.proj || '-';
              const extra = [];
              if (p.minutos) extra.push('Min: ' + p.minutos);
              if (p.usage_delta) extra.push('USG: ' + (p.usage_delta > 0 ? '+' : '') + p.usage_delta + '%');
              if (p.fga) extra.push('FGA: ' + p.fga);
              if (p.pot_ast) extra.push('PotAst: ' + p.pot_ast);
              return '<div style="display:flex;justify-content:space-between;align-items:center;padding:6px 8px;background:var(--bg-card-2);border-radius:7px;font-size:12px;margin-top:4px">' +
                '<div><strong>' + pName + '</strong><br><span class="matchup-txt">' + (extra.join(' · ') || pMerc) + '</span></div>' +
                '<div style="text-align:right"><span class="badge badge-edge">' + pMerc + ': ' + pProy + '</span></div>' +
              '</div>';
            }).join('')
          : '<div class="matchup-txt" style="margin-top:4px">Sin ajustes individuales destacados</div>';

        return '<article class="card">' +
          '<div class="card-top">' +
            leagueBadge(t.liga) +
            '<span class="matchup-txt">' + t.condicion + ' vs <strong>' + (t.rival || 'Rival') + '</strong></span>' +
          '</div>' +
          '<div class="player-name">' + t.equipo + '</div>' +
          '<div class="metrics-row">' +
            '<div><div class="m-lbl">Pts Proy.</div><div class="m-val" style="color:var(--accent)">' + (t.puntos_proy || '-') + '</div></div>' +
            '<div><div class="m-lbl">Pace / Ritmo</div><div class="m-val">' + (t.pace || '-') + '</div></div>' +
            '<div><div class="m-lbl">Off / Def Rtg</div><div class="m-val">' + (t.off_rtg || '-') + ' / ' + (t.def_rtg || '-') + '</div></div>' +
          '</div>' +
          '<div><div class="m-lbl" style="margin-bottom:4px">Bajas &amp; Estado Médico</div>' + bajasHtml + '</div>' +
          '<div><div class="m-lbl">Redistribución &amp; Jugadores Clave</div>' + benefHtml + '</div>' +
        '</article>';
      }).join('');
    }

    initTheme();
    renderEquipos();
  </script>
</body>
</html>
"""


def render_template(template_str, fecha_mst, actualizado_mst, json_payload):
    safe_json = json_payload.replace("</", "<\\/")
    return (
        template_str
        .replace("__BASE_CSS__", BASE_CSS)
        .replace("__COMMON_JS__", COMMON_JS)
        .replace("__FECHA_MST__", fecha_mst)
        .replace("__ACTUALIZADO_MST__", actualizado_mst)
        .replace("__JSON_PAYLOAD__", safe_json)
    )


def main():
    asegurar_archivos_base()

    ahora_mst = datetime.now(TZ_MST)
    fecha_mst_str = ahora_mst.strftime("%d/%m/%Y")
    actualizado_mst_str = ahora_mst.strftime("%d/%m/%Y %H:%M MST")

    data_raw = leer_json(DATA_PATH, {})
    if not isinstance(data_raw, dict):
        data_raw = {}

    equipos_raw = leer_json(EQUIPOS_PATH, {})
    historial_raw = leer_json(HISTORIAL_PATH, [])

    partidos_raw = data_raw.get("partidos") or data_raw.get("juegos") or data_raw.get("games") or []
    props_raw = data_raw.get("props") or data_raw.get("player_props") or []

    partidos = [normalizar_partido(g, i) for i, g in enumerate(partidos_raw) if isinstance(g, dict)]
    props = [normalizar_prop(p, i) for i, p in enumerate(props_raw) if isinstance(p, dict)]
    props.sort(key=lambda x: (x["edge"], x["probabilidad"]), reverse=True)

    top10 = props[:10]
    equipos = normalizar_equipos(equipos_raw, partidos, props)
    historial = actualizar_historial(historial_raw, top10, fecha_mst_str, data_raw)

    payload = {
        "fecha_mst": fecha_mst_str,
        "actualizado_mst": actualizado_mst_str,
        "partidos": partidos,
        "props": props,
        "top10": top10,
        "equipos": equipos,
        "historial": historial,
    }
    json_str = json.dumps(payload, ensure_ascii=False)

    vistas = {
        os.path.join(SITIO_DIR, "picks.html"): HTML_PICKS,
        os.path.join(SITIO_DIR, "index.html"): HTML_INDEX,
        os.path.join(SITIO_DIR, "equipos.html"): HTML_EQUIPOS,
    }

    for ruta_html, tpl in vistas.items():
        contenido = render_template(tpl, fecha_mst_str, actualizado_mst_str, json_str)
        with open(ruta_html, "w", encoding="utf-8") as f:
            f.write(contenido)

    print(
        f"[OK] Vistas HTML generadas en '{SITIO_DIR}/' | "
        f"Partidos: {len(partidos)} | Props: {len(props)} | Top 10: {len(top10)} | Historial: {len(historial)}"
    )


if __name__ == "__main__":
    main()
