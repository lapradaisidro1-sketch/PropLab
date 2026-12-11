#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab - Calificador Histórico Automático y Generador Unificado de Vistas Mobile-First
Genera:
  - sitio/picks.html   (📊 Dashboard Principal: Top 10 Picks, Juegos Hoy, Historial)
  - sitio/index.html   (🔥 Props Hoy: Explorador interactivo + Parlay «Mi boleto»)
  - sitio/equipos.html (🛡️ Equipos Hoy: Tendencias y rachas respaldadas/contradichas)
  - sitio/historial.json (Auditoría automática cruzando resultados reales de ESPN)
Librería estándar de Python 3 exclusivamente.
"""

import datetime
import html
import json
import os
import time
import urllib.request

MST = datetime.timezone(datetime.timedelta(hours=-7))

DIRECTORIO_SITIO = "sitio"
ARCHIVO_DATA = os.path.join(DIRECTORIO_SITIO, "data.json")
ARCHIVO_EQUIPOS = os.path.join(DIRECTORIO_SITIO, "equipos.json")
ARCHIVO_HISTORIAL = os.path.join(DIRECTORIO_SITIO, "historial.json")

ARCHIVO_HTML_PICKS = os.path.join(DIRECTORIO_SITIO, "picks.html")
ARCHIVO_HTML_INDEX = os.path.join(DIRECTORIO_SITIO, "index.html")
ARCHIVO_HTML_EQUIPOS = os.path.join(DIRECTORIO_SITIO, "equipos.html")

RUTAS_ESPN = {
    "NBA": "basketball/nba",
    "NHL": "hockey/nhl",
    "NFL": "football/nfl",
}


def esc(texto):
    return html.escape(str(texto if texto is not None else ""))


def fmt_momio(m):
    try:
        val = int(m)
        return f"+{val}" if val > 0 else str(val)
    except (TypeError, ValueError):
        return "-110"


def momio_a_unidades_ganadas(momio):
    val = int(momio)
    if val > 0:
        return round(val / 100.0, 2)
    return round(100.0 / abs(val), 2)


def consultar_resultados_espn(deporte, fecha_yyyymmdd):
    path = RUTAS_ESPN.get(deporte)
    if not path:
        return {}
    url = f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={fecha_yyyymmdd}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 PropLab-Auditor/1.0"})
    try:
        time.sleep(0.45)
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return {}

    resultados = {}
    for ev in data.get("events") or []:
        eid = str(ev.get("id", ""))
        comp = (ev.get("competitions") or [{}])[0]
        estado_obj = ((comp.get("status") or {}).get("type") or {})
        completado = bool(estado_obj.get("completed", False))
        estado_nombre = estado_obj.get("name", "")
        competidores = comp.get("competitors") or []
        if len(competidores) < 2:
            continue
        loc = next((c for c in competidores if c.get("homeAway") == "home"), competidores[0])
        vis = next((c for c in competidores if c.get("homeAway") == "away"), competidores[1])
        try:
            pts_loc = float((loc.get("score") or {}).get("value", 0))
            pts_vis = float((vis.get("score") or {}).get("value", 0))
        except (TypeError, ValueError):
            pts_loc, pts_vis = 0.0, 0.0

        resultados[eid] = {
            "completado": completado,
            "cancelado": "POSTPONED" in estado_nombre or "CANCELED" in estado_nombre,
            "pts_local": pts_loc,
            "pts_visita": pts_vis,
            "local_nombre": ((loc.get("team") or {}).get("shortDisplayName")) or "",
        }
    return resultados


def consultar_boxscore_jugador_espn(deporte, evento_id, jugador_id, mercado_codigo):
    path = RUTAS_ESPN.get(deporte)
    if not path:
        return None
    url = f"https://site.api.espn.com/apis/site/v2/sports/{path}/summary?event={evento_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 PropLab-Auditor/1.0"})
    try:
        time.sleep(0.45)
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None

    box = (data.get("boxscore") or {}).get("players") or []
    for eq in box:
        for stat_grp in eq.get("statistics") or []:
            keys = [k.upper() for k in (stat_grp.get("keys") or stat_grp.get("labels") or [])]
            for ath_entry in stat_grp.get("athletes") or []:
                aid = str((ath_entry.get("athlete") or {}).get("id", ""))
                if aid != str(jugador_id):
                    continue
                if ath_entry.get("didNotPlay"):
                    return "DNP"
                stats = ath_entry.get("stats") or []
                mapa = dict(zip(keys, stats))
                try:
                    if deporte == "NBA":
                        pts = float(mapa.get("PTS", 0))
                        reb = float(mapa.get("REB", 0))
                        ast = float(mapa.get("AST", 0))
                        tpm = float(str(mapa.get("3PT", "0-0")).split("-")[0])
                        if mercado_codigo == "PTS":
                            return pts
                        if mercado_codigo == "REB":
                            return reb
                        if mercado_codigo == "AST":
                            return ast
                        if mercado_codigo == "3PM":
                            return tpm
                        if mercado_codigo == "PRA":
                            return pts + reb + ast
                    elif deporte == "NHL":
                        g = float(mapa.get("G", 0))
                        a = float(mapa.get("A", 0))
                        sog = float(mapa.get("SOG", mapa.get("S", 0)))
                        if mercado_codigo == "GOL":
                            return g
                        if mercado_codigo == "AST":
                            return a
                        if mercado_codigo == "PTS":
                            return g + a
                        if mercado_codigo == "SOG":
                            return sog
                    elif deporte == "NFL":
                        yds = float(mapa.get("YDS", 0))
                        rec = float(mapa.get("REC", 0))
                        if mercado_codigo in ("PYD", "RYD", "CYD"):
                            return yds
                        if mercado_codigo == "REC":
                            return rec
                except (TypeError, ValueError):
                    return None
    return None


def actualizar_y_calificar_historial(data):
    """
    Lee sitio/historial.json, califica picks de días anteriores como
    ACERTADO, FALLADO o ANULADO cruzando resultados reales de ESPN,
    registra los Top Picks de hoy y calcula KPIs reales por deporte.
    """
    ahora = datetime.datetime.now(MST)
    hoy_str = ahora.strftime("%d/%m/%Y")

    if os.path.exists(ARCHIVO_HISTORIAL):
        try:
            with open(ARCHIVO_HISTORIAL, "r", encoding="utf-8") as f:
                historial = json.load(f)
        except Exception:
            historial = {"registros": []}
    else:
        historial = {"registros": []}

    registros = historial.get("registros") or []
    cache_resultados = {}

    # 1. Calificar picks pendientes de fechas anteriores
    for reg in registros:
        if reg.get("estatus") in ("ACERTADO", "FALLADO", "ANULADO"):
            continue
        if reg.get("fecha_mst") == hoy_str:
            continue

        # Convertir DD/MM/YYYY a YYYYMMDD (y día siguiente UTC)
        try:
            dt_reg = datetime.datetime.strptime(reg["fecha_mst"], "%d/%m/%Y")
        except ValueError:
            continue

        deporte = reg.get("deporte", "NBA")
        eid = str(reg.get("evento_id", ""))
        llave_f1 = f"{deporte}_{dt_reg.strftime('%Y%m%d')}"
        llave_f2 = f"{deporte}_{(dt_reg + datetime.timedelta(days=1)).strftime('%Y%m%d')}"

        if llave_f1 not in cache_resultados:
            cache_resultados[llave_f1] = consultar_resultados_espn(deporte, dt_reg.strftime("%Y%m%d"))
        if llave_f2 not in cache_resultados:
            cache_resultados[llave_f2] = consultar_resultados_espn(
                deporte, (dt_reg + datetime.timedelta(days=1)).strftime("%Y%m%d")
            )

        res_ev = cache_resultados[llave_f1].get(eid) or cache_resultados[llave_f2].get(eid)
        if not res_ev:
            continue

        if res_ev.get("cancelado"):
            reg["estatus"] = "ANULADO"
            reg["unidades"] = 0.0
            reg["resultado_real"] = "Partido pospuesto/cancelado"
            continue

        if not res_ev.get("completado"):
            continue

        pts_loc = res_ev["pts_local"]
        pts_vis = res_ev["pts_visita"]
        momio = int(reg.get("momio", -110))
        ganancia_u = momio_a_unidades_ganadas(momio)

        if reg.get("tipo") == "PROP":
            val_real = consultar_boxscore_jugador_espn(
                deporte, eid, reg.get("jugador_id", ""), reg.get("mercado_codigo", "")
            )
            if val_real == "DNP":
                reg["estatus"] = "ANULADO"
                reg["unidades"] = 0.0
                reg["resultado_real"] = "DNP (No jugó)"
            elif isinstance(val_real, (int, float)):
                linea = float(reg.get("linea", 0))
                lado = reg.get("lado", "OVER")
                reg["resultado_real"] = f"{val_real} (Línea {linea})"
                if val_real == linea:
                    reg["estatus"] = "ANULADO"
                    reg["unidades"] = 0.0
                elif (lado == "OVER" and val_real > linea) or (lado == "UNDER" and val_real < linea):
                    reg["estatus"] = "ACERTADO"
                    reg["unidades"] = ganancia_u
                else:
                    reg["estatus"] = "FALLADO"
                    reg["unidades"] = -1.0
        else:
            # Evaluación de pick de equipo
            sel = reg.get("seleccion", "")
            linea = float(reg.get("linea", 0))
            mkt = reg.get("mercado", "")
            reg["resultado_real"] = f"{pts_loc:.0f}-{pts_vis:.0f}"
            acerto = False
            push = False
            if "Over" in sel:
                if (pts_loc + pts_vis) == linea:
                    push = True
                acerto = (pts_loc + pts_vis) > linea
            elif "Under" in sel:
                if (pts_loc + pts_vis) == linea:
                    push = True
                acerto = (pts_loc + pts_vis) < linea
            elif "Hándicap" in mkt or "Spread" in mkt:
                if (pts_loc + linea) == pts_vis:
                    push = True
                acerto = (pts_loc + linea) > pts_vis
            else:
                local_nom = res_ev.get("local_nombre", "")
                if local_nom and local_nom in sel:
                    acerto = pts_loc > pts_vis
                else:
                    acerto = pts_vis > pts_loc

            if push:
                reg["estatus"] = "ANULADO"
                reg["unidades"] = 0.0
            elif acerto:
                reg["estatus"] = "ACERTADO"
                reg["unidades"] = ganancia_u
            else:
                reg["estatus"] = "FALLADO"
                reg["unidades"] = -1.0

    # 2. Construir lista unificada de Picks de HOY (Jugadores + Equipos)
    picks_hoy = []
    for prop in data.get("props") or []:
        sim = prop.get("simulacion") or {}
        if sim.get("edge", 0) <= 0:
            continue
        picks_hoy.append(
            {
                "pick_id": f"{hoy_str}_{prop['prop_id']}",
                "fecha_mst": hoy_str,
                "evento_id": prop["evento_id"],
                "deporte": prop["deporte"],
                "tipo": "PROP",
                "titulo": f"{prop['jugador']} ({prop['equipo']})",
                "subtitulo": f"{sim['lado_recomendado']} {prop['linea']} {prop['mercado']} vs {prop['rival']}",
                "seleccion": f"{sim['lado_recomendado']} {prop['linea']} {prop['mercado_codigo']}",
                "mercado": prop["mercado"],
                "mercado_codigo": prop["mercado_codigo"],
                "jugador_id": prop["jugador_id"],
                "linea": prop["linea"],
                "lado": sim["lado_recomendado"],
                "momio": sim["momio_casa"],
                "momio_justo": sim["momio_justo"],
                "prob_modelo": sim["prob_modelo"],
                "edge": sim["edge"],
                "confianza": sim["confianza"],
                "kelly_pct": sim["kelly_pct"],
                "casa": prop["casa_apuestas"],
                "dvp": sim["dvp"]["etiqueta"],
                "p10_p50_p90": f"{sim['p10']} / {sim['p50']} / {sim['p90']}",
                "justificacion": sim["justificacion"],
                "riesgos": sim["riesgos"],
            }
        )

    for partido in data.get("partidos") or []:
        sim = partido.get("simulacion") or {}
        ap = sim.get("mejor_apuesta_equipo") or {}
        if ap.get("edge", 0) <= 0:
            continue
        picks_hoy.append(
            {
                "pick_id": f"{hoy_str}_EQ_{partido['evento_id']}",
                "fecha_mst": hoy_str,
                "evento_id": partido["evento_id"],
                "deporte": partido["deporte"],
                "tipo": "EQUIPO",
                "titulo": f"{partido['visita']['nombre_corto']} @ {partido['local']['nombre_corto']}",
                "subtitulo": f"{ap['seleccion']} ({ap['mercado']})",
                "seleccion": ap["seleccion"],
                "mercado": ap["mercado"],
                "mercado_codigo": "TEAM",
                "jugador_id": "",
                "linea": ap["linea"],
                "lado": "TEAM",
                "momio": ap["momio_casa"],
                "momio_justo": ap["momio_justo"],
                "prob_modelo": ap["prob_modelo"],
                "edge": ap["edge"],
                "confianza": ap["confianza"],
                "kelly_pct": ap["kelly_pct"],
                "casa": partido["momios"]["fuente"],
                "dvp": f"Proy: {sim['marcador_texto']}",
                "p10_p50_p90": f"Total {sim['total_proyectado']} | Blowout {sim['blowout_pct']}%",
                "justificacion": [
                    f"Simulación Monte Carlo (10,000 escenarios): {sim['marcador_texto']}.",
                    f"Probabilidad estimada {ap['prob_modelo']}% vs implícita {ap['prob_implicita']}% (+{ap['edge']}% EV).",
                ]
                + (partido.get("impacto_bajas") or {}).get("alertas", []),
                "riesgos": [
                    f"Riesgo de paliza (Blowout): {sim['blowout_pct']}% | Pace factor: {sim['pace_factor']}x."
                ],
            }
        )

    # Ordenar por +EV Edge y confianza
    picks_hoy.sort(
        key=lambda x: (1 if x["confianza"] == "Alta confianza" else 0, x["edge"]),
        reverse=True,
    )

    # Guardar los Top 10 de hoy en historial.json (sin duplicar)
    mapa_reg = {r["pick_id"]: r for r in registros}
    for pk in picks_hoy[:10]:
        if pk["pick_id"] not in mapa_reg:
            mapa_reg[pk["pick_id"]] = {
                "pick_id": pk["pick_id"],
                "fecha_mst": pk["fecha_mst"],
                "evento_id": pk["evento_id"],
                "deporte": pk["deporte"],
                "tipo": pk["tipo"],
                "titulo": pk["titulo"],
                "seleccion": pk["seleccion"],
                "mercado": pk["mercado"],
                "mercado_codigo": pk["mercado_codigo"],
                "jugador_id": pk["jugador_id"],
                "linea": pk["linea"],
                "lado": pk["lado"],
                "momio": pk["momio"],
                "edge": pk["edge"],
                "estatus": "PENDIENTE",
                "unidades": 0.0,
                "resultado_real": "En juego / Programado",
            }
        else:
            # Si sigue pendiente de hoy, actualizar momio/edge vigente
            if mapa_reg[pk["pick_id"]].get("estatus") == "PENDIENTE":
                mapa_reg[pk["pick_id"]]["momio"] = pk["momio"]
                mapa_reg[pk["pick_id"]]["edge"] = pk["edge"]

    registros_finales = sorted(
        mapa_reg.values(),
        key=lambda r: (r.get("fecha_mst", ""), r.get("edge", 0)),
        reverse=True,
    )

    # Calcular resumen histórico real por deporte
    calificados = [r for r in registros_finales if r.get("estatus") in ("ACERTADO", "FALLADO")]
    acertados = sum(1 for r in calificados if r.get("estatus") == "ACERTADO")
    fallados = sum(1 for r in calificados if r.get("estatus") == "FALLADO")
    anulados = sum(1 for r in registros_finales if r.get("estatus") == "ANULADO")
    unidades_netas = round(sum(float(r.get("unidades", 0.0)) for r in calificados), 2)
    win_rate = round((acertados / len(calificados)) * 100.0, 1) if calificados else 0.0
    roi_real = round((unidades_netas / len(calificados)) * 100.0, 1) if calificados else 0.0

    por_deporte = {}
    for dep in ("NBA", "NHL", "NFL"):
        sub = [r for r in calificados if r.get("deporte") == dep]
        w_d = sum(1 for r in sub if r.get("estatus") == "ACERTADO")
        l_d = sum(1 for r in sub if r.get("estatus") == "FALLADO")
        u_d = round(sum(float(r.get("unidades", 0.0)) for r in sub), 2)
        por_deporte[dep] = {
            "ganados": w_d,
            "perdidos": l_d,
            "win_rate": round((w_d / len(sub)) * 100.0, 1) if sub else 0.0,
            "unidades": u_d,
            "roi": round((u_d / len(sub)) * 100.0, 1) if sub else 0.0,
        }

    historial_out = {
        "actualizado_mst": ahora.strftime("%d/%m/%Y %I:%M %p MST"),
        "resumen": {
            "acertados": acertados,
            "fallados": fallados,
            "anulados": anulados,
            "win_rate": win_rate,
            "roi": roi_real,
            "unidades": unidades_netas,
            "por_deporte": por_deporte,
        },
        "registros": registros_finales[:120],
    }

    with open(ARCHIVO_HISTORIAL, "w", encoding="utf-8") as f:
        json.dump(historial_out, f, ensure_ascii=False, indent=2)

    return picks_hoy, historial_out


def css_y_tema_compartido():
    return """
  <style>
    :root {
      --bg: #080c14;
      --surface: #111827;
      --surface-2: #192234;
      --border: #253248;
      --text: #f1f5f9;
      --text-muted: #94a3b8;
      --accent: #10b981;
      --accent-glow: rgba(16, 185, 129, 0.16);
      --danger: #ef4444;
      --warning: #f59e0b;
      --info: #38bdf8;
      --shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
    }
    [data-theme="light"] {
      --bg: #f1f5f9;
      --surface: #ffffff;
      --surface-2: #f8fafc;
      --border: #cbd5e1;
      --text: #0f172a;
      --text-muted: #475569;
      --accent: #059669;
      --accent-glow: rgba(5, 150, 105, 0.14);
      --danger: #dc2626;
      --warning: #d97706;
      --info: #0284c7;
      --shadow: 0 4px 16px rgba(15, 23, 42, 0.08);
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
      padding-bottom: 88px;
      -webkit-font-smoothing: antialiased;
    }
    .app-shell {
      max-width: 740px;
      margin: 0 auto;
      padding: 12px 14px 24px;
    }
    .topbar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 12px 14px;
      margin-bottom: 12px;
      box-shadow: var(--shadow);
    }
    .brand-title {
      font-size: 1.15rem;
      font-weight: 800;
      letter-spacing: -0.02em;
      display: flex;
      align-items: center;
      gap: 7px;
    }
    .brand-badge {
      background: var(--accent-glow);
      color: var(--accent);
      border: 1px solid var(--accent);
      font-size: 0.68rem;
      font-weight: 700;
      padding: 2px 7px;
      border-radius: 999px;
      text-transform: uppercase;
    }
    .meta-sub {
      font-size: 0.74rem;
      color: var(--text-muted);
      margin-top: 2px;
    }
    .theme-btn {
      background: var(--surface-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 11px;
      font-size: 0.82rem;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
    }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 8px;
      margin-bottom: 12px;
    }
    @media (max-width: 480px) {
      .kpi-grid { grid-template-columns: repeat(2, 1fr); }
    }
    .kpi-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 10px;
    }
    .kpi-label {
      font-size: 0.69rem;
      color: var(--text-muted);
      text-transform: uppercase;
      font-weight: 700;
      letter-spacing: 0.03em;
    }
    .kpi-val {
      font-size: 1.15rem;
      font-weight: 800;
      margin-top: 2px;
    }
    .kpi-val.accent { color: var(--accent); }
    .bankroll-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 10px 12px;
      margin-bottom: 12px;
    }
    .bankroll-bar label {
      font-size: 0.8rem;
      font-weight: 700;
      color: var(--text-muted);
    }
    .bankroll-input-wrap {
      display: flex;
      align-items: center;
      gap: 6px;
      background: var(--surface-2);
      border: 1px solid var(--accent);
      border-radius: 9px;
      padding: 5px 10px;
    }
    .bankroll-input-wrap span {
      font-weight: 800;
      color: var(--accent);
      font-size: 0.85rem;
    }
    .bankroll-input-wrap input {
      width: 92px;
      background: transparent;
      border: none;
      color: var(--text);
      font-size: 0.95rem;
      font-weight: 800;
      outline: none;
      text-align: right;
    }
    .tabs-nav {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 6px;
      background: var(--surface);
      padding: 5px;
      border-radius: 12px;
      border: 1px solid var(--border);
      margin-bottom: 12px;
    }
    .tab-btn {
      background: transparent;
      border: none;
      color: var(--text-muted);
      font-weight: 700;
      font-size: 0.8rem;
      padding: 9px 6px;
      border-radius: 9px;
      cursor: pointer;
      transition: 0.15s;
    }
    .tab-btn.active {
      background: var(--accent);
      color: #04130d;
    }
    .filters-row {
      display: flex;
      flex-wrap: wrap;
      gap: 7px;
      margin-bottom: 12px;
      align-items: center;
    }
    .search-input {
      flex: 1 1 180px;
      background: var(--surface);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 10px;
      padding: 9px 12px;
      font-size: 0.85rem;
      outline: none;
    }
    .pill-btn {
      background: var(--surface);
      border: 1px solid var(--border);
      color: var(--text-muted);
      border-radius: 999px;
      padding: 6px 12px;
      font-size: 0.77rem;
      font-weight: 700;
      cursor: pointer;
      white-space: nowrap;
    }
    .pill-btn.active {
      background: var(--accent-glow);
      color: var(--accent);
      border-color: var(--accent);
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 13px;
      margin-bottom: 11px;
      box-shadow: var(--shadow);
    }
    .card-header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 8px;
      margin-bottom: 8px;
    }
    .badge {
      display: inline-block;
      font-size: 0.69rem;
      font-weight: 800;
      padding: 2px 8px;
      border-radius: 6px;
      text-transform: uppercase;
    }
    .badge-sport { background: var(--surface-2); color: var(--info); border: 1px solid var(--border); }
    .badge-ev { background: var(--accent-glow); color: var(--accent); border: 1px solid var(--accent); }
    .badge-conf-alta { background: rgba(16, 185, 129, 0.18); color: var(--accent); }
    .badge-conf-media { background: rgba(245, 158, 11, 0.16); color: var(--warning); }
    .badge-danger { background: rgba(239, 68, 68, 0.15); color: var(--danger); }
    .metrics-strip {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 6px;
      background: var(--surface-2);
      border-radius: 10px;
      padding: 8px;
      margin: 8px 0;
      text-align: center;
    }
    .m-lbl { font-size: 0.66rem; color: var(--text-muted); text-transform: uppercase; }
    .m-val { font-size: 0.88rem; font-weight: 800; margin-top: 1px; }
    details.justificacion {
      margin-top: 8px;
      background: var(--surface-2);
      border-radius: 9px;
      padding: 8px 10px;
      font-size: 0.79rem;
    }
    details.justificacion summary {
      cursor: pointer;
      font-weight: 700;
      color: var(--accent);
    }
    details.justificacion ul {
      margin-top: 6px;
      padding-left: 16px;
      color: var(--text-muted);
    }
    details.justificacion li { margin-bottom: 4px; }
    .streak-pill {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 20px;
      height: 20px;
      border-radius: 5px;
      font-size: 0.68rem;
      font-weight: 800;
      margin-right: 2px;
    }
    .streak-G { background: rgba(16, 185, 129, 0.2); color: var(--accent); border: 1px solid var(--accent); }
    .streak-P { background: rgba(239, 68, 68, 0.18); color: var(--danger); border: 1px solid var(--danger); }
    .score-box {
      background: linear-gradient(135deg, var(--surface-2), var(--accent-glow));
      border: 1px solid var(--accent);
      border-radius: 11px;
      padding: 10px;
      text-align: center;
      margin: 8px 0;
    }
    .score-main {
      font-size: 1.05rem;
      font-weight: 900;
      color: var(--text);
    }
    .score-sub {
      font-size: 0.74rem;
      color: var(--text-muted);
      margin-top: 3px;
    }
    .bottom-nav {
      position: fixed;
      bottom: 0;
      left: 50%;
      transform: translateX(-50%);
      width: 100%;
      max-width: 740px;
      background: var(--surface);
      border-top: 1px solid var(--border);
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      z-index: 90;
      box-shadow: 0 -6px 20px rgba(0, 0, 0, 0.3);
    }
    .nav-item {
      text-decoration: none;
      color: var(--text-muted);
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 9px 4px 11px;
      font-size: 0.74rem;
      font-weight: 700;
      border-top: 3px solid transparent;
      transition: 0.15s;
    }
    .nav-item span.ico { font-size: 1.15rem; margin-bottom: 2px; }
    .nav-item.active {
      color: var(--accent);
      border-top-color: var(--accent);
      background: var(--accent-glow);
    }
    .empty-box {
      text-align: center;
      padding: 28px 16px;
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 14px;
      color: var(--text-muted);
      font-size: 0.88rem;
    }
  </style>
  <script>
    (function() {
      const saved = localStorage.getItem('proplab_theme') || 'dark';
      if (saved === 'light') document.documentElement.setAttribute('data-theme', 'light');
    })();
  </script>
