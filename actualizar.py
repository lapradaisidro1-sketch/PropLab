"""Descarga estadisticas reales de NBA, NHL y NFL (solo stats/calendario, CERO momios de ESPN)
para partidos de HOY hasta 2 DIAS SIGUIENTES en hora de Hermosillo, Sonora (MST, UTC-7)
y construye sitio/data.json."""
import json
import math
import os
import time
import urllib.parse
import urllib.request
import datetime as dt
import pandas as pd

ZONA = dt.timezone(dt.timedelta(hours=-7))  # Hermosillo, Sonora (MST fijo)
AHORA = dt.datetime.now(ZONA)
HOY = AHORA.date()
DIAS_ADELANTE = 2  # Hoy + hasta 2 dias siguientes (3 dias en total)

SDV = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download"
NFLV = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{}.csv"
NFL_JUEGOS = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
NHL_SKATER = "https://api.nhle.com/stats/rest/en/skater/summary"
NHL_GOALIE = "https://api.nhle.com/stats/rest/en/goalie/summary"
ESPN_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard?dates={}&limit=200"

NBA_TEMP = HOY.year + 1 if HOY.month >= 9 else HOY.year
NFL_TEMP = HOY.year if HOY.month >= 8 else HOY.year - 1
NHL_TEMP = HOY.year if HOY.month >= 9 else HOY.year - 1

NORM_TEAM = {
    # NBA
    "GS": "GSW", "SA": "SAS", "NO": "NOP", "NY": "NYK", "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX",
    # NHL
    "TB": "TBL", "NJ": "NJD", "LA": "LAK", "SJ": "SJS", "MON": "MTL", "WAS": "WSH",
    # NFL
    "JAC": "JAX", "WSH": "WAS", "LA": "LAR"
}


def norm_eq(ab, liga=""):
    if not ab:
        return ""
    ab = str(ab).strip().upper()
    if liga == "NHL" and ab == "WAS":
        return "WSH"
    if liga == "NFL" and ab == "LA":
        return "LAR"
    return NORM_TEAM.get(ab, ab)


def num(x):
    try:
        v = float(x)
        return 0 if math.isnan(v) else int(round(v))
    except (TypeError, ValueError):
        return 0


def flt(x, dec=1):
    try:
        v = float(x)
        return 0.0 if math.isnan(v) else round(v, dec)
    except (TypeError, ValueError):
        return 0.0


def bajar_json(url, intentos=3):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PropLab/3.0"})
            with urllib.request.urlopen(req, timeout=35) as r:
                return json.load(r)
        except Exception:
            if i == intentos - 1:
                raise
            time.sleep(1.5 * (i + 1))


def calendario_espn(ruta, liga):
    """Obtiene SOLO fechas, horarios (Hermosillo MST) y cruces de HOY hasta +2 dias (sin momios)."""
    prox = {}
    for delta in range(DIAS_ADELANTE + 1):
        d = HOY + dt.timedelta(days=delta)
        try:
            data = bajar_json(ESPN_SCOREBOARD.format(ruta, d.strftime("%Y%m%d")))
        except Exception as ex:
            print(f"Aviso calendario {liga} {d}: {ex}")
            continue
        for ev in data.get("events", []):
            estado = ev.get("status", {}).get("type", {}).get("state", "")
            if estado == "post":
                continue
            inicio = dt.datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ZONA)
            if not (HOY <= inicio.date() <= HOY + dt.timedelta(days=DIAS_ADELANTE)):
                continue
            comp = ev["competitions"][0]
            lados = {c["homeAway"]: c for c in comp.get("competitors", [])}
            if set(lados) != {"home", "away"}:
                continue
            h = norm_eq(lados["home"]["team"].get("abbreviation"), liga)
            v = norm_eq(lados["away"]["team"].get("abbreviation"), liga)
            t_str = inicio.strftime("%d/%m %H:%M")
            iso_str = inicio.isoformat()
            day_offset = (inicio.date() - HOY).days
            prox.setdefault(h, {"opp": v, "home": True, "time": t_str, "iso": iso_str, "day_offset": day_offset})
            prox.setdefault(v, {"opp": h, "home": False, "time": t_str, "iso": iso_str, "day_offset": day_offset})
    return prox


def calcular_racha(valores, linea, lado="over"):
    racha = 0
    for v in valores:
        ok = v > linea if lado == "over" else v < linea
        if ok:
            racha += 1
        else:
            break
    return racha


