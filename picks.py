import hashlib
import math
import random
import statistics
from collections import defaultdict


MERCADOS_CONFIG = {
    "nba": {
        "puntos": ("PTS", "Puntos", "normal"),
        "rebotes": ("REB", "Rebotes", "normal"),
        "asistencias": ("AST", "Asistencias", "normal"),
        "pra": ("PRA", "Pts + Reb + Ast", "combo"),
        "pr": ("PR", "Pts + Reb", "combo"),
        "pa": ("PA", "Pts + Ast", "combo"),
        "ra": ("RA", "Reb + Ast", "combo"),
        "triples": ("3PM", "Triples", "poisson"),
        "robos": ("STL", "Robos", "poisson"),
        "bloqueos": ("BLK", "Bloqueos", "poisson"),
        "perdidas": ("TO", "Pérdidas", "poisson"),
    },
    "nhl": {
        "tiros": ("SOG", "Tiros a Puerta", "normal"),
        "puntos": ("PTS", "Puntos (G+A)", "poisson"),
        "goles": ("G", "Goles", "poisson"),
        "asistencias": ("A", "Asistencias", "poisson"),
        "bloqueos": ("BS", "Tiros Bloqueados", "poisson"),
        "hits": ("HIT", "Hits", "normal"),
    },
    "nfl": {
        "yardas_pase": ("PASS_YDS", "Yardas Pase", "normal"),
        "yardas_tierra": ("RUSH_YDS", "Yardas Tierra", "normal"),
        "yardas_rec": ("REC_YDS", "Yardas Recepción", "normal"),
        "recepciones": ("REC", "Recepciones", "normal"),
    },
}


def _stat_valor(log: dict, deporte: str, code: str) -> float:
    s = log.get("stats", log)
    if deporte == "nba":
        pts = float(s.get("PTS", s.get("pts", 0)) or 0)
        reb = float(s.get("REB", s.get("reb", 0)) or 0)
        ast = float(s.get("AST", s.get("ast", 0)) or 0)
        tpm = float(s.get("3PM", s.get("tpm", 0)) or 0)
        stl = float(s.get("STL", s.get("stl", 0)) or 0)
        blk = float(s.get("BLK", s.get("blk", 0)) or 0)
        tov = float(s.get("TO", s.get("to", 0)) or 0)
        return {
            "PTS": pts,
            "REB": reb,
            "AST": ast,
            "PRA": pts + reb + ast,
            "PR": pts + reb,
            "PA": pts + ast,
            "RA": reb + ast,
            "3PM": tpm,
            "STL": stl,
            "BLK": blk,
            "TO": tov,
        }.get(code, 0.0)
    if deporte == "nhl":
        g = float(s.get("G", s.get("g", 0)) or 0)
        a = float(s.get("A", s.get("a", 0)) or 0)
        sog = float(s.get("SOG", s.get("sog", 0)) or 0)
        bs = float(s.get("BS", s.get("bs", 0)) or 0)
        hit = float(s.get("HIT", s.get("hit", 0)) or 0)
        return {"SOG": sog, "PTS": g + a, "G": g, "A": a, "BS": bs, "HIT": hit}.get(code, 0.0)
    return float(s.get(code, s.get(code.lower(), 0)) or 0)


def _minutos(log: dict) -> float:
    s = log.get("stats", log)
    raw = s.get("MIN", s.get("min", s.get("TOI", 0)))
    if isinstance(raw, str) and ":" in raw:
        p = raw.split(":")
        try:
            return float(p[0]) + float(p[1]) / 60.0
        except ValueError:
            return 0.0
    try:
        return float(raw or 0)
    except ValueError:
        return 0.0


def _am_to_dec(am: int | float | str | None) -> float | None:
    if am is None or am == "":
        return None
    try:
        n = int(float(am))
        if n == 0:
            return None
        return round(1.0 + (n / 100.0), 3) if n > 0 else round(1.0 + (100.0 / abs(n)), 3)
    except Exception:
        return None


def _fmt_am(am: int | None) -> str:
    if am is None:
        return "N/D"
    return f"+{am}" if am > 0 else str(am)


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