"""


def render_bottom_nav(activa):
    items = [
        ("picks", "picks.html", "📊", "Dashboard"),
        ("index", "index.html", "🔥", "Props Hoy"),
        ("equipos", "equipos.html", "🛡️", "Equipos Hoy"),
    ]
    links = []
    for clave, href, ico, label in items:
        cls = "nav-item active" if clave == activa else "nav-item"
        links.append(f'<a href="{href}" class="{cls}"><span class="ico">{ico}</span>{label}</a>')
    return f'<nav class="bottom-nav">{"".join(links)}</nav>'


def script_tema_y_bankroll():
    return """
  <script>
    function toggleTheme() {
      const isLight = document.documentElement.getAttribute('data-theme') === 'light';
      if (isLight) {
        document.documentElement.removeAttribute('data-theme');
        localStorage.setItem('proplab_theme', 'dark');
      } else {
        document.documentElement.setAttribute('data-theme', 'light');
        localStorage.setItem('proplab_theme', 'light');
      }
      actualizarBotonTema();
    }
    function actualizarBotonTema() {
      const btn = document.getElementById('theme-toggle-btn');
      if (!btn) return;
      const isLight = document.documentElement.getAttribute('data-theme') === 'light';
      btn.textContent = isLight ? '🌙 Oscuro' : '☀️ Claro';
    }
    function obtenerBankroll() {
      const guardado = parseFloat(localStorage.getItem('proplab_bankroll_mxn'));
      return (!isNaN(guardado) && guardado > 0) ? guardado : 1000;
    }
    function recalcularKellyMXN() {
      const inp = document.getElementById('bankroll-mxn-input');
      let bankroll = inp ? parseFloat(inp.value) : obtenerBankroll();
      if (isNaN(bankroll) || bankroll < 0) bankroll = 1000;
      localStorage.setItem('proplab_bankroll_mxn', bankroll);
      document.querySelectorAll('[data-kelly-pct]').forEach(el => {
        const pct = parseFloat(el.getAttribute('data-kelly-pct')) || 0;
        const monto = (bankroll * (pct / 100.0)).toFixed(0);
        el.textContent = '$' + Number(monto).toLocaleString('es-MX') + ' MXN';
      });
    }
    document.addEventListener('DOMContentLoaded', () => {
      actualizarBotonTema();
      const inp = document.getElementById('bankroll-mxn-input');
      if (inp) {
        inp.value = obtenerBankroll();
        inp.addEventListener('input', recalcularKellyMXN);
      }
      recalcularKellyMXN();
    });
  </script>