def impacto_companeros(df, actual, u, mercados):
    """Analiza el rendimiento del jugador CON vs SIN sus 6 companeros de mayor participacion."""
    try:
        eq = df[(df["team"] == u["team"]) & df["cur"] & (df["pid"] != u["pid"])]
        act_eq = actual[actual["team"] == u["team"]]
        if len(act_eq) < 5 or eq.empty:
            return []
        t = eq.groupby("pid").agg(
            nombre=("name", "first"),
            mi=("min", "mean"),
            vo=("vol", "mean"),
            n=("date", "count"),
        )
        t = t[t["n"] >= 4].assign(k=lambda x: x["mi"] if x["mi"].max() > 0 else x["vo"]).nlargest(6, "k")
        res = []
        for pid, r in t.iterrows():
            fechas_con = set(eq[eq["pid"] == pid]["date"])
            con = act_eq[act_eq["date"].isin(fechas_con)]
            sin = act_eq[~act_eq["date"].isin(fechas_con)]
            if len(con) >= 3 and len(sin) >= 2:
                diffs = {}
                for m in mercados:
                    c_mean = float(con[m].mean())
                    s_mean = float(sin[m].mean())
                    diffs[m] = [round(c_mean, 1), round(s_mean, 1)]
                res.append({
                    "name": str(r["nombre"]),
                    "with_games": int(len(con)),
                    "without_games": int(len(sin)),
                    "n": int(len(sin)),
                    "status": "",
                    "out": False,
                    "d": diffs,
                })
        return res
    except Exception:
        return []


def armar_jugadores(df, mercados, proximos, filtro_fn):
    if df.empty or not proximos:
        return []
    df = df.sort_values("date", ascending=False)
    cur_df = df[df["cur"]]
    # Defensa vs Posicion (DvP) en temporada actual
    juego = cur_df.groupby(["opp", "pos", "date"])[mercados].sum()
    permitido = juego.groupby(level=["opp", "pos"]).mean()
    promedio = permitido.groupby(level="pos").mean()
    ranking = permitido.groupby(level="pos").rank(method="first")
    equipos_cnt = permitido.groupby(level="pos").size()

    jugadores = []
    for pid, g in df.groupby("pid", sort=False):
        u = g.iloc[0]
        actual = g[g["cur"]]
        eq = u["team"]
        if len(actual) < 3 or eq not in proximos or not filtro_fn(u["pos"], actual):
            continue
        sig = proximos[eq]
        rival, pos = sig["opp"], u["pos"]
        log = pd.concat([g.head(max(40, len(actual))), g[g["opp"] == rival].head(10)])
        log = log.drop_duplicates("date").sort_values("date", ascending=False)

        props, dvp = [], {}
        for m in mercados:
            s_l10 = actual[m].head(10)
            s_cur = actual[m]
            media = (float(s_l10.mean()) * 0.6 + float(s_cur.mean()) * 0.4)
            min_umbral = 0.25 if m in ("td", "tpm", "g", "stl", "blk", "pass_td") else 1.5
            if media < min_umbral:
                continue
            ref_line = max(0.5, math.floor(media) + 0.5)
            std_val = round(float(s_cur.std(ddof=0)) if len(s_cur) > 1 else max(0.5, media * 0.35), 2)
            vals_recientes = [float(x) for x in s_cur.tolist()]
            props.append({
                "m": m,
                "line": ref_line,
                "ref_line": ref_line,
                "over": None,
                "under": None,
                "has_real_odds": False,
                "std": std_val,
                "streak_over": calcular_racha(vals_recientes, ref_line, "over"),
                "streak_under": calcular_racha(vals_recientes, ref_line, "under"),
            })
            if (rival, pos) in permitido.index and promedio.loc[pos, m] > 0:
                dvp[m] = {
                    "rank": int(ranking.loc[(rival, pos), m]),
                    "of": int(equipos_cnt[pos]),
                    "allowed": round(float(permitido.loc[(rival, pos), m]), 1),
                    "avg": round(float(promedio.loc[pos, m]), 1),
                }
        if not props:
            continue
        cols = ["date", "opp", "home", "cur", "min", "vol"] + mercados
        jugadores.append({
            "id": str(pid),
            "name": str(u["name"]),
            "pos": str(pos),
            "team": eq,
            "opp": rival,
            "home": bool(sig["home"]),
            "time": sig["time"],
            "iso": sig.get("iso", ""),
            "day_offset": int(sig.get("day_offset", 0)),
            "inj": "",
            "inj_detail": "",
            "props": props,
            "dvp": dvp,
            "log": log[cols].to_dict("records"),
            "imp": impacto_companeros(df, actual, u, mercados),
        })
    return jugadores


