#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PropLab Quant Engine · Paso 1 (Ingesta MST Hermosillo + Momios Reales)
- Filtra cartelera estrictamente a HOY en MST (America/Hermosillo, UTC-7) para NBA, NHL y NFL.
- Descarga partidos, spreads/totales, lesiones y estadísticas base desde ESPN.
- Descarga líneas y momios americanos reales de Player Props usando PROPLINE_API_KEY
  (soporta prop-line.com y The Odds API v4 por evento + caché diario en sitio/.cache_odds_us.json).
"""

import json
import math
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

LIGAS_CONFIG = {
    "NBA": {
        "espn_sport": "basketball",
        "espn_league": "nba",
        "odds_sport": "basketball_nba",
        "markets": "player_points,player_rebounds,player_assists,player_threes,player_points_rebounds_assists",
        "pace_base": 99.5,
    },
    "NHL": {
        "espn_sport": "hockey",
        "espn_league": "nhl",
        "odds_sport": "icehockey_nhl",
        "markets": "player_points,player_shots_on_goal,player_goals,player_assists",
        "pace_base": 61.0,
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
    "pts": "Puntos",
    "player_rebounds": "Rebotes",
    "rebounds": "Rebotes",
    "reb": "Rebotes",
    "player_assists": "Asistencias",
    "assists": "Asistencias",
    "ast": "Asistencias",
    "player_threes": "Triples",
    "threes": "Triples",
    "3pm": "Triples",
    "player_points_rebounds_assists": "PRA (Pts+Reb+Ast)",
    "pra": "PRA (Pts+Reb+Ast)",
    "player_shots_on_goal": "Tiros a Puerta",
    "shots_on_goal": "Tiros a Puerta",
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


def http_get_json(url, headers=None, timeout=15):
    req_headers = {
        "User-Agent": "PropLabQuantBot/2.0 (Mozilla/5.0)",
        "Accept": "application/json",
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


def parse_utc_to_mst(iso_str):
    if not iso_str:
        return None
    try:
        clean = iso_str.replace("Z", "+00:00")
        dt_utc = datetime.fromisoformat(clean)
        if dt_utc.tzinfo is None:
            dt_utc = dt_utc.replace(tzinfo=timezone.utc)
        return dt_utc.astimezone(TZ_MST)
    except Exception:
        return None


def registrar_prop_en_mapa(props_map, liga, jugador, mercado_raw, linea, momio_over, momio_under, bookmaker=""):
    j_key = norm_text(jugador)
    if not j_key:
        return
    m_clean = MARKET_LABELS.get(norm_text(mercado_raw).replace(" ", "_"), str(mercado_raw).strip())
    m_key = norm_text(m_clean)
    try:
        linea_f = float(linea)
    except Exception:
        return
    if linea_f <= 0:
        return

    try:
        mo = int(round(float(momio_over))) if momio_over not in (None, "", 0) else -110
    except Exception:
        mo = -110
    try:
        mu = int(round(float(momio_under))) if momio_under not in (None, "", 0) else -110
    except Exception:
        mu = -110

    if mo == 0:
        mo = -110
    if mu == 0:
        mu = -110

    key = f"{liga}|{j_key}|{m_key}"
    existente = props_map.get(key)
    # Preferir cuotas reales distintas de -110 si ya existen
    if existente and (existente.get("momio_over") != -110 or existente.get("momio_under") != -110):
        if mo == -110 and mu == -110:
            return

    props_map[key] = {
        "liga": liga,
        "jugador": jugador.strip(),
        "mercado": m_clean,
        "linea": round(linea_f, 2),
        "momio_over": mo,
        "momio_under": mu,
        "bookmaker": bookmaker,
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
                    if jug and merc and linea:
                        antes = len(props_map)
                        registrar_prop_en_mapa(props_map, liga, jug, merc, linea, mo, mu, "PropLine")
                        if len(props_map) > antes:
                            agregados += 1
                if agregados > 0:
                    print(f"[ODDS] PropLine API conectada correctamente: {agregados} líneas descargadas.")
                    return agregados
    return 0


def descargar_odds_theoddsapi(fecha_iso, ligas_activas, props_map):
    if not API_KEY:
        return 0
    agregados = 0
    for liga in ligas_activas:
        cfg = LIGAS_CONFIG[liga]
        sport_key = cfg["odds_sport"]
        url_events = f"https://api.the-odds-api.com/v4/sports/{sport_key}/events?apiKey={urllib.parse.quote(API_KEY)}"
        st_ev, events = http_get_json(url_events, timeout=12)
        if st_ev != 200 or not isinstance(events, list):
            if st_ev in (401, 403, 429):
                print(f"[ODDS][AVISO] The Odds API ({liga}) devolvió HTTP {st_ev}.")
            continue

        eventos_hoy = []
        for ev in events:
            dt_mst = parse_utc_to_mst(ev.get("commence_time", ""))
            if dt_mst and dt_mst.strftime("%Y-%m-%d") == fecha_iso:
                eventos_hoy.append(ev)

        for ev in eventos_hoy[:8]:
            ev_id = ev.get("id")
            if not ev_id:
                continue
            markets = cfg["markets"]
            url_props = (
                f"https://api.the-odds-api.com/v4/sports/{sport_key}/events/{ev_id}/odds"
                f"?apiKey={urllib.parse.quote(API_KEY)}&regions=us&markets={markets}&oddsFormat=american"
            )
            st_p, odds_data = http_get_json(url_props, timeout=12)
            if st_p != 200 or not isinstance(odds_data, dict):
                continue

            bookmakers = odds_data.get("bookmakers") or []
            for bk in bookmakers:
                bk_name = bk.get("title") or bk.get("key") or "USBook"
                for mkt in bk.get("markets") or []:
                    mkt_key = mkt.get("key") or ""
                    outcomes = mkt.get("outcomes") or []
                    agrupado = {}
                    for out in outcomes:
                        player_name = out.get("description") or out.get("participant") or ""
                        side = str(out.get("name") or "").upper()
                        point = out.get("point")
                        price = out.get("price")
                        if not player_name or point is None:
                            continue
                        p_slot = agrupado.setdefault(player_name, {"linea": point, "over": None, "under": None})
                        if side == "OVER":
                            p_slot["over"] = price
                            p_slot["linea"] = point
                        elif side == "UNDER":
                            p_slot["under"] = price
                            p_slot["linea"] = point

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


def obtener_partidos_espn(fecha_iso, fecha_yyyymmdd):
    partidos = []
    box_scores = {}
    equipos_out = []

    for liga, cfg in LIGAS_CONFIG.items():
        url = (
            f"https://site.api.espn.com/apis/site/v2/sports/"
            f"{cfg['espn_sport']}/{cfg['espn_league']}/scoreboard?dates={fecha_yyyymmdd}"
        )
        status, data = http_get_json(url, timeout=14)
        if status != 200 or not isinstance(data, dict):
            continue

        for ev in data.get("events") or []:
            dt_mst = parse_utc_to_mst(ev.get("date", ""))
            if not dt_mst or dt_mst.strftime("%Y-%m-%d") != fecha_iso:
                continue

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

            # Extraer líneas de partido desde ESPN Pickcenter si existen
            spread_txt = "N/D"
            total_linea = 0.0
            odds_list = comp.get("odds") or []
            if odds_list and isinstance(odds_list[0], dict):
                spread_txt = odds_list[0].get("details") or "N/D"
                try:
                    total_linea = float(odds_list[0].get("overUnder") or 0.0)
                except Exception:
                    total_linea = 0.0

            # Base de proyección por liga
            if liga == "NBA":
                base_pts = 114.5
            elif liga == "NHL":
                base_pts = 3.1
            else:
                base_pts = 22.5

            if total_linea > 0:
                pred_local = round((total_linea / 2.0) + 1.5)
                pred_visita = round((total_linea / 2.0) - 1.5)
            else:
                pred_local = round(base_pts + 2.0)
                pred_visita = round(base_pts - 1.0)

            prob_local = 54.5
            prob_visita = 45.5

            # Extraer box scores si el juego ya empezó o terminó
            for c_item in (home_c, away_c):
                for leader in c_item.get("leaders") or []:
                    cat = leader.get("name") or ""
                    for l_entry in leader.get("leaders") or []:
                        ath = l_entry.get("athlete", {}).get("displayName")
                        val = l_entry.get("value")
                        if ath and val is not None:
                            box_scores.setdefault(ath, {})[cat] = val

            game_id = str(ev.get("id") or f"{liga}_{len(partidos)}")
            hora_mst = dt_mst.strftime("%I:%M %p MST").lstrip("0")

            # Descargar resumen del partido para bajas médicas y líderes/rotación
            bajas_juego = []
            jugadores_esp = []
            sum_url = (
                f"https://site.api.espn.com/apis/site/v2/sports/"
                f"{cfg['espn_sport']}/{cfg['espn_league']}/summary?event={game_id}"
            )
            st_sum, sum_data = http_get_json(sum_url, timeout=12)
            if st_sum == 200 and isinstance(sum_data, dict):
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
                        for entry in (cat_obj.get("leaders") or [])[:3]:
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
                                        "partido": f"{away_abbr} @ {home_abbr}",
                                        "categoria": cat_name,
                                        "promedio": avg_val,
                                    })

            partidos.append({
                "id": game_id,
                "liga": liga,
                "hora_mst": hora_mst,
                "local": home_team,
                "visitante": away_team,
                "local_abbr": home_abbr,
                "visitante_abbr": away_abbr,
                "home_id": home_id,
                "away_id": away_id,
                "marcador_local": pred_local,
                "marcador_visitante": pred_visita,
                "prob_local": prob_local,
                "prob_visitante": prob_visita,
                "pace": cfg["pace_base"],
                "total_proyectado": round(float(pred_local + pred_visita), 1),
                "total_linea": total_linea,
                "spread": spread_txt,
                "bajas": bajas_juego[:10],
                "impacto": (
                    f"Ritmo proyectado {cfg['pace_base']} · Línea Total: "
                    f"{total_linea if total_linea > 0 else pred_local + pred_visita} · "
                    f"{len(bajas_juego)} bajas monitoreadas."
                ),
                "_jugadores_esp": jugadores_esp,
            })

            for cond, eq_n, riv_n, pts_p in [
                ("LOCAL", home_team, away_team, pred_local),
                ("VISITA", away_team, home_team, pred_visita),
            ]:
                bajas_eq = [b for b in bajas_juego if norm_text(b["equipo"]) == norm_text(eq_n)]
                equipos_out.append({
                    "equipo": eq_n,
                    "liga": liga,
                    "rival": riv_n,
                    "condicion": cond,
                    "pace": cfg["pace_base"],
                    "puntos_proy": pts_p,
                    "off_rtg": 114.2 if liga == "NBA" else 0.0,
                    "def_rtg": 112.8 if liga == "NBA" else 0.0,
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
    elif liga == "NHL":
        if "goal" in c:
            return "Goles"
        if "assist" in c:
            return "Asistencias"
        if "point" in c:
            return "Puntos"
    elif liga == "NFL":
        if "pass" in c:
            return "Yardas Pase"
        if "rush" in c:
            return "Yardas Acarreo"
        if "receiv" in c:
            return "Yardas Recepción"
    return None


def construir_props_combinados(partidos, props_map):
    props_finales = []
    usados = set()

    # Crear índice por jugador desde ESPN para asociar equipo/partido a cada línea real
    indice_jugadores = {}
    for g in partidos:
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
            # Buscar coincidencia parcial por apellido si existe en la cartelera de hoy
            apellido = j_norm.split(" ")[-1] if j_norm else ""
            if len(apellido) >= 4:
                for k_j, v_j in indice_jugadores.items():
                    if v_j["liga"] == liga and apellido in k_j:
                        meta = v_j
                        break

        if meta:
            equipo = meta["equipo"]
            rival = meta["rival"]
            partido = meta["partido"]
            base_avg = meta["promedios"].get(merc, linea)
        else:
            # Si no apareció en líderes ESPN, asignarlo al primer juego activo de su liga
            juegos_liga = [p for p in partidos if p["liga"] == liga]
            if not juegos_liga:
                continue
            g0 = juegos_liga[0]
            equipo = g0["local"]
            rival = g0["visitante"]
            partido = f"{g0['visitante_abbr']} @ {g0['local_abbr']}"
            base_avg = linea

        # Ajuste ligero determinístico sobre promedio para estimar proyección inicial antes de Monte Carlo
        factor = 1.04 if base_avg >= linea else 0.96
        proy = round(max(0.5, (base_avg * 0.65 + linea * 0.35) * factor), 1)
        lado = "OVER" if proy >= linea else "UNDER"
        momio_sel = mo if lado == "OVER" else mu

        imp = (abs(momio_sel) / (abs(momio_sel) + 100.0) * 100.0) if momio_sel < 0 else (100.0 / (momio_sel + 100.0) * 100.0)
        diff_rel = abs(proy - linea) / max(linea, 1.0)
        prob = round(min(74.0, max(51.5, 53.0 + diff_rel * 38.0)), 1)
        edge = round(prob - imp, 2)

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
            "proyeccion": proy,
            "media_sim": proy,
            "std": round(max(1.2, linea * 0.24), 2),
            "lado": lado,
            "probabilidad": prob,
            "prob_over": prob if lado == "OVER" else round(100.0 - prob, 1),
            "prob_under": prob if lado == "UNDER" else round(100.0 - prob, 1),
            "momio": momio_sel,
            "momio_over": mo,
            "momio_under": mu,
            "odds": momio_sel,
            "bookmaker": bk,
            "edge": edge,
            "minutos": 33.5 if liga == "NBA" else 19.5,
            "usage_delta": 1.8 if liga == "NBA" else 0.0,
            "fga_proy": round(linea * 0.72, 1) if merc == "Puntos" else 0.0,
            "pot_ast": round(linea * 1.65, 1) if merc == "Asistencias" else 0.0,
            "razon": f"Línea {bk}: {linea} (O {mo:+d} / U {mu:+d}) · Proy. {proy}",
        })

    # 2. Completar con líderes de ESPN si hubo pocos props desde la API
    if len(props_finales) < 25:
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
                linea = round(avg * 2.0) / 2.0
                if linea <= 0.5:
                    linea = 0.5
                proy = round(avg * 1.03, 1)
                lado = "OVER" if proy >= linea else "UNDER"
                prob = round(min(68.0, 52.5 + (abs(proy - linea) / max(linea, 1.0)) * 30.0), 1)
                edge = round(prob - 52.38, 2)

                props_finales.append({
                    "id": f"prop_{len(props_finales)+1}",
                    "liga": liga,
                    "jugador": j_info["jugador"],
                    "equipo": j_info["equipo"],
                    "rival": j_info["rival"],
                    "partido": j_info["partido"],
                    "mercado": merc,
                    "linea": linea,
                    "proyeccion": proy,
                    "media_sim": proy,
                    "std": round(max(1.2, linea * 0.25), 2),
                    "lado": lado,
                    "probabilidad": prob,
                    "prob_over": prob if lado == "OVER" else round(100.0 - prob, 1),
                    "prob_under": prob if lado == "UNDER" else round(100.0 - prob, 1),
                    "momio": -110,
                    "momio_over": -110,
                    "momio_under": -110,
                    "odds": -110,
                    "bookmaker": "Consenso Base",
                    "edge": edge,
                    "minutos": 32.0 if liga == "NBA" else 18.5,
                    "usage_delta": 0.0,
                    "fga_proy": 0.0,
                    "pot_ast": 0.0,
                    "razon": f"Promedio reciente {avg:.1f} vs línea estimada {linea} (sin cuota API activa)",
                })

    return props_finales


def main():
    os.makedirs(SITIO_DIR, exist_ok=True)
    ahora_mst = datetime.now(TZ_MST)
    fecha_iso = ahora_mst.strftime("%Y-%m-%d")
    fecha_mst_str = ahora_mst.strftime("%d/%m/%Y")
    hora_mst_str = ahora_mst.strftime("%H:%M MST")
    fecha_yyyymmdd = ahora_mst.strftime("%Y%m%d")

    print(f"=== PropLab Ingesta | Fecha MST (Hermosillo): {fecha_mst_str} {hora_mst_str} ===")
    if not API_KEY:
        print("[ODDS][AVISO] El secreto PROPLINE_API_KEY está vacío. Se usará consenso base (-110).")

    partidos, equipos_out, box_scores = obtener_partidos_espn(fecha_iso, fecha_yyyymmdd)
    ligas_activas = sorted(list({p["liga"] for p in partidos})) or ["NBA", "NHL", "NFL"]

    props_map = cargar_cache_odds(fecha_iso)
    nuevos = descargar_odds_propline(fecha_iso, props_map)
    if nuevos == 0:
        nuevos = descargar_odds_theoddsapi(fecha_iso, ligas_activas, props_map)

    if props_map:
        guardar_cache_odds(fecha_iso, props_map)

    props = construir_props_combinados(partidos, props_map)

    # Limpiar campo interno temporal de partidos
    for g in partidos:
        g.pop("_jugadores_esp", None)

    reales_count = sum(1 for p in props if p.get("momio") != -110 or p.get("momio_over") != -110 or p.get("momio_under") != -110)
    print(f"[OK] Partidos filtrados HOY ({fecha_mst_str} MST): {len(partidos)}")
    print(f"[OK] Player Props generados HOY: {len(props)}")
    print(f"[ODDS] Props con momio real de casa de apuestas: {reales_count} / {len(props)}")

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