"""


def generar_picks_html(data, picks_hoy, historial):
    meta = data.get("meta") or {}
    partidos = data.get("partidos") or []
    resumen = historial.get("resumen") or {}
    registros = historial.get("registros") or []

    mejor_edge = f"+{picks_hoy[0]['edge']}%" if picks_hoy else "0.0%"
    roi_hist = f"{resumen.get('roi', 0.0):+.1f}%"

    # Tarjetas de Top Picks
    tarjetas_picks = []
    for idx, pk in enumerate(picks_hoy, start=1):
        conf_cls = "badge-conf-alta" if pk["confianza"] == "Alta confianza" else "badge-conf-media"
        just_li = "".join(f"<li>{esc(r)}</li>" for r in pk.get("justificacion", []))
        riesgo_li = "".join(f"<li>⚠️ {esc(r)}</li>" for r in pk.get("riesgos", []))
        top10_attr = "1" if idx <= 10 else "0"
        busqueda_txt = esc(f"{pk['titulo']} {pk['subtitulo']} {pk['deporte']}".lower())

        tarjetas_picks.append(
            f"""
            <article class="card pick-card" data-sport="{esc(pk['deporte'])}" data-top10="{top10_attr}" data-search="{busqueda_txt}">
              <div class="card-header">
                <div>
                  <span class="badge badge-sport">#{idx} · {esc(pk['deporte'])}</span>
                  <span class="badge {conf_cls}">{esc(pk['confianza'])}</span>
                  <h3 style="font-size:0.98rem; margin-top:5px;">{esc(pk['titulo'])}</h3>
                  <div style="font-size:0.84rem; font-weight:700; color:var(--accent);">{esc(pk['subtitulo'])}</div>
                </div>
                <div style="text-align:right;">
                  <span class="badge badge-ev">+{pk['edge']}% EV</span>
                  <div style="font-size:0.72rem; color:var(--text-muted); margin-top:4px;">{esc(pk['casa'])}</div>
                </div>
              </div>
              <div class="metrics-strip">
                <div><div class="m-lbl">Momio Casa</div><div class="m-val">{fmt_momio(pk['momio'])}</div></div>
                <div><div class="m-lbl">Momio Justo</div><div class="m-val" style="color:var(--info);">{fmt_momio(pk['momio_justo'])}</div></div>
                <div><div class="m-lbl">Prob. 10k</div><div class="m-val">{pk['prob_modelo']}%</div></div>
                <div><div class="m-lbl">Kelly ({pk['kelly_pct']}%)</div><div class="m-val" style="color:var(--accent);" data-kelly-pct="{pk['kelly_pct']}">$0 MXN</div></div>
              </div>
              <div style="font-size:0.74rem; color:var(--text-muted); display:flex; justify-content:space-between;">
                <span>{esc(pk['dvp'])}</span>
                <span>P10/P50/P90: {esc(pk['p10_p50_p90'])}</span>
              </div>
              <details class="justificacion">
                <summary>Ver justificación estadística y riesgos</summary>
                <ul>{just_li}{riesgo_li}</ul>
              </details>
            </article>
            """
        )

    # Tarjetas de Juegos (Hoy)
    tarjetas_juegos = []
    for p in partidos:
        sim = p.get("simulacion") or {}
        mom = p.get("momios") or {}
        imp = p.get("impacto_bajas") or {}
        loc = p["local"]
        vis = p["visita"]

        racha_vis = "".join(f'<span class="streak-pill streak-{r}">{r}</span>' for r in vis.get("racha", []))
        racha_loc = "".join(f'<span class="streak-pill streak-{r}">{r}</span>' for r in loc.get("racha", []))

        parciales_txt = " · ".join(
            f"{x['periodo']}: {x['visita']}-{x['local']}" for x in sim.get("parciales", [])
        )
        alertas_html = "".join(
            f'<div style="font-size:0.75rem; color:var(--warning); margin-top:4px;">🏥 {esc(a)}</div>'
            for a in imp.get("alertas", [])
        )

        tarjetas_juegos.append(
            f"""
            <article class="card">
              <div class="card-header">
                <div>
                  <span class="badge badge-sport">{esc(p['deporte'])}</span>
                  <span style="font-size:0.76rem; color:var(--text-muted); margin-left:6px;">🕒 {esc(p['estado'])}</span>
                </div>
                <span style="font-size:0.72rem; color:var(--text-muted);">{esc(mom.get('fuente', 'ESPN'))}</span>
              </div>
              <div style="display:flex; justify-content:space-between; align-items:center; margin:6px 0;">
                <div>
                  <div style="font-weight:800; font-size:0.95rem;">✈️ {esc(vis['nombre'])} <span style="font-size:0.75rem; color:var(--text-muted);">({esc(vis['record'])})</span></div>
                  <div style="margin-top:3px;">{racha_vis}</div>
                </div>
                <div style="text-align:right;">
                  <div style="font-weight:800; font-size:0.95rem;">🏠 {esc(loc['nombre'])} <span style="font-size:0.75rem; color:var(--text-muted);">({esc(loc['record'])})</span></div>
                  <div style="margin-top:3px;">{racha_loc}</div>
                </div>
              </div>
              <div class="score-box">
                <div class="score-main">🎯 {esc(sim.get('marcador_texto', ''))}</div>
                <div class="score-sub">
                  Prob. Victoria: {esc(loc['abreviatura'])} {sim.get('prob_local')}% · {esc(vis['abreviatura'])} {sim.get('prob_visita')}% |
                  Blowout: {sim.get('blowout_pct')}%
                </div>
                <div class="score-sub">{esc(parciales_txt)}</div>
              </div>
              <div class="metrics-strip">
                <div><div class="m-lbl">ML Local</div><div class="m-val">{fmt_momio(mom.get('ml_local'))}</div></div>
                <div><div class="m-lbl">ML Visita</div><div class="m-val">{fmt_momio(mom.get('ml_visita'))}</div></div>
                <div><div class="m-lbl">Spread Loc</div><div class="m-val">{mom.get('spread_local'):+g}</div></div>
                <div><div class="m-lbl">O/U Casa (Proy)</div><div class="m-val">{mom.get('total')} ({sim.get('total_proyectado')})</div></div>
              </div>
              {alertas_html}
            </article>
            """
        )

    # Historial y rendimiento por deporte
    por_dep = resumen.get("por_deporte") or {}
    filas_dep = []
    for dep in ("NBA", "NHL", "NFL"):
        d_info = por_dep.get(dep) or {"ganados": 0, "perdidos": 0, "win_rate": 0.0, "unidades": 0.0, "roi": 0.0}
        filas_dep.append(
            f"""
            <div class="kpi-card">
              <div class="kpi-label">{dep} ({d_info['ganados']}G-{d_info['perdidos']}P)</div>
              <div class="kpi-val accent">{d_info['win_rate']}% WR</div>
              <div style="font-size:0.72rem; color:var(--text-muted);">{d_info['unidades']:+.2f}u · ROI {d_info['roi']:+.1f}%</div>
            </div>
            """
        )

    filas_hist = []
    for r in registros:
        est = r.get("estatus", "PENDIENTE")
        cls_est = (
            "badge-conf-alta"
            if est == "ACERTADO"
            else ("badge-danger" if est == "FALLADO" else "badge-conf-media")
        )
        filas_hist.append(
            f"""
            <div class="card" style="padding:10px 12px;">
              <div style="display:flex; justify-content:space-between; align-items:center;">
                <div>
                  <span class="badge badge-sport">{esc(r.get('deporte'))} · {esc(r.get('fecha_mst'))}</span>
                  <div style="font-weight:800; font-size:0.9rem; margin-top:4px;">{esc(r.get('titulo'))}</div>
                  <div style="font-size:0.78rem; color:var(--text-muted);">{esc(r.get('seleccion'))} ({fmt_momio(r.get('momio'))}) · Res: {esc(r.get('resultado_real'))}</div>
                </div>
                <div style="text-align:right;">
                  <span class="badge {cls_est}">{esc(est)}</span>
                  <div style="font-weight:800; font-size:0.84rem; margin-top:4px;">{float(r.get('unidades', 0.0)):+.2f} u</div>
                </div>
              </div>
            </div>
            """
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PropLab · Dashboard Cuantitativo NBA, NHL y NFL</title>
  {css_y_tema_compartido()}
</head>
<body>
  <main class="app-shell">
    <header class="topbar">
      <div>
        <div class="brand-title">⚡ PropLab <span class="brand-badge">10K Monte Carlo</span></div>
        <div class="meta-sub">Hoy: {esc(meta.get('fecha_hoy'))} · Actualizado: {esc(meta.get('actualizado_mst'))}</div>
      </div>
      <button id="theme-toggle-btn" class="theme-btn" onclick="toggleTheme()">☀️ Claro</button>
    </header>

    <section class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Juegos Hoy</div>
        <div class="kpi-val">{meta.get('total_juegos_hoy', 0)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Top Picks</div>
        <div class="kpi-val accent">{min(10, len(picks_hoy))}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Mejor Edge</div>
        <div class="kpi-val accent">{esc(mejor_edge)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">ROI Histórico</div>
        <div class="kpi-val">{esc(roi_hist)}</div>
      </div>
    </section>

    <section class="bankroll-bar">
      <label for="bankroll-mxn-input">💰 Bankroll (Criterio Kelly 0.25x)</label>
      <div class="bankroll-input-wrap">
        <span>$</span>
        <input id="bankroll-mxn-input" type="number" min="100" step="100" value="1000" />
        <span>MXN</span>
      </div>
    </section>

    <div class="tabs-nav">
      <button class="tab-btn active" onclick="cambiarTab('tab-top10', this)">🏆 Top 10 Picks</button>
      <button class="tab-btn" onclick="cambiarTab('tab-juegos', this)">🏟️ Juegos (Hoy)</button>
      <button class="tab-btn" onclick="cambiarTab('tab-historial', this)">📈 Historial</button>
    </div>

    <section id="tab-top10" class="tab-panel">
      <div class="filters-row">
        <input id="buscador-picks" class="search-input" type="search" placeholder="Buscar jugador, equipo o mercado..." oninput="filtrarPicks()" />
        <button class="pill-btn active" data-dep="TODOS" onclick="selDeporte(this)">Todos</button>
        <button class="pill-btn" data-dep="NBA" onclick="selDeporte(this)">NBA</button>
        <button class="pill-btn" data-dep="NHL" onclick="selDeporte(this)">NHL</button>
        <button class="pill-btn" data-dep="NFL" onclick="selDeporte(this)">NFL</button>
        <button id="btn-solo-top10" class="pill-btn active" onclick="toggleSoloTop10(this)">Solo Top 10</button>
      </div>
      <div id="lista-picks">
        {"".join(tarjetas_picks) if tarjetas_picks else '<div class="empty-box">No hay picks con +EV disponibles para la cartelera actual en MST.</div>'}
      </div>
    </section>

    <section id="tab-juegos" class="tab-panel" style="display:none;">
      {"".join(tarjetas_juegos) if tarjetas_juegos else '<div class="empty-box">No hay partidos programados hoy en Hermosillo (MST) para NBA, NHL o NFL.</div>'}
    </section>

    <section id="tab-historial" class="tab-panel" style="display:none;">
      <div class="kpi-grid" style="grid-template-columns: repeat(3, 1fr);">
        {"".join(filas_dep)}
      </div>
      <div class="card" style="display:flex; justify-content:space-between; font-size:0.82rem; font-weight:700;">
        <span>Record Global: {resumen.get('acertados', 0)}G - {resumen.get('fallados', 0)}P ({resumen.get('anulados', 0)} Anulados)</span>
        <span style="color:var(--accent);">Win Rate: {resumen.get('win_rate', 0.0)}% · {resumen.get('unidades', 0.0):+.2f}u</span>
      </div>
      {"".join(filas_hist) if filas_hist else '<div class="empty-box">Aún no hay registros históricos cerrados. Los picks de hoy se auditarán automáticamente tras finalizar los juegos.</div>'}
    </section>
  </main>

  {render_bottom_nav("picks")}
  {script_tema_y_bankroll()}
  <script>
    let filtroDep = 'TODOS';
    let soloTop10 = true;

    function cambiarTab(idTab, btn) {
      document.querySelectorAll('.tab-panel').forEach(p => p.style.display = 'none');
      document.getElementById(idTab).style.display = 'block';
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
    }
    function selDeporte(btn) {
      document.querySelectorAll('[data-dep]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      filtroDep = btn.getAttribute('data-dep');
      filtrarPicks();
    }
    function toggleSoloTop10(btn) {
      soloTop10 = !soloTop10;
      btn.classList.toggle('active', soloTop10);
      filtrarPicks();
    }
    function filtrarPicks() {
      const q = (document.getElementById('buscador-picks').value || '').toLowerCase().trim();
      document.querySelectorAll('.pick-card').forEach(card => {
        const dep = card.getAttribute('data-sport');
        const isTop = card.getAttribute('data-top10') === '1';
        const txt = card.getAttribute('data-search') || '';
        const okDep = (filtroDep === 'TODOS' || dep === filtroDep);
        const okTop = (!soloTop10 || isTop);
        const okTxt = (!q || txt.includes(q));
        card.style.display = (okDep && okTop && okTxt) ? 'block' : 'none';
      });
    }
    document.addEventListener('DOMContentLoaded', filtrarPicks);
  </script>
</body>
</html>
"""
    with open(ARCHIVO_HTML_PICKS, "w", encoding="utf-8") as f:
        f.write(html_doc)


