import json
import os
import time
import urllib.error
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
        headers={"User-Agent": "Mozilla/5.0 (PropLab Analytics; +https://github.com)"},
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


def _equipos_que_jugaron_ayer(sport: str, league: str, fecha_ayer: str) -> set:
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard?dates={fecha_ayer}"
    data = _get_json(url)
    equipos = set()
    for ev in data.get("events", []):
        for comp in ev.get("competitions", []):
            for c in comp.get("competitors", []):
                abbr = c.get("team", {}).get("abbreviation", "").upper()
                if abbr:
                    equipos.add(abbr)
    return equipos


def _obtener_lesionados_equipo(sport: str, league: str, team_id: str) -> tuple:
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/teams/{team_id}/injuries"
    data = _get_json(url)
    outs = []
    gtds = []
    for item in data.get("injuries", []):
        nombre = item.get("athlete", {}).get("displayName", "")
        status = (item.get("status") or "").upper()
        if not nombre:
            continue
        if any(k in status for k in ("OUT", "DOUBTFUL", "IR", "SUSP")):
            outs.append(nombre)
        elif any(k in status for k in ("QUESTIONABLE", "DAY-TO-DAY", "GTD")):
            gtds.append(nombre)
    return outs, gtds


def _obtener_roster_equipo(sport: str, league: str, team_id: str) -> list:
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/teams/{team_id}/roster"
    data = _get_json(url)
    atletas = []
    # NBA/NHL devuelven athletes directamente; NFL agrupa por offense/defense
    raw_list = data.get("athletes", [])
    for entry in raw_list:
        if "items" in entry:
            for item in entry.get("items", []):
                atletas.append(item)
        else:
            atletas.append(entry)
    return atletas


def _parsear_valor_gamelog(col_name: str, val_raw: str) -> float:
    val_str = str(val_raw or "0").strip()
    if "-" in val_str and not val_str.startswith("-"):
        # Ej. "3-7" en triples -> tomar encestados (3)
        val_str = val_str.split("-")[0]
    try:
        return float(val_str)
    except ValueError:
        return 0.0


def _actualizar_gamelog_jugador(
    sport: str,
    league: str,
    athlete_id: str,
    nombre: str,
    posicion: str,
    equipo_abbr: str,
    cache_logs: dict,
) -> None:
    hoy_iso = datetime.now(TZ_HERMOSILLO).strftime("%Y-%m-%d")
    existente = cache_logs.get(str(athlete_id), {})
    if existente.get("updated_date") == hoy_iso and len(existente.get("logs", [])) >= 5:
        return

    url = f"https://site.web.api.espn.com/apis/common/v3/sports/{sport}/{league}/athletes/{athlete_id}/gamelog"
    data = _get_json(url)
    time.sleep(0.18)

    names = [n.upper() for n in data.get("names", [])]
    events_meta = data.get("events", {})
    if not names or not events_meta:
        return

    logs_nuevos = []
    for st in data.get("seasonTypes", []):
        for cat in st.get("categories", []):
            cat_name = (cat.get("name") or "").lower()
            for ev in cat.get("events", []):
                eid = str(ev.get("eventId", ""))
                meta = events_meta.get(eid, {})
                raw_stats = ev.get("stats", [])
                if not eid or not raw_stats:
                    continue

                stats_dict = {}
                for idx, cname in enumerate(names):
                    if idx >= len(raw_stats):
                        break
                    val_txt = str(raw_stats[idx])
                    if cname in ("MIN", "TOI"):
                        stats_dict[cname] = val_txt
                    else:
                        num = _parsear_valor_gamelog(cname, val_txt)
                        if league == "nfl" and cname == "YDS":
                            if "pass" in cat_name:
                                stats_dict["PASS_YDS"] = num
                            elif "rush" in cat_name:
                                stats_dict["RUSH_YDS"] = num
                            elif "receiv" in cat_name:
                                stats_dict["REC_YDS"] = num
                        else:
                            stats_dict[cname] = num

                logs_nuevos.append({
                    "event_id": eid,
                    "fecha": (meta.get("gameDate") or "")[:10],
                    "rival": meta.get("opponent", {}).get("abbreviation", "RIV"),
                    "local": meta.get("atVs", "vs") == "vs",
                    "stats": stats_dict,
                })

    if logs_nuevos:
        # Eliminar duplicados por event_id
        unicos = {}
        for lg in logs_nuevos:
            if lg["event_id"] not in unicos:
                unicos[lg["event_id"]] = lg
            else:
                unicos[lg["event_id"]]["stats"].update(lg["stats"])

        lista_ordenada = sorted(unicos.values(), key=lambda x: x["fecha"], reverse=True)
        cache_logs[str(athlete_id)] = {
            "nombre": nombre,
            "posicion": posicion,
            "equipo": equipo_abbr,
            "deporte": league,
            "updated_date": hoy_iso,
            "logs": lista_ordenada[:35],
        }


