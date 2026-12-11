#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab Quant Engine · Paso 3: Generador de Vistas Analíticas Mobile-First (MST Hermosillo)
- sitio/picks.html   : Dashboard Principal (Top 10 Edge, Análisis por Partido, Arbitraje/Middles e Historial)
- sitio/index.html   : Todos los Jugadores y Props Hoy (L5/L10, Hit Rate %, DvP, Tesis de Por Qué, Parlay Builder + Bankroll MXN)
- sitio/equipos.html : Análisis Profundo de Equipos (Pace, Ratings, Bajas, Redistribución Usage/Minutos y Todos los Jugadores del Equipo)
"""

import json
import os
from datetime import datetime, timedelta, timezone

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


def actualizar_historial(historial_raw, top10_hoy, fecha_mst_str, data_raw):
    registros = historial_raw if isinstance(historial_raw, list) else []
    box_scores = data_raw.get("box_scores") or {}
    existentes_ids = set()

    for reg in registros:
        if not isinstance(reg, dict):
            continue
        rid = str(reg.get("id") or "")
        existentes_ids.add(rid)

        merc_low = str(reg.get("mercado", "")).lower()
        if "porter" in merc_low or "goles" in merc_low:
            reg["liga"] = "NHL"
        elif "yardas" in merc_low or "recepcion" in merc_low:
            reg["liga"] = "NFL"

        estado = str(reg.get("estado") or "PENDIENTE").upper()
        if estado == "PENDIENTE" and isinstance(box_scores, dict):
            jug = reg.get("jugador", "")
            stats_jug = box_scores.get(jug)
            if isinstance(stats_jug, dict):
                real_val = None
                for k, v in stats_jug.items():
                    kl = str(k).lower()
                    if ("punto" in merc_low and kl in ("pts", "points")) or \
                       ("rebote" in merc_low and kl in ("reb", "rebounds")) or \
                       ("asistencia" in merc_low and kl in ("ast", "assists")) or \
                       ("triple" in merc_low and kl in ("3pm", "3pt")) or \
                       ("porter" in merc_low and kl in ("sog", "shots")) or \
                       ("gol" in merc_low and kl in ("g", "goals")):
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
  --purple: #a855f7;
  --purple-soft: rgba(168, 85, 247, 0.14);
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
  --purple: #7e22ce;
  --purple-soft: rgba(126, 34, 206, 0.12);
  --shadow: 0 4px 16px rgba(15, 23, 42, 0.08);
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.48;
  padding-bottom: 96px;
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
  max-width: 1220px;
  margin: 0 auto;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.brand { display: flex; align-items: center; gap: 10px; }
.brand-logo {
  background: linear-gradient(135deg, #10b981, #3b82f6);
  color: #fff;
  font-weight: 800;
  font-size: 14px;
  padding: 6px 10px;
  border-radius: 8px;
}
.brand-title { font-weight: 800; font-size: 17px; }
.brand-sub { font-size: 11px; color: var(--text-muted); }
.nav-links { display: flex; align-items: center; gap: 6px; overflow-x: auto; }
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
.container { max-width: 1220px; margin: 0 auto; padding: 16px; }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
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
  margin: 22px 0 12px;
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
.pill.active { background: var(--blue); color: #fff; border-color: var(--blue); }
.grid-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 14px;
}
.card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 15px;
  box-shadow: var(--shadow);
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.card-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.badge { font-size: 11px; font-weight: 800; padding: 3px 8px; border-radius: 6px; }
.badge-nba { background: rgba(249, 115, 22, 0.16); color: #fb923c; }
.badge-nhl { background: rgba(56, 189, 248, 0.16); color: #38bdf8; }
.badge-nfl { background: var(--purple-soft); color: #c084fc; }
.badge-edge { background: var(--accent-soft); color: var(--accent); }
.badge-over { background: var(--accent-soft); color: var(--accent); }
.badge-under { background: var(--amber-soft); color: var(--amber); }
.badge-out { background: var(--red-soft); color: var(--red); }
.badge-book { background: var(--blue-soft); color: var(--blue); }
.badge-dvp { background: var(--purple-soft); color: #c084fc; }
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
.metrics-row-4 {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 5px;
  background: var(--bg-card-2);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 7px;
  text-align: center;
}
.m-lbl { font-size: 10px; color: var(--text-muted); text-transform: uppercase; }
.m-val { font-size: 13px; font-weight: 800; margin-top: 1px; }
.reason-box {
  font-size: 12px;
  color: var(--text);
  background: var(--bg-card-2);
  border-left: 3px solid var(--accent);
  padding: 8px 10px;
  border-radius: 6px;
}
.risk-box {
  font-size: 11px;
  color: var(--text-muted);
  background: var(--bg-card-2);
  border-left: 3px solid var(--amber);
  padding: 6px 10px;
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
.btn-add.added { background: var(--accent); color: #fff; border-color: var(--accent); }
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
  grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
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
  max-width: 1220px;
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
  try { return JSON.parse(localStorage.getItem('proplab_boleto') || '[]'); }
  catch (e) { return []; }
}
function saveBoleto(arr) {
  localStorage.setItem('proplab_boleto', JSON.stringify(arr));
  renderBoletoBar();
}
function togglePickBoleto(pickObj) {
  const list = getBoleto();
  const idx = list.findIndex(x => x.id === pickObj.id);
  if (idx >= 0) list.splice(idx, 1);
  else list.push(pickObj);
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
  if (list.length === 0) { bar.style.display = 'none'; return; }
  bar.style.display = 'block';
  let decTotal = 1, probTotal = 1;
  list.forEach(item => {
    decTotal *= americanToDecimal(item.momio);
    probTotal *= ((Number(item.probabilidad) || 55) / 100);
  });
  const amTotal = decimalToAmerican(decTotal);
  const stake = Number((document.getElementById('stakeInput') || {}).value || 200);
  const payout = (stake * decTotal).toFixed(2);
  const summaryEl = document.getElementById('boletoSummary');
  if (summaryEl) {
    summaryEl.innerHTML = '<strong>Mi Boleto (' + list.length + ' legs)</strong> · Momio Parlay: <span style="color:var(--accent);font-weight:800">' + amTotal + '</span> · Prob. Sim: <strong>' + (probTotal * 100).toFixed(1) + '%</strong> · Cobro est. ($' + stake + ' MXN): <strong style="color:var(--accent)">$' + payout + '</strong>';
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
function buildPropCard(p, rankIdx) {
  const boleto = getBoleto();
  const added = boleto.some(x => x.id === p.id);
  const sideCls = p.lado === 'OVER' ? 'badge-over' : 'badge-under';
  const dataStr = encodeURIComponent(JSON.stringify(p));
  const rankHtml = (typeof rankIdx === 'number')
    ? '<span class="badge" style="background:var(--blue-soft);color:var(--blue)">#' + (rankIdx + 1) + '</span>'
    : '';
  const posHtml = p.posicion ? ' <span class="badge badge-book">' + p.posicion + '</span>' : '';

  return '<article class="card">' +
    '<div class="card-top">' +
      '<div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap">' +
        rankHtml + leagueBadge(p.liga) + posHtml +
        '<span class="badge badge-book">' + (p.bookmaker || 'Book') + '</span>' +
      '</div>' +
      '<span class="badge ' + (p.es_momio_real ? 'badge-edge' : 'badge-book') + '">' + (p.es_momio_real ? 'EDGE ' + (p.edge >= 0 ? '+' : '') + p.edge + '%' : 'SIN CUOTA REAL') + ' · Prob ' + p.probabilidad + '%</span>' +
    '</div>' +
    '<div>' +
      '<div class="player-name">' + p.jugador + '</div>' +
      '<div class="matchup-txt">' + p.partido + ' · <strong>' + p.mercado + '</strong> · <span style="color:#c084fc">' + (p.dvp_label || '') + '</span></div>' +
    '</div>' +
    '<div class="metrics-row">' +
      '<div><div class="m-lbl">Recomendación</div><div class="m-val"><span class="badge ' + sideCls + '">' + p.lado + ' ' + p.linea + '</span></div></div>' +
      '<div><div class="m-lbl">Proy. 10k Sims</div><div class="m-val" style="color:var(--accent)">' + p.proyeccion + '</div></div>' +
      '<div><div class="m-lbl">Momio Pick</div><div class="m-val">' + formatOdds(p.momio) + '</div></div>' +
    '</div>' +
    '<div class="metrics-row-4">' +
      '<div><div class="m-lbl">Prom. L5</div><div class="m-val">' + (p.l5_avg || '-') + '</div></div>' +
      '<div><div class="m-lbl">Hit L10</div><div class="m-val">' + (p.hit_l10 || 60) + '%</div></div>' +
      '<div><div class="m-lbl">Min / USG</div><div class="m-val">' + (p.minutos || '-') + 'm / +' + (p.usage_delta || 0) + '%</div></div>' +
      '<div><div class="m-lbl">Kelly 1/4</div><div class="m-val" style="color:var(--accent)">' + (p.kelly || 0) + '%</div></div>' +
    '</div>' +
    '<div class="reason-box">' + (p.tesis || p.razon || '') + '</div>' +
    '<div class="risk-box">' + (p.fuente_linea || '') + ' · ' + (p.riesgo || '') + '</div>' +
    '<button class="btn-add ' + (added ? 'added' : '') + '" onclick="togglePickBoleto(JSON.parse(decodeURIComponent(\'' + dataStr + '\')))">' +
      (added ? 'En Mi Boleto ✓' : '+ Agregar a Mi Boleto') +
    '</button>' +
  '</article>';
}
"""

