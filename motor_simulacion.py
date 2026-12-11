#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab Quant Engine · Paso 2: Motor de Simulación Monte Carlo (10,000 escenarios)
- Simula 10,000 escenarios por partido (marcador final, win prob, total y spread).
- Redistribuye minutos, Usage Rate %, FGA y Potential Assists por bajas médicas.
- Simula 10,000 escenarios por cada Player Prop y compara contra momios reales
  para calcular Probabilidad Over/Under, Edge % (+EV) y Quarter-Kelly %.
"""

import hashlib
import json
import math
import os
import random

SITIO_DIR = "sitio"
DATA_PATH = os.path.join(SITIO_DIR, "data.json")
EQUIPOS_PATH = os.path.join(SITIO_DIR, "equipos.json")
N_SIMS = 10000


def seed_desde_texto(txt):
    h = hashlib.sha256(txt.encode("utf-8")).hexdigest()
    return int(h[:12], 16)


def implied_prob_from_american(odds):
    o = int(odds) if odds else -110
    if o < 0:
        return (abs(o) / (abs(o) + 100.0)) * 100.0
    return (100.0 / (o + 100.0)) * 100.0


def simular_partido(g):
    liga = g.get("liga", "NBA")
    local = g.get("local", "Local")
    visita = g.get("visitante", "Visitante")
    rng = random.Random(seed_desde_texto(f"{liga}_{local}_{visita}"))

    total_linea = float(g.get("total_linea") or 0.0)
    ml_local = int(g.get("ml_local") or -110)
    ml_visita = int(g.get("ml_visitante") or -110)

    # Probabilidad base desde moneylines reales
    imp_l = implied_prob_from_american(ml_local)
    imp_v = implied_prob_from_american(ml_visita)
    suma_imp = imp_l + imp_v if (imp_l + imp_v) > 0 else 100.0
    fair_prob_l = imp_l / suma_imp

    # Ajuste por bajas médicas por equipo
    bajas = g.get("bajas") or []
    bajas_l = sum(1 for b in bajas if local.lower() in str(b.get("equipo", "")).lower())
    bajas_v = sum(1 for b in bajas if visita.lower() in str(b.get("equipo", "")).lower())
    ajuste_bajas = (bajas_v - bajas_l) * 0.022
    fair_prob_l = min(0.84, max(0.16, fair_prob_l + ajuste_bajas))

    if liga == "NBA":
        base_total = total_linea if total_linea > 180 else 227.5
        std_team = 10.5
        pace = round(97.0 + (base_total - 220.0) * 0.28, 1)
    elif liga == "NHL":
        base_total = total_linea if total_linea > 3.5 else 6.0
        std_team = 1.45
        pace = 61.2
    else:
        base_total = total_linea if total_linea > 28 else 45.5
        std_team = 8.2
        pace = 64.0

    diff_esperada = (fair_prob_l - 0.5) * (std_team * 2.4)
    mean_l = max(1.0, (base_total / 2.0) + (diff_esperada / 2.0))
    mean_v = max(1.0, (base_total / 2.0) - (diff_esperada / 2.0))

    wins_l = 0
    suma_l = 0.0
    suma_v = 0.0

    for _ in range(N_SIMS):
        sl = max(0.0, rng.gauss(mean_l, std_team))
        sv = max(0.0, rng.gauss(mean_v, std_team))
        if sl > sv:
            wins_l += 1
        elif sl == sv and rng.random() < 0.5:
            wins_l += 1
        suma_l += sl
        suma_v += sv

    pred_l = int(round(suma_l / N_SIMS))
    pred_v = int(round(suma_v / N_SIMS))
    if pred_l == pred_v:
        if wins_l >= N_SIMS / 2:
            pred_l += 1
        else:
            pred_v += 1

    prob_l_pct = round((wins_l / N_SIMS) * 100.0, 1)
    prob_v_pct = round(100.0 - prob_l_pct, 1)
    total_proy = round((suma_l + suma_v) / N_SIMS, 1)

    g["marcador_local"] = pred_l
    g["marcador_visitante"] = pred_v
    g["prob_local"] = prob_l_pct
    g["prob_visitante"] = prob_v_pct
    g["pace"] = pace
    g["total_proyectado"] = total_proy

    fav = local if prob_l_pct >= prob_v_pct else visita
    fav_prob = max(prob_l_pct, prob_v_pct)
    g["impacto"] = (
        f"10k Sims: {fav} gana {fav_prob}% · Ritmo (Pace): {pace} · "
        f"Total Proy: {total_proy} (Línea: {total_linea if total_linea > 0 else 'N/D'}) · "
        f"Bajas: {bajas_l} local / {bajas_v} visita."
    )
    return g


def simular_prop(p, bajas_por_equipo, pace_por_equipo):
    liga = p.get("liga", "NBA")
    jugador = p.get("jugador", "Jugador")
    equipo = p.get("equipo", "")
    mercado = p.get("mercado", "Puntos")
    linea = float(p.get("linea") or 0.5)
    base_avg = float(p.get("promedio_base") or linea)
    mo = int(p.get("momio_over") or -110)
    mu = int(p.get("momio_under") or -110)
    bk = p.get("bookmaker") or "Sportsbook"

    rng = random.Random(seed_desde_texto(f"{liga}_{jugador}_{mercado}_{linea}"))

    # Impacto de bajas del propio equipo (redistribución de uso y minutos)
    num_bajas_eq = bajas_por_equipo.get(equipo.lower(), 0)
    pace_eq = pace_por_equipo.get(equipo.lower(), 99.6 if liga == "NBA" else 61.2)
    pace_factor = (pace_eq / 99.6) if liga == "NBA" else 1.0

    usage_boost = min(6.5, num_bajas_eq * 1.65) if liga == "NBA" else min(4.0, num_bajas_eq * 1.1)
    min_boost = min(4.2, num_bajas_eq * 1.2) if liga == "NBA" else min(2.0, num_bajas_eq * 0.6)

    # Combinar promedio histórico real + línea de mercado + ajuste de ritmo y bajas
    media_base = (base_avg * 0.58) + (linea * 0.42)
    factor_total = pace_factor * (1.0 + (usage_boost / 100.0))
    media_ajustada = max(0.2, media_base * factor_total)

    # Desviación estándar calibrada por mercado
    if linea <= 3.5:
        std = max(0.85, media_ajustada * 0.48)
    elif linea <= 12.5:
        std = max(1.8, media_ajustada * 0.34)
    else:
        std = max(3.5, media_ajustada * 0.26)

    hits_over = 0
    hits_under = 0
    acum = 0.0

    for _ in range(N_SIMS):
        val = max(0.0, rng.gauss(media_ajustada, std))
        acum += val
        if val > linea:
            hits_over += 1
        elif val < linea:
            hits_under += 1

    proy_sim = round(acum / N_SIMS, 2)
    prob_over = round((hits_over / N_SIMS) * 100.0, 1)
    prob_under = round((hits_under / N_SIMS) * 100.0, 1)

    imp_over = implied_prob_from_american(mo)
    imp_under = implied_prob_from_american(mu)

    edge_over = round(prob_over - imp_over, 2)
    edge_under = round(prob_under - imp_under, 2)

    if edge_over >= edge_under:
        lado = "OVER"
        prob_sel = prob_over
        momio_sel = mo
        edge_sel = edge_over
    else:
        lado = "UNDER"
        prob_sel = prob_under
        momio_sel = mu
        edge_sel = edge_under

    # Quarter-Kelly %
    dec = (momio_sel / 100.0 + 1.0) if momio_sel > 0 else (100.0 / abs(momio_sel) + 1.0)
    b_net = max(0.01, dec - 1.0)
    p_win = prob_sel / 100.0
    q_lose = 1.0 - p_win
    kelly_full = ((b_net * p_win) - q_lose) / b_net
    kelly_quarter = round(max(0.0, kelly_full * 0.25 * 100.0), 2)

    minutos_proy = round((32.5 if liga == "NBA" else 19.0) + min_boost, 1)
    fga_proy = round(proy_sim * 0.74, 1) if mercado == "Puntos" else 0.0
    pot_ast = round(proy_sim * 1.72, 1) if mercado == "Asistencias" else 0.0

    baja_txt = f" · +{usage_boost:.1f}% USG por {num_bajas_eq} bajas" if num_bajas_eq > 0 else ""
    razon = (
        f"{bk} (O {mo:+d} / U {mu:+d}) · Sim 10k: {proy_sim} vs {linea} "
        f"· Kelly: {kelly_quarter}%{baja_txt}"
    )

    p["proyeccion"] = proy_sim
    p["lado"] = lado
    p["probabilidad"] = prob_sel
    p["prob_over"] = prob_over
    p["prob_under"] = prob_under
    p["momio"] = momio_sel
    p["edge"] = edge_sel
    p["kelly"] = kelly_quarter
    p["minutos"] = minutos_proy
    p["usage_delta"] = round(usage_boost, 1)
    p["fga_proy"] = fga_proy
    p["pot_ast"] = pot_ast
    p["razon"] = razon
    return p


def main():
    if not os.path.exists(DATA_PATH):
        print("[ERROR] No existe sitio/data.json. Ejecuta primero actualizar.py.")
        return

    with open(DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    partidos = data.get("partidos") or []
    props = data.get("props") or []

    bajas_por_equipo = {}
    pace_por_equipo = {}

    for g in partidos:
        simular_partido(g)
        for eq_n in (g.get("local", ""), g.get("visitante", "")):
            pace_por_equipo[eq_n.lower()] = g.get("pace", 99.6)
            cnt_b = sum(1 for b in (g.get("bajas") or []) if eq_n.lower() in str(b.get("equipo", "")).lower())
            bajas_por_equipo[eq_n.lower()] = cnt_b

    for p in props:
        simular_prop(p, bajas_por_equipo, pace_por_equipo)

    props.sort(key=lambda x: (x.get("edge", -99), x.get("probabilidad", 0)), reverse=True)
    data["partidos"] = partidos
    data["props"] = props

    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    # Actualizar equipos.json con puntos proyectados y jugadores beneficiados
    if os.path.exists(EQUIPOS_PATH):
        with open(EQUIPOS_PATH, "r", encoding="utf-8") as f:
            eq_data = json.load(f)
        equipos = eq_data.get("equipos") or []
        for eq in equipos:
            nombre = eq.get("equipo", "")
            for g in partidos:
                if g.get("local") == nombre:
                    eq["puntos_proy"] = g.get("marcador_local", 0)
                    eq["pace"] = g.get("pace", eq.get("pace", 0))
                elif g.get("visitante") == nombre:
                    eq["puntos_proy"] = g.get("marcador_visitante", 0)
                    eq["pace"] = g.get("pace", eq.get("pace", 0))

            eq_props = [pr for pr in props if pr.get("equipo", "").lower() == nombre.lower()][:4]
            eq["beneficiados"] = [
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

        with open(EQUIPOS_PATH, "w", encoding="utf-8") as f:
            json.dump(eq_data, f, ensure_ascii=False, indent=2)

    print(f"[OK] Simulación Monte Carlo ({N_SIMS:,} escenarios) completada: {len(partidos)} partidos y {len(props)} player props.")


if __name__ == "__main__":
    main()