def generar_index_html(data):
    meta = data.get("meta") or {}
    partidos = data.get("partidos") or []
    props = data.get("props") or []

    pildoras_partidos = [
        '<button class="pill-btn active" data-ev="TODOS" onclick="filtrarPorJuego(this)">Todos los Juegos</button>'
    ]
    for p in partidos:
        etq = f"{p['deporte']}: {p['visita']['abreviatura']}@{p['local']['abreviatura']}"
        pildoras_partidos.append(
            f'<button class="pill-btn" data-ev="{esc(p["evento_id"])}" onclick="filtrarPorJuego(this)">{esc(etq)}</button>'
        )

    tarjetas_props = []
    for pr in props:
        sim = pr.get("simulacion") or {}
        hr = sim.get("hit_rates") or {}
        dvp = sim.get("dvp") or {}
        aj = sim.get("ajuste_bajas") or {}

        badge_bajas = ""
        if aj.get("activo"):
            badge_bajas = (
                f'<div style="font-size:0.73rem; color:var(--warning); margin-top:5px;">'
                f'⚡ Boost por bajas ({esc(", ".join(aj.get("bajas_nombres", [])))}): '
                f'+{aj.get("delta_min")} min · +{aj.get("delta_usg")}% USG</div>'
            )

        tarjetas_props.append(
            f"""
            <article class="card prop-item" data-ev="{esc(pr['evento_id'])}" data-search="{esc((pr['jugador'] + ' ' + pr['equipo'] + ' ' + pr['mercado']).lower())}">
              <div class="card-header">
                <div>
                  <span class="badge badge-sport">{esc(pr['deporte'])} · {esc(pr['equipo'])} vs {esc(pr['rival'])}</span>
                  <span class="badge" style="background:var(--surface-2); border:1px solid var(--border);">{esc(dvp.get('etiqueta', 'DvP #15/30'))}</span>
                  <h3 style="font-size:1rem; margin-top:5px;">{esc(pr['jugador'])} <span style="font-size:0.76rem; color:var(--text-muted);">({esc(pr['posicion'])})</span></h3>
                  <div style="font-size:0.86rem; font-weight:800; color:var(--accent);">
                    {esc(sim.get('lado_recomendado'))} {pr['linea']} {esc(pr['mercado'])} ({fmt_momio(sim.get('momio_casa'))})
                  </div>
                </div>
                <div style="text-align:right;">
                  <span class="badge badge-ev">+{sim.get('edge')}% EV</span>
                  <div style="font-size:0.74rem; font-weight:700; margin-top:4px;">Justo: {fmt_momio(sim.get('momio_justo'))}</div>
                </div>
              </div>

              <div class="metrics-strip" style="grid-template-columns: repeat(5, 1fr);">
                <div><div class="m-lbl">L5</div><div class="m-val">{hr.get('L5', 0)}%</div></div>
                <div><div class="m-lbl">L10</div><div class="m-val">{hr.get('L10', 0)}%</div></div>
                <div><div class="m-lbl">L20</div><div class="m-val">{hr.get('L20', 0)}%</div></div>
                <div><div class="m-lbl">H2H</div><div class="m-val">{hr.get('H2H', 0)}%</div></div>
                <div><div class="m-lbl">Temp</div><div class="m-val">{hr.get('Temp', 0)}%</div></div>
              </div>

              <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.76rem; background:var(--surface-2); padding:7px 10px; border-radius:9px;">
                <span>Distribución 10k: <b>P10:</b> {sim.get('p10')} · <b style="color:var(--accent);">P50: {sim.get('p50')}</b> · <b>P90:</b> {sim.get('p90')}</span>
                <button class="pill-btn active" onclick='agregarAlBoleto({json.dumps({
                    "id": pr["prop_id"],
                    "jugador": pr["jugador"],
                    "pick": f"{sim.get("lado_recomendado")} {pr["linea"]} {pr["mercado_codigo"]}",
                    "momio": sim.get("momio_casa", -110)
                }, ensure_ascii=False)})'>+ Boleto</button>
              </div>
              {badge_bajas}
            </article>
            """
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PropLab · Props Hoy ({esc(meta.get('dd_mm'))} MST)</title>
  {css_y_tema_compartido()}
  <style>
    .horiz-scroll {{
      display: flex;
      gap: 7px;
      overflow-x: auto;
      padding-bottom: 6px;
      margin-bottom: 10px;
      scrollbar-width: none;
    }}
    .horiz-scroll::-webkit-scrollbar {{ display: none; }}
    .fab-boleto {{
      position: fixed;
      right: 16px;
      bottom: 76px;
      background: var(--accent);
      color: #04130d;
      border: none;
      border-radius: 999px;
      padding: 12px 18px;
      font-weight: 900;
      font-size: 0.88rem;
      box-shadow: 0 8px 24px rgba(16, 185, 129, 0.45);
      cursor: pointer;
      z-index: 95;
    }}
    .modal-backdrop {{
      display: none;
      position: fixed;
      inset: 0;
      background: rgba(0, 0, 0, 0.68);
      z-index: 120;
      align-items: flex-end;
      justify-content: center;
    }}
    .modal-sheet {{
      width: 100%;
      max-width: 740px;
      background: var(--surface);
      border-top: 2px solid var(--accent);
      border-radius: 18px 18px 0 0;
      padding: 16px;
      max-height: 82vh;
      overflow-y: auto;
    }}
  </style>
</head>
<body>
  <main class="app-shell">
    <header class="topbar">
      <div>
        <div class="brand-title">🔥 Props Hoy <span class="brand-badge">{esc(meta.get('dd_mm'))} MST</span></div>
        <div class="meta-sub">Cartelera filtrada a Hermosillo, Sonora · {meta.get('total_props_hoy', 0)} mercados simulados</div>
      </div>
      <button id="theme-toggle-btn" class="theme-btn" onclick="toggleTheme()">☀️ Claro</button>
    </header>

    <div class="horiz-scroll">
      {"".join(pildoras_partidos)}
    </div>

    <div class="filters-row">
      <input id="buscador-props" class="search-input" type="search" placeholder="Filtrar jugador, equipo o estadística (PTS, SOG, YDS)..." oninput="filtrarProps()" />
    </div>

    <section id="contenedor-props">
      {"".join(tarjetas_props) if tarjetas_props else '<div class="empty-box">No hay player props activos para los partidos de hoy en MST.</div>'}
    </section>
  </main>

  <button class="fab-boleto" onclick="abrirBoleto()">🎟️ Mi boleto (<span id="boleto-count">0</span>)</button>

  <div id="modal-boleto" class="modal-backdrop" onclick="if(event.target===this) cerrarBoleto()">
    <div class="modal-sheet">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
        <h3>🎟️ Mi Boleto Parlay</h3>
        <button class="pill-btn" onclick="cerrarBoleto()">Cerrar ✕</button>
      </div>
      <div id="boleto-lista"></div>
      <div class="score-box" style="margin-top:10px;">
        <div class="score-main">Momio Combinado: <span id="boleto-momio">+100</span> (<span id="boleto-dec">2.00x</span>)</div>
        <div style="margin-top:8px; display:flex; justify-content:center; align-items:center; gap:8px;">
          <label style="font-size:0.8rem; font-weight:700;">Apuesta MXN:</label>
          <input id="boleto-stake" type="number" value="200" min="10" style="width:90px; padding:5px; border-radius:7px; border:1px solid var(--border); background:var(--surface); color:var(--text); font-weight:800; text-align:right;" oninput="renderizarBoleto()" />
          <span style="font-weight:800; color:var(--accent);">Pago: <span id="boleto-pago">$400 MXN</span></span>
        </div>
      </div>
      <div style="display:flex; justify-content:flex-end; margin-top:8px;">
        <button class="pill-btn" onclick="vaciarBoleto()">Vaciar boleto</button>
      </div>
    </div>
  </div>

  {render_bottom_nav("index")}
  {script_tema_y_bankroll()}
  <script>
    let eventoFiltro = 'TODOS';
    let boleto = JSON.parse(localStorage.getItem('proplab_boleto') || '[]');

    function filtrarPorJuego(btn) {{
      document.querySelectorAll('[data-ev]').forEach(b => {{
        if (b.tagName === 'BUTTON') b.classList.remove('active');
      }});
      btn.classList.add('active');
      eventoFiltro = btn.getAttribute('data-ev');
      filtrarProps();
    }}
    function filtrarProps() {{
      const q = (document.getElementById('buscador-props').value || '').toLowerCase().trim();
      document.querySelectorAll('.prop-item').forEach(el => {{
        const ev = el.getAttribute('data-ev');
        const txt = el.getAttribute('data-search') || '';
        const okEv = (eventoFiltro === 'TODOS' || ev === eventoFiltro);
        const okTxt = (!q || txt.includes(q));
        el.style.display = (okEv && okTxt) ? 'block' : 'none';
      }});
    }}
    function amADec(m) {{
      return m < 0 ? (1 + 100 / Math.abs(m)) : (1 + m / 100);
    }}
    function decAAm(d) {{
      if (d <= 1.01) return '-10000';
      return d >= 2.0 ? '+' + Math.round((d - 1) * 100) : '' + Math.round(-100 / (d - 1));
    }}
    function agregarAlBoleto(item) {{
      if (!boleto.some(x => x.id === item.id)) {{
        boleto.push(item);
        localStorage.setItem('proplab_boleto', JSON.stringify(boleto));
      }}
      actualizarContadorBoleto();
      abrirBoleto();
    }}
    function quitarDelBoleto(id) {{
      boleto = boleto.filter(x => x.id !== id);
      localStorage.setItem('proplab_boleto', JSON.stringify(boleto));
      renderizarBoleto();
    }}
    function vaciarBoleto() {{
      boleto = [];
      localStorage.setItem('proplab_boleto', '[]');
      renderizarBoleto();
    }}
    function actualizarContadorBoleto() {{
      document.getElementById('boleto-count').textContent = boleto.length;
    }}
    function abrirBoleto() {{
      renderizarBoleto();
      document.getElementById('modal-boleto').style.display = 'flex';
    }}
    function cerrarBoleto() {{
      document.getElementById('modal-boleto').style.display = 'none';
    }}
    function renderizarBoleto() {{
      actualizarContadorBoleto();
      const cont = document.getElementById('boleto-lista');
      if (!boleto.length) {{
        cont.innerHTML = '<div class="empty-box">Tu boleto está vacío. Agrega selecciones con "+ Boleto".</div>';
        document.getElementById('boleto-momio').textContent = '---';
        document.getElementById('boleto-dec').textContent = '1.00x';
        document.getElementById('boleto-pago').textContent = '$0 MXN';
        return;
      }}
      let decTotal = 1.0;
      cont.innerHTML = boleto.map(item => {{
        decTotal *= amADec(item.momio);
        const mTxt = item.momio > 0 ? '+' + item.momio : item.momio;
        return `<div class="card" style="padding:8px 10px; display:flex; justify-content:space-between; align-items:center;">
          <div><b>${{item.jugador}}</b><div style="font-size:0.78rem; color:var(--accent);">${{item.pick}} (${{mTxt}})</div></div>
          <button class="pill-btn" onclick="quitarDelBoleto('${{item.id}}')">✕</button>
        </div>`;
      }}).join('');
      const stake = parseFloat(document.getElementById('boleto-stake').value) || 0;
      document.getElementById('boleto-dec').textContent = decTotal.toFixed(2) + 'x';
      document.getElementById('boleto-momio').textContent = decAAm(decTotal);
      document.getElementById('boleto-pago').textContent = '$' + (stake * decTotal).toFixed(0) + ' MXN';
    }}
    document.addEventListener('DOMContentLoaded', actualizarContadorBoleto);
  </script>
</body>
</html>
"""
    with open(ARCHIVO_HTML_INDEX, "w", encoding="utf-8") as f:
        f.write(html_doc)


def generar_equipos_html(equipos_data):
    meta = equipos_data.get("meta") or {}
    partidos = equipos_data.get("partidos_simulados") or []

    tarjetas_equipos = []
    for p in partidos:
        sim = p.get("simulacion") or {}
        mom = p.get("momios") or {}
        total_casa = float(mom.get("total", 220.0))
        total_proy = float(sim.get("total_proyectado", 220.0))
        spread_loc = float(mom.get("spread_local", -2.5))

        for lado_key, es_local in (("local", True), ("visita", False)):
            eq = p[lado_key]
            rival = p["visita" if es_local else "local"]
            pts_eq_proy = sim.get("marcador_local") if es_local else sim.get("marcador_visita")
            racha_html = "".join(
                f'<span class="streak-pill streak-{r}">{r}</span>' for r in eq.get("racha", [])
            )

            # Tendencia 1: Over/Under de Partido
            over_rate = float(eq.get("over_rate_l10", 50.0))
            tendencia_over = over_rate >= 55.0
            modelo_apoya_total = (total_proy > total_casa) if tendencia_over else (total_proy <= total_casa)
            icono_t1 = "✅ Respalda" if modelo_apoya_total else "⚠ Contradice"
            desc_t1 = (
                f"Tendencia Over {over_rate:.0f}% en L10 (Línea {total_casa})"
                if tendencia_over
                else f"Tendencia Under {100.0 - over_rate:.0f}% en L10 (Línea {total_casa})"
            )

            # Tendencia 2: Producción ofensiva del equipo (Team Total)
            pf_l5 = float(eq.get("pf_l5", 0))
            pf_temp = float(eq.get("pf_temp", 0))
            tendencia_ataque = pf_l5 >= pf_temp
            modelo_apoya_tt = (pts_eq_proy >= pf_temp) if tendencia_ataque else (pts_eq_proy < pf_temp)
            icono_t2 = "✅ Respalda" if modelo_apoya_tt else "⚠ Contradice"
            desc_t2 = f"Promedio L5: {pf_l5:.1f} vs Temp: {pf_temp:.1f} (Proy 10k: {pts_eq_proy})"

            # Tendencia 3: Spread / Hándicap
            ats_rate = float(eq.get("ats_rate_l10", 50.0))
            sp_eq = spread_loc if es_local else round(-spread_loc, 1)
            prob_sp = sim.get("prob_spread_local", 50.0) if es_local else round(100.0 - sim.get("prob_spread_local", 50.0), 1)
            modelo_apoya_sp = (prob_sp >= 52.0) if ats_rate >= 50.0 else (prob_sp < 52.0)
            icono_t3 = "✅ Respalda" if modelo_apoya_sp else "⚠ Contradice"
            desc_t3 = f"Cobertura Spread {ats_rate:.0f}% L10 ({sp_eq:+g}) · Prob. Sim: {prob_sp}%"

            tarjetas_equipos.append(
                f"""
                <article class="card eq-card" data-sport="{esc(p['deporte'])}">
                  <div class="card-header">
                    <div>
                      <span class="badge badge-sport">{esc(p['deporte'])} · vs {esc(rival['abreviatura'])}</span>
                      <h3 style="font-size:1rem; margin-top:4px;">{esc(eq['nombre'])} <span style="font-size:0.78rem; color:var(--text-muted);">({esc(eq['record'])})</span></h3>
                    </div>
                    <div>{racha_html}</div>
                  </div>
                  <div class="score-sub" style="margin-bottom:8px;">
                    Proyección Modelo 10k: <b>{esc(sim.get('marcador_texto'))}</b> (Total {total_proy})
                  </div>
                  <div style="display:flex; flex-direction:column; gap:6px; font-size:0.8rem;">
                    <div style="background:var(--surface-2); padding:8px 10px; border-radius:9px; display:flex; justify-content:space-between; align-items:center;">
                      <span><b>Totales:</b> {esc(desc_t1)}</span>
                      <span style="font-weight:800; white-space:nowrap;">{icono_t1}</span>
                    </div>
                    <div style="background:var(--surface-2); padding:8px 10px; border-radius:9px; display:flex; justify-content:space-between; align-items:center;">
                      <span><b>Pts Equipo:</b> {esc(desc_t2)}</span>
                      <span style="font-weight:800; white-space:nowrap;">{icono_t2}</span>
                    </div>
                    <div style="background:var(--surface-2); padding:8px 10px; border-radius:9px; display:flex; justify-content:space-between; align-items:center;">
                      <span><b>Hándicap:</b> {esc(desc_t3)}</span>
                      <span style="font-weight:800; white-space:nowrap;">{icono_t3}</span>
                    </div>
                  </div>
                </article>
                """
            )

    html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PropLab · Tendencias de Equipos Hoy ({esc(meta.get('dd_mm'))} MST)</title>
  {css_y_tema_compartido()}
</head>
<body>
  <main class="app-shell">
    <header class="topbar">
      <div>
        <div class="brand-title">🛡️ Equipos Hoy <span class="brand-badge">{esc(meta.get('dd_mm'))} MST</span></div>
        <div class="meta-sub">Validación cuantitativa de rachas vs marcador proyectado Monte Carlo</div>
      </div>
      <button id="theme-toggle-btn" class="theme-btn" onclick="toggleTheme()">☀️ Claro</button>
    </header>

    <div class="filters-row">
      <button class="pill-btn active" onclick="filtrarEq('TODOS', this)">Todos</button>
      <button class="pill-btn" onclick="filtrarEq('NBA', this)">NBA</button>
      <button class="pill-btn" onclick="filtrarEq('NHL', this)">NHL</button>
      <button class="pill-btn" onclick="filtrarEq('NFL', this)">NFL</button>
    </div>

    <section>
      {"".join(tarjetas_equipos) if tarjetas_equipos else '<div class="empty-box">No hay equipos con partidos programados hoy en Hermosillo (MST).</div>'}
    </section>
  </main>

  {render_bottom_nav("equipos")}
  {script_tema_y_bankroll()}
  <script>
    function filtrarEq(dep, btn) {{
      document.querySelectorAll('.filters-row .pill-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.querySelectorAll('.eq-card').forEach(c => {{
        c.style.display = (dep === 'TODOS' || c.getAttribute('data-sport') === dep) ? 'block' : 'none';
      }});
    }}
  </script>
</body>
</html>
"""
    with open(ARCHIVO_HTML_EQUIPOS, "w", encoding="utf-8") as f:
        f.write(html_doc)


def generar_sitio():
    if not os.path.exists(ARCHIVO_DATA):
        raise FileNotFoundError(f"Falta {ARCHIVO_DATA}. Ejecuta primero actualizar.py y motor_simulacion.py")

    with open(ARCHIVO_DATA, "r", encoding="utf-8") as f:
        data = json.load(f)

    equipos_data = {}
    if os.path.exists(ARCHIVO_EQUIPOS):
        with open(ARCHIVO_EQUIPOS, "r", encoding="utf-8") as f:
            equipos_data = json.load(f)

    picks_hoy, historial = actualizar_y_calificar_historial(data)
    generar_picks_html(data, picks_hoy, historial)
    generar_index_html(data)
    generar_equipos_html(equipos_data)

    print("[OK] Vistas HTML generadas correctamente en sitio/: picks.html, index.html, equipos.html")
    print(f"[OK] Historial actualizado en {ARCHIVO_HISTORIAL}")


if __name__ == "__main__":
    generar_sitio()
