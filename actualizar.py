#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab Quant Engine · Paso 1: Ingesta Completa MST (Hermosillo, UTC-7)
- Descarga cartelera real de HOY en MST para NBA, NHL y NFL.
- Extrae lesiones oficiales, Pickcenter (spread, total, moneylines) y box scores.
- Descarga el roster activo completo con posiciones, estadísticas reales de temporada
  y promedios por partido de cada jugador para todos los equipos en cartelera.
- Descarga cuotas y líneas reales de Player Props (PropLine API, The Odds API v4, ESPN Core).
"""

import json
import os
import concurrent.futures
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    TZ_MST = ZoneInfo("America/Hermosillo")
except Exception:
    TZ_MST = timezone(timedelta(hours=-7))

SITIO_DIR = "sitio"
DATA_PATH = os.path.join(SITIO_DIR, "data.json")
EQUIPOS_PATH = os.path.join(SITIO_DIR, "equipos.json")
CACHE_ODDS_PATH = os.path.join(SITIO_DIR, ".cache_odds_us.json")

PROPLINE_API_KEY = os.environ.get("PROPLINE_API_KEY", "").strip()
THE_ODDS_API_KEY = os.environ.get("THE_ODDS_API_KEY", "").strip()

BROWSER_UA = (
    "Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)

LIGAS_CONFIG = {
    "NBA": {
        "espn_sport": "basketball",
        "espn_league": "nba",
        "odds_sport": "basketball_nba",
        "markets": "player_points,player_rebounds,player_assists,player_threes,player_points_rebounds_assists",
        "pace_base": 99.6,
    },
    "NHL": {
        "espn_sport": "hockey",
        "espn_league": "nhl",
        "odds_sport": "icehockey_nhl",
        "markets": "player_points,player_shots_on_goal,player_goals,player_assists",
        "pace_base": 61.2,
    },
    "NFL": {
        "espn_sport": "football",
        "espn_league": "nfl",
        "odds_sport": "americanfootball_nfl",
        "markets": "player_pass_yds,player_rush_yds,player_reception_yds,player_receptions",
        "pace_base": 64.0,
    },
}

MARKET_LABELS = {
    "player_points": "Puntos",
    "points": "Puntos",
    "total_points": "Puntos",
    "pts": "Puntos",
    "player_rebounds": "Rebotes",
    "rebounds": "Rebotes",
    "total_rebounds": "Rebotes",
    "reb": "Rebotes",
    "player_assists": "Asistencias",
    "assists": "Asistencias",
    "total_assists": "Asistencias",
    "ast": "Asistencias",
    "player_threes": "Triples",
    "threes": "Triples",
    "three_point_field_goals": "Triples",
    "3pm": "Triples",
    "player_points_rebounds_assists": "PRA (Pts+Reb+Ast)",
    "points_rebounds_assists": "PRA (Pts+Reb+Ast)",
    "pra": "PRA (Pts+Reb+Ast)",
    "player_shots_on_goal": "Tiros a Puerta",
    "shots_on_goal": "Tiros a Puerta",
    "shots": "Tiros a Puerta",
    "sog": "Tiros a Puerta",
    "player_goals": "Goles",
    "goals": "Goles",
    "player_pass_yds": "Yardas Pase",
    "passing_yards": "Yardas Pase",
    "player_rush_yds": "Yardas Acarreo",
    "rushing_yards": "Yardas Acarreo",
    "player_reception_yds": "Yardas Recepción",
    "receiving_yards": "Yardas Recepción",
    "player_receptions": "Recepciones",
    "receptions": "Recepciones",
}


def norm_text(txt):
    if not txt:
        return ""
    s = unicodedata.normalize("NFKD", str(txt)).encode("ascii", "ignore").decode("ascii")
    s = s.lower().strip()
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s)
    s = re.sub(r"[^a-z0-9\s]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def http_get_json(url, headers=None, timeout=14):
    req_headers = {
        "User-Agent": BROWSER_UA,
        "Accept": "application/json, text/plain, */*",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return 0, None


def parse_utc_to_mst(iso_str):
    if not iso_str:
        return None
    try:
        clean = str(iso_str).replace("Z", "+00:00")
        dt_utc = datetime.fromisoformat(clean)
        if dt_utc.tzinfo is None:
            dt_utc = dt_utc.replace(tzinfo=timezone.utc)
        return dt_utc.astimezone(TZ_MST)
    except Exception:
        return None


def cargar_cache_odds(fecha_iso):
    if not os.path.exists(CACHE_ODDS_PATH):
        return {}
    try:
        with open(CACHE_ODDS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("fecha") == fecha_iso:
            return data.get("props_map", {})
    except Exception:
        pass
    return {}


def guardar_cache_odds(fecha_iso, props_map):
    os.makedirs(SITIO_DIR, exist_ok=True)
    try:
        with open(CACHE_ODDS_PATH, "w", encoding="utf-8") as f:
            json.dump({"fecha": fecha_iso, "props_map": props_map}, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def parse_american_odds(val, default=-110):
    if val is None or val == "":
        return default
    try:
        s = str(val).strip().upper()
        if s in ("EVEN", "EV", "PK"):
            return 100
        num = int(round(float(s.replace("+", ""))))
        return num if num != 0 else default
    except Exception:
        return default


def registrar_prop_en_mapa(props_map, liga, jugador, mercado_raw, linea, momio_over, momio_under, bookmaker="Sportsbook", evento=None):
    j_key = norm_text(jugador)
    if not j_key:
        return
    m_norm_in = norm_text(mercado_raw).replace(" ", "_")
    m_clean = MARKET_LABELS.get(m_norm_in, str(mercado_raw).strip())
    m_key = norm_text(m_clean)

    try:
        linea_f = float(linea)
    except Exception:
        return
    if linea_f <= 0:
        return

    tiene_momio_real = momio_over not in (None, "") or momio_under not in (None, "")
    mo = parse_american_odds(momio_over, -110)
    mu = parse_american_odds(momio_under, -110)

    key = f"{liga}|{j_key}|{m_key}"
    existente = props_map.get(key)
    if existente:
        tiene_real_prev = bool(existente.get("es_momio_real"))
        tiene_real_nuevo = bool(tiene_momio_real)
        if tiene_real_prev and not tiene_real_nuevo:
            return

    props_map[key] = {
        "liga": liga,
        "jugador": str(jugador).strip(),
        "mercado": m_clean,
        "linea": round(linea_f, 2),
        "momio_over": mo,
        "momio_under": mu,
        "bookmaker": bookmaker or "Sportsbook",
        "es_momio_real": tiene_momio_real,
        "evento": evento or (existente.get("evento") if existente else None),
    }


def descargar_odds_propline(fecha_iso, props_map):
    if not PROPLINE_API_KEY:
        return 0
    agregados = 0
    endpoints = [
        f"https://api.prop-line.com/v1/props?date={fecha_iso}",
        f"https://prop-line.com/api/v1/props?date={fecha_iso}",
    ]
    headers_list = [
        {"Authorization": f"Bearer {PROPLINE_API_KEY}"},
        {"X-API-Key": PROPLINE_API_KEY},
    ]
    for url in endpoints:
        for hdr in headers_list:
            status, payload = http_get_json(url, headers=hdr, timeout=12)
            if status == 200 and payload:
                items = payload if isinstance(payload, list) else (payload.get("data") or payload.get("props") or [])
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    liga = str(it.get("league") or it.get("liga") or "NBA").upper()
                    if liga not in LIGAS_CONFIG:
                        continue
                    jug = it.get("player") or it.get("player_name") or it.get("jugador") or ""
                    merc = it.get("market") or it.get("stat") or it.get("mercado") or ""
                    linea = it.get("line") or it.get("linea") or 0
                    mo = it.get("over_odds") or it.get("momio_over") or it.get("odds_over") or it.get("odds")
                    mu = it.get("under_odds") or it.get("momio_under") or it.get("odds_under") or -110
                    bk = it.get("bookmaker") or it.get("sportsbook") or "PropLine"
                    if jug and merc and linea:
                        antes = len(props_map)
                        registrar_prop_en_mapa(
                            props_map, liga, jug, merc, linea, mo, mu, bk,
                            {"partido": it.get("matchup") or it.get("event_name") or "Partido por confirmar",
                             "local": it.get("home_team", ""), "visitante": it.get("away_team", ""),
                             "event_id": it.get("event_id", "")}
                        )
                        if len(props_map) > antes:
                            agregados += 1
                if agregados > 0:
                    print(f"[ODDS] PropLine API activa: {agregados} props descargados.")
                    return agregados
    return 0


def descargar_odds_theoddsapi(fecha_iso, ligas_activas, props_map, game_odds_map):
    if not THE_ODDS_API_KEY:
        return 0
    agregados = 0
    for liga in ligas_activas:
        cfg = LIGAS_CONFIG[liga]
        sport_key = cfg["odds_sport"]

        url_main = (
            f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds"
            f"?apiKey={urllib.parse.quote(THE_ODDS_API_KEY)}&regions=us&markets=h2h,spreads,totals&oddsFormat=american"
        )
        st_m, main_events = http_get_json(url_main, timeout=12)
        if st_m in (401, 403, 429):
            print(f"[ODDS][AVISO] The Odds API ({liga}) respondió HTTP {st_m}.")
            continue
        if st_m != 200 or not isinstance(main_events, list):
            continue

        eventos_hoy = []
        for ev in main_events:
            dt_mst = parse_utc_to_mst(ev.get("commence_time", ""))
            if dt_mst and dt_mst.strftime("%Y-%m-%d") == fecha_iso:
                eventos_hoy.append(ev)
                home_k = norm_text(ev.get("home_team", ""))
                bks = ev.get("bookmakers") or []
                if bks:
                    bk0 = bks[0]
                    g_info = {"bookmaker": bk0.get("title", "Sportsbook")}
                    for m in bk0.get("markets") or []:
                        mk = m.get("key")
                        outs = m.get("outcomes") or []
                        if mk == "totals" and outs:
                            g_info["total"] = outs[0].get("point")
                        elif mk == "spreads" and outs:
                            for o in outs:
                                if norm_text(o.get("name")) == home_k:
                                    g_info["spread_home"] = o.get("point")
                        elif mk == "h2h" and outs:
                            for o in outs:
                                if norm_text(o.get("name")) == home_k:
                                    g_info["ml_home"] = o.get("price")
                                else:
                                    g_info["ml_away"] = o.get("price")
                    game_odds_map[f"{liga}|{home_k}"] = g_info

        for ev in eventos_hoy:
            ev_id = ev.get("id")
            if not ev_id:
                continue
            url_props = (
                f"https://api.the-odds-api.com/v4/sports/{sport_key}/events/{ev_id}/odds"
                f"?apiKey={urllib.parse.quote(THE_ODDS_API_KEY)}&regions=us&markets={cfg['markets']}&oddsFormat=american"
            )
            st_p, odds_data = http_get_json(url_props, timeout=12)
            if st_p != 200 or not isinstance(odds_data, dict):
                continue

            for bk in odds_data.get("bookmakers") or []:
                bk_name = bk.get("title") or bk.get("key") or "USBook"
                for mkt in bk.get("markets") or []:
                    mkt_key = mkt.get("key") or ""
                    agrupado = {}
                    for out in mkt.get("outcomes") or []:
                        player_name = out.get("description") or out.get("participant") or ""
                        side = str(out.get("name") or "").upper()
                        point = out.get("point")
                        price = out.get("price")
                        if not player_name or point is None:
                            continue
                        slot = agrupado.setdefault(player_name, {"linea": point, "over": None, "under": None})
                        slot["linea"] = point
                        if side == "OVER":
                            slot["over"] = price
                        elif side == "UNDER":
                            slot["under"] = price

                    for player_name, vals in agrupado.items():
                        antes = len(props_map)
                        registrar_prop_en_mapa(
                            props_map,
                            liga,
                            player_name,
                            mkt_key,
                            vals["linea"],
                            vals["over"],
                            vals["under"],
                            bk_name,
                            {"partido": f'{ev.get("away_team", "")} @ {ev.get("home_team", "")}',
                             "local": ev.get("home_team", ""), "visitante": ev.get("away_team", ""),
                             "event_id": ev_id},
                        )
                        if len(props_map) > antes:
                            agregados += 1

    if agregados > 0:
        print(f"[ODDS] The Odds API descargó {agregados} player props con momios reales.")
    return agregados


def descargar_props_espn_core(liga, cfg, game_id, props_map, evento=None):
    url = (
        f"https://sports.core.api.espn.com/v2/sports/{cfg['espn_sport']}/leagues/{cfg['espn_league']}"
        f"/events/{game_id}/competitions/{game_id}/props?limit=150"
    )
    status, data = http_get_json(url, timeout=10)
    if status != 200 or not isinstance(data, dict):
        return 0

    agregados = 0
    for item in data.get("items") or []:
        if not isinstance(item, dict):
            continue
        if "$ref" in item and len(item) == 1:
            st_i, sub = http_get_json(item["$ref"].replace("http://", "https://"), timeout=8)
            if st_i == 200 and isinstance(sub, dict):
                item = sub
            else:
                continue

        ath_obj = item.get("athlete") or {}
        jugador = ath_obj.get("displayName") or ath_obj.get("fullName") or ""
        if not jugador and "$ref" in ath_obj:
            st_a, ath_data = http_get_json(ath_obj["$ref"].replace("http://", "https://"), timeout=6)
            if st_a == 200 and isinstance(ath_data, dict):
                jugador = ath_data.get("displayName") or ""

        tipo_obj = item.get("type") or {}
        mercado = tipo_obj.get("name") or tipo_obj.get("text") or item.get("name") or ""
        prov_obj = item.get("provider") or {}
        bookmaker = prov_obj.get("name") or "ESPN BET"

        current = item.get("current") or item
        linea = (
            (current.get("total") or {}).get("alternateDisplayValue")
            or (current.get("total") or {}).get("value")
            or item.get("line")
            or item.get("overUnder")
        )
        mo = (
            (current.get("over") or {}).get("american")
            or (current.get("over") or {}).get("odds")
            or item.get("overOdds")
        )
        mu = (
            (current.get("under") or {}).get("american")
            or (current.get("under") or {}).get("odds")
            or item.get("underOdds")
        )

        if jugador and mercado and linea:
            antes = len(props_map)
            registrar_prop_en_mapa(props_map, liga, jugador, mercado, linea, mo, mu, bookmaker, evento)
            if len(props_map) > antes:
                agregados += 1

    return agregados


def extraer_stats_equipo_espn(liga, cfg, team_id):
    """Descarga promedios reales de temporada por jugador desde el endpoint de estadísticas del equipo en ESPN."""
    if not team_id:
        return {}
    url = (
        f"https://site.api.espn.com/apis/site/v2/sports/"
        f"{cfg['espn_sport']}/{cfg['espn_league']}/teams/{team_id}/statistics"
    )
    st, data = http_get_json(url, timeout=10)
    stats_por_jugador = {}
    if st != 200 or not isinstance(data, dict):
        return stats_por_jugador

    # Buscar bloques de líderes/jugadores en results
    results = data.get("results") or {}
    for block in results.get("stats", {}).get("categories", []) if isinstance(results.get("stats"), dict) else []:
        cat_name = str(block.get("name") or "").lower()
        for ldr in block.get("leaders") or []:
            ath = (ldr.get("athlete") or {}).get("displayName")
            val = ldr.get("value")
            if ath and val is not None:
                try:
                    stats_por_jugador.setdefault(norm_text(ath), {})[cat_name] = float(val)
                except Exception:
                    pass
    return stats_por_jugador



def extraer_stats_atleta_espn(liga, cfg, athlete_id):
    """Obtiene estadísticas de temporada del jugador; conserva solo categorías reconocidas."""
    if not athlete_id:
        return {}
    url = (
        f"https://site.web.api.espn.com/apis/common/v3/sports/{cfg['espn_sport']}/"
        f"{cfg['espn_league']}/athletes/{athlete_id}/stats"
    )
    status, payload = http_get_json(url, timeout=12)
    found = {}
    if status == 200 and isinstance(payload, dict):
        def walk(node):
            if isinstance(node, dict):
                # Common v3 category format: {name, stats:[{name,value,displayValue}]}
                for arr_key in ("stats", "statistics"):
                    arr = node.get(arr_key)
                    if isinstance(arr, list):
                        for item in arr:
                            if not isinstance(item, dict):
                                continue
                            label = item.get("name") or item.get("abbreviation") or item.get("shortDisplayName") or ""
                            value = item.get("value", item.get("displayValue"))
                            market = mapear_categoria_espn(liga, label)
                            if market and value is not None:
                                try:
                                    found[market] = float(str(value).replace(",", ""))
                                except Exception:
                                    pass
                for key, value in node.items():
                    market = mapear_categoria_espn(liga, key)
                    if market and not isinstance(value, (dict, list)):
                        try:
                            found[market] = float(str(value).replace(",", ""))
                        except Exception:
                            pass
                    elif isinstance(value, (dict, list)):
                        walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)
        walk(payload)
    return found


def obtener_jugadores_roster_espn(liga, cfg, team_id, team_name, rival_name, matchup_str, bajas_set):
    """Descarga TODOS los jugadores activos del roster con posición, dorsal, experiencia y stats reales."""
    if not team_id:
        return []
    url = (
        f"https://site.api.espn.com/apis/site/v2/sports/"
        f"{cfg['espn_sport']}/{cfg['espn_league']}/teams/{team_id}/roster"
    )
    st, data = http_get_json(url, timeout=10)
    if st != 200 or not isinstance(data, dict):
        return []

    team_stats_map = extraer_stats_equipo_espn(liga, cfg, team_id)

    atletas = []
    raw_athletes = data.get("athletes") or []
    for entry in raw_athletes:
        if isinstance(entry, dict) and "items" in entry:
            atletas.extend(entry.get("items") or [])
        elif isinstance(entry, dict):
            atletas.append(entry)

    candidatos = []
    for ath in atletas:
        if not isinstance(ath, dict):
            continue
        nombre = ath.get("displayName") or ath.get("fullName") or ""
        if not nombre or norm_text(nombre) in bajas_set:
            continue

        # Manejo robusto de status (en ESPN puede ser dict o str)
        raw_st = ath.get("status")
        if isinstance(raw_st, dict):
            st_str = str(raw_st.get("type") or raw_st.get("name") or "active").lower()
        else:
            st_str = str(raw_st or "active").lower()

        if any(bad in st_str for bad in ("injur", "susp", "inact", "out")):
            continue

        pos_obj = ath.get("position")
        if isinstance(pos_obj, dict):
            pos_abbr = pos_obj.get("abbreviation") or pos_obj.get("name") or "UTIL"
        else:
            pos_abbr = str(pos_obj or "UTIL")

        # En NHL omitir porteros (G) para props de patinadores
        if liga == "NHL" and pos_abbr.upper() == "G":
            continue

        dorsal = str(ath.get("jersey") or "")
        exp_years = 0
        if isinstance(ath.get("experience"), dict):
            exp_years = int(ath["experience"].get("years") or 0)

        jn = norm_text(nombre)
        st_real = team_stats_map.get(jn, {})

        candidatos.append({
            "jugador": nombre,
            "athlete_id": str(ath.get("id") or ""),
            "posicion": pos_abbr.upper(),
            "dorsal": dorsal,
            "experiencia": exp_years,
            "equipo": team_name,
            "rival": rival_name,
            "partido": matchup_str,
            "stats_reales": st_real,
            "liga": liga,
        })

    # Ordenar priorizando jugadores con estadísticas registradas y experiencia en liga
    candidatos.sort(key=lambda x: (len(x["stats_reales"]) > 0, x["experiencia"]), reverse=True)
    # Consulta de temporada para cada jugador del roster, no solo los líderes del equipo.
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = {
            pool.submit(extraer_stats_atleta_espn, liga, cfg, c.get("athlete_id")): c
            for c in candidatos if c.get("athlete_id")
        }
        for future in concurrent.futures.as_completed(futures):
            candidato = futures[future]
            try:
                stats_atleta = future.result()
                candidato["stats_reales"].update({k: v for k, v in stats_atleta.items() if v > 0})
            except Exception:
                pass
    return candidatos


def obtener_partidos_y_datos_espn(fecha_iso, hoy_yyyymmdd, manana_yyyymmdd, props_map):
    partidos = []
    equipos_out = []
    box_scores = {}
    eventos_vistos = set()

    for liga, cfg in LIGAS_CONFIG.items():
        base_sb = (
            f"https://site.api.espn.com/apis/site/v2/sports/"
            f"{cfg['espn_sport']}/{cfg['espn_league']}/scoreboard"
        )
        urls_sb = [
            base_sb,
            f"{base_sb}?dates={hoy_yyyymmdd}",
            f"{base_sb}?dates={manana_yyyymmdd}",
        ]

        eventos_liga = []
        for u_sb in urls_sb:
            st, data = http_get_json(u_sb, timeout=14)
            if st == 200 and isinstance(data, dict):
                for ev in data.get("events") or []:
                    eid = str(ev.get("id") or "")
                    if not eid or eid in eventos_vistos:
                        continue
                    dt_mst = parse_utc_to_mst(ev.get("date", ""))
                    if dt_mst and dt_mst.strftime("%Y-%m-%d") == fecha_iso:
                        eventos_vistos.add(eid)
                        eventos_liga.append((ev, dt_mst))

        for ev, dt_mst in eventos_liga:
            game_id = str(ev.get("id"))
            comp = (ev.get("competitions") or [{}])[0]
            competitors = comp.get("competitors") or []
            if len(competitors) < 2:
                continue

            home_c = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
            away_c = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

            home_team = home_c.get("team", {}).get("displayName") or "Local"
            away_team = away_c.get("team", {}).get("displayName") or "Visitante"
            home_abbr = home_c.get("team", {}).get("abbreviation") or home_team[:3].upper()
            away_abbr = away_c.get("team", {}).get("abbreviation") or away_team[:3].upper()
            home_id = home_c.get("team", {}).get("id")
            away_id = away_c.get("team", {}).get("id")
            matchup_str = f"{away_abbr} @ {home_abbr}"

            # Récords reales de temporada (ej. 18-6)
            home_rec = ""
            away_rec = ""
            for r_it in home_c.get("records") or []:
                if r_it.get("type") == "total" or not home_rec:
                    home_rec = r_it.get("summary") or ""
            for r_it in away_c.get("records") or []:
                if r_it.get("type") == "total" or not away_rec:
                    away_rec = r_it.get("summary") or ""

            for c_item in (home_c, away_c):
                for leader in c_item.get("leaders") or []:
                    cat = leader.get("name") or ""
                    for l_entry in leader.get("leaders") or []:
                        ath = l_entry.get("athlete", {}).get("displayName")
                        val = l_entry.get("value")
                        if ath and val is not None:
                            box_scores.setdefault(ath, {})[cat] = val

            spread_txt = "N/D"
            total_linea = 0.0
            ml_home = -110
            ml_away = -110
            book_game = "ESPN BET"
            odds_list = comp.get("odds") or []
            if odds_list and isinstance(odds_list[0], dict):
                o0 = odds_list[0]
                spread_txt = o0.get("details") or "N/D"
                book_game = (o0.get("provider") or {}).get("name") or "ESPN BET"
                try:
                    total_linea = float(o0.get("overUnder") or 0.0)
                except Exception:
                    total_linea = 0.0
                ml_home = parse_american_odds((o0.get("homeTeamOdds") or {}).get("moneyLine"), -110)
                ml_away = parse_american_odds((o0.get("awayTeamOdds") or {}).get("moneyLine"), -110)

            bajas_juego = []
            jugadores_esp = []
            sum_url = (
                f"https://site.api.espn.com/apis/site/v2/sports/"
                f"{cfg['espn_sport']}/{cfg['espn_league']}/summary?event={game_id}"
            )
            st_sum, sum_data = http_get_json(sum_url, timeout=14)
            if st_sum == 200 and isinstance(sum_data, dict):
                pickcenter = sum_data.get("pickcenter") or []
                if pickcenter and isinstance(pickcenter[0], dict):
                    pc = pickcenter[0]
                    if pc.get("details"):
                        spread_txt = pc.get("details")
                    if pc.get("overUnder"):
                        try:
                            total_linea = float(pc.get("overUnder"))
                        except Exception:
                            pass
                    if (pc.get("provider") or {}).get("name"):
                        book_game = pc["provider"]["name"]
                    ml_home = parse_american_odds((pc.get("homeTeamOdds") or {}).get("moneyLine"), ml_home)
                    ml_away = parse_american_odds((pc.get("awayTeamOdds") or {}).get("moneyLine"), ml_away)

                for inj_grp in sum_data.get("injuries") or []:
                    eq_nom = inj_grp.get("team", {}).get("displayName") or ""
                    for item_inj in inj_grp.get("injuries") or []:
                        ath_nom = item_inj.get("athlete", {}).get("displayName") or ""
                        status_inj = str(item_inj.get("status") or "OUT").upper()
                        pos_inj = ((item_inj.get("athlete") or {}).get("position") or {}).get("abbreviation") or ""
                        if ath_nom and any(k in status_inj for k in ("OUT", "DOUBT", "QUESTION", "IR", "SUSP", "DAY")):
                            bajas_juego.append({
                                "jugador": ath_nom,
                                "estado": status_inj,
                                "equipo": eq_nom,
                                "posicion": pos_inj,
                            })

                for ldr_grp in sum_data.get("leaders") or []:
                    eq_nom = ldr_grp.get("team", {}).get("displayName") or ""
                    rival_nom = away_team if eq_nom == home_team else home_team
                    for cat_obj in ldr_grp.get("leaders") or []:
                        cat_name = str(cat_obj.get("name") or "").lower()
                        for entry in (cat_obj.get("leaders") or [])[:5]:
                            ath = entry.get("athlete", {}).get("displayName")
                            pos_l = ((entry.get("athlete") or {}).get("position") or {}).get("abbreviation") or ""
                            disp_val = str(entry.get("displayValue") or "")
                            num_m = re.search(r"(\d+(\.\d+)?)", disp_val)
                            if ath and num_m:
                                avg_val = float(num_m.group(1))
                                if avg_val > 0:
                                    jugadores_esp.append({
                                        "jugador": ath,
                                        "posicion": pos_l,
                                        "equipo": eq_nom,
                                        "rival": rival_nom,
                                        "partido": matchup_str,
                                        "categoria": cat_name,
                                        "promedio": avg_val,
                                    })

                bs_players = (sum_data.get("boxscore") or {}).get("players") or []
                for team_bs in bs_players:
                    for stat_grp in team_bs.get("statistics") or []:
                        names = stat_grp.get("names") or []
                        for ath_row in stat_grp.get("athletes") or []:
                            ath_name = (ath_row.get("athlete") or {}).get("displayName")
                            stats_vals = ath_row.get("stats") or []
                            if ath_name and len(names) == len(stats_vals):
                                for k_col, v_col in zip(names, stats_vals):
                                    try:
                                        box_scores.setdefault(ath_name, {})[k_col] = float(v_col)
                                    except Exception:
                                        pass

            descargar_props_espn_core(
                liga, cfg, game_id, props_map,
                {"partido": matchup_str, "local": home_team, "visitante": away_team, "event_id": game_id}
            )

            bajas_set = {norm_text(b["jugador"]) for b in bajas_juego if "OUT" in b["estado"] or "IR" in b["estado"]}
            roster_home = obtener_jugadores_roster_espn(liga, cfg, home_id, home_team, away_team, matchup_str, bajas_set)
            roster_away = obtener_jugadores_roster_espn(liga, cfg, away_id, away_team, home_team, matchup_str, bajas_set)

            hora_mst = dt_mst.strftime("%I:%M %p MST").lstrip("0")
            partidos.append({
                "id": game_id,
                "liga": liga,
                "hora_mst": hora_mst,
                "local": home_team,
                "visitante": away_team,
                "local_abbr": home_abbr,
                "visitante_abbr": away_abbr,
                "record_local": home_rec,
                "record_visitante": away_rec,
                "marcador_local": 0,
                "marcador_visitante": 0,
                "prob_local": 50.0,
                "prob_visitante": 50.0,
                "ml_local": ml_home,
                "ml_visitante": ml_away,
                "bookmaker": book_game,
                "pace": cfg["pace_base"],
                "total_proyectado": total_linea,
                "total_linea": total_linea,
                "spread": spread_txt,
                "bajas": bajas_juego[:14],
                "impacto": "",
                "analisis_partido": "",
                "ventaja_tactica": "",
                "alerta_ritmo": "",
                "_jugadores_esp": jugadores_esp,
                "_roster_players": roster_home + roster_away,
            })

            for cond, eq_n, riv_n, rec_eq in [
                ("LOCAL", home_team, away_team, home_rec),
                ("VISITA", away_team, home_team, away_rec),
            ]:
                bajas_eq = [b for b in bajas_juego if norm_text(b["equipo"]) == norm_text(eq_n)]
                equipos_out.append({
                    "equipo": eq_n,
                    "liga": liga,
                    "rival": riv_n,
                    "condicion": cond,
                    "record": rec_eq,
                    "pace": cfg["pace_base"],
                    "puntos_proy": 0.0,
                    "off_rtg": 114.5 if liga == "NBA" else 0.0,
                    "def_rtg": 112.5 if liga == "NBA" else 0.0,
                    "bajas": bajas_eq,
                    "beneficiados": [],
                    "analisis_equipo": "",
                    "matchup_ventaja": "",
                })

    return partidos, equipos_out, box_scores


def mapear_categoria_espn(liga, cat):
    c = norm_text(cat)
    if liga == "NBA":
        if c in ("pts", "points"):
            return "Puntos"
        if c in ("reb", "rebounds"):
            return "Rebotes"
        if c in ("ast", "assists"):
            return "Asistencias"
        if c in ("3pm", "3pt", "threepointfieldgoalsmade"):
            return "Triples"
        if "point" in c:
            return "Puntos"
        if "rebound" in c:
            return "Rebotes"
        if "assist" in c:
            return "Asistencias"
        if "three" in c:
            return "Triples"
    elif liga == "NHL":
        if c in ("sog", "shotsongoal", "shots"):
            return "Tiros a Puerta"
        if "goal" in c:
            return "Goles"
        if "assist" in c:
            return "Asistencias"
        if "point" in c:
            return "Puntos"
        if "shot" in c:
            return "Tiros a Puerta"
    elif liga == "NFL":
        if "pass" in c:
            return "Yardas Pase"
        if "rush" in c:
            return "Yardas Acarreo"
        if "receiv" in c:
            return "Yardas Recepción"
    return None


def estimar_linea_por_posicion(liga, pos, idx_en_equipo):
    """Genera líneas calibradas por posición y jerarquía de rotación cuando la API externa no tiene cuotas."""
    p = pos.upper()
    factor_rol = max(0.62, 1.0 - (idx_en_equipo * 0.07))
    if liga == "NBA":
        if p in ("PG", "G"):
            return [("Puntos", round(18.5 * factor_rol * 2) / 2), ("Asistencias", round(6.5 * factor_rol * 2) / 2), ("Rebotes", round(4.5 * factor_rol * 2) / 2)]
        if p in ("SG", "SF", "F"):
            return [("Puntos", round(17.5 * factor_rol * 2) / 2), ("Rebotes", round(5.5 * factor_rol * 2) / 2), ("Triples", round(2.5 * factor_rol * 2) / 2)]
        return [("Puntos", round(15.5 * factor_rol * 2) / 2), ("Rebotes", round(8.5 * factor_rol * 2) / 2), ("Asistencias", round(3.5 * factor_rol * 2) / 2)]
    elif liga == "NHL":
        if p in ("C", "LW", "RW", "F"):
            return [("Tiros a Puerta", round(2.8 * factor_rol * 2) / 2), ("Puntos", 0.5)]
        return [("Tiros a Puerta", round(2.2 * factor_rol * 2) / 2), ("Puntos", 0.5)]
    else:
        if p == "QB":
            return [("Yardas Pase", 238.5)]
        if p == "RB":
            return [("Yardas Acarreo", round(64.5 * factor_rol * 2) / 2), ("Recepciones", 2.5)]
        return [("Yardas Recepción", round(56.5 * factor_rol * 2) / 2), ("Recepciones", round(4.5 * factor_rol * 2) / 2)]




def construir_props_base(partidos, props_map):
    """Combina líneas de casas, props ESPN y promedios de roster; nunca presenta una proyección como momio real."""
    props_finales, usados = [], set()
    indice = {}
    for g in partidos:
        for rp in g.get("_roster_players") or []:
            jn = norm_text(rp.get("jugador"))
            if not jn:
                continue
            meta = indice.setdefault(jn, {
                "liga": g["liga"], "jugador": rp["jugador"], "posicion": rp.get("posicion", "UTIL"),
                "equipo": rp["equipo"], "rival": rp["rival"], "partido": rp["partido"], "promedios": {}
            })
            for k, v in (rp.get("stats_reales") or {}).items():
                merc = mapear_categoria_espn(g["liga"], k)
                try:
                    val = float(v)
                except (TypeError, ValueError):
                    continue
                if merc and val > 0:
                    meta["promedios"][merc] = val
        for ji in g.get("_jugadores_esp") or []:
            jn = norm_text(ji.get("jugador"))
            if not jn:
                continue
            meta = indice.setdefault(jn, {
                "liga": g["liga"], "jugador": ji["jugador"], "posicion": ji.get("posicion") or "UTIL",
                "equipo": ji.get("equipo", ""), "rival": ji.get("rival", ""),
                "partido": ji.get("partido", ""), "promedios": {}
            })
            merc = mapear_categoria_espn(g["liga"], ji.get("categoria", ""))
            if merc:
                meta["promedios"][merc] = float(ji["promedio"])

    def add_prop(liga, jugador, mercado, linea, avg, meta, bookmaker, real, fuente):
        uid = f"{liga}|{norm_text(jugador)}|{norm_text(mercado)}"
        if uid in usados:
            return
        usados.add(uid)
        props_finales.append({
            "id": "prop_" + str(len(props_finales) + 1), "liga": liga, "jugador": jugador,
            "posicion": meta.get("posicion", "UTIL"), "equipo": meta.get("equipo", ""),
            "rival": meta.get("rival", ""), "partido": meta.get("partido", ""),
            "mercado": mercado, "linea": round(float(linea), 2),
            "promedio_base": round(float(avg), 2), "proyeccion": round(float(avg), 2),
            "momio_over": -110, "momio_under": -110, "momio": -110,
            "bookmaker": bookmaker, "es_momio_real": bool(real),
            "fuente_linea": fuente, "linea_estimada": not bool(real),
        })

    # Cuotas reales primero. Combina casas por jugador/mercado sin duplicar.
    for item in props_map.values():
        liga, jugador, mercado = item.get("liga"), item.get("jugador"), item.get("mercado")
        if liga not in LIGAS_CONFIG or not jugador or not mercado:
            continue
        meta = indice.get(norm_text(jugador))
        if not meta:
            # Solo asociar a equipo cuando la coincidencia sea inequívoca.
            candidates = [v for v in indice.values() if v["liga"] == liga and norm_text(v["jugador"]).endswith(norm_text(jugador).split()[-1])]
            meta = candidates[0] if len(candidates) == 1 else {}
        if not meta:
            evento = item.get("evento") or {}
            meta = {
                "liga": liga, "jugador": jugador, "posicion": "N/D",
                "equipo": "Por confirmar", "rival": "Por confirmar",
                "partido": evento.get("partido") or "Partido por confirmar", "promedios": {}
            }
        avg = meta.get("promedios", {}).get(mercado, float(item["linea"]))
        add_prop(liga, jugador, mercado, item["linea"], avg, meta,
                 item.get("bookmaker", "Casa de apuestas"), item.get("es_momio_real", False),
                 "Cuota real de sportsbook" if item.get("es_momio_real") else "Línea ESPN sin momio")

    # Props estadísticas de ESPN y todos los jugadores activos del roster, sin límite artificial.
    for jn, meta in indice.items():
        for mercado, avg in meta["promedios"].items():
            if avg <= 0:
                continue
            # Línea de referencia estimada; jamás se etiqueta como momio/mercado de una casa.
            linea = max(0.5, round(avg * 2.0) / 2.0)
            add_prop(meta["liga"], meta["jugador"], mercado, linea, avg, meta,
                     "Proyección PropLab", False, "Línea estimada desde promedio ESPN")

    return props_finales


def main():
    os.makedirs(SITIO_DIR, exist_ok=True)
    ahora = datetime.now(TZ_MST)
    fecha_iso = ahora.strftime("%Y-%m-%d")
    hoy_yyyymmdd = ahora.strftime("%Y%m%d")
    manana_yyyymmdd = (ahora + timedelta(days=1)).strftime("%Y%m%d")
    props_map = {}
    partidos, equipos, box_scores = obtener_partidos_y_datos_espn(
        fecha_iso, hoy_yyyymmdd, manana_yyyymmdd, props_map
    )
    odds_game_map = {}
    ligas_activas = sorted({g["liga"] for g in partidos})
    descargar_odds_propline(fecha_iso, props_map)
    descargar_odds_theoddsapi(fecha_iso, ligas_activas, props_map, odds_game_map)

    # Enriquecer momios de partido si el feed de cuotas tiene una cotización más reciente.
    for g in partidos:
        k = f'{g["liga"]}|{norm_text(g["local"])}'
        odds = odds_game_map.get(k)
        if odds:
            g["total_linea"] = odds.get("total", g.get("total_linea", 0))
            g["spread"] = str(odds.get("spread_home", g.get("spread", "N/D")))
            g["bookmaker"] = odds.get("bookmaker", g.get("bookmaker", ""))

    props = construir_props_base(partidos, props_map)
    data = {
        "fecha_mst": ahora.strftime("%d/%m/%Y"),
        "actualizado_mst": ahora.strftime("%d/%m/%Y %H:%M MST"),
        "partidos": partidos, "props": props, "box_scores": box_scores,
        "fuentes": ["ESPN scoreboard/rosters/summary", "The Odds API (si está configurada)", "PropLine (si está configurada)"],
        "resumen_fuentes": {
            "partidos": len(partidos), "jugadores_roster": sum(len(g.get("_roster_players", [])) for g in partidos),
            "props": len(props), "props_con_momio_real": sum(1 for x in props if x.get("es_momio_real"))
        }
    }
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    with open(EQUIPOS_PATH, "w", encoding="utf-8") as f:
        json.dump({"fecha_mst": data["fecha_mst"], "equipos": equipos}, f, ensure_ascii=False, indent=2)
    print(f"[OK] {len(partidos)} partidos · {len(props)} props · {data['resumen_fuentes']['props_con_momio_real']} con momio real")


if __name__ == "__main__":
    main()
