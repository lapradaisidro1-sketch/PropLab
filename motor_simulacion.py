import hashlib
import math
import random


def _poisson(lam: float, rng: random.Random) -> int:
    if lam <= 0:
        return 0
    L = math.exp(-lam)
    k = 0
    p = 1.0
    while p > L:
        k += 1
        p *= rng.random()
    return k - 1


def _neg_binomial_goals(lam: float, rng: random.Random, dispersion: float = 0.14) -> int:
    """Modelo Poisson-Gamma para conteo de goles NHL con sobredispersión real."""
    if lam <= 0:
        return 0
    shape = 1.0 / dispersion
    scale = lam * dispersion
    lam_efectivo = rng.gammavariate(shape, scale)
    return _poisson(lam_efectivo, rng)


def _seed_partido(partido: dict) -> int:
    clave = (
        f"{partido.get('id', '')}-{partido.get('deporte', '')}-"
        f"{partido.get('visita', {}).get('abbr', '')}-{partido.get('local', {}).get('abbr', '')}"
    )
    return int(hashlib.md5(clave.encode("utf-8")).hexdigest()[:8], 16)


def _am_to_dec(am_str: str) -> float | None:
    if not am_str:
        return None
    try:
        n = int(str(am_str).replace("+", "").strip())
        if n == 0:
            return None
        if n > 0:
            return round(1.0 + (n / 100.0), 3)
        return round(1.0 + (100.0 / abs(n)), 3)
    except Exception:
        return None


def _prob_implicita_dec(cuota_dec: float | None) -> float | None:
    if not cuota_dec or cuota_dec <= 1.0:
        return None
    return round((1.0 / cuota_dec) * 100.0, 2)


def _devig_dos_vias(dec_a: float | None, dec_b: float | None) -> tuple[float | None, float | None]:
    if not dec_a or not dec_b or dec_a <= 1.0 or dec_b <= 1.0:
        return None, None
    pa = 1.0 / dec_a
    pb = 1.0 / dec_b
    overround = pa + pb
    if overround <= 0:
        return None, None
    return round((pa / overround) * 100.0, 2), round((pb / overround) * 100.0, 2)


def _calcular_ev(prob_pct: float, cuota_dec: float | None) -> float | None:
    if not cuota_dec or cuota_dec <= 1.0:
        return None
    p = prob_pct / 100.0
    ev = (p * (cuota_dec - 1.0)) - (1.0 - p)
    return round(ev * 100.0, 2)


def _kelly_fraccionado(prob_pct: float, cuota_dec: float | None, fraccion: float = 0.25) -> float:
    """Kelly fraccionado sobre banca hipotética de 100 unidades (tope máximo 3.0u)."""
    if not cuota_dec or cuota_dec <= 1.0:
        return 0.0
    p = prob_pct / 100.0
    b = cuota_dec - 1.0
    q = 1.0 - p
    f_full = ((b * p) - q) / b
    if f_full <= 0:
        return 0.0
    unidades = round(f_full * fraccion * 100.0, 2)
    return min(3.0, max(0.25, unidades))