HTML_PICKS = r"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>PropLab · Top 10 Picks, Análisis de Juegos e Historial (MST)</title>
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
        <a href="index.html">Todos los Jugadores &amp; Boleto</a>
        <a href="equipos.html">Análisis Equipos</a>
        <button id="themeBtn" class="theme-btn" onclick="toggleTheme()">Modo Claro</button>
      </nav>
    </div>
  </header>

  <main class="container">
    <section class="kpi-grid" id="kpiGrid"></section>

    <div class="section-head">
      <h2>Top 10 Mejores Apuestas Hoy (Análisis Completo + Edge %)</h2>
      <div class="pill-group" id="ligaPills">
        <button class="pill active" data-liga="TODOS" onclick="setLiga('TODOS')">TODOS</button>
        <button class="pill" data-liga="NBA" onclick="setLiga('NBA')">NBA</button>
        <button class="pill" data-liga="NHL" onclick="setLiga('NHL')">NHL</button>
        <button class="pill" data-liga="NFL" onclick="setLiga('NFL')">NFL</button>
      </div>
    </div>
    <section class="grid-cards" id="top10Grid"></section>

    <div class="section-head">
      <h2>Juegos Hoy (Horario MST · A Quién Le Va Mejor, Marcador &amp; Alertas)</h2>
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
      document.querySelectorAll('#ligaPills .pill').forEach(b => b.classList.toggle('active', b.dataset.liga === l));
      renderAll();
    }

    function setHistFilter(e) {
      histFiltro = e;
      document.querySelectorAll('#histPills .pill').forEach(b => b.classList.toggle('active', b.dataset.est === e));
      renderHistorial();
    }

    function renderKPIs() {
      const hist = DB.historial || [];
      const ganados = hist.filter(x => x.estado === 'GANADO').length;
      const perdidos = hist.filter(x => x.estado === 'PERDIDO').length;
      const totalDec = ganados + perdidos;
      const winRate = totalDec > 0 ? ((ganados / totalDec) * 100).toFixed(1) + '%' : 'N/D';
      const conCuota = (DB.props || []).filter(p => p.es_momio_real);
      conCuota.sort((a, b) => (b.edge - a.edge) || (b.probabilidad - a.probabilidad));
      const topEdge = conCuota.length ? (conCuota[0].edge >= 0 ? '+' : '') + conCuota[0].edge + '%' : 'N/D';
      const jugadoresUnicos = new Set((DB.props || []).map(p => p.jugador)).size;

      document.getElementById('kpiGrid').innerHTML =
        '<div class="kpi-card"><div class="kpi-label">Juegos Hoy (MST)</div><div class="kpi-val">' + DB.partidos.length + '</div><div class="kpi-sub">NBA · NHL · NFL</div></div>' +
        '<div class="kpi-card"><div class="kpi-label">Jugadores &amp; Props</div><div class="kpi-val">' + jugadoresUnicos + ' / ' + DB.props.length + '</div><div class="kpi-sub">Rotación completa 10k sims</div></div>' +
        '<div class="kpi-card"><div class="kpi-label">Mejor Edge Hoy</div><div class="kpi-val" style="color:var(--accent)">' + topEdge + '</div><div class="kpi-sub">Valor esperado +EV</div></div>' +
        '<div class="kpi-card"><div class="kpi-label">Récord Historial</div><div class="kpi-val">' + ganados + '-' + perdidos + '</div><div class="kpi-sub">Efectividad: ' + winRate + '</div></div>';
    }

    function renderTop10() {
      const grid = document.getElementById('top10Grid');
      let items = (DB.props || []).filter(p => p.es_momio_real);
      if (ligaFiltro !== 'TODOS') items = items.filter(p => p.liga === ligaFiltro);
      items.sort((a, b) => (b.edge - a.edge) || (b.probabilidad - a.probabilidad));
      items = items.slice(0, 10);

      if (items.length === 0) {
        grid.innerHTML = '<div class="empty-msg">No hay props con momio de sportsbook verificado para este filtro. Consulta “Todos los Jugadores & Boleto” para ver proyecciones estadísticas sin cuota; no se muestran como apuestas reales.</div>';
        return;
      }

      grid.innerHTML = items.map((p, idx) => buildPropCard(p, idx)).join('');
    }

    function renderJuegos() {
      const grid = document.getElementById('juegosGrid');
      let games = DB.partidos || [];
      if (ligaFiltro !== 'TODOS') games = games.filter(g => g.liga === ligaFiltro);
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
            '<div style="display:flex;gap:6px;align-items:center">' + leagueBadge(g.liga) + '<span class="badge badge-book">' + (g.spread || 'N/D') + '</span></div>' +
            '<span class="matchup-txt"><strong>' + g.hora_mst + '</strong></span>' +
          '</div>' +
          '<div class="score-box">' +
            '<div class="team-col"><span class="team-name">' + g.visitante + '</span><span class="team-prob">' + (g.record_visitante ? g.record_visitante + ' · ' : '') + 'ML ' + formatOdds(g.ml_visitante) + ' (' + g.prob_visitante + '%)</span></div>' +
            '<div class="score-num">' + g.marcador_visitante + ' - ' + g.marcador_local + '</div>' +
            '<div class="team-col" style="text-align:right"><span class="team-name">' + g.local + '</span><span class="team-prob">' + (g.record_local ? g.record_local + ' · ' : '') + 'ML ' + formatOdds(g.ml_local) + ' (' + g.prob_local + '%)</span></div>' +
          '</div>' +
          '<div class="reason-box"><strong>' + (g.ventaja_tactica || g.impacto) + '</strong></div>' +
          '<div class="reason-box"><strong>Análisis del partido:</strong> ' + (g.analisis_partido || g.impacto || 'Análisis no disponible') + '</div>' +
          '<div class="risk-box"><strong>' + (g.mercado_total_label || 'Total proyectado') + ':</strong> ' + (g.prediccion_total ?? g.total_proyectado ?? 'N/D') + ' · Línea sportsbook: ' + (g.total_linea || 'N/D') + '</div>' +
          '<div class="risk-box">' + (g.alerta_ritmo || '') + '</div>' +
          '<div class="matchup-txt">' + (g.modelo_metodo || 'Predicción estadística PropLab; consulta las fuentes y líneas disponibles.') + '</div>' +
          '<div><div class="m-lbl" style="margin-bottom:4px">Reporte de Bajas Médicas</div>' + bajasHtml + '</div>' +
        '</article>';
      }).join('');
    }

    function renderHistorial() {
      const wrap = document.getElementById('historialWrap');
      let hist = DB.historial || [];
      if (histFiltro !== 'TODOS') hist = hist.filter(h => h.estado === histFiltro);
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
          '<td>' + h.mercado + ' <strong>' + h.lado + ' ' + h.linea + '</strong> (' + formatOdds(h.momio) + ')</td>' +
          '<td>' + h.proyeccion + '</td>' +
          '<td>' + realTxt + '</td>' +
          '<td>' + (h.edge >= 0 ? '+' : '') + h.edge + '%</td>' +
          '<td><span class="badge ' + stCls + '">' + h.estado + '</span></td>' +
        '</tr>';
      }).join('');

      wrap.innerHTML = '<table><thead><tr><th>Fecha</th><th>Liga</th><th>Jugador</th><th>Pick &amp; Momio</th><th>Proy</th><th>Real</th><th>Edge</th><th>Estado</th></tr></thead><tbody>' + rows + '</tbody></table>';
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
  <title>PropLab · Todos los Jugadores, Props y Constructor de Boleto (MST)</title>
  <style>__BASE_CSS__</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-logo">PROPLAB</span>
        <div>
          <div class="brand-title">Todos los Jugadores + Mi Boleto</div>
          <div class="brand-sub">Fecha MST: __FECHA_MST__ · Act: __ACTUALIZADO_MST__</div>
        </div>
      </div>
      <nav class="nav-links">
        <a href="picks.html">Top 10 &amp; Juegos</a>
        <a href="index.html" class="active">Todos los Jugadores &amp; Boleto</a>
        <a href="equipos.html">Análisis Equipos</a>
        <button id="themeBtn" class="theme-btn" onclick="toggleTheme()">Modo Claro</button>
      </nav>
    </div>
  </header>

  <main class="container">
    <div class="section-head">
      <h2>Mi Boleto / Parlay Builder &amp; Bankroll (MXN)</h2>
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <label style="font-size:12px;color:var(--text-muted)">Bankroll ($):</label>
        <input id="bankrollInput" type="number" value="2000" min="100" step="100" class="input-ctrl" style="width:95px" oninput="renderBoletoPanel()">
        <label style="font-size:12px;color:var(--text-muted)">Apuesta ($):</label>
        <input id="stakeInput" type="number" value="200" min="10" step="10" class="input-ctrl" style="width:90px" oninput="renderBoletoPanel();renderBoletoBar()">
        <button class="pill" onclick="saveBoleto([]);renderAll()">Vaciar</button>
      </div>
    </div>
    <section class="card" id="boletoPanel" style="margin-bottom:18px"></section>

    <div class="section-head">
      <h2>Todos los Jugadores y Props Hoy (<span id="countProps">0</span>)</h2>
    </div>
    <section class="filter-bar">
      <input id="searchInput" type="text" class="input-ctrl" placeholder="Buscar jugador, equipo o mercado..." oninput="renderProps()">
      <select id="ligaSelect" class="input-ctrl" onchange="renderProps()">
        <option value="TODOS">Todas las ligas (NBA/NHL/NFL)</option>
        <option value="NBA">NBA</option>
        <option value="NHL">NHL</option>
        <option value="NFL">NFL</option>
      </select>
      <select id="mercadoSelect" class="input-ctrl" onchange="renderProps()">
        <option value="TODOS">Todos los mercados</option>
        <option value="Puntos">Puntos</option>
        <option value="Rebotes">Rebotes</option>
        <option value="Asistencias">Asistencias</option>
        <option value="Triples">Triples</option>
        <option value="Tiros a Puerta">Tiros a Puerta</option>
        <option value="Yardas">Yardas / Recepciones</option>
      </select>
      <select id="ladoSelect" class="input-ctrl" onchange="renderProps()">
        <option value="TODOS">Lado: OVER y UNDER</option>
        <option value="OVER">Solo OVER</option>
        <option value="UNDER">Solo UNDER</option>
      </select>
      <select id="sortSelect" class="input-ctrl" onchange="renderProps()">
        <option value="edge">Ordenar: Mayor Edge %</option>
        <option value="prob">Ordenar: Mayor Probabilidad %</option>
        <option value="player">Ordenar: Jugador A-Z</option>
      </select>
    </section>

    <section class="grid-cards" id="allPropsGrid"></section>
    <div class="section-head"><h2>Directorio de jugadores activos de la cartelera</h2></div>
    <p class="matchup-txt" style="margin:-4px 0 12px">Incluye el roster recibido de ESPN aunque el jugador todavía no tenga una línea de sportsbook o estadísticas suficientes para proyectar un prop.</p>
    <section class="grid-cards" id="allRosterGrid"></section>
  </main>

  <script id="proplab-data" type="application/json">__JSON_PAYLOAD__</script>
  <script>
    __COMMON_JS__
    const DB = JSON.parse(document.getElementById('proplab-data').textContent);

    function renderBoletoPanel() {
      const panel = document.getElementById('boletoPanel');
      const list = getBoleto();
      const bankroll = Number((document.getElementById('bankrollInput') || {}).value || 2000);
      if (list.length === 0) {
        panel.innerHTML = '<div class="matchup-txt">Tu boleto está vacío. Toca <strong>+ Agregar a Mi Boleto</strong> en cualquier jugador para simular momio parlay, probabilidad conjunta y gestión de bankroll (' + bankroll + ' MXN).</div>';
        return;
      }
      let decTotal = 1, probTotal = 1, kellySum = 0;
      const legsHtml = list.map(item => {
        decTotal *= americanToDecimal(item.momio);
        probTotal *= ((Number(item.probabilidad) || 55) / 100);
        kellySum += Number(item.kelly || 1.0);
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
      const kellySugerido = Math.min(bankroll * 0.15, (bankroll * (kellySum / list.length) / 100)).toFixed(0);

      panel.innerHTML =
        '<div style="display:flex;flex-direction:column;gap:6px">' + legsHtml + '</div>' +
        '<div class="metrics-row-4" style="margin-top:8px">' +
          '<div><div class="m-lbl">Momio Parlay (' + list.length + ')</div><div class="m-val" style="color:var(--accent)">' + amTotal + '</div></div>' +
          '<div><div class="m-lbl">Prob. Simulada</div><div class="m-val">' + (probTotal * 100).toFixed(1) + '%</div></div>' +
          '<div><div class="m-lbl">Stake Kelly Sug.</div><div class="m-val">$' + kellySugerido + ' MXN</div></div>' +
          '<div><div class="m-lbl">Cobro / Ganancia</div><div class="m-val" style="color:var(--accent)">$' + payout + ' (+$' + profit + ')</div></div>' +
        '</div>';
    }

    function renderProps() {
      const q = (document.getElementById('searchInput').value || '').toLowerCase().trim();
      const liga = document.getElementById('ligaSelect').value;
      const mercado = document.getElementById('mercadoSelect').value;
      const lado = document.getElementById('ladoSelect').value;
      const sortBy = document.getElementById('sortSelect').value;

      let list = (DB.props || []).filter(p => {
        if (liga !== 'TODOS' && p.liga !== liga) return false;
        if (lado !== 'TODOS' && p.lado !== lado) return false;
        if (mercado !== 'TODOS' && !String(p.mercado || '').toLowerCase().includes(mercado.toLowerCase())) return false;
        if (q) {
          const hay = (p.jugador + ' ' + p.equipo + ' ' + p.partido + ' ' + p.mercado + ' ' + (p.posicion || '')).toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      if (sortBy === 'prob') list.sort((a, b) => b.probabilidad - a.probabilidad);
      else if (sortBy === 'player') list.sort((a, b) => a.jugador.localeCompare(b.jugador));
      else list.sort((a, b) => (b.edge - a.edge) || (b.probabilidad - a.probabilidad));

      document.getElementById('countProps').textContent = list.length;
      const grid = document.getElementById('allPropsGrid');

      if (list.length === 0) {
        grid.innerHTML = '<div class="empty-msg">Ningún jugador coincide con los filtros actuales.</div>';
        return;
      }

      grid.innerHTML = list.map(p => buildPropCard(p, null)).join('');
    }

    function renderRosterDirectory() {
      const q = (document.getElementById('searchInput').value || '').toLowerCase().trim();
      const liga = document.getElementById('ligaSelect').value;
      const map = new Map();
      (DB.partidos || []).forEach(g => {
        (g._roster_players || []).forEach(p => {
          if (liga !== 'TODOS' && g.liga !== liga) return;
          const key = g.liga + '|' + p.jugador;
          map.set(key, { ...p, liga: g.liga });
        });
      });
      const rows = Array.from(map.values()).filter(p => {
        const hay = [p.jugador, p.equipo, p.rival, p.posicion, p.liga].join(' ').toLowerCase();
        return !q || hay.includes(q);
      }).sort((a,b) => a.jugador.localeCompare(b.jugador));
      const grid = document.getElementById('allRosterGrid');
      if (!rows.length) {
        grid.innerHTML = '<div class="empty-msg">El feed de roster no devolvió jugadores para esta cartelera. Esto no significa que el jugador esté fuera; indica que el proveedor no entregó el roster.</div>';
        return;
      }
      grid.innerHTML = rows.map(p => {
        const count = (DB.props || []).filter(x => x.liga === p.liga && x.jugador === p.jugador).length;
        return '<article class="card"><div class="card-top">' + leagueBadge(p.liga) +
          '<span class="badge ' + (count ? 'badge-edge' : 'badge-book') + '">' + (count ? count + ' props/proyecciones' : 'Sin prop disponible') + '</span></div>' +
          '<div class="player-name">' + p.jugador + '</div><div class="matchup-txt">' + p.equipo + ' · ' + (p.posicion || 'Posición N/D') + ' · vs ' + (p.rival || 'Rival N/D') + '</div>' +
          '<div class="risk-box">' + (count ? 'Consulta sus mercados en la lista de props.' : 'No se inventa una línea: falta estadística verificable o un mercado publicado por sportsbook.') + '</div></article>';
      }).join('');
    }

    function renderAll() { renderBoletoPanel(); renderProps(); renderRosterDirectory(); }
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
  <title>PropLab · Análisis Profundo de Equipos, Bajas y Jugadores Hoy (MST)</title>
  <style>__BASE_CSS__</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <span class="brand-logo">PROPLAB</span>
        <div>
          <div class="brand-title">Análisis Táctico de Equipos</div>
          <div class="brand-sub">Fecha MST: __FECHA_MST__ · Pace, Bajas, Usage Rate, FGA y Matchups</div>
        </div>
      </div>
      <nav class="nav-links">
        <a href="picks.html">Top 10 &amp; Juegos</a>
        <a href="index.html">Todos los Jugadores &amp; Boleto</a>
        <a href="equipos.html" class="active">Análisis Equipos</a>
        <button id="themeBtn" class="theme-btn" onclick="toggleTheme()">Modo Claro</button>
      </nav>
    </div>
  </header>

  <main class="container">
    <div class="section-head">
      <h2>Análisis Completo por Equipo Hoy (MST)</h2>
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
      document.querySelectorAll('#eqLigaPills .pill').forEach(b => b.classList.toggle('active', b.dataset.liga === l));
      renderEquipos();
    }

    function renderEquipos() {
      const grid = document.getElementById('equiposGrid');
      let teams = DB.equipos || [];
      if (eqLiga !== 'TODOS') teams = teams.filter(t => t.liga === eqLiga);
      if (teams.length === 0) {
        grid.innerHTML = '<div class="empty-msg">No hay datos de equipos disponibles para hoy (MST).</div>';
        return;
      }

      grid.innerHTML = teams.map(t => {
        const bajasHtml = (t.bajas && t.bajas.length > 0)
          ? t.bajas.map(b => '<span class="badge badge-out" style="margin:2px 4px 2px 0;display:inline-block">' + (b.jugador || 'Baja') + ' (' + (b.estado || 'OUT') + ')</span>').join('')
          : '<span style="font-size:12px;color:var(--text-muted)">Plantilla completa / sin bajas clave</span>';

        const benefHtml = (t.beneficiados && t.beneficiados.length > 0)
          ? t.beneficiados.map(p => {
              const extra = [];
              if (p.posicion) extra.push(p.posicion);
              if (p.minutos) extra.push('Min: ' + p.minutos);
              if (p.usage_delta) extra.push('USG: +' + p.usage_delta + '%');
              if (p.fga) extra.push('FGA: ' + p.fga);
              if (p.pot_ast) extra.push('PotAst: ' + p.pot_ast);
              const sideBadge = p.lado ? '<span class="badge ' + (p.lado === 'OVER' ? 'badge-over' : 'badge-under') + '">' + p.lado + ' ' + p.linea + '</span> ' : '';
              return '<div style="display:flex;justify-content:space-between;align-items:center;padding:7px 9px;background:var(--bg-card-2);border-radius:7px;font-size:12px;margin-top:5px;gap:6px">' +
                '<div><strong>' + p.jugador + '</strong><br><span class="matchup-txt">' + extra.join(' · ') + '</span></div>' +
                '<div style="text-align:right">' + sideBadge + '<span class="badge badge-edge">' + p.mercado + ': ' + p.proyeccion + '</span></div>' +
              '</div>';
            }).join('')
          : '<div class="matchup-txt" style="margin-top:4px">Sin ajustes individuales destacados</div>';

        return '<article class="card">' +
          '<div class="card-top">' +
            '<div style="display:flex;gap:6px;align-items:center">' + leagueBadge(t.liga) + (t.record ? '<span class="badge badge-book">' + t.record + '</span>' : '') + '</div>' +
            '<span class="matchup-txt">' + t.condicion + ' vs <strong>' + (t.rival || 'Rival') + '</strong></span>' +
          '</div>' +
          '<div class="player-name">' + t.equipo + '</div>' +
          '<div class="metrics-row-4">' +
            '<div><div class="m-lbl">Pts Proy.</div><div class="m-val" style="color:var(--accent)">' + (t.puntos_proy || '-') + '</div></div>' +
            '<div><div class="m-lbl">Prob. Win</div><div class="m-val">' + (t.win_prob || 50) + '%</div></div>' +
            '<div><div class="m-lbl">Pace</div><div class="m-val">' + (t.pace || '-') + '</div></div>' +
            '<div><div class="m-lbl">Off/Def</div><div class="m-val">' + (t.off_rtg || '-') + '/' + (t.def_rtg || '-') + '</div></div>' +
          '</div>' +
          '<div class="reason-box">' + (t.analisis_equipo || '') + '</div>' +
          '<div class="risk-box">' + (t.matchup_ventaja || '') + '</div>' +
          '<div><div class="m-lbl" style="margin-bottom:4px">Bajas &amp; Estado Médico</div>' + bajasHtml + '</div>' +
          '<div><div class="m-lbl">Jugadores Activos, Redistribución &amp; Recomendaciones</div>' + benefHtml + '</div>' +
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
    equipos_raw = leer_json(EQUIPOS_PATH, {})
    historial_raw = leer_json(HISTORIAL_PATH, [])

    partidos = data_raw.get("partidos") or []
    props = data_raw.get("props") or []
    props.sort(key=lambda x: (x.get("edge", -99), x.get("probabilidad", 0)), reverse=True)

    props_con_cuota = [p for p in props if p.get("es_momio_real")]
    props_con_cuota.sort(key=lambda x: (x.get("edge", -99), x.get("probabilidad", 0)), reverse=True)
    top10 = props_con_cuota[:10]
    equipos = equipos_raw.get("equipos") if isinstance(equipos_raw, dict) else []
    historial = actualizar_historial(historial_raw, top10, fecha_mst_str, data_raw)

    payload = {
        "fecha_mst": fecha_mst_str,
        "actualizado_mst": actualizado_mst_str,
        "partidos": partidos,
        "props": props,
        "top10": top10,
        "equipos": equipos or [],
        "historial": historial,
    }
    json_str = json.dumps(payload, ensure_ascii=False)

    vistas = {
        os.path.join(SITIO_DIR, "picks.html"): HTML_PICKS,
        os.path.join(SITIO_DIR, "index.html"): HTML_INDEX,
        os.path.join(SITIO_DIR, "equipos.html"): HTML_EQUIPOS,
    }

    for ruta_html, tpl in vistas.items():
        with open(ruta_html, "w", encoding="utf-8") as f:
            f.write(render_template(tpl, fecha_mst_str, actualizado_mst_str, json_str))

    print(
        f"[OK] Vistas HTML generadas | Partidos: {len(partidos)} | "
        f"Props: {len(props)} | Top 10: {len(top10)} | Historial: {len(historial)}"
    )


if __name__ == "__main__":
    main()