def _simular_prop_10k(
    seed_str: str,
    proy: float,
    std_hist: float,
    linea: float,
    modelo: str,
    min_cv: float,
    iteraciones: int = 10000,
) -> tuple[float, float, float, float]:
    """
    Ejecuta 10,000 simulaciones Monte Carlo por prop incorporando incertidumbre
    en minutos/ritmo (multiplicador compartido) y distribución estadística adecuada.
    Retorna: (over_pct, under_pct, p10, p90).
    """
    seed_int = int(hashlib.md5(seed_str.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed_int)

    overs = 0
    unders = 0
    resultados = []
    sigma = max(std_hist, proy * 0.24, 0.45)

    for _ in range(iteraciones):
        # Factor compartido de entorno/minutos/ritmo (incertidumbre de guion de partido)
        factor_entorno = max(0.65, min(1.35, rng.gauss(1.0, min_cv)))
        media_trial = max(0.0, proy * factor_entorno)

        if modelo == "poisson":
            val = float(_poisson(media_trial, rng))
        elif modelo == "combo":
            # Simulación conjunta correlacionada (el factor_entorno afecta a todos los componentes a la vez)
            val = max(0.0, rng.gauss(media_trial, sigma * 0.92))
        else:
            val = max(0.0, rng.gauss(media_trial, sigma))

        if val > linea:
            overs += 1
        elif val < linea:
            unders += 1
        resultados.append(val)

    resultados.sort()
    over_pct = round((overs / iteraciones) * 100.0, 1)
    under_pct = round((unders / iteraciones) * 100.0, 1)
    p10 = round(resultados[int(iteraciones * 0.10)], 1)
    p90 = round(resultados[int(iteraciones * 0.90)], 1)
    return over_pct, under_pct, p10, p90


def procesar_jugadores_y_picks(
    cache_logs: dict,
    partidos_hoy: list,
    lineas_props: dict,
    actualizado_mst: str = "",
) -> tuple:
    """
    Construye:
    - fichas_jugadores: Plantilla completa de rotación con Temporada, L20, L10, L5,
      Local/Visita, momios verificados (cuando existen) y splits 'SIN [Compañero X]'.
    - tablas_props: Tablas separadas para NBA, NHL y NFL (Partes 13.2, 13.3, 13.4).
    - fichas_individuales: Justificación completa de 5 argumentos + 3 riesgos por pick (Parte 14).
    - clasificacion_final: 4 categorías exactas (Parte 15) + control de riesgo 100u (Parte 16).
    """
    equipos_contexto = {}
    for p in partidos_hoy:
        dep = p.get("deporte", "nba").lower()
        for lado, rival_lado in (("local", "visita"), ("visita", "local")):
            eq_info = p.get(lado, {})
            riv_info = p.get(rival_lado, {})
            abbr = eq_info.get("abbr", "").upper()
            if not abbr:
                continue
            bajas_out = {n.lower(): "OUT" for n in eq_info.get("lesionados_out", [])}
            bajas_gtd = {n.lower(): "GTD" for n in eq_info.get("lesionados_gtd", [])}
            equipos_contexto[f"{dep}:{abbr}"] = {
                "partido_str": f"{p.get('visita', {}).get('abbr', 'VIS')} @ {p.get('local', {}).get('abbr', 'LOC')}",
                "hora_mst": p.get("hora_mst", ""),
                "deporte": dep,
                "equipo": abbr,
                "rival": riv_info.get("abbr", "RIV").upper(),
                "es_local": lado == "local",
                "bajas_out": bajas_out,
                "bajas_gtd": bajas_gtd,
                "rival_b2b": bool(riv_info.get("es_b2b", False)),
                "propio_b2b": bool(eq_info.get("es_b2b", False)),
                "riesgo_blowout": dep == "nba" and abs(
                    p.get("analisis", {}).get("proy_local", 0) - p.get("analisis", {}).get("proy_visita", 0)
                ) >= 13,
            }

    por_equipo = defaultdict(list)
    for pid, info in cache_logs.items():
        dep = (info.get("deporte") or "nba").lower()
        eq = (info.get("equipo") or "").upper()
        clave_eq = f"{dep}:{eq}"
        if clave_eq not in equipos_contexto:
            continue

        nombre = info.get("nombre") or f"Jugador {pid}"
        if nombre.lower() in equipos_contexto[clave_eq]["bajas_out"]:
            continue

        logs_validos = [g for g in info.get("logs", []) if _minutos(g) > 0 or dep == "nfl"]
        if not logs_validos:
            continue

        logs_validos.sort(key=lambda x: x.get("fecha", ""), reverse=True)
        por_equipo[clave_eq].append({
            "id": str(pid),
            "nombre": nombre,
            "posicion": info.get("posicion", ""),
            "equipo": eq,
            "deporte": dep,
            "logs": logs_validos,
        })

    fichas_jugadores = []
    tablas_props = {"nba": [], "nhl": [], "nfl": []}
    todos_candidatos = []
    descartadas = []

    for clave_eq, roster in por_equipo.items():
        ctx = equipos_contexto[clave_eq]
        dep = ctx["deporte"]
        mercados = MERCADOS_CONFIG.get(dep, {})

        roster.sort(
            key=lambda j: statistics.mean([_minutos(g) for g in j["logs"][:10]]) if j["logs"] else 0,
            reverse=True,
        )
        rotacion = roster[:14]

        eventos_por_id = {
            comp["id"]: {str(g.get("event_id")) for g in comp["logs"] if g.get("event_id")}
            for comp in rotacion
        }

        for jug in rotacion:
            logs = jug["logs"]
            eventos_jug = {str(g.get("event_id")) for g in logs if g.get("event_id")}
            mins_all = [_minutos(g) for g in logs]
            min_temp = round(statistics.mean(mins_all), 1)
            min_l20 = round(statistics.mean(mins_all[:20]), 1)
            min_l10 = round(statistics.mean(mins_all[:10]), 1)
            min_l5 = round(statistics.mean(mins_all[:5]), 1)
            std_min = statistics.stdev(mins_all[:10]) if len(mins_all[:10]) >= 3 else 3.2
            cv_min = max(0.06, min(0.22, std_min / max(1.0, min_l10))) if dep != "nfl" else 0.12

            es_gtd = jug["nombre"].lower() in ctx["bajas_gtd"]
            mercados_ficha = {}

            for m_slug, (scode, etiqueta, modelo_dist) in mercados.items():
                serie_all = [_stat_valor(g, dep, scode) for g in logs]
                serie_l20 = serie_all[:20]
                serie_l10 = serie_all[:10]
                serie_l5 = serie_all[:5]

                prom_temp = round(statistics.mean(serie_all), 1)
                prom_l20 = round(statistics.mean(serie_l20), 1)
                prom_l10 = round(statistics.mean(serie_l10), 1)
                prom_l5 = round(statistics.mean(serie_l5), 1)

                if prom_temp < 0.35 and prom_l10 < 0.35:
                    continue

                std_hist = statistics.stdev(serie_l10) if len(serie_l10) >= 3 else max(0.8, prom_l10 * 0.28)

                clave_prop = f"{jug['nombre'].lower()}|{m_slug}"
                prop_real = lineas_props.get(clave_prop, {})
                linea = prop_real.get("linea")
                es_verificada = linea is not None

                if es_verificada:
                    momio_over_am = int(prop_real.get("momio_over", -110))
                    momio_under_am = int(prop_real.get("momio_under", -110))
                    dec_over = _am_to_dec(momio_over_am)
                    dec_under = _am_to_dec(momio_under_am)
                    fuente_cuota = prop_real.get("casa", "The Odds API")
                else:
                    base_ref = (prom_l10 * 0.50) + (prom_temp * 0.50)
                    linea = max(0.5, math.floor(base_ref) + 0.5)
                    momio_over_am = None
                    momio_under_am = None
                    dec_over = None
                    dec_under = None
                    fuente_cuota = "Línea ref. modelo (cuota no verificada)"

                hits_l10 = sum(1 for v in serie_l10 if v > linea)
                hr_l10 = round((hits_l10 / len(serie_l10)) * 100)

                # Splits SIN cada compañero del equipo
                sin_companeros = []
                for comp in rotacion:
                    if comp["id"] == jug["id"]:
                        continue
                    eids_sin = eventos_jug - eventos_por_id[comp["id"]]
                    if not eids_sin:
                        continue
                    logs_sin = [g for g in logs if str(g.get("event_id")) in eids_sin]
                    vals_sin = [_stat_valor(g, dep, scode) for g in logs_sin]
                    mins_sin = [_minutos(g) for g in logs_sin]
                    prom_sin = round(statistics.mean(vals_sin), 1)
                    diff = round(prom_sin - prom_temp, 1)
                    hr_sin = round((sum(1 for v in vals_sin if v > linea) / len(vals_sin)) * 100)
                    sin_companeros.append({
                        "companero_id": comp["id"],
                        "companero_nombre": comp["nombre"],
                        "out_hoy": comp["nombre"].lower() in ctx["bajas_out"],
                        "juegos_sin": len(vals_sin),
                        "promedio_sin": prom_sin,
                        "diferencial": diff,
                        "minutos_sin": round(statistics.mean(mins_sin), 1),
                        "hit_rate_sin": hr_sin,
                        "event_ids_sin": list(eids_sin),
                    })
                sin_companeros.sort(key=lambda x: (x["out_hoy"], abs(x["diferencial"])), reverse=True)

                # Proyección ponderada (Volumen + Eficiencia + Splits por baja OUT + Fatiga)
                proy = (prom_l10 * 0.40) + (prom_l20 * 0.25) + (prom_temp * 0.20) + (prom_l5 * 0.15)
                splits_out_hoy = [s for s in sin_companeros if s["out_hoy"] and abs(s["diferencial"]) >= 0.7]
                nota_split = ""
                if splits_out_hoy:
                    top_s = splits_out_hoy[0]
                    peso_split = min(0.45, 0.15 * top_s["juegos_sin"])
                    proy = (proy * (1.0 - peso_split)) + (top_s["promedio_sin"] * peso_split)
                    nota_split = (
                        f"Sin {top_s['companero_nombre']} (OUT hoy), promedia {top_s['promedio_sin']} "
                        f"({top_s['diferencial']:+.1f}) en {top_s['juegos_sin']} juego(s)."
                    )
                if ctx["rival_b2b"]:
                    proy *= 1.04
                if ctx["propio_b2b"]:
                    proy *= 0.97
                proy = round(proy, 1)

                # 10,000 Simulaciones Monte Carlo bilaterales (Over % y Under %)
                over_pct, under_pct, p10, p90 = _simular_prop_10k(
                    seed_str=f"{jug['id']}-{m_slug}-{linea}",
                    proy=proy,
                    std_hist=std_hist,
                    linea=linea,
                    modelo=modelo_dist,
                    min_cv=cv_min,
                )

                mercados_ficha[m_slug] = {
                    "etiqueta": etiqueta,
                    "linea": linea,
                    "proyeccion": proy,
                    "over_pct": over_pct,
                    "under_pct": under_pct,
                    "es_linea_real": es_verificada,
                    "fuente_cuota": fuente_cuota,
                    "momio_over_dec": dec_over,
                    "momio_under_dec": dec_under,
                    "momio_over_txt": f"{dec_over:.2f} ({_fmt_am(momio_over_am)})" if dec_over else "No verificada",
                    "momio_under_txt": f"{dec_under:.2f} ({_fmt_am(momio_under_am)})" if dec_under else "No verificada",
                    "prom_temporada": prom_temp,
                    "prom_l20": prom_l20,
                    "prom_l10": prom_l10,
                    "prom_l5": prom_l5,
                    "hit_rate_l10": hr_l10,
                    "sin_companeros": sin_companeros,
                }

                # Evaluar ambos lados: OVER y UNDER
                lado_elegido = "Over" if over_pct >= under_pct else "Under"
                prob_lado = over_pct if lado_elegido == "Over" else under_pct
                dec_lado = dec_over if lado_elegido == "Over" else dec_under
                am_lado = momio_over_am if lado_elegido == "Over" else momio_under_am

                prob_impl = round((1.0 / dec_lado) * 100.0, 2) if dec_lado else None
                ev_pct = round(((prob_lado / 100.0) * (dec_lado - 1.0) - (1.0 - prob_lado / 100.0)) * 100.0, 2) if dec_lado else None
                cuota_min_dec = round(100.0 / max(1.0, prob_lado), 2)

                # Kelly fraccionado (1/4 Kelly en banca de 100u)
                kelly_u = 0.0
                if dec_lado and ev_pct and ev_pct > 0:
                    b = dec_lado - 1.0
                    p = prob_lado / 100.0
                    f_full = ((b * p) - (1.0 - p)) / b
                    kelly_u = min(2.5, max(0.25, round(f_full * 0.25 * 100.0, 2)))

                cv_prop = round((std_hist / max(0.5, proy)), 2)
                incertidumbre = "Alta" if (cv_prop >= 0.45 or len(logs) < 5 or es_gtd) else ("Media" if cv_prop >= 0.28 else "Baja")

                # Filtros de Calidad (Parte 12)
                razon_descarte = None
                if not es_verificada:
                    razon_descarte = "Cuota de mercado no verificada (sin llave Odds API activa para este prop)."
                elif es_gtd:
                    razon_descarte = f"{jug['nombre']} figura como Cuestionable (GTD); incertidumbre de minutos."
                elif len(logs) < 4:
                    razon_descarte = f"Muestra estadística insuficiente ({len(logs)} juegos registrados)."
                elif ctx["riesgo_blowout"] and lado_elegido == "Over":
                    razon_descarte = "Alto riesgo de paliza (margen proyectado ≥13 pts); titulares pueden descansar el 4Q."
                elif ev_pct is None or ev_pct < 2.5:
                    razon_descarte = f"Valor esperado insuficiente ({ev_pct:+.2f}%): el margen de la casa absorbe la ventaja."

                fecha_ultimo_log = logs[0].get("fecha", "N/D")
                fecha_primer_log = logs[-1].get("fecha", "N/D")

                ficha_apuesta = {
                    "id_pick": f"{jug['id']}_{m_slug}_{lado_elegido.lower()}",
                    "partido": ctx["partido_str"],
                    "hora_mst": ctx["hora_mst"],
                    "deporte": dep.upper(),
                    "jugador": jug["nombre"],
                    "equipo": jug["equipo"],
                    "rival": ctx["rival"],
                    "posicion": jug["posicion"] or "Rotación",
                    "mercado": etiqueta,
                    "lado": lado_elegido,
                    "linea": linea,
                    "proyeccion": proy,
                    "over_pct": over_pct,
                    "under_pct": under_pct,
                    "prob_estimada": prob_lado,
                    "prob_implicita": prob_impl,
                    "cuota_decimal": dec_lado,
                    "cuota_americana": _fmt_am(am_lado),
                    "ev": ev_pct,
                    "cuota_min_aceptable": cuota_min_dec,
                    "kelly_u": kelly_u,
                    "incertidumbre": incertidumbre,
                    "cv_volatilidad": cv_prop,
                    "verificada": es_verificada,
                    "fuente_cuota": fuente_cuota,
                    "rango_80": f"[{p10}, {p90}]",
                    "min_proy": min_l10,
                    "razon_descarte": razon_descarte,
                    "argumentos_5": [
                        f"1. Proyección de volumen y ritmo: {proy} {etiqueta} estimados en {min_l10} min proyectados frente a línea {linea} ({lado_elegido} {prob_lado}% en 10,000 sims).",
                        f"2. Consistencia en ventanas múltiples: Temp. {prom_temp} | L20 {prom_l20} | L10 {prom_l10} | L5 {prom_l5} (Hit Rate L10 Over: {hr_l10}%).",
                        (
                            f"3. Impacto de disponibilidad en plantilla: {nota_split}"
                            if nota_split
                            else f"3. Estabilidad de rol: {min_l10} min en L10 frente a {min_temp} min de temporada ({'localía favorable' if ctx['es_local'] else 'jugando de visita'})."
                        ),
                        f"4. Contexto del rival ({ctx['rival']}): {'rival llega cansado en Back-to-Back, favoreciendo volumen ofensivo.' if ctx['rival_b2b'] else 'enfrentamiento con ritmo y rotación estándar.'}",
                        (
                            f"5. Rentabilidad matemática (+EV): cuota decimal {dec_lado:.2f} (implícita {prob_impl}%) genera EV de {ev_pct:+.2f}% (cuota mínima aceptable: {cuota_min_dec:.2f})."
                            if dec_lado and ev_pct is not None
                            else f"5. Umbral de cuota requerido: se necesita cuota decimal ≥ {cuota_min_dec:.2f} para obtener valor esperado positivo."
                        ),
                    ],
                    "riesgos_3": [
                        f"1. Dispersión estadística: el rango del 80% de simulaciones va de {p10} a {p90} {etiqueta} (volatilidad {incertidumbre.lower()}).",
                        "2. Riesgo de faltas tempranas o reducción de minutos en cierre desnivelado.",
                        "3. Ajustes tácticos o dobles marcas del rival que reduzcan la eficiencia esperada.",
                    ],
                    "estadisticas_respaldo": (
                        f"Muestra de {len(logs)} juegos oficiales ({fecha_primer_log} al {fecha_ultimo_log}, fuente: ESPN Boxscores · consulta {actualizado_mst}): "
                        f"Temporada {prom_temp}, L20 {prom_l20}, L10 {prom_l10}, L5 {prom_l5}; Minutos L10: {min_l10}."
                    ),
                    "escenario_favorable": (
                        f"Partido competitivo hasta los últimos 4 minutos, {jug['nombre']} sostiene {min_l10}+ min "
                        f"y mantiene su volumen habitual de oportunidades ({lado_elegido} {linea})."
                    ),
                    "escenario_desfavorable": (
                        f"Problemas de faltas en la primera mitad, rotación recortada o baja efectividad inusual "
                        f"que lo deje en el extremo bajo de su rango ({p10 if lado_elegido == 'Over' else p90})."
                    ),
                    "conclusion": (
                        f"VALOR POSITIVO DEMOSTRADO ({ev_pct:+.2f}% EV): Considerar {lado_elegido} {linea} {etiqueta} "
                        f"solo a cuota decimal ≥ {cuota_min_dec:.2f}. Exposición sugerida: {kelly_u}u sobre banca de 100u."
                        if not razon_descarte and ev_pct is not None
                        else f"NO RECOMENDADA / DESCARTADA: {razon_descarte}"
                    ),
                }

                # Agregar a Tabla 2 / 3 / 4 si es relevante (top props por jugador)
                if len(tablas_props[dep]) < 35 and (es_verificada or abs(proy - linea) >= 0.8):
                    tablas_props[dep].append(ficha_apuesta)

                if not razon_descarte and ev_pct is not None and ev_pct >= 2.5:
                    todos_candidatos.append(ficha_apuesta)
                elif (prom_temp >= linea and hr_l10 <= 35) or (es_verificada and ev_pct is not None and ev_pct <= -4.0):
                    descartadas.append(ficha_apuesta)

            if not mercados_ficha:
                continue

            historial_compacto = []
            for g in logs:
                vals = {
                    m_slug: _stat_valor(g, dep, scode)
                    for m_slug, (scode, _, _) in mercados.items()
                    if m_slug in mercados_ficha
                }
                historial_compacto.append({
                    "event_id": str(g.get("event_id", "")),
                    "fecha": g.get("fecha", "")[:10],
                    "rival": g.get("rival", "RIV"),
                    "local": bool(g.get("local", True)),
                    "min": round(_minutos(g), 1),
                    "stats": vals,
                })

            fichas_jugadores.append({
                "id": jug["id"],
                "nombre": jug["nombre"],
                "equipo": jug["equipo"],
                "rival": ctx["rival"],
                "deporte": dep,
                "posicion": jug["posicion"],
                "min_temporada": min_temp,
                "min_l20": min_l20,
                "min_l10": min_l10,
                "min_l5": min_l5,
                "bajas_equipo_hoy": list(ctx["bajas_out"].keys()),
                "mercados": mercados_ficha,
                "historial": historial_compacto,
            })

    # Ordenar tablas por probabilidad / EV
    for dep in ("nba", "nhl", "nfl"):
        tablas_props[dep].sort(
            key=lambda x: (x["verificada"], x["ev"] if x["ev"] is not None else -99, x["prob_estimada"]),
            reverse=True,
        )
        tablas_props[dep] = tablas_props[dep][:20]

    # Parte 15: Clasificación Final en 4 categorías exactas
    mayor_prob = sorted(todos_candidatos, key=lambda x: x["prob_estimada"], reverse=True)[:10]
    mayor_ev = sorted(todos_candidatos, key=lambda x: x["ev"] or -99, reverse=True)[:10]
    menor_vol = sorted(
        [c for c in todos_candidatos if c["incertidumbre"] in ("Baja", "Media")],
        key=lambda x: (x["cv_volatilidad"], -x["prob_estimada"]),
    )[:10]

    descartadas.sort(key=lambda x: (x["ev"] if x["ev"] is not None else -50))

    estado_valor = (
        "OK"
        if todos_candidatos
        else "NO SE IDENTIFICARON APUESTAS CON VALOR SUFICIENTE"
    )

    clasificacion_final = {
        "estado_valor": estado_valor,
        "mayor_probabilidad": mayor_prob,
        "mayor_ev": mayor_ev,
        "menor_volatilidad": menor_vol,
        "descartadas": descartadas[:10],
    }

    return fichas_jugadores, tablas_props, todos_candidatos[:15], clasificacion_final
