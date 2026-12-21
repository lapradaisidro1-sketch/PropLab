import json
import os
import time
import unicodedata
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


def _norm_name(s: str) -> str:
    txt = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii")
    return txt.lower().replace(".", "").replace("'", "").replace("-", " ").strip()


def _get_json(url: str, timeout: int = 12, headers: dict | None = None) -> dict | list:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (PropLab Quantitative Engine; +https://github.com)", **(headers or {})},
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
    if not isinstance(summary_data, dict):
        return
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
    Lee PROPLINE_API_KEY (o ODDS_API_KEY) desde GitHub Secrets para descargar
    momios reales de partidos (h2h, spreads, totals) y de player props.
    """
    pl_key = os.environ.get("PROPLINE_API_KEY", "").strip()
    oa_key = (os.environ.get("THE_ODDS_API_KEY", "") or os.environ.get("ODDS_API_KEY", "")).strip()
    proveedores = []
    if oa_key:
        proveedores.append(("https://api.the-odds-api.com/v4/sports", f"apiKey={oa_key}&", {}))
    if pl_key:
        proveedores.append(("https://api.prop-line.com/v1/sports", "", {"X-API-Key": pl_key}))
    api_key = oa_key or pl_key
    cache = _cargar_json(CACHE_PROPS_PATH, {})
    if time.time() - cache.get("_ts", 0) > 3 * 3600:
        cache = {}
    if not api_key:
        return (
            cache.get("props", {}) if isinstance(cache, dict) else {},
            cache.get("juegos", {}) if isinstance(cache, dict) else {},
        )

    ahora_ts = time.time()
    if cache.get("_ts") and (ahora_ts - cache["_ts"]) < 1500 and (cache.get("props") or cache.get("juegos")):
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
        # 1. Momios principales de cada partido (Moneyline, Spread, Total)
        for base, q, hdr in proveedores:
            odds_juegos = _get_json(f"{base}/{skey}/odds?{q}regions=us&markets=h2h,spreads,totals&oddsFormat=american", headers=hdr)
            if isinstance(odds_juegos, list) and odds_juegos:
                break
        else:
            print(f"AVISO: sin momios para {skey} (revisa clave o cuota de la API)")
            continue
        if not isinstance(odds_juegos, list):
            continue

        for ev in odds_juegos[:12]:
            eid = ev.get("id")
            home_n = _norm_name(ev.get("home_team", ""))
            away_n = _norm_name(ev.get("away_team", ""))
            if not eid or not home_n or not away_n:
                continue

            j_entry = {
                "ml_loc": "",
                "ml_vis": "",
                "spread_loc_num": None,
                "linea_total": None,
                "over_odds": "",
                "under_odds": "",
            }
            for bk in ev.get("bookmakers", [])[:2]:
                for mkt in bk.get("markets", []):
                    mkey = mkt.get("key")
                    for out in mkt.get("outcomes", []):
                        oname = _norm_name(out.get("name", ""))
                        price = out.get("price")
                        point = out.get("point")
                        if mkey == "h2h":
                            if oname == home_n and not j_entry["ml_loc"]:
                                j_entry["ml_loc"] = _fmt_ml(price)
                            elif oname == away_n and not j_entry["ml_vis"]:
                                j_entry["ml_vis"] = _fmt_ml(price)
                        elif mkey == "spreads" and oname == home_n and point is not None and j_entry["spread_loc_num"] is None:
                            j_entry["spread_loc_num"] = float(point)
                        elif mkey == "totals":
                            if oname == "over" and point is not None and j_entry["linea_total"] is None:
                                j_entry["linea_total"] = float(point)
                                j_entry["over_odds"] = _fmt_ml(price)
                            elif oname == "under" and not j_entry["under_odds"]:
                                j_entry["under_odds"] = _fmt_ml(price)

            juegos_map[f"{away_n}|{home_n}"] = j_entry

            # 2. Momios de Player Props del partido
            pdata = _get_json(f"{base}/{skey}/events/{eid}/odds?{q}regions=us&markets={markets_str}&oddsFormat=american", headers=hdr)
            time.sleep(0.2)
            if not isinstance(pdata, dict):
                continue
            for bk in pdata.get("bookmakers", [])[:2]:
                bk_title = bk.get("title", "Sportsbook US")
                for mkt in bk.get("markets", []):
                    slug = market_alias.get(mkt.get("key"))
                    if not slug:
                        continue
                    for out in mkt.get("outcomes", []):
                        jug = _norm_name(out.get("description", ""))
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

    if props_map or juegos_map:
        _guardar_json(CACHE_PROPS_PATH, {"_ts": ahora_ts, "props": props_map, "juegos": juegos_map})
        return props_map, juegos_map
    return (
        cache.get("props", {}) if isinstance(cache, dict) else {},
        cache.get("juegos", {}) if isinstance(cache, dict) else {},
    )


def ejecutar_actualizacion() -> None:
    ayer, hoy, manana, actualizado_mst = _fechas_hermosillo()
    cache_logs = _cargar_json(CACHE_LOGS_PATH, {})
    lineas_props, juegos_odds_map = _obtener_momios_reales()

    partidos_todos = []
    eventos_boxscore_descargados = set()

    for league, (sport, liga_espn) in LIGAS.items():
        eventos_vistos = set()

        for fecha_q in (hoy, manana):
            sb = _get_json(f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{liga_espn}/scoreboard?dates={fecha_q}")
            if not isinstance(sb, dict):
                continue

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

                home_abbr = home_c.get("team", {}).get("abbreviation", "LOC").upper()
                away_abbr = away_c.get("team", {}).get("abbreviation", "VIS").upper()
                home_disp = home_c.get("team", {}).get("displayName", home_abbr)
                away_disp = away_c.get("team", {}).get("displayName", away_abbr)

                venue = comp.get("venue", {})
                sede_str = f"{venue.get('fullName', 'Arena Oficial')}, {venue.get('address', {}).get('city', '')}".strip(", ")

                summary = _get_json(f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{liga_espn}/summary?event={eid}")
                if not isinstance(summary, dict):
                    summary = {}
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

                # Completar/actualizar momios del partido desde PROPLINE_API_KEY
                j_api = juegos_odds_map.get(f"{_norm_name(away_disp)}|{_norm_name(home_disp)}", {})
                if j_api:
                    if j_api.get("ml_loc"):
                        ml_loc = j_api["ml_loc"]
                    if j_api.get("ml_vis"):
                        ml_vis = j_api["ml_vis"]
                    if j_api.get("linea_total") is not None:
                        linea_total = j_api["linea_total"]
                    if j_api.get("over_odds"):
                        over_odds = j_api["over_odds"]
                    if j_api.get("under_odds"):
                        under_odds = j_api["under_odds"]
                    if j_api.get("spread_loc_num") is not None:
                        sp_n = float(j_api["spread_loc_num"])
                        spread_loc_num = sp_n
                        if sp_n < 0:
                            spread_txt = f"{home_abbr} {sp_n}"
                        elif sp_n > 0:
                            spread_txt = f"{away_abbr} -{sp_n}"
                        else:
                            spread_txt = "PK (0)"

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
                                if isinstance(past_sum, dict)
                                else hoy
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
        "fuentes": "ESPN Official API + PROPLINE_API_KEY (Cuotas y Player Props en vivo)",
        "momios_ts": _cargar_json(CACHE_PROPS_PATH, {}).get("_ts", 0) if lineas_props else 0,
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
    print(f"PropLab actualizado: {len(partidos_todos)} partidos, {len(fichas_jugadores)} jugadores, {len(lineas_props)} props con momio.")


if __name__ == "__main__":
    ejecutar_actualizacion()