def nba():
    prox = calendario_espn("basketball/nba", "NBA")
    if not prox:
        return []
    filas = []
    for anio in (NBA_TEMP - 1, NBA_TEMP):
        try:
            d = pd.read_parquet(f"{SDV}/espn_nba_player_boxscores/player_box_{anio}.parquet")
        except Exception as ex:
            print(f"Aviso parquet NBA {anio}: {ex}")
            continue
        d = d[d["season_type"].isin([2, 3]) & d["minutes"].notna() & (d["minutes"].astype(float) > 0)]
        for r in d.to_dict("records"):
            p, rb, a = num(r["points"]), num(r["rebounds"]), num(r["assists"])
            st, bk = num(r.get("steals")), num(r.get("blocks"))
            filas.append({
                "pid": num(r["athlete_id"]),
                "name": r["athlete_display_name"],
                "pos": r.get("athlete_position_abbreviation") or "G-F",
                "team": norm_eq(r["team_abbreviation"], "NBA"),
                "opp": norm_eq(r["opponent_team_abbreviation"], "NBA"),
                "home": r["home_away"] == "home",
                "date": str(r["game_date"])[:10],
                "cur": anio == NBA_TEMP,
                "min": num(r["minutes"]),
                "vol": num(r["field_goals_attempted"]),
                "pts": p,
                "reb": rb,
                "ast": a,
                "tpm": num(r["three_point_field_goals_made"]),
                "pra": p + rb + a,
                "pr": p + rb,
                "pa": p + a,
                "ra": rb + a,
                "stl": st,
                "blk": bk,
            })
    mercados = ["pts", "reb", "ast", "tpm", "pra", "pr", "pa", "ra", "stl", "blk"]
    return armar_jugadores(pd.DataFrame(filas), mercados, prox, lambda pos, g: g["min"].head(10).mean() >= 16)


def nfl():
    prox = calendario_espn("football/nfl", "NFL")
    if not prox:
        return []
    juegos = pd.read_csv(NFL_JUEGOS)
    fechas = {}
    for r in juegos[juegos["season"] >= NFL_TEMP - 1].to_dict("records"):
        for eq in (r["home_team"], r["away_team"]):
            fechas[(r["season"], r["week"], norm_eq(eq, "NFL"))] = (r["gameday"], eq == r["home_team"])
    filas = []
    for anio in (NFL_TEMP - 1, NFL_TEMP):
        try:
            d = pd.read_csv(NFLV.format(anio), low_memory=False)
        except Exception as ex:
            print(f"Aviso nflverse {anio}: {ex}")
            continue
        d = d[d["position"].isin(["QB", "RB", "WR", "TE"])]
        for r in d.to_dict("records"):
            eq = norm_eq(r["team"], "NFL")
            info = fechas.get((anio, r["week"], eq))
            if not info:
                continue
            pos = r["position"]
            att = num(r.get("attempts"))
            car = num(r.get("carries"))
            tgt = num(r.get("targets"))
            vol = att if pos == "QB" else car + tgt
            rush_y = num(r.get("rushing_yards"))
            rec_y = num(r.get("receiving_yards"))
            td = num(r.get("rushing_tds")) + num(r.get("receiving_tds")) + (num(r.get("passing_tds")) if pos == "QB" else 0)
            filas.append({
                "pid": r["player_id"],
                "name": r["player_display_name"],
                "pos": pos,
                "team": eq,
                "opp": norm_eq(r["opponent_team"], "NFL"),
                "home": info[1],
                "date": info[0],
                "cur": anio == NFL_TEMP,
                "min": 0,
                "vol": vol,
                "pass": num(r.get("passing_yards")),
                "comp": num(r.get("completions")),
                "pass_td": num(r.get("passing_tds")),
                "rush": rush_y,
                "carries": car,
                "rec_yds": rec_y,
                "rec": num(r.get("receptions")),
                "rush_rec": rush_y + rec_y,
                "td": td,
            })
    mercados = ["pass", "comp", "pass_td", "rush", "carries", "rec_yds", "rec", "rush_rec", "td"]
    return armar_jugadores(pd.DataFrame(filas), mercados, prox, lambda pos, g: g["vol"].head(5).mean() >= (14 if pos == "QB" else 3.5))


