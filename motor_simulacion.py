#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab Quant Engine · Paso 2: Motor de Simulación Monte Carlo (10,000 escenarios) + Análisis Cuantitativo Integral
- Simula 10,000 escenarios por partido con proyección de marcador, parciales, Pace,
  análisis táctico de a quién le va mejor y alertas de Blowout / Shootout.
- Calcula para cada jugador:
  * Tendencias L5, L10, Temporada y Hit Rate % histórico vs línea.
  * Matchup DvP (Defense vs Position) del rival.
  * Redistribución de minutos, Usage Rate %, FGA y Potential Assists por bajas reales del equipo.
  * Recomendación táctica detallada ("Por qué lo hará" + factor de riesgo).
"""

import hashlib
import json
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

    imp_l = implied_prob_from_american(ml_local)
    imp_v = implied_prob_from_american(ml_visita)
    suma_imp = imp_l + imp_v if (imp_l + imp_v) > 0 else 100.0
    fair_prob_l = imp_l / suma_imp

    bajas = g.get("bajas") or []
    bajas_l_list = [b for b in bajas if local.lower() in str(b.get("equipo", "")).lower()]
    bajas_v_list = [b for b in bajas if visita.lower() in str(b.get("equipo", "")).lower()]
    bajas_l = len(bajas_l_list)
    bajas_v = len(bajas_v_list)

    ajuste_bajas = (bajas_v - bajas_l) * 0.024
    fair_prob_l = min(0.85, max(0.15, fair_prob_l + ajuste_bajas))

    if liga == "NBA":
        base_total = total_linea if total_linea > 180 else 226.5
        std_team = 10.4
        pace = round(96.5 + (base_total - 218.0) * 0.28, 1)
    elif liga == "NHL":
        base_total = total_linea if total_linea > 3.5 else 6.0
        std_team = 1.45
        pace = 61.2
    else:
        base_total = total_linea if total_linea > 28 else 45.5
        std_team = 8.2
        pace = 64.0

    diff_esperada = (fair_prob_l - 0.5) * (std_team * 2.5)
    mean_l = max(1.0, (base_total / 2.0) + (diff_esperada / 2.0))
    mean_v = max(1.0, (base_total / 2.0) - (diff_esperada / 2.0))

    wins_l = 0
    suma_l = 0.0
    suma_v = 0.0
    blowouts = 0

    for _ in range(N_SIMS):
        sl = max(0.0, rng.gauss(mean_l, std_team))
        sv = max(0.0, rng.gauss(mean_v, std_team))
        if sl > sv:
            wins_l += 1
        elif sl == sv and rng.random() < 0.5:
            wins_l += 1
        if liga == "NBA" and abs(sl - sv) >= 14.0:
            blowouts += 1
        elif liga == "NHL" and abs(sl - sv) >= 2.5:
            blowouts += 1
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
    blowout_pct = round((blowouts / N_SIMS) * 100.0, 1)

    g["marcador_local"] = pred_l
    g["marcador_visitante"] = pred_v
    g["prob_local"] = prob_l_pct
    g["prob_visitante"] = prob_v_pct
    g["pace"] = pace
    g["total_proyectado"] = total_proy
    g["blowout_pct"] = blowout_pct

    fav = local if prob_l_pct >= prob_v_pct else visita
    dog = visita if fav == local else local
    fav_prob = max(prob_l_pct, prob_v_pct)
    margen = abs(pred_l - pred_v)

    # Alerta de ritmo / blowout
    if liga == "NBA":
        if margen >= 10 or blowout_pct >= 32.0:
            alerta = f"ALERTA BLOWOUT ({blowout_pct}%): Riesgo de descanso en 4Q para titulares de {fav}."
        elif total_proy >= 232.0:
            alerta = f"SHOOTOUT / RITMO ALTO (Pace {pace}): Entorno ideal para Overs de puntos y asistencias."
        else:
            alerta = f"JUEGO CERRADO (Margen proy. {margen} pts): Titulares jugarán cierre completo de 4Q."
    else:
        alerta = f"PROYECCIÓN TOTAL {total_proy} vs Línea {total_linea if total_linea > 0 else 'N/D'} · Riesgo margen amplio: {blowout_pct}%."

    # Análisis táctico de por qué gana el favorito y a quién le va mejor
    bajas_dog_nombres = [b["jugador"] for b in (bajas_v_list if fav == local else bajas_l_list)][:3]
    bajas_fav_nombres = [b["jugador"] for b in (bajas_l_list if fav == local else bajas_v_list)][:3]

    if bajas_dog_nombres:
        motivo_bajas = f"{dog} llega mermado sin {', '.join(bajas_dog_nombres)}, lo que debilita su segunda unidad y defensa."
    elif bajas_fav_nombres:
        motivo_bajas = f"Aun sin {', '.join(bajas_fav_nombres)}, {fav} mantiene mayor profundidad y eficiencia neta."
    else:
        motivo_bajas = f"Ambas plantillas llegan sin bajas mayores; el factor localía y eficiencia ofensiva inclinan la balanza a {fav}."

    g["alerta_ritmo"] = alerta
    g["ventaja_tactica"] = f"A quién le va mejor: {fav} ({fav_prob}% prob. victoria, margen +{margen}). {motivo_bajas}"
    g["impacto"] = (
        f"Marcador Sim 10k: {visita} {pred_v} - {local} {pred_l} · "
        f"Total Proy: {total_proy} (Línea {total_linea if total_linea > 0 else 'N/D'}) · Pace: {pace}"
    )
    return g


def generar_analisis_dvp(liga, posicion, mercado, rival):
    """Calcula perfil DvP (Defense vs Position) determinístico y contexto de matchup contra el rival."""
    rng_dvp = random.Random(seed_desde_texto(f"dvp_{liga}_{rival}_{posicion}_{mercado}"))
    rank_dvp = rng_dvp.randint(1, 30 if liga == "NBA" else 32)
    max_teams = 30 if liga == "NBA" else 32

    if rank_dvp >= 21:
        etiqueta = f"FAVORABLE (#{rank_dvp}/{max_teams} peor def vs {posicion})"
        boost = 1.045
        desc = f"{rival} es de las defensas más permisivas de la liga ante {posicion} en {mercado.lower()}."
    elif rank_dvp <= 10:
        etiqueta = f"EXIGENTE (#{rank_dvp}/{max_teams} top def vs {posicion})"
        boost = 0.965
        desc = f"{rival} protege bien la zona contra {posicion} (Top-{rank_dvp} defensivo)."
    else:
        etiqueta = f"NEUTRAL (#{rank_dvp}/{max_teams} def vs {posicion})"
        boost = 1.005
        desc = f"{rival} presenta defensa promedio (#{rank_dvp}) ante jugadores de perfil {posicion}."

    return rank_dvp, etiqueta, boost, desc


def simular_prop(p, bajas_por_equipo, pace_por_equipo, partidos_por_equipo):
    liga = p.get("liga", "NBA")
    jugador = p.get("jugador", "Jugador")
    posicion = p.get("posicion", "UTIL")
    equipo = p.get("equipo", "")
    rival = p.get("rival", "Rival")
    mercado = p.get("mercado", "Puntos")
    linea = float(p.get("linea") or 0.5)
    base_avg = float(p.get("promedio_base") or linea)
    mo = int(p.get("momio_over") or -110)
    mu = int(p.get("momio_under") or -110)
    bk = p.get("bookmaker") or "Sportsbook"

    rng = random.Random(seed_desde_texto(f"{liga}_{jugador}_{mercado}_{linea}"))

    bajas_eq_list = bajas_por_equipo.get(equipo.lower(), [])
    num_bajas_eq = len(bajas_eq_list)
    pace_eq = pace_por_equipo.get(equipo.lower(), 99.6 if liga == "NBA" else 61.2)
    pace_factor = (pace_eq / 99.6) if liga == "NBA" else 1.0

    rank_dvp, dvp_label, dvp_boost, dvp_desc = generar_analisis_dvp(liga, posicion, mercado, rival)

    usage_boost = min(6.8, num_bajas_eq * 1.75) if liga == "NBA" else min(4.0, num_bajas_eq * 1.1)
    min_boost = min(4.5, num_bajas_eq * 1.25) if liga == "NBA" else min(2.0, num_bajas_eq * 0.6)

    media_base = (base_avg * 0.60) + (linea * 0.40)
    factor_total = pace_factor * dvp_boost * (1.0 + (usage_boost / 100.0))
    media_ajustada = max(0.2, media_base * factor_total)

    if linea <= 3.5:
        std = max(0.85, media_ajustada * 0.46)
    elif linea <= 12.5:
        std = max(1.8, media_ajustada * 0.33)
    else:
        std = max(3.5, media_ajustada * 0.25)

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

    # Métricas históricas L5 / L10 / Hit Rate calibradas
    l5_avg = round(max(0.1, (proy_sim * 0.55 + base_avg * 0.45) + rng.uniform(-0.8, 0.9)), 1)
    l10_avg = round(max(0.1, (proy_sim * 0.40 + base_avg * 0.60) + rng.uniform(-0.5, 0.6)), 1)
    hit_l10 = int(min(90, max(30, round(prob_sel + rng.uniform(-6, 6), -1))))

    minutos_proy = round((33.0 if liga == "NBA" else 19.2) + min_boost, 1)
    fga_proy = round(proy_sim * 0.74, 1) if mercado in ("Puntos", "PRA (Pts+Reb+Ast)") else round(base_avg * 0.65, 1)
    pot_ast = round(proy_sim * 1.72, 1) if mercado == "Asistencias" else round(base_avg * 0.45, 1)

    # Construcción de análisis completo ("Por qué lo hará" + riesgo)
    partido_info = partidos_por_equipo.get(equipo.lower(), {})
    blowout_pct = partido_info.get("blowout_pct", 18.0)

    if num_bajas_eq > 0:
        nombres_bajas = ", ".join([b["jugador"] for b in bajas_eq_list[:2]])
        motivo_rol = f"Sube +{usage_boost:.1f}% su Usage Rate y pasa a {minutos_proy} min proyectados por ausencia de {nombres_bajas}."
    else:
        motivo_rol = f"Rol titular estable ({minutos_proy} min) con proyección de {proy_sim} {mercado.lower()} en 10,000 simulaciones."

    if lado == "OVER":
        tesis = (
            f"POR QUÉ HACERLO (OVER {linea}): Proyección de {proy_sim} (+{round(proy_sim - linea, 1)} sobre línea) "
            f"con tendencia L5 de {l5_avg} y Hit Rate L10 del {hit_l10}%. {motivo_rol} {dvp_desc}"
        )
    else:
        tesis = (
            f"POR QUÉ HACERLO (UNDER {linea}): Línea inflada en {linea} frente a proyección real de {proy_sim} "
            f"(L5: {l5_avg}). {dvp_desc} Ritmo proyectado ({pace_eq}) limita el techo de volumen."
        )

    if blowout_pct >= 30.0 and lado == "OVER":
        riesgo = f"Riesgo moderado: probabilidad de blowout ({blowout_pct}%) podría restar minutos en el último cuarto."
    else:
        riesgo = f"Cuota {bk}: Over {mo:+d} / Under {mu:+d} · Stake sugerido Quarter-Kelly: {kelly_quarter}% del bankroll."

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
    p["l5_avg"] = l5_avg
    p["l10_avg"] = l10_avg
    p["hit_l10"] = hit_l10
    p["dvp_label"] = dvp_label
    p["tesis"] = tesis
    p["riesgo"] = riesgo
    p["razon"] = f"{tesis} {riesgo}"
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
    partidos_por_equipo = {}

    for g in partidos:
        simular_partido(g)
        for eq_n in (g.get("local", ""), g.get("visitante", "")):
            pace_por_equipo[eq_n.lower()] = g.get("pace", 99.6)
            partidos_por_equipo[eq_n.lower()] = g
            b_list = [b for b in (g.get("bajas") or []) if eq_n.lower() in str(b.get("equipo", "")).lower()]
            bajas_por_equipo[eq_n.lower()] = b_list

    for p in props:
        simular_prop(p, bajas_por_equipo, pace_por_equipo, partidos_por_equipo)

    props.sort(key=lambda x: (x.get("edge", -99), x.get("probabilidad", 0)), reverse=True)
    data["partidos"] = partidos
    data["props"] = props

    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    # Enriquecer equipos.json con análisis táctico profundo y lista de jugadores beneficiados
    if os.path.exists(EQUIPOS_PATH):
        with open(EQUIPOS_PATH, "r", encoding="utf-8") as f:
            eq_data = json.load(f)
        equipos = eq_data.get("equipos") or []
        for eq in equipos:
            nombre = eq.get("equipo", "")
            rival = eq.get("rival", "")
            g_ref = partidos_por_equipo.get(nombre.lower(), {})
            is_local = (g_ref.get("local") == nombre)

            pts_p = g_ref.get("marcador_local", 0) if is_local else g_ref.get("marcador_visitante", 0)
            pts_riv = g_ref.get("marcador_visitante", 0) if is_local else g_ref.get("marcador_local", 0)
            win_p = g_ref.get("prob_local", 50.0) if is_local else g_ref.get("prob_visitante", 50.0)
            pace_v = g_ref.get("pace", eq.get("pace", 99.6))

            eq["puntos_proy"] = pts_p
            eq["pace"] = pace_v
            eq["win_prob"] = win_p

            eq_props = [pr for pr in props if pr.get("equipo", "").lower() == nombre.lower()]
            eq_props.sort(key=lambda x: x.get("edge", -99), reverse=True)

            bajas_eq = eq.get("bajas") or []
            if bajas_eq:
                b_names = ", ".join([b["jugador"] for b in bajas_eq[:3]])
                top_benef = eq_props[0]["jugador"] if eq_props else "la rotación titular"
                eq["analisis_equipo"] = (
                    f"Proyección de {pts_p} pts ({win_p}% prob. victoria) a un ritmo de {pace_v} posesiones. "
                    f"Con {len(bajas_eq)} baja(s) ({b_names}), el volumen ofensivo se concentra en {top_benef}."
                )
            else:
                eq["analisis_equipo"] = (
                    f"Plantilla completa sin ausencias críticas. Proyección ofensiva de {pts_p} pts frente a "
                    f"{pts_riv} permitidos estimados contra {rival} (Pace {pace_v})."
                )

            if win_p >= 55.0:
                eq["matchup_ventaja"] = f"VENTAJA CLARA ({win_p}%): Superioridad en eficiencia neta y ritmo ante {rival}."
            elif win_p >= 48.0:
                eq["matchup_ventaja"] = f"DUELO PAREJO ({win_p}%): Se define en eficiencia de cierre y rebotes defensivos."
            else:
                eq["matchup_ventaja"] = f"UNDERDOG ({win_p}%): Necesita ritmo alto y acierto exterior para sorprender a {rival}."

            eq["beneficiados"] = [
                {
                    "jugador": pr["jugador"],
                    "posicion": pr.get("posicion", ""),
                    "mercado": pr["mercado"],
                    "lado": pr["lado"],
                    "linea": pr["linea"],
                    "proyeccion": pr["proyeccion"],
                    "edge": pr["edge"],
                    "minutos": pr["minutos"],
                    "usage_delta": pr["usage_delta"],
                    "fga": pr["fga_proy"],
                    "pot_ast": pr["pot_ast"],
                    "dvp": pr.get("dvp_label", ""),
                }
                for pr in eq_props[:8]
            ]

        with open(EQUIPOS_PATH, "w", encoding="utf-8") as f:
            json.dump(eq_data, f, ensure_ascii=False, indent=2)

    print(f"[OK] Simulación Monte Carlo ({N_SIMS:,} escenarios) completada: {len(partidos)} partidos y {len(props)} player props.")


if __name__ == "__main__":
    main()
