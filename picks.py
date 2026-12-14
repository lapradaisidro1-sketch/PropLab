import math
import statistics
from collections import defaultdict


MERCADOS_CONFIG = {
    "nba": {
        "puntos": ("PTS", "Puntos"),
        "rebotes": ("REB", "Rebotes"),
        "asistencias": ("AST", "Asistencias"),
        "pra": ("PRA", "Pts + Reb + Ast"),
        "pr": ("PR", "Pts + Reb"),
        "pa": ("PA", "Pts + Ast"),
        "triples": ("3PM", "Triples"),
    },
    "nhl": {
        "tiros": ("SOG", "Tiros a Puerta"),
        "puntos": ("PTS", "Puntos"),
        "goles": ("G", "Goles"),
        "asistencias": ("A", "Asistencias"),
    },
    "nfl": {
        "yardas_pase": ("PASS_YDS", "Yardas Pase"),
        "yardas_tierra": ("RUSH_YDS", "Yardas Tierra"),
        "yardas_rec": ("REC_YDS", "Yardas Recepción"),
        "recepciones": ("REC", "Recepciones"),
    },
}


def _stat_valor(log: dict, deporte: str, code: str) -> float:
    s = log.get("stats", log)
    if deporte == "nba":
        pts = float(s.get("PTS", s.get("pts", 0)) or 0)
        reb = float(s.get("REB", s.get("reb", 0)) or 0)
        ast = float(s.get("AST", s.get("ast", 0)) or 0)
        tpm = float(s.get("3PM", s.get("tpm", 0)) or 0)
        return {
            "PTS": pts,
            "REB": reb,
            "AST": ast,
            "PRA": pts + reb + ast,
            "PR": pts + reb,
            "PA": pts + ast,
            "3PM": tpm,
        }.get(code, 0.0)
    if deporte == "nhl":
        g = float(s.get("G", s.get("g", 0)) or 0)
        a = float(s.get("A", s.get("a", 0)) or 0)
        sog = float(s.get("SOG", s.get("sog", 0)) or 0)
        return {"SOG": sog, "PTS": g + a, "G": g, "A": a}.get(code, 0.0)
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


def _prob_implicita(momio: int) -> float:
    if momio < 0:
        return abs(momio) / (abs(momio) + 100.0)
    return 100.0 / (momio + 100.0)


