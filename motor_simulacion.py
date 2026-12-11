#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab - Motor Cuantitativo Monte Carlo (10,000 escenarios por partido y por jugador)
Modelos:
  - NBA & NFL: Gaussiano ajustado por localía, ritmo/posesiones (Pace) y desviación estándar.
  - NHL: Poisson bivariado para goles esperados.
  - Redistribución dinámica por bajas ('Out' / 'Injured Reserve').
  - Player Props: Hit rates (L5, L10, L20, H2H, Temp), DvP #1/30, percentiles P10/P50/P90,
    momio justo americano, +EV Edge y Criterio de Kelly fraccionado.
Librería estándar de Python 3 exclusivamente.
"""

import json
import math
import os
import random

DIRECTORIO_SITIO = "sitio"
ARCHIVO_DATA = os.path.join(DIRECTORIO_SITIO, "data.json")
ARCHIVO_EQUIPOS = os.path.join(DIRECTORIO_SITIO, "equipos.json")

N_SIMULACIONES = 10000
FRACCION_KELLY = 0.25  # Quarto de Kelly para gestión cuantitativa conservadora


def momio_americano_a_prob(momio):
    if momio is None or momio == 0:
        return 0.5238
    if momio < 0:
        return abs(momio) / (abs(momio) + 100.0)
    return 100.0 / (momio + 100.0)


def momio_americano_a_decimal(momio):
    if momio is None or momio == 0:
        return 1.91
    if momio < 0:
        return round(1.0 + (100.0 / abs(momio)), 4)
    return round(1.0 + (momio / 100.0), 4)


def prob_a_momio_americano(prob):
    p = min(0.96, max(0.04, prob))
    if p >= 0.5:
        return int(round(-100.0 * p / (1.0 - p)))
    return int(round(100.0 * (1.0 - p) / p))


def muestrear_poisson(rng, lam):
    """Generador exacto de Knuth para distribución de Poisson."""
    lam_seguro = max(0.05, min(25.0, lam))
    l_val = math.exp(-lam_seguro)
    k = 0
    p = 1.0
    while p > l_val:
        k += 1
        p *= rng.random()
    return k - 1


def calcular_impacto_bajas(partido):
    """
    Detecta jugadores con estatus 'Out' o 'Injured Reserve', calcula el impacto
    en puntos del equipo y redistribuye minutos, Usage Rate, FGA y asistencias
    entre los compañeros activos.
    """
    deporte = partido["deporte"]
    bajas_loc = [b for b in partido.get("bajas_local", []) if b.get("es_baja_confirmada")]
    bajas_vis = [b for b in partido.get("bajas_visita", []) if b.get("es_baja_confirmada")]

    peso_baja = 2.4 if deporte == "NBA" else (0.28 if deporte == "NHL" else 1.8)
    penalizacion_local = min(7.5 if deporte != "NHL" else 0.9, len(bajas_loc) * peso_baja)
    penalizacion_visita = min(7.5 if deporte != "NHL" else 0.9, len(bajas_vis) * peso_baja)

    alertas = []
    if bajas_loc:
        nombres = ", ".join(b["nombre"] for b in bajas_loc[:3])
        extra = f" (+{len(bajas_loc) - 3} más)" if len(bajas_loc) > 3 else ""
        alertas.append(
            f"Bajas en {partido['local']['nombre_corto']}: {nombres}{extra}. "
            f"Redistribución de Usage/Minutos hacia titulares activos (-{penalizacion_local:.1f} pts proy)."
        )
    if bajas_vis:
        nombres = ", ".join(b["nombre"] for b in bajas_vis[:3])
        extra = f" (+{len(bajas_vis) - 3} más)" if len(bajas_vis) > 3 else ""
        alertas.append(
            f"Bajas en {partido['visita']['nombre_corto']}: {nombres}{extra}. "
            f"Ajuste ofensivo de -{penalizacion_visita:.1f} pts y mayor volumen en rotación."
        )

    # Factor de redistribución positiva para jugadores activos del mismo equipo
    boost_local = {
        "factor_stat": round(1.0 + min(0.16, len(bajas_loc) * 0.042), 4),
        "delta_min": round(min(5.5, len(bajas_loc) * 1.4), 1),
        "delta_usg": round(min(4.8, len(bajas_loc) * 1.2), 1),
        "delta_fga": round(min(3.6, len(bajas_loc) * 0.9), 1),
        "delta_ast": round(min(1.8, len(bajas_loc) * 0.45), 1),
        "bajas_count": len(bajas_loc),
        "bajas_nombres": [b["nombre"] for b in bajas_loc[:3]],
    }
    boost_visita = {
        "factor_stat": round(1.0 + min(0.16, len(bajas_vis) * 0.042), 4),
        "delta_min": round(min(5.5, len(bajas_vis) * 1.4), 1),
        "delta_usg": round(min(4.8, len(bajas_vis) * 1.2), 1),
        "delta_fga": round(min(3.6, len(bajas_vis) * 0.9), 1),
        "delta_ast": round(min(1.8, len(bajas_vis) * 0.45), 1),
        "bajas_count": len(bajas_vis),
        "bajas_nombres": [b["nombre"] for b in bajas_vis[:3]],
    }

    return {
        "penalizacion_local": penalizacion_local,
        "penalizacion_visita": penalizacion_visita,
        "boost_local": boost_local,
        "boost_visita": boost_visita,
        "alertas": alertas,
    }


def simular_partido_monte_carlo(partido, impacto_bajas):
    """
    Ejecuta 10,000 iteraciones Monte Carlo para proyectar marcador exacto,
    probabilidades de victoria, total, hándicap, parciales y Blowout %.
    """
    deporte = partido["deporte"]
    local = partido["local"]
    visita = partido["visita"]
    momios = partido["momios"]

    semilla = int(partido["evento_id"]) if str(partido["evento_id"]).isdigit() else 202612
    rng = random.Random(semilla)

    # Mezcla ponderada de Temporada (55%) y L10 (45%) + cruce ofensiva vs defensiva
    of_loc = local["pf_temp"] * 0.55 + local["pf_l10"] * 0.45
    def_loc = local["pc_temp"] * 0.55 + local["pc_l10"] * 0.45
    of_vis = visita["pf_temp"] * 0.55 + visita["pf_l10"] * 0.45
    def_vis = visita["pc_temp"] * 0.55 + visita["pc_l10"] * 0.45

    if deporte == "NBA":
        pace_factor = ((of_loc + def_loc) + (of_vis + def_vis)) / (2.0 * 226.5)
        pace_factor = max(0.91, min(1.10, pace_factor))
        mu_local = ((of_loc + def_vis) / 2.0) * pace_factor + 2.8 - impacto_bajas["penalizacion_local"]
        mu_visita = ((of_vis + def_loc) / 2.0) * pace_factor - impacto_bajas["penalizacion_visita"]
        std_dev = 11.6
        umbral_blowout = 15
    elif deporte == "NFL":
        pace_factor = ((of_loc + def_loc) + (of_vis + def_vis)) / (2.0 * 45.5)
        pace_factor = max(0.88, min(1.12, pace_factor))
        mu_local = ((of_loc + def_vis) / 2.0) * pace_factor + 2.3 - impacto_bajas["penalizacion_local"]
        mu_visita = ((of_vis + def_loc) / 2.0) * pace_factor - impacto_bajas["penalizacion_visita"]
        std_dev = 10.1
        umbral_blowout = 14
    else:  # NHL - Modelo Poisson bivariado
        pace_factor = ((of_loc + def_loc) + (of_vis + def_vis)) / (2.0 * 6.0)
        pace_factor = max(0.85, min(1.18, pace_factor))
        mu_local = max(1.4, ((of_loc + def_vis) / 2.0) * pace_factor + 0.22 - impacto_bajas["penalizacion_local"])
        mu_visita = max(1.3, ((of_vis + def_loc) / 2.0) * pace_factor - impacto_bajas["penalizacion_visita"])
        std_dev = 1.45
        umbral_blowout = 3

    victorias_local = 0
    victorias_visita = 0
    blowouts = 0
    overs_linea = 0
    cubre_spread_local = 0

    suma_local = 0.0
    suma_visita = 0.0
    linea_total = float(momios.get("total", 220.0))
    spread_local = float(momios.get("spread_local", -2.5))

    if deporte == "NHL":
        # Poisson bivariado con componente compartido de ritmo de juego (lambda_0)
        lam_0 = 0.18 * min(mu_local, mu_visita)
        lam_1 = max(0.2, mu_local - lam_0)
        lam_2 = max(0.2, mu_visita - lam_0)
        for _ in range(N_SIMULACIONES):
            g_comun = muestrear_poisson(rng, lam_0)
            g_loc = g_comun + muestrear_poisson(rng, lam_1)
            g_vis = g_comun + muestrear_poisson(rng, lam_2)
            if g_loc == g_vis:
                # Desempate OT / Shootout con leve ventaja local
                if rng.random() < 0.525:
                    g_loc += 1
                else:
                    g_vis += 1
            suma_local += g_loc
            suma_visita += g_vis
            if g_loc > g_vis:
                victorias_local += 1
            else:
                victorias_visita += 1
            if abs(g_loc - g_vis) >= umbral_blowout:
                blowouts += 1
            if (g_loc + g_vis) > linea_total:
                overs_linea += 1
            if (g_loc + spread_local) > g_vis:
                cubre_spread_local += 1
    else:
        # Gaussiano correlacionado por ritmo (NBA / NFL)
        for _ in range(N_SIMULACIONES):
            choque_ritmo = rng.gauss(0.0, std_dev * 0.35)
            pts_loc = max(0, int(round(rng.gauss(mu_local, std_dev * 0.93) + choque_ritmo)))
            pts_vis = max(0, int(round(rng.gauss(mu_visita, std_dev * 0.93) + choque_ritmo)))
            if pts_loc == pts_vis:
                if rng.random() < 0.53:
                    pts_loc += 3 if deporte == "NFL" else 4
                else:
                    pts_vis += 3 if deporte == "NFL" else 4
            suma_local += pts_loc
            suma_visita += pts_vis
            if pts_loc > pts_vis:
                victorias_local += 1
            else:
                victorias_visita += 1
            if abs(pts_loc - pts_vis) >= umbral_blowout:
                blowouts += 1
            if (pts_loc + pts_vis) > linea_total:
                overs_linea += 1
            if (pts_loc + spread_local) > pts_vis:
                cubre_spread_local += 1

    marcador_local = int(round(suma_local / N_SIMULACIONES))
    marcador_visita = int(round(suma_visita / N_SIMULACIONES))
    if marcador_local == marcador_visita:
        if victorias_local >= victorias_visita:
            marcador_local += 1
        else:
            marcador_visita += 1

    total_proyectado = round((suma_local + suma_visita) / N_SIMULACIONES, 1)
    handicap_proyectado = round((suma_visita - suma_local) / N_SIMULACIONES, 1)

    prob_local = round((victorias_local / N_SIMULACIONES) * 100.0, 1)
    prob_visita = round((victorias_visita / N_SIMULACIONES) * 100.0, 1)
    prob_over = round((overs_linea / N_SIMULACIONES) * 100.0, 1)
    prob_under = round(100.0 - prob_over, 1)
    prob_spread_loc = round((cubre_spread_local / N_SIMULACIONES) * 100.0, 1)
    blowout_pct = round((blowouts / N_SIMULACIONES) * 100.0, 1)

    # Desglose por cuartos / periodos
    if deporte == "NHL":
        pesos = [("P1", 0.31), ("P2", 0.35), ("P3", 0.34)]
    elif deporte == "NBA":
        pesos = [("Q1", 0.255), ("Q2", 0.25), ("Q3", 0.245), ("Q4", 0.25)]
    else:
        pesos = [("Q1", 0.22), ("Q2", 0.28), ("Q3", 0.23), ("Q4", 0.27)]

    parciales = []
    acum_l, acum_v = 0, 0
    for idx_p, (etq, w) in enumerate(pesos):
        if idx_p == len(pesos) - 1:
            pl_pts = max(0, marcador_local - acum_l)
            pv_pts = max(0, marcador_visita - acum_v)
        else:
            pl_pts = int(round(marcador_local * w))
            pv_pts = int(round(marcador_visita * w))
            acum_l += pl_pts
            acum_v += pv_pts
        parciales.append({"periodo": etq, "local": pl_pts, "visita": pv_pts})

    # Evaluar +EV en mercados de equipo (ML, Total, Spread)
    imp_ml_loc = momio_americano_a_prob(momios.get("ml_local", -110)) * 100.0
    imp_ml_vis = momio_americano_a_prob(momios.get("ml_visita", -110)) * 100.0
    imp_over = momio_americano_a_prob(momios.get("momio_over", -110)) * 100.0
    imp_under = momio_americano_a_prob(momios.get("momio_under", -110)) * 100.0
    imp_sp_loc = momio_americano_a_prob(momios.get("momio_spread_local", -110)) * 100.0

    candidatos_equipo = [
        {
            "tipo": "EQUIPO",
            "mercado": "Moneyline",
            "seleccion": f"{local['nombre_corto']} Gana",
            "linea": 0.0,
            "prob_modelo": prob_local,
            "prob_implicita": round(imp_ml_loc, 1),
            "edge": round(prob_local - imp_ml_loc, 1),
            "momio_casa": momios.get("ml_local", -110),
        },
        {
            "tipo": "EQUIPO",
            "mercado": "Moneyline",
            "seleccion": f"{visita['nombre_corto']} Gana",
            "linea": 0.0,
            "prob_modelo": prob_visita,
            "prob_implicita": round(imp_ml_vis, 1),
            "edge": round(prob_visita - imp_ml_vis, 1),
            "momio_casa": momios.get("ml_visita", -110),
        },
        {
            "tipo": "EQUIPO",
            "mercado": "Total Puntos/Goles",
            "seleccion": f"Over {linea_total}",
            "linea": linea_total,
            "prob_modelo": prob_over,
            "prob_implicita": round(imp_over, 1),
            "edge": round(prob_over - imp_over, 1),
            "momio_casa": momios.get("momio_over", -110),
        },
        {
            "tipo": "EQUIPO",
            "mercado": "Total Puntos/Goles",
            "seleccion": f"Under {linea_total}",
            "linea": linea_total,
            "prob_modelo": prob_under,
            "prob_implicita": round(imp_under, 1),
            "edge": round(prob_under - imp_under, 1),
            "momio_casa": momios.get("momio_under", -110),
        },
        {
            "tipo": "EQUIPO",
            "mercado": "Hándicap / Spread",
            "seleccion": f"{local['nombre_corto']} {spread_local:+g}",
            "linea": spread_local,
            "prob_modelo": prob_spread_loc,
            "prob_implicita": round(imp_sp_loc, 1),
            "edge": round(prob_spread_loc - imp_sp_loc, 1),
            "momio_casa": momios.get("momio_spread_local", -110),
        },
    ]

    mejor_apuesta_equipo = max(candidatos_equipo, key=lambda c: c["edge"])
    dec = momio_americano_a_decimal(mejor_apuesta_equipo["momio_casa"])
    p_dec = mejor_apuesta_equipo["prob_modelo"] / 100.0
    b_net = max(0.01, dec - 1.0)
    kelly_full = max(0.0, ((b_net * p_dec) - (1.0 - p_dec)) / b_net)
    mejor_apuesta_equipo["kelly_pct"] = round(min(6.5, kelly_full * FRACCION_KELLY * 100.0), 2)
    mejor_apuesta_equipo["momio_justo"] = prob_a_momio_americano(p_dec)
    mejor_apuesta_equipo["confianza"] = (
        "Alta confianza" if mejor_apuesta_equipo["edge"] >= 5.5 else "Confianza media"
    )

    return {
        "iteraciones": N_SIMULACIONES,
        "marcador_texto": f"{local['nombre_corto']} {marcador_local} - {visita['nombre_corto']} {marcador_visita}",
        "marcador_local": marcador_local,
        "marcador_visita": marcador_visita,
        "prob_local": prob_local,
        "prob_visita": prob_visita,
        "total_proyectado": total_proyectado,
        "handicap_proyectado": handicap_proyectado,
        "prob_over": prob_over,
        "prob_under": prob_under,
        "prob_spread_local": prob_spread_loc,
        "blowout_pct": blowout_pct,
        "pace_factor": round(pace_factor, 3),
        "parciales": parciales,
        "mejor_apuesta_equipo": mejor_apuesta_equipo,
    }


def simular_prop_monte_carlo(prop, partido, dvp_info):
    """
    Simula 10,000 escenarios por jugador incorporando historial L5/L10/L20/H2H/Temp,
    ranking DvP, ritmo de juego, riesgo de blowout y redistribución por bajas.
    """
    deporte = prop["deporte"]
    linea = float(prop["linea"])
    serie_20 = prop.get("serie_l20") or [linea]
    serie_h2h = prop.get("serie_h2h") or [linea]

    # Hit rates históricos reales contra la línea
    def hit_rate(serie):
        if not serie:
            return 50.0
        hits = sum(1 for v in serie if v > linea)
        return round((hits / len(serie)) * 100.0, 1)

    hr_l5 = hit_rate(serie_20[-5:])
    hr_l10 = hit_rate(serie_20[-10:])
    hr_l20 = hit_rate(serie_20)
    hr_h2h = hit_rate(serie_h2h)
    hr_temp = round((hr_l20 * 0.65 + hr_l10 * 0.35), 1)

    # Media ponderada bayesiana + factores situacionales
    media_base = (
        prop["media_l5"] * 0.32
        + prop["media_l10"] * 0.38
        + prop["media_temp"] * 0.30
    )

    sim_partido = partido["simulacion"]
    impacto = partido["impacto_bajas"]
    boost = impacto["boost_local"] if prop["es_local"] else impacto["boost_visita"]

    factor_dvp = dvp_info.get("factor", 1.0)
    factor_pace = sim_partido.get("pace_factor", 1.0)
    factor_bajas = boost.get("factor_stat", 1.0)

    # Penalización leve si hay alto riesgo de paliza (Blowout > 32%)
    blowout_pct = sim_partido.get("blowout_pct", 15.0)
    factor_blowout = 0.965 if blowout_pct > 32.0 else 1.0

    mu_proyectada = media_base * factor_dvp * factor_pace * factor_bajas * factor_blowout

    # Desviación estándar empírica de los últimos 20 juegos
    varianza = sum((x - prop["media_temp"]) ** 2 for x in serie_20) / max(1, len(serie_20))
    std_emp = max(0.45, math.sqrt(varianza))

    semilla = sum(ord(c) for c in prop["prop_id"])
    rng = random.Random(semilla)

    muestras = []
    overs = 0
    unders = 0

    for _ in range(N_SIMULACIONES):
        if deporte == "NHL" and prop["mercado_codigo"] in ("GOL", "AST", "PTS"):
            val = float(muestrear_poisson(rng, mu_proyectada))
        else:
            val = max(0.0, rng.gauss(mu_proyectada, std_emp))
        muestras.append(val)
        if val > linea:
            overs += 1
        elif val < linea:
            unders += 1

    muestras.sort()
    p10 = round(muestras[int(0.10 * N_SIMULACIONES)], 1)
    p50 = round(muestras[int(0.50 * N_SIMULACIONES)], 1)
    p90 = round(muestras[int(0.90 * N_SIMULACIONES)], 1)

    prob_over = round((overs / N_SIMULACIONES) * 100.0, 1)
    prob_under = round((unders / N_SIMULACIONES) * 100.0, 1)

    imp_over = momio_americano_a_prob(prop["momio_over"]) * 100.0
    imp_under = momio_americano_a_prob(prop["momio_under"]) * 100.0

    edge_over = round(prob_over - imp_over, 1)
    edge_under = round(prob_under - imp_under, 1)

    if edge_over >= edge_under:
        lado_rec = "OVER"
        prob_rec = prob_over
        imp_rec = round(imp_over, 1)
        edge_rec = edge_over
        momio_rec = int(prop["momio_over"])
    else:
        lado_rec = "UNDER"
        prob_rec = prob_under
        imp_rec = round(imp_under, 1)
        edge_rec = edge_under
        momio_rec = int(prop["momio_under"])

    p_dec = prob_rec / 100.0
    momio_justo = prob_a_momio_americano(p_dec)
    dec_casa = momio_americano_a_decimal(momio_rec)
    b_net = max(0.01, dec_casa - 1.0)
    kelly_full = max(0.0, ((b_net * p_dec) - (1.0 - p_dec)) / b_net)
    kelly_pct = round(min(6.0, kelly_full * FRACCION_KELLY * 100.0), 2)

    confianza = "Alta confianza" if (edge_rec >= 6.0 and prob_rec >= 58.0) else "Confianza media"

    # Justificación cuantitativa y riesgos
    razones = [
        f"Proyección mediana Monte Carlo (10k): {p50} {prop['mercado_codigo']} vs línea {linea} ({lado_rec}).",
        f"Enfrentamiento {dvp_info.get('etiqueta', 'DvP #15/30')} ante {prop['rival']} (factor {factor_dvp:.2f}x).",
        f"Cumplimiento reciente: L5 {hr_l5:.0f}% | L10 {hr_l10:.0f}% | L20 {hr_l20:.0f}%.",
    ]
    if boost["bajas_count"] > 0:
        razones.append(
            f"Impulso por bajas ({', '.join(boost['bajas_nombres'])}): "
            f"+{boost['delta_min']} min, +{boost['delta_usg']}% Usage, +{boost['delta_fga']} FGA."
        )

    riesgos = []
    if blowout_pct >= 28.0:
        riesgos.append(f"Riesgo de paliza ({blowout_pct:.0f}% Blowout) podría reducir minutos en el cierre.")
    if dvp_info.get("rank", 15) <= 8 and lado_rec == "OVER":
        riesgos.append(f"Defensa rival élite ({dvp_info['etiqueta']}) exige eficiencia alta.")
    if not riesgos:
        riesgos.append("Varianza estándar de ritmo; sin alertas críticas de rotación.")

    return {
        "proyeccion_media": round(mu_proyectada, 1),
        "p10": p10,
        "p50": p50,
        "p90": p90,
        "hit_rates": {
            "L5": hr_l5,
            "L10": hr_l10,
            "L20": hr_l20,
            "H2H": hr_h2h,
            "Temp": hr_temp,
        },
        "dvp": dvp_info,
        "ajuste_bajas": {
            "activo": boost["bajas_count"] > 0,
            "bajas_count": boost["bajas_count"],
            "bajas_nombres": boost["bajas_nombres"],
            "delta_min": boost["delta_min"],
            "delta_usg": boost["delta_usg"],
            "delta_fga": boost["delta_fga"],
            "delta_ast": boost["delta_ast"],
            "minutos_proy": round(prop["minutos_base"] + boost["delta_min"], 1),
            "usage_proy": round(prop["usage_rate"] + boost["delta_usg"], 1),
        },
        "lado_recomendado": lado_rec,
        "prob_over": prob_over,
        "prob_under": prob_under,
        "prob_modelo": prob_rec,
        "prob_implicita": imp_rec,
        "momio_casa": momio_rec,
        "momio_justo": momio_justo,
        "edge": edge_rec,
        "confianza": confianza,
        "kelly_pct": kelly_pct,
        "justificacion": razones,
        "riesgos": riesgos,
    }


def ejecutar_simulacion():
    if not os.path.exists(ARCHIVO_DATA):
        raise FileNotFoundError(f"No se encontró {ARCHIVO_DATA}. Ejecuta primero actualizar.py")

    with open(ARCHIVO_DATA, "r", encoding="utf-8") as f:
        data = json.load(f)

    equipos_data = {}
    if os.path.exists(ARCHIVO_EQUIPOS):
        with open(ARCHIVO_EQUIPOS, "r", encoding="utf-8") as f:
            equipos_data = json.load(f)

    dvp_global = data.get("dvp") or {}
    mapa_partidos = {}

    for partido in data.get("partidos") or []:
        impacto = calcular_impacto_bajas(partido)
        partido["impacto_bajas"] = impacto
        sim = simular_partido_monte_carlo(partido, impacto)
        partido["simulacion"] = sim
        mapa_partidos[partido["evento_id"]] = partido

    props_simulados = []
    for prop in data.get("props") or []:
        partido = mapa_partidos.get(prop["evento_id"])
        if not partido:
            continue
        deporte = prop["deporte"]
        rival_id = prop["rival_id"]
        pos = prop["posicion"]
        dvp_equipo = (dvp_global.get(deporte) or {}).get(rival_id) or {}
        dvp_info = dvp_equipo.get(
            pos,
            {"rank": 15, "total": 30, "etiqueta": "DvP #15/30", "factor": 1.0},
        )
        prop["simulacion"] = simular_prop_monte_carlo(prop, partido, dvp_info)
        props_simulados.append(prop)

    # Ordenar props por +EV Edge descendente
    props_simulados.sort(key=lambda x: x["simulacion"]["edge"], reverse=True)
    data["props"] = props_simulados

    # Vincular simulaciones de partidos también en equipos.json para evaluar tendencias
    if equipos_data:
        equipos_data["partidos_simulados"] = data.get("partidos") or []
        with open(ARCHIVO_EQUIPOS, "w", encoding="utf-8") as f:
            json.dump(equipos_data, f, ensure_ascii=False, indent=2)

    with open(ARCHIVO_DATA, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(
        f"[OK] Simulación Monte Carlo (10,000 escenarios) completada: "
        f"{len(data.get('partidos', []))} partidos y {len(props_simulados)} player props."
    )


if __name__ == "__main__":
    ejecutar_simulacion()
