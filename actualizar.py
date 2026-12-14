import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from motor_simulacion import simular_y_analizar_partido
from picks import procesar_jugadores_y_picks

TZ_HERMOSILLO = timezone(timedelta(hours=-7))

LIGAS = {
    "nba": ("basketball", "nba"),
    "nhl": ("hockey", "nhl"),
    "nfl": ("football", "nfl"),
}

CACHE_LOGS_PATH = os.path.join("sitio", ".cache_espn_logs.json")
CACHE_PROPS_PATH = os.path.join("sitio", ".cache_props_us.json")


def _get_json(url: str, timeout: int = 12) -> dict:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (PropLab Quantitative Engine; +https://github.com)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return {}


def _cargar_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def _guardar_json(path: str, data) -> None:
    carpeta = os.path.dirname(path)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _fechas_hermosillo() -> tuple:
    ahora = datetime.now(TZ_HERMOSILLO)
    ayer = (ahora - timedelta(days=1)).strftime("%Y%m%d")
    hoy = ahora.strftime("%Y%m%d")
    manana = (ahora + timedelta(days=1)).strftime("%Y%m%d")
    return ayer, hoy, manana, ahora.strftime("%Y-%m-%d %H:%M MST")


def _fmt_ml(val) -> str:
    if val is None or val == "":
        return ""
    try:
        n = int(float(val))
        return f"+{n}" if n > 0 else str(n)
    except Exception:
        return str(val)


def _parse_stat_token(raw: str) -> float:
    txt = str(raw or "0").strip()
    if "-" in txt and not txt.startswith("-"):
        txt = txt.split("-")[0]
    try:
        return float(txt)
    except ValueError:
        return 0.0


def _extraer_boxscore_a_cache(
    summary_data: dict,
    league: str,
    fecha_iso: str,
    cache_logs: dict,
    eventos_ya_procesados: set,
) -> None:
    header = summary_data.get("header", {})
    eid = str(header.get("id", ""))
    if not eid or eid in eventos_ya_procesados:
        return
    eventos_ya_procesados.add(eid)

    comps = header.get("competitions", [{}])[0].get("competitors", [])
    equipos_map = {}
    for c in comps:
        abbr = c.get("team", {}).get("abbreviation", "").upper()
        equipos_map[abbr] = c.get("homeAway") == "home"

    abbrs = list(equipos_map.keys())
    box_players = summary_data.get("boxscore", {}).get("players", [])

    for team_block in box_players:
        eq_abbr = team_block.get("team", {}).get("abbreviation", "").upper()
        if not eq_abbr:
            continue
        rival_abbr = next((a for a in abbrs if a != eq_abbr), "RIV")
        es_local = equipos_map.get(eq_abbr, True)

        for stat_cat in team_block.get("statistics", []):
            cat_name = (stat_cat.get("name") or "").lower()
            labels = [lbl.upper() for lbl in stat_cat.get("labels", [])]
            if not labels:
                continue

            for ath_row in stat_cat.get("athletes", []):
                ath = ath_row.get("athlete", {})
                aid = str(ath.get("id", ""))
                nombre = ath.get("displayName", "")
                pos = ath.get("position", {}).get("abbreviation", "")
                vals = ath_row.get("stats", [])
                if not aid or not nombre or not vals:
                    continue

                stats_parsed = {}
                for idx, lbl in enumerate(labels):
                    if idx >= len(vals):
                        break
                    raw_v = str(vals[idx])
                    if lbl in ("MIN", "TOI"):
                        stats_parsed[lbl] = raw_v
                    else:
                        num = _parse_stat_token(raw_v)
                        if lbl in ("3PT", "3PM"):
                            stats_parsed["3PM"] = num
                        elif league == "nfl" and lbl == "YDS":
                            if "pass" in cat_name:
                                stats_parsed["PASS_YDS"] = num
                            elif "rush" in cat_name:
                                stats_parsed["RUSH_YDS"] = num
                            elif "receiv" in cat_name:
                                stats_parsed["REC_YDS"] = num
                        else:
                            stats_parsed[lbl] = num

                entry = cache_logs.setdefault(aid, {
                    "nombre": nombre,
                    "posicion": pos,
                    "equipo": eq_abbr,
                    "deporte": league,
                    "logs": [],
                })
                entry["equipo"] = eq_abbr
                if pos:
                    entry["posicion"] = pos

                existente = next((g for g in entry["logs"] if str(g.get("event_id")) == eid), None)
                if existente:
                    existente["stats"].update(stats_parsed)
                else:
                    entry["logs"].append({
                        "event_id": eid,
                        "fecha": fecha_iso[:10],
                        "rival": rival_abbr,
                        "local": es_local,
                        "stats": stats_parsed,
                    })
                    entry["logs"].sort(key=lambda x: x.get("fecha", ""), reverse=True)
                    entry["logs"] = entry["logs"][:30]


def _analizar_last_five(l5_block: dict, team_abbr: str, hoy_mst: str, deporte: str) -> dict:
    events = l5_block.get("events", [])
    gf_list = []
    ga_list = []
    wins = 0
    es_b2b = False
    tres_en_cuatro = False
    dias_descanso = 2
    ultimos_eids = []

    dt_hoy = datetime.strptime(hoy_mst, "%Y%m%d").replace(tzinfo=TZ_HERMOSILLO)
    juegos_ultimos_4_dias = 0

    for idx, ev in enumerate(events[:8]):
        eid = str(ev.get("id", ""))
        if eid:
            ultimos_eids.append(eid)

        gdate = ev.get("gameDate", "")
        if gdate:
            try:
                dt_g = datetime.fromisoformat(gdate.replace("Z", "+00:00")).astimezone(TZ_HERMOSILLO)
                diff_dias = (dt_hoy.date() - dt_g.date()).days
                if idx == 0 and diff_dias >= 1:
                    dias_descanso = diff_dias - 1
                    if diff_dias == 1:
                        es_b2b = True
                if 1 <= diff_dias <= 3:
                    juegos_ultimos_4_dias += 1
            except Exception:
                pass

        home_abbr = ev.get("homeTeam", {}).get("abbreviation", "").upper()
        home_score = float(ev.get("homeTeamScore", 0) or 0)
        away_score = float(ev.get("awayTeamScore", 0) or 0)

        if home_score == 0 and away_score == 0:
            continue

        if home_abbr == team_abbr:
            gf, ga = home_score, away_score
        else:
            gf, ga = away_score, home_score

        gf_list.append(gf)
        ga_list.append(ga)
        if gf > ga:
            wins += 1

    if juegos_ultimos_4_dias >= 2:
        tres_en_cuatro = True

    total_j = len(gf_list)
    if total_j > 0:
        gf_prom = round(sum(gf_list) / total_j, 2)
        ga_prom = round(sum(ga_list) / total_j, 2)
        racha = f"{wins}-{total_j - wins}"
        win_pct = round(wins / total_j, 2)
    else:
        gf_prom = 113.5 if deporte == "nba" else (3.0 if deporte == "nhl" else 22.0)
        ga_prom = 113.5 if deporte == "nba" else (3.0 if deporte == "nhl" else 22.0)
        racha = "N/D"
        win_pct = 0.5

    return {
        "gf_l5": gf_prom,
        "ga_l5": ga_prom,
        "racha_l5": racha,
        "win_pct_l5": win_pct,
        "es_b2b": es_b2b,
        "tres_en_cuatro": tres_en_cuatro,
        "dias_descanso": dias_descanso,
        "ultimos_eids": ultimos_eids,
    }


def _obtener_momios_reales() -> tuple[dict, dict]:
    """
    Consulta The Odds API si ODDS_API_KEY está configurada en GitHub Secrets.
    Retorna (props_map, juegos_odds_map). Nunca inventa cuotas si no hay respuesta.
    """
    api_key = os.environ.get("ODDS_API_KEY", "").strip()
    cache = _cargar_json(CACHE_PROPS_PATH, {})
    if not api_key:
        return (
            cache.get("props", {}) if isinstance(cache, dict) else {},
            cache.get("juegos", {}) if isinstance(cache, dict) else {},
        )

    ahora_ts = time.time()
    if cache.get("_ts") and (ahora_ts - cache["_ts"]) < 1800 and cache.get("props"):
        return cache.get("props", {}), cache.get("juegos", {})

    props_map = {}
    juegos_map = {}
    sport_keys = {
        "nba": ("basketball_nba", "player_points,player_rebounds,player_assists,player_points_rebounds_assists,player_threes"),
        "nhl": ("icehockey_nhl", "player_shots_on_goal,player_points,player_goals,player_assists"),
        "nfl": ("americanfootball_nfl", "player_pass_yds,player_rush_yds,player_reception_yds,player_receptions"),
    }
    market_alias = {
        "player_points": "puntos",
        "player_rebounds": "rebotes",
        "player_assists": "asistencias",
        "player_points_rebounds_assists": "pra",
        "player_threes": "triples",
        "player_shots_on_goal": "tiros",
        "player_goals": "goles",
        "player_pass_yds": "yardas_pase",
        "player_rush_yds": "yardas_tierra",
        "player_reception_yds": "yardas_rec",
        "player_receptions": "recepciones",
    }

    for _, (skey, markets_str) in sport_keys.items():
        eventos = _get_json(f"https://api.the-odds-api.com/v4/sports/{skey}/events?apiKey={api_key}")
        if not isinstance(eventos, list):
            continue
        for ev in eventos[:8]:
            eid = ev.get("id")
            if not eid:
                continue
            pdata = _get_json(
                f"https://api.the-odds-api.com/v4/sports/{skey}/events/{eid}/odds"
                f"?apiKey={api_key}&regions=us&markets={markets_str}&oddsFormat=american"
            )
            time.sleep(0.25)
            for bk in pdata.get("bookmakers", [])[:2]:
                bk_title = bk.get("title", "The Odds API")
                for mkt in bk.get("markets", []):
                    slug = market_alias.get(mkt.get("key"))
                    if not slug:
                        continue
                    for out in mkt.get("outcomes", []):
                        jug = (out.get("description") or "").lower().strip()
                        lado = (out.get("name") or "").lower()
                        punto = out.get("point")
                        precio = out.get("price", -110)
                        if not jug or punto is None:
                            continue
                        clave = f"{jug}|{slug}"
                        entry = props_map.setdefault(
                            clave,
                            {"linea": float(punto), "momio_over": -110, "momio_under": -110, "casa": bk_title},
                        )
                        if lado == "over":
                            entry["linea"] = float(punto)
                            entry["momio_over"] = int(precio)
                        elif lado == "under":
                            entry["momio_under"] = int(precio)

    if props_map:
        _guardar_json(CACHE_PROPS_PATH, {"_ts": ahora_ts, "props": props_map, "juegos": juegos_map})
        return props_map, juegos_map
    return (
        cache.get("props", {}) if isinstance(cache, dict) else {},
        cache.get("juegos", {}) if isinstance(cache, dict) else {},
    )


def ejecutar_actualizacion() -> None:
    ayer, hoy, manana, actualizado_mst = _fechas_hermosillo()
    cache_logs = _cargar_json(CACHE_LOGS_PATH, {})
    lineas_props, _ = _obtener_momios_reales()

    partidos_todos = []
    eventos_boxscore_descargados = set()

    for league, (sport, liga_espn) in LIGAS.items():
        eventos_vistos = set()

        for fecha_q in (hoy, manana):
            sb = _get_json(f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{liga_espn}/scoreboard?dates={fecha_q}")

            for ev in sb.get("events", []):
                eid = str(ev.get("id", ""))
                if not eid or eid in eventos_vistos:
                    continue

                fecha_utc_str = ev.get("date", "")
                try:
                    dt_utc = datetime.fromisoformat(fecha_utc_str.replace("Z", "+00:00"))
                    dt_mst = dt_utc.astimezone(TZ_HERMOSILLO)
                    if dt_mst.strftime("%Y%m%d") != hoy:
                        continue
                    hora_mst = dt_mst.strftime("%I:%M %p MST")
                except Exception:
                    hora_mst = "Hoy MST"

                eventos_vistos.add(eid)
                comp = (ev.get("competitions") or [{}])[0]
                competitors = comp.get("competitors", [])
                if len(competitors) < 2:
                    continue

                home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
                away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

                venue = comp.get("venue", {})
                sede_str = f"{venue.get('fullName', 'Arena Oficial')}, {venue.get('address', {}).get('city', '')}".strip(", ")

                summary = _get_json(f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{liga_espn}/summary?event={eid}")
                time.sleep(0.15)

                pickcenter = summary.get("pickcenter", [])
                odds_source = pickcenter[0] if pickcenter else ((comp.get("odds") or [{}])[0])
                linea_total = odds_source.get("overUnder")
                spread_txt = odds_source.get("details", "")
                spread_loc_num = odds_source.get("spread")
                ml_loc = _fmt_ml(odds_source.get("homeTeamOdds", {}).get("moneyLine"))
                ml_vis = _fmt_ml(odds_source.get("awayTeamOdds", {}).get("moneyLine"))
                over_odds = _fmt_ml(odds_source.get("overOdds"))
                under_odds = _fmt_ml(odds_source.get("underOdds"))

                predictor = summary.get("predictor", {})
                bpi_loc = predictor.get("homeTeam", {}).get("gameProjection")

                l5_por_abbr = {}
                for l5_item in summary.get("lastFiveGames", []):
                    t_abbr = l5_item.get("team", {}).get("abbreviation", "").upper()
                    if t_abbr:
                        l5_por_abbr[t_abbr] = l5_item

                injuries_por_abbr = {}
                notas_lesiones = []
                for inj_team in summary.get("injuries", []):
                    t_abbr = inj_team.get("team", {}).get("abbreviation", "").upper()
                    outs, gtds = [], []
                    for item in inj_team.get("injuries", []):
                        aname = item.get("athlete", {}).get("displayName", "")
                        status = (item.get("status") or "").upper()
                        detalle = item.get("details", {}).get("type", "") or item.get("shortComment", "")
                        if not aname:
                            continue
                        if any(k in status for k in ("OUT", "DOUBTFUL", "IR", "SUSP")):
                            outs.append(aname)
                            if detalle and len(notas_lesiones) < 4:
                                notas_lesiones.append(f"{aname} ({t_abbr} - {status}): {detalle}")
                        elif any(k in status for k in ("QUESTIONABLE", "DAY-TO-DAY", "GTD")):
                            gtds.append(aname)
                    injuries_por_abbr[t_abbr] = (outs, gtds)

                titulares_espn = [
                    art.get("headline", "")
                    for art in summary.get("news", {}).get("articles", [])[:2]
                    if art.get("headline")
                ]
                h2h_resumen = ""
                ss = summary.get("seasonseries", [])
                if ss and isinstance(ss, list):
                    h2h_resumen = ss[0].get("summary", "")

                ats_por_abbr = {}
                for ats_item in summary.get("againstTheSpread", []):
                    t_abbr = ats_item.get("team", {}).get("abbreviation", "").upper()
                    recs = ats_item.get("records", [])
                    if t_abbr and recs:
                        ats_por_abbr[t_abbr] = recs[0].get("summary", "")

                info_lados = {}
                for tag, cobj, ml_val in (("local", home_c, ml_loc), ("visita", away_c, ml_vis)):
                    t = cobj.get("team", {})
                    tid = str(t.get("id", ""))
                    abbr = t.get("abbreviation", "EQ").upper()
                    nombre_eq = t.get("displayName", abbr)

                    records = cobj.get("records", [])
                    record_str = records[0].get("summary", "0-0") if records else "0-0"
                    rec_loc = next((r.get("summary", "") for r in records if r.get("type") == "home"), "")
                    rec_vis = next((r.get("summary", "") for r in records if r.get("type") == "road"), "")

                    l5_stats = _analizar_last_five(l5_por_abbr.get(abbr, {}), abbr, hoy, league)
                    outs, gtds = injuries_por_abbr.get(abbr, ([], []))

                    for past_eid in l5_stats["ultimos_eids"][:6]:
                        if past_eid and past_eid not in eventos_boxscore_descargados:
                            past_sum = _get_json(
                                f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{liga_espn}/summary?event={past_eid}"
                            )
                            time.sleep(0.12)
                            past_date = (
                                past_sum.get("header", {})
                                .get("competitions", [{}])[0]
                                .get("date", hoy)
                            )
                            _extraer_boxscore_a_cache(
                                past_sum, league, past_date, cache_logs, eventos_boxscore_descargados
                            )

                    info_lados[tag] = {
                        "id": tid,
                        "abbr": abbr,
                        "nombre": nombre_eq,
                        "record": record_str,
                        "record_local": rec_loc,
                        "record_visita": rec_vis,
                        "moneyline": ml_val,
                        "ats_record": ats_por_abbr.get(abbr, ""),
                        "es_b2b": l5_stats["es_b2b"],
                        "tres_en_cuatro": l5_stats["tres_en_cuatro"],
                        "dias_descanso": l5_stats["dias_descanso"],
                        "gf_l5": l5_stats["gf_l5"],
                        "ga_l5": l5_stats["ga_l5"],
                        "racha_l5": l5_stats["racha_l5"],
                        "win_pct_l5": l5_stats["win_pct_l5"],
                        "lesionados_out": outs,
                        "lesionados_gtd": gtds,
                    }

                clima_txt = ""
                gi = summary.get("gameInfo", {})
                if gi.get("weather"):
                    w = gi["weather"]
                    clima_txt = f"{w.get('displayValue', '')} ({w.get('temperature', '')}°F)".strip()

                partido_obj = {
                    "id": eid,
                    "deporte": league,
                    "hora_mst": hora_mst,
                    "hora_consulta_mst": actualizado_mst,
                    "sede": sede_str,
                    "estado": ev.get("status", {}).get("type", {}).get("shortDetail", "Programado"),
                    "spread_mercado": spread_txt,
                    "spread_local_num": spread_loc_num,
                    "linea_total": linea_total,
                    "over_odds": over_odds,
                    "under_odds": under_odds,
                    "bpi_prob_local": bpi_loc,
                    "titulares_espn": titulares_espn,
                    "h2h_resumen": h2h_resumen,
                    "notas_lesiones": notas_lesiones,
                    "clima": clima_txt or "Estadio techado / condiciones estables",
                    "local": info_lados["local"],
                    "visita": info_lados["visita"],
                }
                partido_obj["analisis"] = simular_y_analizar_partido(partido_obj)
                partidos_todos.append(partido_obj)

    _guardar_json(CACHE_LOGS_PATH, cache_logs)

    fichas_jugadores, tablas_props, fichas_individuales, clasificacion_final = procesar_jugadores_y_picks(
        cache_logs, partidos_todos, lineas_props, actualizado_mst
    )

    salida_final = {
        "actualizado_mst": actualizado_mst,
        "fuentes": "ESPN Official API (Scoreboard, Summary, Boxscores, Injuries) + The Odds API (si configurada)",
        "banca_referencia": {
            "unidades_totales": 100,
            "metodo_staking": "Kelly Fraccionado (1/4 Kelly, tope 2.5u-3.0u por jugada)",
            "regla_control": "Sin apuestas garantizadas. Si incertidumbre > ventaja o falta cuota verificada, se descarta.",
        },
        "resumen": {
            "total_partidos": len(partidos_todos),
            "total_jugadores": len(fichas_jugadores),
            "nba": sum(1 for p in partidos_todos if p["deporte"] == "nba"),
            "nhl": sum(1 for p in partidos_todos if p["deporte"] == "nhl"),
            "nfl": sum(1 for p in partidos_todos if p["deporte"] == "nfl"),
        },
        "partidos": partidos_todos,
        "tablas_props": tablas_props,
        "fichas_individuales": fichas_individuales,
        "clasificacion_final": clasificacion_final,
        "jugadores_fichas": fichas_jugadores,
    }

    _guardar_json("data.json", salida_final)
    _guardar_json(os.path.join("sitio", "data.json"), salida_final)
    print(f"PropLab actualizado: {len(partidos_todos)} partidos, {len(fichas_jugadores)} jugadores.")


if __name__ == "__main__":
    ejecutar_actualizacion()