def procesar_jugadores_y_picks(
    cache_logs: dict,
    partidos_hoy: list,
    lineas_props: dict,
) -> tuple:
    """
    Construye:
    1. fichas_jugadores: Todos los jugadores de rotación de los equipos que juegan hoy,
       con promedios Temporada, L10, L5, historial completo y matriz 'sin_companeros'
       para filtrar cómo rinde un jugador SIN Luka Doncic, SIN LeBron, etc.
    2. picks_categorizados:
       - mejor_rendimiento (+EV real)
       - tendencias_calientes (Hit Rate L10 >= 75%)
       - factor_entorno (Boost real por compañero OUT hoy)
       - alertas_trampa (Jugadores/líneas a evitar)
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
            equipos_contexto[f"{dep}:{abbr}"] = {
                "deporte": dep,
                "equipo": abbr,
                "rival": riv_info.get("abbr", "RIV").upper(),
                "es_local": lado == "local",
                "hora_mst": p.get("hora_mst", ""),
                "bajas_out": bajas_out,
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

        # Excluir jugadores que están OUT hoy de la lista de activos
        nombre = info.get("nombre") or f"Jugador {pid}"
        if nombre.lower() in equipos_contexto[clave_eq]["bajas_out"]:
            continue

        logs_validos = [g for g in info.get("logs", []) if _minutos(g) > 0 or dep == "nfl"]
        if len(logs_validos) < 2:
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
    rendimiento = []
    tendencias = []
    entorno = []
    trampas = []

    for clave_eq, roster in por_equipo.items():
        ctx = equipos_contexto[clave_eq]
        dep = ctx["deporte"]
        mercados = MERCADOS_CONFIG.get(dep, {})

        roster.sort(
            key=lambda j: statistics.mean([_minutos(g) for g in j["logs"][:10]]) if j["logs"] else 0,
            reverse=True,
        )
        rotacion = roster[:12]

        eventos_por_id = {
            comp["id"]: {str(g.get("event_id")) for g in comp["logs"] if g.get("event_id")}
            for comp in rotacion
        }

        for jug in rotacion:
            logs = jug["logs"]
            eventos_jug = {str(g.get("event_id")) for g in logs if g.get("event_id")}
            min_temp = round(statistics.mean([_minutos(g) for g in logs]), 1)
            min_l10 = round(statistics.mean([_minutos(g) for g in logs[:10]]), 1)

            mercados_ficha = {}
            for m_slug, (scode, etiqueta) in mercados.items():
                serie_all = [_stat_valor(g, dep, scode) for g in logs]
                serie_l10 = serie_all[:10]
                serie_l5 = serie_all[:5]

                prom_temp = round(statistics.mean(serie_all), 1)
                prom_l10 = round(statistics.mean(serie_l10), 1)
                prom_l5 = round(statistics.mean(serie_l5), 1)

                # Omitir mercados irrelevantes (ej. centros sin triples o jugadores con 0.0)
                if prom_temp < 0.4 and prom_l10 < 0.4:
                    continue

                clave_prop = f"{jug['nombre'].lower()}|{m_slug}"
                prop_real = lineas_props.get(clave_prop, {})
                linea = prop_real.get("linea")
                es_real = linea is not None
                if not es_real:
                    base = (prom_l10 * 0.55) + (prom_temp * 0.45)
                    linea = max(0.5, math.floor(base) + 0.5)

                momio_over = int(prop_real.get("momio_over", -110))
                momio_under = int(prop_real.get("momio_under", -110))

                hits_l10 = sum(1 for v in serie_l10 if v > linea)
                hr_l10 = round((hits_l10 / len(serie_l10)) * 100)

                # Calcular splits SIN cada compañero del equipo
                sin_companeros = []
                for comp in rotacion:
                    if comp["id"] == jug["id"]:
                        continue
                    eids_sin = eventos_jug - eventos_por_id[comp["id"]]
                    if len(eids_sin) < 2:
                        continue

                    logs_sin = [g for g in logs if str(g.get("event_id")) in eids_sin]
                    vals_sin = [_stat_valor(g, dep, scode) for g in logs_sin]
                    mins_sin = [_minutos(g) for g in logs_sin]

                    prom_sin = round(statistics.mean(vals_sin), 1)
                    diff = round(prom_sin - prom_temp, 1)
                    hits_sin = sum(1 for v in vals_sin if v > linea)
                    hr_sin = round((hits_sin / len(vals_sin)) * 100)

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

                mercados_ficha[m_slug] = {
                    "etiqueta": etiqueta,
                    "linea": linea,
                    "es_linea_real": es_real,
                    "momio_over": momio_over,
                    "momio_under": momio_under,
                    "prom_temporada": prom_temp,
                    "prom_l10": prom_l10,
                    "prom_l5": prom_l5,
                    "hit_rate_l10": hr_l10,
                    "sin_companeros": sin_companeros,
                }

                # --- EVALUACIÓN SINCERA DE PICKS ---
                splits_out_hoy = [
                    s for s in sin_companeros
                    if s["out_hoy"] and s["diferencial"] >= 1.0 and s["juegos_sin"] >= 2
                ]

                proy = (prom_l10 * 0.50) + (prom_temp * 0.30) + (prom_l5 * 0.20)
                nota_entorno = ""
                if splits_out_hoy:
                    top_s = splits_out_hoy[0]
                    proy = (proy * 0.55) + (top_s["promedio_sin"] * 0.45)
                    nota_entorno = (
                        f"Sin {top_s['companero_nombre']} (OUT hoy), sube de {prom_temp} a "
                        f"{top_s['promedio_sin']} (+{top_s['diferencial']}) en {top_s['juegos_sin']} juegos."
                    )
                if ctx["rival_b2b"]:
                    proy *= 1.04

                desv = max(1.1, proy * 0.27)
                z = (proy - linea) / desv
                prob_est = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
                edge = round((prob_est - _prob_implicita(momio_over)) * 100, 1)

                base_pick = {
                    "jugador": jug["nombre"],
                    "equipo": jug["equipo"],
                    "rival": ctx["rival"],
                    "deporte": dep.upper(),
                    "mercado": etiqueta,
                    "pick": f"Over {linea}",
                    "linea": linea,
                    "momio": momio_over,
                    "proyeccion": round(proy, 1),
                    "prom_l10": prom_l10,
                    "hit_rate_l10": hr_l10,
                    "edge": edge,
                    "es_linea_real": es_real,
                }

                # 1. Mejor rendimiento (+EV)
                if edge >= 6.0 and proy >= linea + 0.7 and not ctx["riesgo_blowout"]:
                    c1 = dict(base_pick)
                    extra = nota_entorno if nota_entorno else f"Promedia {prom_l10} en L10 ({min_l10} min)."
                    c1["razon"] = f"Proyección PropLab {round(proy, 1)} vs línea {linea} (Edge +{edge}%). {extra}"
                    rendimiento.append(c1)

                # 2. Tendencias calientes
                if hr_l10 >= 75 and prom_l5 >= prom_l10 * 0.95:
                    c2 = dict(base_pick)
                    c2["razon"] = (
                        f"Cumplió la línea en {hr_l10}% de sus últimos 10 partidos "
                        f"(L5: {prom_l5} | L10: {prom_l10}) con rol estable."
                    )
                    tendencias.append(c2)

                # 3. Factor Entorno (lesiones / B2B rival)
                if splits_out_hoy or (ctx["rival_b2b"] and proy > linea + 0.8):
                    c3 = dict(base_pick)
                    if splits_out_hoy:
                        c3["razon"] = f"Efecto lesión: {nota_entorno} Hit Rate sin él: {splits_out_hoy[0]['hit_rate_sin']}%."
                    else:
                        c3["razon"] = (
                            f"Rival ({ctx['rival']}) llega cansado en Back-to-Back; "
                            f"proyección ajustada sube a {round(proy, 1)}."
                        )
                    entorno.append(c3)

                # 4. Alertas trampa
                if min_temp >= 18 and min_l10 <= min_temp - 4.5 and prom_temp > linea:
                    t1 = dict(base_pick)
                    t1["pick"] = f"EVITAR Over {linea}"
                    t1["razon"] = (
                        f"Trampa de promedio anual: su media de temporada ({prom_temp}) engaña porque sus minutos "
                        f"cayeron de {min_temp} a {min_l10} en L10."
                    )
                    trampas.append(t1)

            if not mercados_ficha:
                continue

            historial_compacto = []
            for g in logs:
                vals = {
                    m_slug: _stat_valor(g, dep, scode)
                    for m_slug, (scode, _) in mercados.items()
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
                "min_l10": min_l10,
                "bajas_equipo_hoy": list(ctx["bajas_out"].keys()),
                "mercados": mercados_ficha,
                "historial": historial_compacto,
            })

    rendimiento.sort(key=lambda x: x["edge"], reverse=True)
    tendencias.sort(key=lambda x: (x["hit_rate_l10"], x["edge"]), reverse=True)
    entorno.sort(key=lambda x: x["edge"], reverse=True)

    picks_categorizados = {
        "mejor_rendimiento": rendimiento[:10],
        "tendencias_calientes": tendencias[:10],
        "factor_entorno": entorno[:10],
        "alertas_trampa": trampas[:6],
    }
    return fichas_jugadores, picks_categorizados