def nhl():
    prox = calendario_espn("hockey/nhl", "NHL")
    if not prox:
        return []
    filas = []
    for anio in (NHL_TEMP - 1, NHL_TEMP):
        for mes in (10, 11, 12, 1, 2, 3, 4, 5, 6):
            a = anio if mes >= 10 else anio + 1
            desde = dt.date(a, mes, 1)
            if desde > HOY:
                continue
            hasta = (desde + dt.timedelta(days=32)).replace(day=1)
            filtro = f'seasonId={anio}{anio + 1} and gameTypeId=2 and gameDate>="{desde}" and gameDate<"{hasta}"'
            n = 0
            while True:
                q = urllib.parse.urlencode({
                    "isGame": "true",
                    "isAggregate": "false",
                    "start": n,
                    "limit": 100,
                    "sort": '[{"property":"gameId"},{"property":"playerId"}]',
                    "cayenneExp": filtro,
                })
                try:
                    r = bajar_json(f"{NHL_SKATER}?{q}")
                except Exception:
                    break
                batch = r.get("data", [])
                for x in batch:
                    pos = "D" if x.get("positionCode") == "D" else "F"
                    filas.append({
                        "pid": x["playerId"],
                        "name": x["skaterFullName"],
                        "pos": pos,
                        "team": norm_eq(x["teamAbbrev"], "NHL"),
                        "opp": norm_eq(x["opponentTeamAbbrev"], "NHL"),
                        "home": x.get("homeRoad") == "H",
                        "date": str(x["gameDate"])[:10],
                        "cur": anio == NHL_TEMP,
                        "min": round((x.get("timeOnIcePerGame") or 0) / 60),
                        "vol": num(x.get("shots")),
                        "g": num(x.get("goals")),
                        "as": num(x.get("assists")),
                        "pt": num(x.get("points")),
                        "sog": num(x.get("shots")),
                        "ppp": num(x.get("ppPoints")),
                        "sv": 0,
                    })
                n += len(batch)
                if not batch or n >= r.get("total", 0):
                    break
            # Porteros (Saves)
            n_g = 0
            while True:
                qg = urllib.parse.urlencode({
                    "isGame": "true",
                    "isAggregate": "false",
                    "start": n_g,
                    "limit": 100,
                    "sort": '[{"property":"gameId"},{"property":"playerId"}]',
                    "cayenneExp": filtro,
                })
                try:
                    rg = bajar_json(f"{NHL_GOALIE}?{qg}")
                except Exception:
                    break
                batch_g = rg.get("data", [])
                for x in batch_g:
                    if (x.get("timeOnIce") or 0) < 1800:
                        continue
                    filas.append({
                        "pid": x["playerId"],
                        "name": x["goalieFullName"],
                        "pos": "G",
                        "team": norm_eq(x["teamAbbrev"], "NHL"),
                        "opp": norm_eq(x["opponentTeamAbbrev"], "NHL"),
                        "home": x.get("homeRoad") == "H",
                        "date": str(x["gameDate"])[:10],
                        "cur": anio == NHL_TEMP,
                        "min": round((x.get("timeOnIce") or 0) / 60),
                        "vol": num(x.get("shotsAgainst")),
                        "g": 0,
                        "as": 0,
                        "pt": 0,
                        "sog": 0,
                        "ppp": 0,
                        "sv": num(x.get("saves")),
                    })
                n_g += len(batch_g)
                if not batch_g or n_g >= rg.get("total", 0):
                    break
    mercados = ["g", "as", "pt", "sog", "ppp", "sv"]
    return armar_jugadores(pd.DataFrame(filas), mercados, prox, lambda pos, g: g["min"].head(10).mean() >= 11)


if __name__ == "__main__":
    salida = {
        "updated": AHORA.strftime("%Y-%m-%d %H:%M MST"),
        "updated_date": HOY.isoformat(),
        "window_days": DIAS_ADELANTE,
        "days": [
            {"offset": i, "date": (HOY + dt.timedelta(days=i)).isoformat(), "label": ["Hoy", "Mañana", "Pasado mañana"][i], "dm": (HOY + dt.timedelta(days=i)).strftime("%d/%m")}
            for i in range(DIAS_ADELANTE + 1)
        ],
        "errors": [],
    }
    for liga, fn in (("NBA", nba), ("NHL", nhl), ("NFL", nfl)):
        try:
            salida[liga] = fn()
            print(f"{liga}: {len(salida[liga])} jugadores activos en ventana de 3 dias")
        except Exception as e:
            salida[liga] = []
            salida["errors"].append(f"{liga}: {e}")
            print("ERROR", liga, repr(e))

    os.makedirs("sitio", exist_ok=True)
    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, separators=(",", ":"))