def _obtener_momios_reales_opcional() -> dict:
    """Si existe ODDS_API_KEY en entorno, descarga líneas reales; si no, usa caché o vacío."""
    api_key = os.environ.get("ODDS_API_KEY", "").strip()
    cache = _cargar_json(CACHE_PROPS_PATH, {})
    if not api_key:
        return cache if isinstance(cache, dict) else {}

    # Refrescar cada 30 min máximo para cuidar cuota
    ahora_ts = time.time()
    if cache.get("_ts") and (ahora_ts - cache["_ts"]) < 1800 and cache.get("props"):
        return cache["props"]

    props_map = {}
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
        ev_url = f"https://api.the-odds-api.com/v4/sports/{skey}/events?apiKey={api_key}"
        eventos = _get_json(ev_url)
        if not isinstance(eventos, list):
            continue
        for ev in eventos[:8]:
            eid = ev.get("id")
            if not eid:
                continue
            p_url = (
                f"https://api.the-odds-api.com/v4/sports/{skey}/events/{eid}/odds"
                f"?apiKey={api_key}&regions=us&markets={markets_str}&oddsFormat=american"
            )
            pdata = _get_json(p_url)
            time.sleep(0.35)
            for bk in pdata.get("bookmakers", [])[:2]:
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
                        entry = props_map.setdefault(clave, {"linea": float(punto), "momio_over": -110, "momio_under": -110})
                        if lado == "over":
                            entry["linea"] = float(punto)
                            entry["momio_over"] = int(precio)
                        elif lado == "under":
                            entry["momio_under"] = int(precio)

    if props_map:
        _guardar_json(CACHE_PROPS_PATH, {"_ts": ahora_ts, "props": props_map})
        return props_map
    return cache.get("props", {}) if isinstance(cache, dict) else {}


def ejecutar_actualizacion() -> None:
    ayer, hoy, manana, actualizado_mst = _fechas_hermosillo()
    cache_logs = _cargar_json(CACHE_LOGS_PATH, {})
    lineas_props = _obtener_momios_reales_opcional()

    partidos_todos = []
    equipos_procesados = set()

    for league, (sport, liga_espn) in LIGAS.items():
        equipos_ayer = _equipos_que_jugaron_ayer(sport, liga_espn, ayer)
        eventos_vistos = set()

        for fecha_q in (hoy, manana):
            sb_url = f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{liga_espn}/scoreboard?dates={fecha_q}"
            sb = _get_json(sb_url)

            for ev in sb.get("events", []):
                eid = str(ev.get("id", ""))
                if not eid or eid in eventos_vistos:
                    continue

                # Filtrar estrictamente al día de hoy en Hermosillo MST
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

                odds_list = comp.get("odds", [])
                linea_total = None
                spread_txt = ""
                if odds_list:
                    linea_total = odds_list[0].get("overUnder")
                    spread_txt = odds_list[0].get("details", "")

                info_lados = {}
                for tag, cobj in (("local", home_c), ("visita", away_c)):
                    t = cobj.get("team", {})
                    tid = str(t.get("id", ""))
                    abbr = t.get("abbreviation", "EQ").upper()
                    nombre_eq = t.get("displayName", abbr)
                    logo = t.get("logo", "")

                    records = cobj.get("records", [])
                    record_str = records[0].get("summary", "0-0") if records else "0-0"

                    outs, gtds = _obtener_lesionados_equipo(sport, liga_espn, tid)

                    # Descargar roster y game logs de rotación (top 13 jugadores)
                    clave_eq_proc = f"{league}:{tid}"
                    if tid and clave_eq_proc not in equipos_procesados:
                        equipos_procesados.add(clave_eq_proc)
                        roster = _obtener_roster_equipo(sport, liga_espn, tid)
                        for atl in roster[:14]:
                            aid = str(atl.get("id", ""))
                            aname = atl.get("displayName", "")
                            apos = atl.get("position", {}).get("abbreviation", "")
                            if aid and aname:
                                _actualizar_gamelog_jugador(
                                    sport, liga_espn, aid, aname, apos, abbr, cache_logs
                                )

                    info_lados[tag] = {
                        "id": tid,
                        "abbr": abbr,
                        "nombre": nombre_eq,
                        "logo": logo,
                        "record": record_str,
                        "es_b2b": abbr in equipos_ayer,
                        "lesionados_out": outs,
                        "lesionados_gtd": gtds,
                        "racha_l5": record_str,
                        "win_pct_l5": 0.5,
                    }

                partido_obj = {
                    "id": eid,
                    "deporte": league,
                    "hora_mst": hora_mst,
                    "estado": ev.get("status", {}).get("type", {}).get("shortDetail", "Programado"),
                    "spread_mercado": spread_txt,
                    "linea_total": linea_total,
                    "local": info_lados["local"],
                    "visita": info_lados["visita"],
                }
                partido_obj["analisis"] = simular_y_analizar_partido(partido_obj)
                partidos_todos.append(partido_obj)

    _guardar_json(CACHE_LOGS_PATH, cache_logs)

    fichas_jugadores, picks_categorizados = procesar_jugadores_y_picks(
        cache_logs, partidos_todos, lineas_props
    )

    salida_final = {
        "actualizado_mst": actualizado_mst,
        "resumen": {
            "total_partidos": len(partidos_todos),
            "total_jugadores": len(fichas_jugadores),
            "nba": sum(1 for p in partidos_todos if p["deporte"] == "nba"),
            "nhl": sum(1 for p in partidos_todos if p["deporte"] == "nhl"),
            "nfl": sum(1 for p in partidos_todos if p["deporte"] == "nfl"),
        },
        "partidos": partidos_todos,
        "picks_categorizados": picks_categorizados,
        "jugadores_fichas": fichas_jugadores,
    }

    _guardar_json("data.json", salida_final)
    _guardar_json(os.path.join("sitio", "data.json"), salida_final)
    print(f"PropLab actualizado: {len(partidos_todos)} partidos, {len(fichas_jugadores)} jugadores.")


if __name__ == "__main__":
    ejecutar_actualizacion()