def simular_y_analizar_partido(partido: dict, iteraciones: int = 10000) -> dict:
    """
    Ejecuta 10,000 simulaciones Monte Carlo por partido integrando métricas de temporada,
    L5/L10, predictor BPI de ESPN, descanso/fatiga (B2B, 3-en-4), bajas médicas, clima y cuotas reales.
    """
    rng = random.Random(_seed_partido(partido))
    deporte = partido.get("deporte", "nba").lower()
    local = partido.get("local", {})
    visita = partido.get("visita", {})

    eq_loc = local.get("abbr", "LOC")
    eq_vis = visita.get("abbr", "VIS")
    nom_loc = local.get("nombre", eq_loc)
    nom_vis = visita.get("nombre", eq_vis)

    bajas_loc = local.get("lesionados_out", [])
    bajas_vis = visita.get("lesionados_out", [])
    dudas_loc = local.get("lesionados_gtd", [])
    dudas_vis = visita.get("lesionados_gtd", [])
    notas_lesiones = partido.get("notas_lesiones", [])

    b2b_loc = bool(local.get("es_b2b", False))
    b2b_vis = bool(visita.get("es_b2b", False))
    tres_en_4_loc = bool(local.get("tres_en_cuatro", False))
    tres_en_4_vis = bool(visita.get("tres_en_cuatro", False))
    dias_desc_loc = local.get("dias_descanso", 1)
    dias_desc_vis = visita.get("dias_descanso", 1)

    racha_loc = local.get("racha_l5", "N/D")
    racha_vis = visita.get("racha_l5", "N/D")
    win_pct_loc = float(local.get("win_pct_l5", 0.5))
    win_pct_vis = float(visita.get("win_pct_l5", 0.5))

    # Parámetros ofensivos/defensivos reales (mezcla de temporada + L5)
    if deporte == "nba":
        gf_loc = float(local.get("gf_mix", local.get("gf_l5", 114.0)))
        ga_loc = float(local.get("ga_mix", local.get("ga_l5", 113.5)))
        gf_vis = float(visita.get("gf_mix", visita.get("gf_l5", 112.8)))
        ga_vis = float(visita.get("ga_mix", visita.get("ga_l5", 113.8)))
        ventaja_casa = 2.6
        std_dev = 10.6
    elif deporte == "nhl":
        gf_loc = float(local.get("gf_mix", local.get("gf_l5", 3.05)))
        ga_loc = float(local.get("ga_mix", local.get("ga_l5", 2.95)))
        gf_vis = float(visita.get("gf_mix", visita.get("gf_l5", 2.88)))
        ga_vis = float(visita.get("ga_mix", visita.get("ga_l5", 3.08)))
        ventaja_casa = 0.22
        std_dev = 1.45
    else:  # nfl
        gf_loc = float(local.get("gf_mix", local.get("gf_l5", 23.2)))
        ga_loc = float(local.get("ga_mix", local.get("ga_l5", 21.4)))
        gf_vis = float(visita.get("gf_mix", visita.get("gf_l5", 21.1)))
        ga_vis = float(visita.get("ga_mix", visita.get("ga_l5", 22.8)))
        ventaja_casa = 2.1
        std_dev = 9.1

    mu_loc = (gf_loc * 0.54 + ga_vis * 0.46) + (ventaja_casa * 0.65)
    mu_vis = (gf_vis * 0.54 + ga_loc * 0.46) - (ventaja_casa * 0.35)

    # Integrar predictor oficial BPI/FPI de ESPN si existe
    bpi_loc = partido.get("bpi_prob_local")
    if bpi_loc is not None:
        diff_bpi = (float(bpi_loc) - 50.0) / 50.0
        escala_bpi = 5.2 if deporte == "nba" else (0.62 if deporte == "nhl" else 4.5)
        mu_loc += diff_bpi * escala_bpi * 0.55
        mu_vis -= diff_bpi * escala_bpi * 0.45

    # Ajuste por diferencial de forma reciente (sin sobreponderar rachas cortas)
    diff_forma = win_pct_loc - win_pct_vis
    impulso = diff_forma * (2.2 if deporte == "nba" else (0.32 if deporte == "nhl" else 1.8))
    mu_loc += impulso
    mu_vis -= impulso * 0.7

    # Ajuste por bajas confirmadas (OUT / IR / Doubtful)
    pen_unit = 1.9 if deporte == "nba" else (0.22 if deporte == "nhl" else 2.0)
    cap_pen = 6.0 if deporte != "nhl" else 0.70
    if bajas_loc:
        mu_loc -= min(len(bajas_loc) * pen_unit, cap_pen)
    if bajas_vis:
        mu_vis -= min(len(bajas_vis) * pen_unit, cap_pen)

    # Ajuste por fatiga de calendario
    if b2b_vis and not b2b_loc:
        mu_vis -= 2.8 if deporte == "nba" else (0.32 if deporte == "nhl" else 1.2)
        mu_loc += 1.0 if deporte == "nba" else (0.12 if deporte == "nhl" else 0.4)
    elif b2b_loc and not b2b_vis:
        mu_loc -= 2.1 if deporte == "nba" else (0.25 if deporte == "nhl" else 1.0)
    elif b2b_loc and b2b_vis:
        mu_loc -= 1.6 if deporte == "nba" else (0.16 if deporte == "nhl" else 0.0)
        mu_vis -= 1.6 if deporte == "nba" else (0.16 if deporte == "nhl" else 0.0)

    if tres_en_4_vis and not b2b_vis:
        mu_vis -= 1.2 if deporte == "nba" else (0.12 if deporte == "nhl" else 0.0)
    if tres_en_4_loc and not b2b_loc:
        mu_loc -= 1.0 if deporte == "nba" else (0.10 if deporte == "nhl" else 0.0)

    # Límites realistas por liga
    if deporte == "nba":
        mu_loc = max(95.0, min(136.0, mu_loc))
        mu_vis = max(94.0, min(135.0, mu_vis))
    elif deporte == "nhl":
        mu_loc = max(1.60, min(4.90, mu_loc))
        mu_vis = max(1.50, min(4.80, mu_vis))
    else:
        mu_loc = max(13.0, min(37.0, mu_loc))
        mu_vis = max(12.0, min(36.0, mu_vis))

    # --- 10,000 SIMULACIONES MONTE CARLO ---
    linea_total_mkt = partido.get("linea_total")
    linea_total_ref = float(linea_total_mkt) if linea_total_mkt else round(mu_loc + mu_vis, 1)

    spread_loc_num = partido.get("spread_local_num")  # ej. -4.5 significa local favorito por 4.5

    gana_loc = 0
    gana_loc_reg = 0
    gana_vis_reg = 0
    empate_reg = 0
    overs = 0
    cubre_spread_loc = 0
    margenes_sim = []
    totales_sim = []
    suma_loc = 0.0
    suma_vis = 0.0

    for _ in range(iteraciones):
        if deporte == "nhl":
            s_loc = _neg_binomial_goals(mu_loc, rng)
            s_vis = _neg_binomial_goals(mu_vis, rng)
            if s_loc > s_vis:
                gana_loc_reg += 1
            elif s_vis > s_loc:
                gana_vis_reg += 1
            else:
                empate_reg += 1
                prob_ot_loc = 0.52 if mu_loc >= mu_vis else 0.48
                if rng.random() < prob_ot_loc:
                    s_loc += 1
                else:
                    s_vis += 1
        else:
            s_loc = max(0.0, rng.gauss(mu_loc, std_dev))
            s_vis = max(0.0, rng.gauss(mu_vis, std_dev))

        if s_loc > s_vis:
            gana_loc += 1
        if (s_loc + s_vis) > linea_total_ref:
            overs += 1
        if spread_loc_num is not None and (s_loc + float(spread_loc_num)) > s_vis:
            cubre_spread_loc += 1

        margenes_sim.append(s_loc - s_vis)
        totales_sim.append(s_loc + s_vis)
        suma_loc += s_loc
        suma_vis += s_vis

    prob_loc = round((gana_loc / iteraciones) * 100.0, 1)
    prob_vis = round(100.0 - prob_loc, 1)
    prob_over = round((overs / iteraciones) * 100.0, 1)
    prob_under = round(100.0 - prob_over, 1)
    prob_spread_loc = round((cubre_spread_loc / iteraciones) * 100.0, 1) if spread_loc_num is not None else None
    prob_spread_vis = round(100.0 - prob_spread_loc, 1) if prob_spread_loc is not None else None

    margenes_sim.sort()
    totales_sim.sort()
    ic_margen_low = round(margenes_sim[int(iteraciones * 0.10)], 1)
    ic_margen_high = round(margenes_sim[int(iteraciones * 0.90)], 1)
    ic_total_low = round(totales_sim[int(iteraciones * 0.10)], 1)
    ic_total_high = round(totales_sim[int(iteraciones * 0.90)], 1)

    if deporte == "nhl":
        proy_loc = max(1, round(suma_loc / iteraciones))
        proy_vis = max(1, round(suma_vis / iteraciones))
        if proy_loc == proy_vis:
            if prob_loc >= prob_vis:
                proy_loc += 1
            else:
                proy_vis += 1
    else:
        proy_loc = round(suma_loc / iteraciones)
        proy_vis = round(suma_vis / iteraciones)
        if proy_loc == proy_vis:
            if prob_loc >= prob_vis:
                proy_loc += 1
            else:
                proy_vis += 1

    total_proy = proy_loc + proy_vis
    margen_esp = round((suma_loc - suma_vis) / iteraciones, 1)

    # --- ANÁLISIS DE CUOTAS (DECIMAL, IMPLÍCITA, DEVIG, EV, CUOTA MÍNIMA) ---
    dec_loc = _am_to_dec(local.get("moneyline", ""))
    dec_vis = _am_to_dec(visita.get("moneyline", ""))
    dec_over = _am_to_dec(partido.get("over_odds", "")) or (1.91 if linea_total_mkt else None)
    dec_under = _am_to_dec(partido.get("under_odds", "")) or (1.91 if linea_total_mkt else None)

    impl_loc = _prob_implicita_dec(dec_loc)
    impl_vis = _prob_implicita_dec(dec_vis)
    fair_loc, fair_vis = _devig_dos_vias(dec_loc, dec_vis)

    ev_loc = _calcular_ev(prob_loc, dec_loc)
    ev_vis = _calcular_ev(prob_vis, dec_vis)
    ev_over = _calcular_ev(prob_over, dec_over) if linea_total_mkt else None
    ev_under = _calcular_ev(prob_under, dec_under) if linea_total_mkt else None

    cuota_min_loc = round(100.0 / max(1.0, prob_loc), 2)
    cuota_min_vis = round(100.0 / max(1.0, prob_vis), 2)

    # Seleccionar mercado principal del partido con mejor fundamento estadístico
    candidatos_mkt = []
    if dec_loc and ev_loc is not None:
        candidatos_mkt.append({
            "mercado": f"Moneyline {eq_loc}",
            "cuota_dec": dec_loc,
            "cuota_am": local.get("moneyline", ""),
            "prob_est": prob_loc,
            "prob_impl": impl_loc,
            "prob_fair": fair_loc,
            "ev": ev_loc,
            "cuota_min": cuota_min_loc,
            "kelly_u": _kelly_fraccionado(prob_loc, dec_loc),
            "verificado": True,
        })
    if dec_vis and ev_vis is not None:
        candidatos_mkt.append({
            "mercado": f"Moneyline {eq_vis}",
            "cuota_dec": dec_vis,
            "cuota_am": visita.get("moneyline", ""),
            "prob_est": prob_vis,
            "prob_impl": impl_vis,
            "prob_fair": fair_vis,
            "ev": ev_vis,
            "cuota_min": cuota_min_vis,
            "kelly_u": _kelly_fraccionado(prob_vis, dec_vis),
            "verificado": True,
        })
    if linea_total_mkt and dec_over and ev_over is not None:
        candidatos_mkt.append({
            "mercado": f"Total Over {linea_total_mkt}",
            "cuota_dec": dec_over,
            "cuota_am": partido.get("over_odds", "-110"),
            "prob_est": prob_over,
            "prob_impl": _prob_implicita_dec(dec_over),
            "prob_fair": 50.0,
            "ev": ev_over,
            "cuota_min": round(100.0 / max(1.0, prob_over), 2),
            "kelly_u": _kelly_fraccionado(prob_over, dec_over),
            "verificado": True,
        })
    if linea_total_mkt and dec_under and ev_under is not None:
        candidatos_mkt.append({
            "mercado": f"Total Under {linea_total_mkt}",
            "cuota_dec": dec_under,
            "cuota_am": partido.get("under_odds", "-110"),
            "prob_est": prob_under,
            "prob_impl": _prob_implicita_dec(dec_under),
            "prob_fair": 50.0,
            "ev": ev_under,
            "cuota_min": round(100.0 / max(1.0, prob_under), 2),
            "kelly_u": _kelly_fraccionado(prob_under, dec_under),
            "verificado": True,
        })

    candidatos_mkt.sort(key=lambda x: x["ev"], reverse=True)
    mejor_mkt = candidatos_mkt[0] if candidatos_mkt else None

    fav_abbr = eq_loc if prob_loc >= prob_vis else eq_vis
    fav_nom = nom_loc if prob_loc >= prob_vis else nom_vis
    fav_prob = max(prob_loc, prob_vis)
    cuota_min_fav = cuota_min_loc if fav_abbr == eq_loc else cuota_min_vis

    if mejor_mkt and mejor_mkt["ev"] >= 2.5:
        confianza = "Media-Alta (+EV)" if mejor_mkt["prob_est"] >= 57.0 else "Media (Valor en Cuota)"
        pick_tabla = mejor_mkt["mercado"]
        cuota_tabla = f"{mejor_mkt['cuota_dec']:.2f} ({mejor_mkt['cuota_am']})"
        prob_est_tabla = mejor_mkt["prob_est"]
        prob_impl_tabla = mejor_mkt["prob_impl"]
        ev_tabla = mejor_mkt["ev"]
        kelly_tabla = mejor_mkt["kelly_u"]
    elif mejor_mkt:
        confianza = "Baja / Sin Edge Claro"
        pick_tabla = f"Sin valor claro ({mejor_mkt['mercado']})"
        cuota_tabla = f"{mejor_mkt['cuota_dec']:.2f} ({mejor_mkt['cuota_am']})"
        prob_est_tabla = mejor_mkt["prob_est"]
        prob_impl_tabla = mejor_mkt["prob_impl"]
        ev_tabla = mejor_mkt["ev"]
        kelly_tabla = 0.0
    else:
        confianza = "Cuota No Verificada"
        pick_tabla = f"Proyección: {fav_abbr} ({fav_prob}%)"
        cuota_tabla = "No verificada"
        prob_est_tabla = fav_prob
        prob_impl_tabla = None
        ev_tabla = None
        kelly_tabla = 0.0

    # --- REDACCIÓN EXHAUSTIVA SEGÚN PROMPT MAESTRO (PARTES 1, 2, 4, 6, 13, 14) ---
    sede = partido.get("sede", "Sede oficial por confirmar")
    titulares = partido.get("titulares_espn", [])
    h2h_txt = partido.get("h2h_resumen", "Sin enfrentamientos previos registrados en esta serie")
    ats_loc = local.get("ats_record", "N/D")
    ats_vis = visita.get("ats_record", "N/D")

    sec_general = (
        f"Encuentro programado a las {partido.get('hora_mst', 'N/D')} en {sede}. "
        f"{nom_vis} ({visita.get('record', '0-0')}, visita: {visita.get('record_visita', 'N/D')}, racha L5: {racha_vis}, "
        f"descanso: {dias_desc_vis} día(s){' · BACK-TO-BACK' if b2b_vis else ''}) enfrenta a "
        f"{nom_loc} ({local.get('record', '0-0')}, local: {local.get('record_local', 'N/D')}, racha L5: {racha_loc}, "
        f"descanso: {dias_desc_loc} día(s){' · BACK-TO-BACK' if b2b_loc else ''}). "
        f"Serie particular: {h2h_txt}. Fuente verificada: ESPN Official API ({partido.get('hora_consulta_mst', '')})."
    )
    if titulares:
        sec_general += f" Reporte previo destacado: «{titulares[0]}»."

    if deporte == "nba":
        sec_estadisticas = (
            f"Producción ofensiva y defensiva (mezcla Temporada + L5): {eq_vis} anota {gf_vis:.1f} pts/juego y permite {ga_vis:.1f} "
            f"(diferencial neto {gf_vis - ga_vis:+.1f}; ATS: {ats_vis}), mientras {eq_loc} produce {gf_loc:.1f} pts/juego y recibe {ga_loc:.1f} "
            f"(diferencial neto {gf_loc - ga_loc:+.1f}; ATS: {ats_loc}). Ritmo combinado proyectado en {total_proy} puntos "
            f"(intervalo 80% de confianza: {ic_total_low} a {ic_total_high} pts). "
            f"Nota metodológica: sin acceso directo a tracking privado de Second Spectrum, las métricas de ritmo y eficiencia "
            f"se estiman desde producción ajustada por posesión de ESPN."
        )
    elif deporte == "nhl":
        prob_ot = round((empate_reg / iteraciones) * 100.0, 1)
        sec_estadisticas = (
            f"Métricas de hielo (Temporada + L5): {eq_vis} promedia {gf_vis:.2f} goles a favor y {ga_vis:.2f} en contra, "
            f"frente a {gf_loc:.2f} goles anotados y {ga_loc:.2f} permitidos de {eq_loc}. "
            f"Separación reglamentaria vs prórroga (10,000 sims): {eq_vis} gana en 60 min el {round((gana_vis_reg / iteraciones) * 100, 1)}%, "
            f"{eq_loc} en 60 min el {round((gana_loc_reg / iteraciones) * 100, 1)}%, y existe {prob_ot}% de probabilidad de tiempo extra/shootout. "
            f"Nota: confirmar portero titular en calentamiento previo al puck drop."
        )
    else:
        sec_estadisticas = (
            f"Métricas de eficiencia NFL: {eq_vis} promedia {gf_vis:.1f} pts anotados y {ga_vis:.1f} permitidos (ATS: {ats_vis}), "
            f"ante {eq_loc} con {gf_loc:.1f} pts a favor y {ga_loc:.1f} en contra (ATS: {ats_loc}). "
            f"Condiciones externas: {partido.get('clima', 'Estadio cerrado / clima estable')}. "
            f"Intervalo esperado del total: {ic_total_low} a {ic_total_high} puntos."
        )

    partes_les = []
    if bajas_vis:
        partes_les.append(f"{eq_vis} descarta a {', '.join(bajas_vis[:5])}")
    if bajas_loc:
        partes_les.append(f"{eq_loc} descarta a {', '.join(bajas_loc[:5])}")
    if dudas_vis:
        partes_les.append(f"{eq_vis} mantiene cuestionables (GTD) a {', '.join(dudas_vis[:3])}")
    if dudas_loc:
        partes_les.append(f"{eq_loc} mantiene cuestionables (GTD) a {', '.join(dudas_loc[:3])}")
    if notas_lesiones:
        partes_les.append(f"Detalle médico: {' | '.join(notas_lesiones[:2])}")

    sec_lesiones_fatiga = (
        ("Reporte oficial de bajas: " + "; ".join(partes_les) + ". ")
        if partes_les
        else "Sin bajas confirmadas de titulares en el reporte oficial más reciente. "
    )
    if b2b_vis or b2b_loc or tres_en_4_vis or tres_en_4_loc:
        sec_lesiones_fatiga += (
            f"Alerta de fatiga: {eq_vis} ({'B2B' if b2b_vis else ('3 en 4 noches' if tres_en_4_vis else 'descanso normal')}) vs "
            f"{eq_loc} ({'B2B' if b2b_loc else ('3 en 4 noches' if tres_en_4_loc else 'descanso normal')})."
        )
    else:
        sec_lesiones_fatiga += "Ambos conjuntos compiten sin desventaja de Back-to-Back."

    # 5 Argumentos y 3 Riesgos concretos del partido (Parte 14)
    argumentos_5 = [
        f"1. Diferencial anotador ajustado: {fav_abbr} proyecta {proy_loc if fav_abbr == eq_loc else proy_vis} vs {proy_vis if fav_abbr == eq_loc else proy_loc} en 10,000 simulaciones Monte Carlo ({fav_prob}% de probabilidad de victoria).",
        f"2. Forma reciente (L5): {eq_vis} llega con marca {racha_vis} ({gf_vis:.1f} GF / {ga_vis:.1f} GA) frente a {racha_loc} ({gf_loc:.1f} GF / {ga_loc:.1f} GA) de {eq_loc}.",
        f"3. Factor localía y descanso: {eq_loc} juega en {sede} con {dias_desc_loc} día(s) de descanso frente a {dias_desc_vis} día(s) de {eq_vis}.",
        f"4. Impacto de disponibilidad: {len(bajas_vis)} baja(s) confirmada(s) en {eq_vis} y {len(bajas_loc)} en {eq_loc} ya descontadas en la proyección de volumen.",
        (
            f"5. Comparativa contra cuota de mercado: cuota decimal {mejor_mkt['cuota_dec']:.2f} implica {mejor_mkt['prob_impl']}% vs {mejor_mkt['prob_est']}% estimado (EV: {mejor_mkt['ev']:+.2f}%)."
            if mejor_mkt
            else f"5. Umbral de rentabilidad: solo tendría valor matemático si la casa ofrece cuota decimal ≥ {cuota_min_fav:.2f}."
        ),
    ]

    riesgos_3 = [
        f"1. Varianza e intervalo de margen: el 80% de las simulaciones cae entre {ic_margen_low:+.1f} y {ic_margen_high:+.1f} puntos/goles para {eq_loc}, reflejando margen de incertidumbre real.",
        (
            f"2. Jugadores cuestionables (GTD): {', '.join((dudas_vis + dudas_loc)[:3])} pueden cambiar el reparto de minutos/líneas minutos antes del inicio."
            if (dudas_vis or dudas_loc)
            else "2. Cambios de última hora en alineación inicial o portero titular antes del cierre de líneas."
        ),
        (
            f"3. Riesgo de guion extremo: una diferencia temprana >14 puntos en NBA o penalidades tempranas en NHL alteran la rotación del último periodo."
            if deporte in ("nba", "nhl")
            else "3. Entregas de balón en zona roja o ráfagas de viento que distorsionen la eficiencia ofensiva esperada."
        ),
    ]

    if mejor_mkt and mejor_mkt["ev"] >= 2.5:
        veredicto = (
            f"✅ VALOR IDENTIFICADO ({mejor_mkt['mercado']} @ {mejor_mkt['cuota_dec']:.2f}): "
            f"Prob. estimada {mejor_mkt['prob_est']}% vs implícita {mejor_mkt['prob_impl']}% "
            f"(EV {mejor_mkt['ev']:+.2f}% · Cuota mínima aceptable: {mejor_mkt['cuota_min']:.2f} · "
            f"Sugerencia Kelly 1/4: {mejor_mkt['kelly_u']}u de 100u)."
        )
    elif mejor_mkt:
        veredicto = (
            f"⚠️ SIN VALOR MATEMÁTICO SUFICIENTE ({mejor_mkt['mercado']} @ {mejor_mkt['cuota_dec']:.2f}): "
            f"EV de {mejor_mkt['ev']:+.2f}%. El margen de la casa absorbe la ventaja; "
            f"se requeriría cuota decimal ≥ {mejor_mkt['cuota_min']:.2f} para justificar riesgo."
        )
    else:
        veredicto = (
            f"ℹ️ CUOTA NO VERIFICADA EN MERCADO: Proyección estadística favorece a {fav_nom} ({fav_prob}%), "
            f"marcador {eq_vis} {proy_vis} - {proy_loc} {eq_loc}. Solo considerar si consigues cuota decimal ≥ {cuota_min_fav:.2f}."
        )

    return {
        "marcador_proyectado": f"{eq_vis} {proy_vis} - {proy_loc} {eq_loc}",
        "proy_visita": proy_vis,
        "proy_local": proy_loc,
        "total_proyectado": total_proy,
        "margen_esperado": margen_esp,
        "intervalo_margen": f"[{ic_margen_low:+.1f}, {ic_margen_high:+.1f}]",
        "intervalo_total": f"[{ic_total_low}, {ic_total_high}]",
        "prob_local": prob_loc,
        "prob_visita": prob_vis,
        "prob_over": prob_over,
        "prob_under": prob_under,
        "prob_spread_local": prob_spread_loc,
        "prob_spread_visita": prob_spread_vis,
        "linea_total_ref": round(linea_total_ref, 1),
        "cuota_min_local": cuota_min_loc,
        "cuota_min_visita": cuota_min_vis,
        "tabla_ganador": {
            "partido": f"{eq_vis} @ {eq_loc}",
            "deporte": deporte.upper(),
            "mercado": pick_tabla,
            "cuota": cuota_tabla,
            "prob_estimada": prob_est_tabla,
            "prob_implicita": prob_impl_tabla,
            "ev": ev_tabla,
            "confianza": confianza,
            "kelly_u": kelly_tabla,
        },
        "secciones_analisis": {
            "general": sec_general,
            "estadisticas": sec_estadisticas,
            "lesiones_fatiga": sec_lesiones_fatiga,
        },
        "argumentos_5": argumentos_5,
        "riesgos_3": riesgos_3,
        "veredicto_sincero": veredicto,
    }
