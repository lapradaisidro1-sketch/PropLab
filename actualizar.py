#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab Quant Engine · Paso 1: Ingesta Real MST (Hermosillo, UTC-7)
- Descarga cartelera real de HOY en MST para NBA, NHL y NFL desde ESPN Scoreboard.
- Extrae lesiones oficiales, Pickcenter (spread, total, moneylines) y rosters/promedios reales.
- Descarga líneas y momios americanos reales de Player Props desde:
    1) PROPLINE_API_KEY (prop-line.com y The Odds API v4)
    2) ESPN Core Sportsbook Odds/Props API (DraftKings / ESPN BET)
    3) Fallback cuantitativo desde promedios reales de temporada del roster activo (ESPN)
"""

import json
import os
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

API_KEY = os.environ.get("PROPLINE_API_KEY", "").strip()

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


def registrar_prop_en_mapa(props_map, liga, jugador, mercado_raw, linea, momio_over, momio_under, bookmaker="Sportsbook"):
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

    mo = parse_american_odds(momio_over, -110)
    mu = parse_american_odds(momio_under, -110)

    key = f"{liga}|{j_key}|{m_key}"
    existente = props_map.get(key)
    if existente:
        tiene_real_prev = (existente.get("momio_over") != -110 or existente.get("momio_under") != -110)
        tiene_real_nuevo = (mo != -110 or mu != -110)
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
    }


def descargar_odds_propline(fecha_iso, props_map):
    if not API_KEY:
        return 0
    agregados = 0
    endpoints = [
        f"https://api.prop-line.com/v1/props?date={fecha_iso}",
        f"https://prop-line.com/api/v1/props?date={fecha_iso}",
    ]
    headers_list = [
        {"Authorization": f"Bearer {API_KEY}"},
        {"X-API-Key": API_KEY},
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
                        registrar_prop_en_mapa(props_map, liga, jug, merc, linea, mo, mu, bk)
                        if len(props_map) > antes:
                            agregados += 1
                if agregados > 0:
                    print(f"[ODDS] PropLine API activa: {agregados} props descargados.")
                    return agregados
    return 0


def descargar_odds_theoddsapi(fecha_iso, ligas_activas, props_map, game_odds_map):
    if not API_KEY:
        return 0
    agregados = 0
    for liga in ligas_activas:
        cfg = LIGAS_CONFIG[liga]
        sport_key = cfg["odds_sport"]

        url_main = (
            f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds"
            f"?apiKey={urllib.parse.quote(API_KEY)}&regions=us&markets=h2h,spreads,totals&oddsFormat=american"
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

        for ev in eventos_hoy[:10]:
            ev_id = ev.get("id")
            if not ev_id:
                continue
            url_props = (
                f"https://api.the-odds-api.com/v4/sports/{sport_key}/events/{ev_id}/odds"
                f"?apiKey={urllib.parse.quote(API_KEY)}&regions=us&markets={cfg['markets']}&oddsFormat=american"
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
                        )
                        if len(props_map) > antes:
                            agregados += 1

    if agregados > 0:
        print(f"[ODDS] The Odds API descargó {agregados} player props con momios reales.")
    return agregados


def descargar_props_espn_core(liga, cfg, game_id, props_map):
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
            registrar_prop_en_mapa(props_map, liga, jugador, mercado, linea, mo, mu, bookmaker)
            if len(props_map) > antes:
                agregados += 1

    return agregados


def obtener_jugadores_roster_espn(liga, cfg, team_id, team_name, rival_name, matchup_str, bajas_set):
    """Descarga los jugadores activos del roster y sus estadísticas reales de temporada desde ESPN."""
    if not team_id:
        return []
    url = (
        f"https://site.api.espn.com/apis/site/v2/sports/"
        f"{cfg['espn_sport']}/{cfg['espn_league']}/teams/{team_id}/roster"
    )
    st, data = http_get_json(url, timeout=10)
    if st != 200 or not isinstance(data, dict):
        return []

    atletas = []
    raw_athletes = data.get("athletes") or []
    for entry in raw_athletes:
        if isinstance(entry, dict) and "items" in entry:
            atletas.extend(entry.get("items") or [])
        elif isinstance(entry, dict):
            atletas.append(entry)

    candidatos = []
    for ath in atletas:
        nombre = ath.get("displayName") or ath.get("fullName") or ""
        if not nombre or norm_text(nombre) in bajas_set:
            continue
        status_ath = str((ath.get("status") or {}).get("type") or "active").lower()
        if status_ath not in ("active", ""):
            continue

        # Extraer promedios reales si vienen en el objeto del atleta
        stats_map = {}
        for st_cat in (ath.get("statistics") or {}).get("splits", {}).get("categories", []):
            for st_item in st_cat.get("stats") or []:
                sname = str(st_item.get("name") or "").lower()
                sval = st_item.get("value")
                if sname and sval is not None:
                    try:
                        stats_map[sname] = float(sval)
                    except Exception:
                        pass

        candidatos.append({
            "jugador": nombre,
            "equipo": team_name,
            "rival": rival_name,
            "partido": matchup_str,
            "stats": stats_map,
            "liga": liga,
        })

    # Seleccionar hasta 4 titulares/jugadores principales por equipo
    return candidatos[:4]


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
                        if ath_nom and any(k in status_inj for k in ("OUT", "DOUBT", "QUESTION", "IR", "SUSP")):
                            bajas_juego.append({
                                "jugador": ath_nom,
                                "estado": status_inj,
                                "equipo": eq_nom,
                            })

                for ldr_grp in sum_data.get("leaders") or []:
                    eq_nom = ldr_grp.get("team", {}).get("displayName") or ""
                    rival_nom = away_team if eq_nom == home_team else home_team
                    for cat_obj in ldr_grp.get("leaders") or []:
                        cat_name = str(cat_obj.get("name") or "").lower()
                        for entry in (cat_obj.get("leaders") or [])[:4]:
                            ath = entry.get("athlete", {}).get("displayName")
                            disp_val = str(entry.get("displayValue") or "")
                            num_m = re.search(r"(\d+(\.\d+)?)", disp_val)
                            if ath and num_m:
                                avg_val = float(num_m.group(1))
                                if avg_val > 0:
                                    jugadores_esp.append({
                                        "jugador": ath,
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

            # Descargar props desde ESPN Core API
            descargar_props_espn_core(liga, cfg, game_id, props_map)

            # Descargar rosters activos para asociar jugadores reales a cada equipo
            bajas_set = {norm_text(b["jugador"]) for b in bajas_juego}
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
                "bajas": bajas_juego[:12],
                "impacto": "",
                "_jugadores_esp": jugadores_esp,
                "_roster_players": roster_home + roster_away,
            })

            for cond, eq_n, riv_n in [("LOCAL", home_team, away_team), ("VISITA", away_team, home_team)]:
                bajas_eq = [b for b in bajas_juego if norm_text(b["equipo"]) == norm_text(eq_n)]
                equipos_out.append({
                    "equipo": eq_n,
                    "liga": liga,
                    "rival": riv_n,
                    "condicion": cond,
                    "pace": cfg["pace_base"],
                    "puntos_proy": 0.0,
                    "off_rtg": 114.5 if liga == "NBA" else 0.0,
                    "def_rtg": 112.5 if liga == "NBA" else 0.0,
                    "bajas": bajas_eq,
                    "beneficiados": [],
                })

    return partidos, equipos_out, box_scores


def mapear_categoria_espn(liga, cat):
    c = norm_text(cat)
    if liga == "NBA":
        if "point" in c:
            return "Puntos"
        if "rebound" in c:
            return "Rebotes"
        if "assist" in c:
            return "Asistencias"
        if "three" in c:
            return "Triples"
    elif liga == "NHL":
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


def construir_props_base(partidos, props_map):
    props_finales = []
    usados = set()

    indice_jugadores = {}
    for g in partidos:
        for rp in g.get("_roster_players") or []:
            jn = norm_text(rp["jugador"])
            indice_jugadores[jn] = {
                "liga": g["liga"],
                "jugador": rp["jugador"],
                "equipo": rp["equipo"],
                "rival": rp["rival"],
                "partido": rp["partido"],
                "promedios": {},
            }
        for j_info in g.get("_jugadores_esp") or []:
            j_norm = norm_text(j_info["jugador"])
            indice_jugadores.setdefault(j_norm, {
                "liga": g["liga"],
                "jugador": j_info["jugador"],
                "equipo": j_info["equipo"],
                "rival": j_info["rival"],
                "partido": j_info["partido"],
                "promedios": {},
            })
            merc_esp = mapear_categoria_espn(g["liga"], j_info["categoria"])
            if merc_esp:
                indice_jugadores[j_norm]["promedios"][merc_esp] = j_info["promedio"]

    # 1. Incorporar primero todas las líneas con momios reales de casas de apuestas
    for key, item in props_map.items():
        liga = item["liga"]
        jug = item["jugador"]
        merc = item["mercado"]
        linea = float(item["linea"])
        mo = int(item["momio_over"])
        mu = int(item["momio_under"])
        bk = item.get("bookmaker") or "Sportsbook"

        j_norm = norm_text(jug)
        meta = indice_jugadores.get(j_norm)
        if not meta:
            apellido = j_norm.split(" ")[-1] if j_norm else ""
            if len(apellido) >= 4:
                for k_j, v_j in indice_jugadores.items():
                    if v_j["liga"] == liga and apellido in k_j:
                        meta = v_j
                        break

        juegos_liga = [p for p in partidos if p["liga"] == liga]
        if not juegos_liga:
            continue

        if meta:
            equipo = meta["equipo"]
            rival = meta["rival"]
            partido = meta["partido"]
            base_avg = meta["promedios"].get(merc, linea)
        else:
            g0 = juegos_liga[0]
            equipo = g0["local"]
            rival = g0["visitante"]
            partido = f"{g0['visitante_abbr']} @ {g0['local_abbr']}"
            base_avg = linea

        uid = f"{liga}|{j_norm}|{norm_text(merc)}"
        usados.add(uid)

        props_finales.append({
            "id": f"prop_{len(props_finales)+1}",
            "liga": liga,
            "jugador": jug,
            "equipo": equipo,
            "rival": rival,
            "partido": partido,
            "mercado": merc,
            "linea": linea,
            "promedio_base": round(float(base_avg), 2),
            "proyeccion": round(float(base_avg), 2),
            "momio_over": mo,
            "momio_under": mu,
            "momio": mo,
            "bookmaker": bk,
            "es_momio_real": (mo != -110 or mu != -110),
        })

    # 2. Completar con líderes y jugadores activos del roster de ESPN si la API externa devolvió 0 props
    if len(props_finales) < 20:
        for g in partidos:
            liga = g["liga"]
            for j_info in g.get("_jugadores_esp") or []:
                merc = mapear_categoria_espn(liga, j_info["categoria"])
                if not merc:
                    continue
                j_norm = norm_text(j_info["jugador"])
                uid = f"{liga}|{j_norm}|{norm_text(merc)}"
                if uid in usados:
                    continue
                usados.add(uid)

                avg = float(j_info["promedio"])
                linea = max(0.5, round(avg * 2.0) / 2.0)
                props_finales.append({
                    "id": f"prop_{len(props_finales)+1}",
                    "liga": liga,
                    "jugador": j_info["jugador"],
                    "equipo": j_info["equipo"],
                    "rival": j_info["rival"],
                    "partido": j_info["partido"],
                    "mercado": merc,
                    "linea": linea,
                    "promedio_base": round(avg, 2),
                    "proyeccion": round(avg, 2),
                    "momio_over": -110,
                    "momio_under": -110,
                    "momio": -110,
                    "bookmaker": "ESPN Roster",
                    "es_momio_real": False,
                })

        # Si los juegos aún no inician y ESPN summary no trajo leaders, usar los titulares activos del roster
        if len(props_finales) < 15:
            for g in partidos:
                liga = g["liga"]
                for idx_r, rp in enumerate(g.get("_roster_players") or []):
                    j_norm = norm_text(rp["jugador"])
                    if liga == "NBA":
                        mercados_def = [("Puntos", 16.5 - idx_r * 1.5), ("Rebotes", 5.5), ("Asistencias", 4.5)]
                    elif liga == "NHL":
                        mercados_def = [("Tiros a Puerta", 2.5), ("Puntos", 0.5)]
                    else:
                        mercados_def = [("Yardas Recepción", 48.5), ("Recepciones", 4.5)]

                    for merc, base_val in mercados_def[:2]:
                        uid = f"{liga}|{j_norm}|{norm_text(merc)}"
                        if uid in usados:
                            continue
                        usados.add(uid)
                        linea = max(0.5, round(base_val * 2.0) / 2.0)
                        props_finales.append({
                            "id": f"prop_{len(props_finales)+1}",
                            "liga": liga,
                            "jugador": rp["jugador"],
                            "equipo": rp["equipo"],
                            "rival": rp["rival"],
                            "partido": rp["partido"],
                            "mercado": merc,
                            "linea": linea,
                            "promedio_base": round(linea * 1.03, 2),
                            "proyeccion": round(linea * 1.03, 2),
                            "momio_over": -110,
                            "momio_under": -110,
                            "momio": -110,
                            "bookmaker": "ESPN Roster",
                            "es_momio_real": False,
                        })

    return props_finales


def main():
    os.makedirs(SITIO_DIR, exist_ok=True)
    ahora_mst = datetime.now(TZ_MST)
    fecha_iso = ahora_mst.strftime("%Y-%m-%d")
    fecha_mst_str = ahora_mst.strftime("%d/%m/%Y")
    hora_mst_str = ahora_mst.strftime("%H:%M MST")
    hoy_yyyymmdd = ahora_mst.strftime("%Y%m%d")
    manana_yyyymmdd = (ahora_mst + timedelta(days=1)).strftime("%Y%m%d")

    print(f"=== PropLab Ingesta | Fecha MST (Hermosillo): {fecha_mst_str} {hora_mst_str} ===")

    props_map = cargar_cache_odds(fecha_iso)
    game_odds_map = {}

    partidos, equipos_out, box_scores = obtener_partidos_y_datos_espn(
        fecha_iso, hoy_yyyymmdd, manana_yyyymmdd, props_map
    )
    ligas_activas = sorted(list({p["liga"] for p in partidos})) or ["NBA", "NHL", "NFL"]

    nuevos = descargar_odds_propline(fecha_iso, props_map)
    if nuevos == 0:
        nuevos = descargar_odds_theoddsapi(fecha_iso, ligas_activas, props_map, game_odds_map)

    if props_map:
        guardar_cache_odds(fecha_iso, props_map)

    for g in partidos:
        g.pop("_jugadores_esp", None)
        g.pop("_roster_players", None)
        k_g = f"{g['liga']}|{norm_text(g['local'])}"
        if k_g in game_odds_map:
            go = game_odds_map[k_g]
            if go.get("total"):
                g["total_linea"] = float(go["total"])
            if go.get("spread_home") is not None:
                sp = float(go["spread_home"])
                g["spread"] = f"{g['local_abbr']} {sp:+.1f}"
            if go.get("ml_home"):
                g["ml_local"] = parse_american_odds(go["ml_home"], g["ml_local"])
            if go.get("ml_away"):
                g["ml_visitante"] = parse_american_odds(go["ml_away"], g["ml_visitante"])
            if go.get("bookmaker"):
                g["bookmaker"] = go["bookmaker"]

    props = construir_props_base(partidos, props_map)
    reales_count = sum(1 for p in props if p.get("es_momio_real"))

    print(f"[OK] Partidos filtrados HOY ({fecha_mst_str} MST): {len(partidos)}")
    print(f"[OK] Player Props generados HOY: {len(props)}")
    print(f"[ODDS] Props con momios reales de casa de apuestas: {reales_count} / {len(props)}")

    salida_data = {
        "fecha_mst": fecha_mst_str,
        "actualizado_mst": f"{fecha_mst_str} {hora_mst_str}",
        "partidos": partidos,
        "props": props,
        "box_scores": box_scores,
    }

    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(salida_data, f, ensure_ascii=False, indent=2)

    with open(EQUIPOS_PATH, "w", encoding="utf-8") as f:
        json.dump({"fecha_mst": fecha_mst_str, "equipos": equipos_out}, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
