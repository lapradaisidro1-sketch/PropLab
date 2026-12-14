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


def _seed_partido(partido: dict) -> int:
    clave = f"{partido.get('id', '')}-{partido.get('deporte', '')}-{partido.get('local', {}).get('abbr', '')}"
    return int(hashlib.md5(clave.encode("utf-8")).hexdigest()[:8], 16)


def simular_y_analizar_partido(partido: dict, iteraciones: int = 10000) -> dict:
    """
    Combina estadísticas reales de temporada y últimos 5 juegos (L5), predictor BPI de ESPN,
    reporte médico, desgaste Back-to-Back, momios reales y 10,000 simulaciones Monte Carlo
    para producir marcadores realistas (sin empates repetitivos en NHL) y un análisis extenso.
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

    racha_loc = local.get("racha_l5", "3-2")
    racha_vis = visita.get("racha_l5", "3-2")
    win_pct_loc = float(local.get("win_pct_l5", 0.5))
    win_pct_vis = float(visita.get("win_pct_l5", 0.5))

    # Estadísticas reales extraídas de ESPN (temporada + L5)
    if deporte == "nba":
        gf_loc = float(local.get("gf_l5", 114.2))
        ga_loc = float(local.get("ga_l5", 113.4))
        gf_vis = float(visita.get("gf_l5", 112.8))
        ga_vis = float(visita.get("ga_l5", 113.9))
        ventaja_casa = 2.7
        std_dev = 10.8
    elif deporte == "nhl":
        gf_loc = float(local.get("gf_l5", 3.10))
        ga_loc = float(local.get("ga_l5", 2.95))
        gf_vis = float(visita.get("gf_l5", 2.85))
        ga_vis = float(visita.get("ga_l5", 3.10))
        ventaja_casa = 0.24
        std_dev = 1.45
    else:  # nfl
        gf_loc = float(local.get("gf_l5", 23.4))
        ga_loc = float(local.get("ga_l5", 21.2))
        gf_vis = float(visita.get("gf_l5", 21.0))
        ga_vis = float(visita.get("ga_l5", 22.6))
        ventaja_casa = 2.2
        std_dev = 9.2

    # Expectativa base cruzando ataque propio vs defensa permitida del rival
    mu_loc = ((gf_loc * 0.55 + ga_vis * 0.45)) + (ventaja_casa * 0.65)
    mu_vis = ((gf_vis * 0.55 + ga_loc * 0.45)) - (ventaja_casa * 0.35)

    # Integrar predictor oficial de ESPN (BPI) si existe
    bpi_loc = partido.get("bpi_prob_local")
    if bpi_loc is not None:
        diff_bpi = (float(bpi_loc) - 50.0) / 50.0  # -1 a +1
        ajuste_bpi = diff_bpi * (5.5 if deporte == "nba" else (0.65 if deporte == "nhl" else 4.8))
        mu_loc += ajuste_bpi * 0.55
        mu_vis -= ajuste_bpi * 0.45

    # Ajuste por racha reciente (L5)
    diff_forma = win_pct_loc - win_pct_vis
    impulso_forma = diff_forma * (2.6 if deporte == "nba" else (0.35 if deporte == "nhl" else 2.2))
    mu_loc += impulso_forma
    mu_vis -= impulso_forma * 0.7

    # Ajuste por lesiones confirmadas (OUT / IR / Doubtful)
    pen_unit = 2.1 if deporte == "nba" else (0.24 if deporte == "nhl" else 2.2)
    cap_pen = 6.5 if deporte != "nhl" else 0.75
    if bajas_loc:
        mu_loc -= min(len(bajas_loc) * pen_unit, cap_pen)
    if bajas_vis:
        mu_vis -= min(len(bajas_vis) * pen_unit, cap_pen)

    # Ajuste por fatiga Back-to-Back
    if b2b_vis and not b2b_loc:
        mu_vis -= 2.9 if deporte == "nba" else (0.34 if deporte == "nhl" else 1.5)
        mu_loc += 1.1 if deporte == "nba" else (0.14 if deporte == "nhl" else 0.5)
    elif b2b_loc and not b2b_vis:
        mu_loc -= 2.2 if deporte == "nba" else (0.26 if deporte == "nhl" else 1.2)
    elif b2b_loc and b2b_vis:
        if deporte == "nba":
            mu_loc -= 1.8
            mu_vis -= 1.8
        elif deporte == "nhl":
            mu_loc -= 0.18
            mu_vis -= 0.18

    # Pisos realistas
    if deporte == "nba":
        mu_loc = max(96.0, min(136.0, mu_loc))
        mu_vis = max(94.0, min(135.0, mu_vis))
    elif deporte == "nhl":
        mu_loc = max(1.65, min(4.85, mu_loc))
        mu_vis = max(1.55, min(4.75, mu_vis))
    else:
        mu_loc = max(13.0, min(37.0, mu_loc))
        mu_vis = max(12.0, min(36.0, mu_vis))

    # Simulación Monte Carlo (10,000 corridas)
    linea_total_ref = float(partido.get("linea_total") or round(mu_loc + mu_vis, 1))
    gana_loc = 0
    overs = 0
    marcadores_freq = {}
    suma_loc = 0.0
    suma_vis = 0.0

    for _ in range(iteraciones):
        if deporte == "nhl":
            s_loc = _poisson(mu_loc, rng)
            s_vis = _poisson(mu_vis, rng)
            if s_loc == s_vis:
                prob_ot_loc = 0.52 if mu_loc >= mu_vis else 0.48
                if rng.random() < prob_ot_loc:
                    s_loc += 1
                else:
                    s_vis += 1
            clave_m = (s_vis, s_loc)
            marcadores_freq[clave_m] = marcadores_freq.get(clave_m, 0) + 1
        else:
            s_loc = max(0.0, rng.gauss(mu_loc, std_dev))
            s_vis = max(0.0, rng.gauss(mu_vis, std_dev))

        if s_loc > s_vis:
            gana_loc += 1
        if (s_loc + s_vis) > linea_total_ref:
            overs += 1
        suma_loc += s_loc
        suma_vis += s_vis

    prob_loc = round((gana_loc / iteraciones) * 100, 1)
    prob_vis = round(100.0 - prob_loc, 1)
    prob_over = round((overs / iteraciones) * 100, 1)
    prob_under = round(100.0 - prob_over, 1)

    if deporte == "nhl":
        # Elegir entre los 2 marcadores exactos más frecuentes de la simulación para evitar repeticiones artificiales
        top_marcadores = sorted(marcadores_freq.items(), key=lambda x: x[1], reverse=True)
        proy_vis, proy_loc = top_marcadores[0][0]
        if (proy_vis, proy_loc) == (3, 4) and len(top_marcadores) > 1 and top_marcadores[1][1] >= top_marcadores[0][1] * 0.72:
            proy_vis, proy_loc = top_marcadores[1][0]
    else:
        proy_loc = round(suma_loc / iteraciones)
        proy_vis = round(suma_vis / iteraciones)
        if proy_loc == proy_vis:
            if prob_loc >= prob_vis:
                proy_loc += 1
            else:
                proy_vis += 1

    total_proy = proy_loc + proy_vis
    margen = abs(proy_loc - proy_vis)
    favorito = eq_loc if proy_loc > proy_vis else eq_vis
    nom_fav = nom_loc if proy_loc > proy_vis else nom_vis
    prob_fav = max(prob_loc, prob_vis)

    # --- REDACCIÓN PERIODÍSTICA Y ANALÍTICA EXTENSA ---
    titulares = partido.get("titulares_espn", [])
    h2h_txt = partido.get("h2h_resumen", "")
    ats_loc = local.get("ats_record", "")
    ats_vis = visita.get("ats_record", "")

    # Párrafo 1: Contexto, momento reciente y fuentes de información
    parrafo_contexto = (
        f"{nom_vis} ({visita.get('record', '0-0')}, racha reciente {racha_vis}) visita a "
        f"{nom_loc} ({local.get('record', '0-0')}, racha {racha_loc}) en un cruce donde los números "
        f"recientes marcan diferencias claras: {eq_vis} promedia {gf_vis:.1f} anotados y {ga_vis:.1f} permitidos "
        f"en sus últimas presentaciones, frente a {gf_loc:.1f} a favor y {ga_loc:.1f} en contra de {eq_loc}."
    )
    if h2h_txt:
        parrafo_contexto += f" En la serie particular de la temporada: {h2h_txt}."
    if titulares:
        parrafo_contexto += f" Según los reportes previos de ESPN: «{titulares[0]}»."

    # Párrafo 2: Bajas médicas, rotación y desgaste físico
    partes_bajas = []
    if bajas_vis:
        partes_bajas.append(
            f"{eq_vis} llega mermado sin {', '.join(bajas_vis[:4])}, lo que obliga a redistribuir tiros, "
            f"tiempo en cancha y responsabilidad ofensiva entre los titulares sanos"
        )
    if bajas_loc:
        partes_bajas.append(
            f"{eq_loc} tampoco contará con {', '.join(bajas_loc[:4])}, restando profundidad en su rotación"
        )
    if dudas_vis or dudas_loc:
        dudas_all = []
        if dudas_vis:
            dudas_all.append(f"{eq_vis} ({', '.join(dudas_vis[:2])})")
        if dudas_loc:
            dudas_all.append(f"{eq_loc} ({', '.join(dudas_loc[:2])})")
        partes_bajas.append(f"permanecen en duda hasta el calentamiento {' y '.join(dudas_all)}")

    if b2b_vis and not b2b_loc:
        partes_bajas.append(
            f"además, {eq_vis} juega en Back-to-Back de visitante tras tener actividad anoche, factor que suele "
            f"pasar factura en el cierre y en la transición defensiva"
        )
    elif b2b_loc and not b2b_vis:
        partes_bajas.append(
            f"en el aspecto físico, {eq_loc} afronta su segundo juego en noches consecutivas (Back-to-Back), "
            f"lo que reduce su ventaja de localía"
        )
    elif b2b_loc and b2b_vis:
        partes_bajas.append(
            "ambas escuadras llegan en Back-to-Back sin descanso, escenario que históricamente favorece "
            "posesiones más largas y menor porcentaje de efectividad"
        )

    if partes_bajas:
        parrafo_rotacion = "En el apartado de disponibilidad y desgaste: " + "; ".join(partes_bajas) + "."
    else:
        parrafo_rotacion = (
            "Ambos conjuntos llegan con descanso adecuado y sin bajas de última hora que alteren "
            "su esquema titular habitual, permitiendo evaluar el duelo en igualdad de condiciones físicas."
        )
    if notas_lesiones:
        parrafo_rotacion += f" Parte médico destacado: {notas_lesiones[0]}."

    # Párrafo 3: Duelo táctico por deporte y lectura de momios
    ml_loc = local.get("moneyline", "")
    ml_vis = visita.get("moneyline", "")
    spread_txt = partido.get("spread_mercado", "")
    info_momios = []
    if spread_txt:
        info_momios.append(f"Hándicap: {spread_txt}")
    if ml_loc and ml_vis:
        info_momios.append(f"ML {eq_vis} {ml_vis} / {eq_loc} {ml_loc}")
    if partido.get("linea_total"):
        info_momios.append(f"Total mercado: {partido['linea_total']}")
    if ats_loc or ats_vis:
        info_momios.append(f"ATS: {eq_vis} ({ats_vis or 'N/D'}) vs {eq_loc} ({ats_loc or 'N/D'})")

    if deporte == "nba":
        ritmo_comb = gf_loc + gf_vis
        estilo = "ritmo acelerado de alto volumen de triples y transición" if ritmo_comb >= 231 else (
            "duelo físico de media cancha y defensas cerradas" if ritmo_comb <= 218 else "ritmo balanceado de posesiones"
        )
        parrafo_tactico = (
            f"Tácticamente se proyecta un {estilo} (total combinado estimado en {total_proy} puntos). "
            f"La clave pasará por el control del rebote defensivo y las pérdidas en transición."
        )
    elif deporte == "nhl":
        parrafo_tactico = (
            f"Sobre el hielo se anticipa un choque marcado por la efectividad en Power Play y la solidez bajo los tres postes "
            f"(proyección de {total_proy} goles totales). Con {eq_vis} promediando {gf_vis:.2f} goles y {eq_loc} {gf_loc:.2f}, "
            f"la disciplina para evitar penalidades será determinante."
        )
    else:
        clima = partido.get("clima", "condiciones estables")
        parrafo_tactico = (
            f"En las trincheras NFL ({clima}), la eficiencia en tercera oportunidad y zona roja inclina la balanza "
            f"hacia un marcador proyectado de {total_proy} puntos totales."
        )

    if info_momios:
        parrafo_tactico += f" Referencia de casas de apuestas: {' | '.join(info_momios)}."

    # Veredicto sincero y recomendación directa
    if deporte == "nba" and margen >= 12:
        veredicto = (
            f"⚠️ CUIDADO CON PALIZA ({favorito} por +{margen}): {nom_fav} tiene {prob_fav}% de probabilidad simulada, "
            f"pero si rompe el juego en el 3er cuarto sus titulares pueden descansar todo el último periodo. "
            f"Mejor hándicap de {favorito} que Overs altos de sus estrellas."
        )
        pick_partido = f"{favorito} Hándicap / Ganador ({prob_fav}%)"
    elif prob_fav >= 61.0:
        veredicto = (
            f"✅ LECTURA SÓLIDA — {nom_fav} ({prob_fav}% prob.): ventaja respaldada por momento L5, diferencial "
            f"anotador y situación de descanso. Marcador esperado: {eq_vis} {proy_vis} - {proy_loc} {eq_loc}."
        )
        pick_partido = f"{favorito} a Ganar ({ml_loc if favorito == eq_loc else ml_vis or f'{prob_fav}%'})"
    elif max(prob_over, prob_under) >= 59.0:
        lado = "OVER" if prob_over > prob_under else "UNDER"
        pct = max(prob_over, prob_under)
        veredicto = (
            f"📊 VALOR EN EL TOTAL ({lado} {linea_total_ref}): partido cerrado en ganador, pero {pct}% de las "
            f"10,000 simulaciones apuntan al {lado} (proyección PropLab: {total_proy})."
        )
        pick_partido = f"{lado} {linea_total_ref} ({pct}%)"
    else:
        veredicto = (
            f"⚖️ JUEGO DE MONEDA AL AIRE ({eq_vis} {proy_vis} - {proy_loc} {eq_loc}): fuerzas muy niveladas "
            f"({prob_vis}% vs {prob_loc}%). No regales dinero en ganador directo; enfócate en Player Props con respaldo."
        )
        pick_partido = f"Pasar ganador · Buscar Props"

    return {
        "marcador_proyectado": f"{eq_vis} {proy_vis} - {proy_loc} {eq_loc}",
        "proy_visita": proy_vis,
        "proy_local": proy_loc,
        "total_proyectado": total_proy,
        "prob_local": prob_loc,
        "prob_visita": prob_vis,
        "prob_over": prob_over,
        "prob_under": prob_under,
        "linea_total_ref": round(linea_total_ref, 1),
        "pick_partido": pick_partido,
        "secciones_analisis": {
            "contexto": parrafo_contexto,
            "rotacion": parrafo_rotacion,
            "tactico": parrafo_tactico,
        },
        "veredicto_sincero": veredicto,
    }
