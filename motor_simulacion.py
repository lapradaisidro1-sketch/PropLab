import math
import random


def _poisson(lam: float) -> int:
    if lam <= 0:
        return 0
    L = math.exp(-lam)
    k = 0
    p = 1.0
    while p > L:
        k += 1
        p *= random.random()
    return k - 1


def simular_y_analizar_partido(partido: dict, iteraciones: int = 10000) -> dict:
    """
    Simula 10,000 escenarios y construye un análisis profundo combinando:
    - Rendimiento ofensivo/defensivo y forma reciente (L5)
    - Impacto real de jugadores lesionados (OUT / DOUBTFUL)
    - Fatiga de calendario (Back-to-Back / descanso)
    - Entorno específico (ritmo NBA, porteros NHL, clima/trincheras NFL)
    - Veredicto sincero para apostadores y detección de riesgo de blowout
    """
    deporte = partido.get("deporte", "nba").lower()
    local = partido.get("local", {})
    visita = partido.get("visita", {})

    eq_loc = local.get("abbr", "LOC")
    eq_vis = visita.get("abbr", "VIS")

    bajas_loc = local.get("lesionados_out", [])
    bajas_vis = visita.get("lesionados_out", [])
    dudas_loc = local.get("lesionados_gtd", [])
    dudas_vis = visita.get("lesionados_gtd", [])

    b2b_loc = bool(local.get("es_b2b", False))
    b2b_vis = bool(visita.get("es_b2b", False))

    racha_loc = local.get("racha_l5", "3-2")
    racha_vis = visita.get("racha_l5", "3-2")

    # Bases ofensivas y defensivas calibradas por deporte
    if deporte == "nba":
        off_loc = float(local.get("pts_favor", 114.5))
        def_loc = float(local.get("pts_contra", 113.5))
        off_vis = float(visita.get("pts_favor", 113.0))
        def_vis = float(visita.get("pts_contra", 114.0))
        ventaja_casa = 2.6
        std_dev = 11.2
    elif deporte == "nhl":
        off_loc = float(local.get("pts_favor", 3.15))
        def_loc = float(local.get("pts_contra", 2.95))
        off_vis = float(visita.get("pts_favor", 2.95))
        def_vis = float(visita.get("pts_contra", 3.10))
        ventaja_casa = 0.22
        std_dev = 1.45
    else:  # nfl
        off_loc = float(local.get("pts_favor", 23.2))
        def_loc = float(local.get("pts_contra", 21.8))
        off_vis = float(visita.get("pts_favor", 21.5))
        def_vis = float(visita.get("pts_contra", 22.5))
        ventaja_casa = 2.1
        std_dev = 9.4

    # Expectativa base cruzando ataque vs defensa rival
    mu_loc = ((off_loc + def_vis) / 2.0) + (ventaja_casa * 0.65)
    mu_vis = ((off_vis + def_loc) / 2.0) - (ventaja_casa * 0.35)

    factores = []

    # 1. Ajuste por forma reciente L5
    win_pct_loc = float(local.get("win_pct_l5", 0.5))
    win_pct_vis = float(visita.get("win_pct_l5", 0.5))
    diff_forma = win_pct_loc - win_pct_vis
    if abs(diff_forma) >= 0.35:
        impulso = (2.2 if deporte == "nba" else (0.25 if deporte == "nhl" else 2.0)) * diff_forma
        mu_loc += impulso
        mu_vis -= impulso * 0.6
        lider_forma = f"{eq_loc} ({racha_loc})" if diff_forma > 0 else f"{eq_vis} ({racha_vis})"
        factores.append(
            f"🔥 Momento actual: {lider_forma} llega con mejor ejecución reciente en sus últimos 5 juegos."
        )

    # 2. Impacto de bajas confirmadas
    if bajas_loc:
        pen = min(len(bajas_loc) * (2.3 if deporte == "nba" else (0.22 if deporte == "nhl" else 2.4)),
                  7.0 if deporte != "nhl" else 0.65)
        mu_loc -= pen
        factores.append(
            f"🏥 Bajas en {eq_loc} ({', '.join(bajas_loc[:4])}): pierde creación primaria; sube el volumen "
            f"de los secundarios pero cae la eficiencia colectiva."
        )
    if bajas_vis:
        pen = min(len(bajas_vis) * (2.3 if deporte == "nba" else (0.22 if deporte == "nhl" else 2.4)),
                  7.0 if deporte != "nhl" else 0.65)
        mu_vis -= pen
        factores.append(
            f"🏥 Bajas en {eq_vis} ({', '.join(bajas_vis[:4])}): rotación corta obliga a cargar más minutos "
            f"en titulares disponibles."
        )
    if dudas_loc or dudas_vis:
        lista_dudas = [f"{eq_loc}: {', '.join(dudas_loc[:2])}"] if dudas_loc else []
        if dudas_vis:
            lista_dudas.append(f"{eq_vis}: {', '.join(dudas_vis[:2])}")
        factores.append(f"⏳ En duda (GTD): {' | '.join(lista_dudas)}. Confirma alineación 30 min antes del inicio.")

    # 3. Fatiga y calendario (Back-to-Back)
    if b2b_vis and not b2b_loc:
        mu_vis -= 2.8 if deporte == "nba" else (0.28 if deporte == "nhl" else 1.5)
        mu_loc += 1.1 if deporte == "nba" else (0.12 if deporte == "nhl" else 0.5)
        factores.append(
            f"🔋 Ventaja física para {eq_loc}: {eq_vis} juega en Back-to-Back de visita; suele caer su "
            f"intensidad defensiva y efectividad en la segunda mitad."
        )
    elif b2b_loc and not b2b_vis:
        mu_loc -= 2.1 if deporte == "nba" else (0.22 if deporte == "nhl" else 1.2)
        factores.append(
            f"🔋 Fatiga en {eq_loc}: llega en Back-to-Back, riesgo de piernas pesadas en el cierre."
        )
    elif b2b_loc and b2b_vis:
        if deporte == "nba":
            mu_loc -= 1.6
            mu_vis -= 1.6
        factores.append(
            "🪫 Doble Back-to-Back: ambos equipos juegan sin descanso; escenario propenso a ritmo trabado e imprecisiones."
        )

    # 4. Contexto táctico específico por liga
    if deporte == "nba":
        ritmo_total = (off_loc + off_vis) / 2.0
        etiqueta_ritmo = "Alto (tiroteo)" if ritmo_total >= 116 else ("Lento (media cancha)" if ritmo_total <= 109 else "Equilibrado")
        factores.append(
            f"⚡ Ritmo proyectado {etiqueta_ritmo}: {eq_loc} ({racha_loc}) vs {eq_vis} ({racha_vis})."
        )
    elif deporte == "nhl":
        factores.append(
            f"🥅 Ritmo de hielo y portería: {eq_loc} ({off_loc:.2f} GF/J) vs {eq_vis} ({off_vis:.2f} GF/J). "
            f"Verifica confirmación de portero titular antes de entrar al Total."
        )
    else:
        clima = partido.get("clima", "Estadio controlado / condiciones estables")
        factores.append(
            f"🏈 Entorno NFL: {clima}. Eficiencia anotadora: {eq_loc} ({off_loc:.1f} pts) vs {eq_vis} ({off_vis:.1f} pts)."
        )

    # 5. Simulación Monte Carlo (10,000 corridas)
    gana_loc = 0
    suma_loc = 0.0
    suma_vis = 0.0
    linea_total_ref = float(partido.get("linea_total") or (mu_loc + mu_vis))
    overs = 0

    for _ in range(iteraciones):
        if deporte == "nhl":
            s_loc = _poisson(max(1.2, mu_loc))
            s_vis = _poisson(max(1.1, mu_vis))
            if s_loc == s_vis:
                if random.random() < (0.53 if mu_loc >= mu_vis else 0.47):
                    s_loc += 1
                else:
                    s_vis += 1
        else:
            s_loc = max(0.0, random.gauss(mu_loc, std_dev))
            s_vis = max(0.0, random.gauss(mu_vis, std_dev))

        if s_loc > s_vis:
            gana_loc += 1
        if (s_loc + s_vis) > linea_total_ref:
            overs += 1
        suma_loc += s_loc
        suma_vis += s_vis

    prob_loc = round((gana_loc / iteraciones) * 100, 1)
    prob_vis = round(100.0 - prob_loc, 1)
    prob_over = round((overs / iteraciones) * 100, 1)

    proy_loc = round(suma_loc / iteraciones)
    proy_vis = round(suma_vis / iteraciones)
    if proy_loc == proy_vis:
        if mu_loc >= mu_vis:
            proy_loc += 1
        else:
            proy_vis += 1

    total_proy = proy_loc + proy_vis
    margen = abs(proy_loc - proy_vis)
    favorito = eq_loc if proy_loc > proy_vis else eq_vis
    prob_fav = max(prob_loc, prob_vis)

    # 6. Veredicto sincero para apostadores
    if deporte == "nba" and margen >= 13:
        veredicto = (
            f"⚠️ CUIDADO CON BLOWOUT ({favorito} por +{margen}): buen perfil para hándicap de {favorito}, "
            f"pero evita Overs altos de sus estrellas porque podrían descansar el 4to cuarto."
        )
    elif prob_fav >= 64.0 and not (b2b_loc and favorito == eq_loc):
        veredicto = (
            f"✅ JUGADA FUERTE: {favorito} ({prob_fav}% prob. simulada) tiene clara ventaja de rotación y entorno. "
            f"Total proyectado: {total_proy} pts."
        )
    elif abs(prob_over - 50.0) >= 12.0:
        lado_tot = "OVER" if prob_over > 50 else "UNDER"
        pct_tot = prob_over if prob_over > 50 else round(100.0 - prob_over, 1)
        veredicto = (
            f"📊 VALOR EN EL TOTAL ({lado_tot} {linea_total_ref}): {pct_tot}% de simulaciones respaldan esta tendencia "
            f"(proyección {total_proy}). Partido cerrado en ganador."
        )
    else:
        veredicto = (
            f"⚖️ PARTIDO PAREJO ({eq_vis} {proy_vis} - {proy_loc} {eq_loc}): poca ventaja en ganador directo; "
            f"mejor buscar props individuales de jugadores con volumen seguro."
        )

    return {
        "marcador_proyectado": f"{eq_vis} {proy_vis} - {proy_loc} {eq_loc}",
        "proy_visita": proy_vis,
        "proy_local": proy_loc,
        "total_proyectado": total_proy,
        "prob_local": prob_loc,
        "prob_visita": prob_vis,
        "prob_over": prob_over,
        "linea_total_ref": round(linea_total_ref, 1),
        "factores_clave": factores,
        "veredicto_sincero": veredicto,
    }
