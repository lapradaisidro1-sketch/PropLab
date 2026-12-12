"""Descarga MOMIOS REALES (Player Props + Game Lines: Moneyline, Spread, Totals)
de casas de apuestas reales (PropLine API y/o The Odds API) para NBA, NHL y NFL
de HOY hasta 2 DIAS SIGUIENTES. CERO momios de ESPN y CERO momios falsos -110."""
import json
import math
import os
import time
import unicodedata
import urllib.parse
import urllib.request
import datetime as dt

ZONA = dt.timezone(dt.timedelta(hours=-7))  # Hermosillo, Sonora (MST)
AHORA = dt.datetime.now(ZONA)
HOY = AHORA.date()
DIAS_ADELANTE = 2

PROPLINE_BASE = "https://api.prop-line.com/v1/sports"
ODDSAPI_BASE = "https://api.the-odds-api.com/v4/sports"

CASAS_PREF = [
    "pinnacle", "draftkings", "fanduel", "betmgm", "caesars",
    "bet365", "bovada", "betonlineag", "hardrockbet", "coderemx", "strendus"
]

MAPA_PROPS = {
    "NBA": {
        "player_points": "pts",
        "player_rebounds": "reb",
        "player_assists": "ast",
        "player_threes": "tpm",
        "player_points_rebounds_assists": "pra",
        "player_points_rebounds": "pr",
        "player_points_assists": "pa",
        "player_rebounds_assists": "ra",
        "player_steals": "stl",
        "player_blocks": "blk",
    },
    "NHL": {
        "player_goals": "g",
        "player_assists": "as",
        "player_points": "pt",
        "player_shots_on_goal": "sog",
        "player_power_play_points": "ppp",
        "player_total_saves": "sv",
    },
    "NFL": {
        "player_pass_yds": "pass",
        "player_pass_completions": "comp",
        "player_pass_tds": "pass_td",
        "player_rush_yds": "rush",
        "player_rush_attempts": "carries",
        "player_reception_yds": "rec_yds",
        "player_receptions": "rec",
        "player_rush_reception_yds": "rush_rec",
        "player_anytime_td": "td",
    },
}

DEPORTE_KEYS = {
    "NBA": ["basketball_nba"],
    "NHL": ["icehockey_nhl", "hockey_nhl"],
    "NFL": ["americanfootball_nfl", "football_nfl"],
}


def limpio(texto):
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    partes = "".join(c for c in t if c.isalnum() or c == " ").split()
    return " ".join(p for p in partes if p not in ("jr", "sr", "ii", "iii", "iv"))


def palabras_eq(nombre):
    t = unicodedata.normalize("NFKD", str(nombre or "")).encode("ascii", "ignore").decode().lower()
    stop = {"the", "club", "city", "united", "new", "los", "san", "st", "state"}
    return {w for w in "".join(c if c.isalnum() else " " for c in t).split() if len(w) > 2 and w not in stop}


def impl_prob(amer):
    if amer is None or amer == 0:
        return None
    return 100.0 / (amer + 100.0) if amer > 0 else (-amer) / (-amer + 100.0)


def no_vig(over_am, under_am):
    po, pu = impl_prob(over_am), impl_prob(under_am)
    if not po or not pu or (po + pu) <= 0:
        return None, None
    s = po + pu
    return round(po / s, 4), round(pu / s, 4)


def pedir_json(url, headers=None, intentos=3):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers=headers or {"User-Agent": "PropLab/3.0"})
            with urllib.request.urlopen(req, timeout=35) as r:
                return json.load(r)
        except Exception as ex:
            if i == intentos - 1:
                raise
            time.sleep(1.2 * (i + 1))


def detectar_deporte_propline(clave, liga, disponibles):
    for k in DEPORTE_KEYS[liga]:
        if k in disponibles:
            return k
    return DEPORTE_KEYS[liga][0]


def extraer_game_odds(evento):
    """Extrae mejores momios reales de Moneyline, Spread y Total entre todas las casas."""
    casas = {b["key"]: b for b in evento.get("bookmakers", [])}
    orden = [k for k in CASAS_PREF if k in casas] + [k for k in casas if k not in CASAS_PREF]
    home_name = evento.get("home_team", "")
    away_name = evento.get("away_team", "")

    h2h_books, spread_books, total_books = [], [], []
    for k in orden:
        b = casas[k]
        title = b.get("title", k)
        for m in b.get("markets", []):
            if m.get("suspended_at") or m.get("line_type", "main") != "main":
                continue
            mk = m.get("key")
            outs = m.get("outcomes", [])
            if mk == "h2h":
                hp = ap = None
                for o in outs:
                    if o.get("name") == home_name or o.get("side") == "home":
                        hp = o.get("price")
                    elif o.get("name") == away_name or o.get("side") == "away":
                        ap = o.get("price")
                if isinstance(hp, (int, float)) and isinstance(ap, (int, float)):
                    h2h_books.append({"book": title, "home": round(hp), "away": round(ap)})
            elif mk == "spreads":
                hs = hp = as_ = ap = None
                for o in outs:
                    if o.get("name") == home_name or o.get("side") == "home":
                        hs, hp = o.get("point"), o.get("price")
                    elif o.get("name") == away_name or o.get("side") == "away":
                        as_, ap = o.get("point"), o.get("price")
                if hs is not None and isinstance(hp, (int, float)) and isinstance(ap, (int, float)):
                    spread_books.append({"book": title, "home_line": float(hs), "home_odds": round(hp), "away_line": float(as_), "away_odds": round(ap)})
            elif mk == "totals":
                pt = op = up = None
                for o in outs:
                    nm = str(o.get("name", "")).lower()
                    if nm == "over":
                        pt, op = o.get("point"), o.get("price")
                    elif nm == "under":
                        up = o.get("price")
                if pt is not None and isinstance(op, (int, float)) and isinstance(up, (int, float)):
                    total_books.append({"book": title, "line": float(pt), "over": round(op), "under": round(up)})

    out = {}
    if h2h_books:
        best_h = max(h2h_books, key=lambda x: x["home"])
        best_a = max(h2h_books, key=lambda x: x["away"])
        nv_h, nv_a = no_vig(h2h_books[0]["home"], h2h_books[0]["away"])
        out["h2h"] = {
            "home": best_h["home"],
            "home_book": best_h["book"],
            "away": best_a["away"],
            "away_book": best_a["book"],
            "nv_home": nv_h,
            "nv_away": nv_a,
            "books": h2h_books[:8],
        }
    if spread_books:
        ref = spread_books[0]
        same_line = [x for x in spread_books if x["home_line"] == ref["home_line"]]
        best_h = max(same_line, key=lambda x: x["home_odds"])
        best_a = max(same_line, key=lambda x: x["away_odds"])
        out["spread"] = {
            "home_line": ref["home_line"],
            "home_odds": best_h["home_odds"],
            "home_book": best_h["book"],
            "away_line": ref["away_line"],
            "away_odds": best_a["away_odds"],
            "away_book": best_a["book"],
            "books": spread_books[:8],
        }
    if total_books:
        ref = total_books[0]
        same_tot = [x for x in total_books if x["line"] == ref["line"]]
        best_o = max(same_tot, key=lambda x: x["over"])
        best_u = max(same_tot, key=lambda x: x["under"])
        nv_o, nv_u = no_vig(ref["over"], ref["under"])
        out["total"] = {
            "line": ref["line"],
            "over": best_o["over"],
            "over_book": best_o["book"],
            "under": best_u["under"],
            "under_book": best_u["book"],
            "nv_over": nv_o,
            "nv_under": nv_u,
            "books": total_books[:8],
        }
    return out


def extraer_player_props(evento, mapa_mkt):
    """Agrupa todas las lineas principales de cada jugador por mercado y elige mejor momio."""
    casas = {b["key"]: b for b in evento.get("bookmakers", [])}
    orden = [k for k in CASAS_PREF if k in casas] + [k for k in casas if k not in CASAS_PREF]
    por_clave = {}

    for k in orden:
        b = casas[k]
        title = b.get("title", k)
        for m in b.get("markets", []):
            if m.get("suspended_at") or m.get("key") not in mapa_mkt:
                continue
            if m.get("line_type", "main") != "main":
                continue
            mkt_code = mapa_mkt[m["key"]]
            pares = {}
            for o in m.get("outcomes", []):
                lado = str(o.get("name", "")).lower()
                desc = o.get("description") or o.get("player") or ""
                pt = o.get("point")
                pr = o.get("price")
                if lado in ("over", "under") and desc and pt is not None and isinstance(pr, (int, float)):
                    pares.setdefault((limpio(desc), float(pt)), {})[lado] = round(pr)
                elif mkt_code == "td" and desc and isinstance(pr, (int, float)) and lado in ("yes", "over"):
                    pares.setdefault((limpio(desc), 0.5), {})["over"] = round(pr)
            for (jug_norm, punto), lados in pares.items():
                if "over" not in lados:
                    continue
                under_pr = lados.get("under")
                por_clave.setdefault((jug_norm, mkt_code), []).append({
                    "book": title,
                    "line": punto,
                    "over": lados["over"],
                    "under": under_pr,
                })

    salida = {}
    for key, lista in por_clave.items():
        # Elegir linea consensuada de la primera casa preferida y buscar mejores precios en esa linea
        ref_line = lista[0]["line"]
        en_linea = [x for x in lista if x["line"] == ref_line]
        best_o = max(en_linea, key=lambda x: x["over"])
        con_under = [x for x in en_linea if isinstance(x.get("under"), int)]
        best_u = max(con_under, key=lambda x: x["under"]) if con_under else None
        nv_o, nv_u = no_vig(best_o["over"], best_u["under"] if best_u else None)
        salida[key] = {
            "line": ref_line,
            "over": best_o["over"],
            "over_book": best_o["book"],
            "under": best_u["under"] if best_u else None,
            "under_book": best_u["book"] if best_u else None,
            "book": best_o["book"],
            "has_real_odds": True,
            "nv_over": nv_o,
            "nv_under": nv_u,
            "books": lista[:10],
        }
    return salida


def tracking_movimiento(datos, equipos_data):
    """Guarda apertura en datos/lineas.json y calcula movimiento de linea/momio."""
    ruta = "datos/lineas.json"
    try:
        with open(ruta, encoding="utf-8") as f:
            ant = json.load(f)
    except Exception:
        ant = {}
    hoy_str = HOY.isoformat()
    nuevo = {}

    for liga in ("NBA", "NHL", "NFL"):
        for p in datos.get(liga, []):
            for pr in p.get("props", []):
                if not pr.get("has_real_odds"):
                    continue
                k = f"PROP|{liga}|{p['id']}|{pr['m']}"
                prev = ant.get(k)
                ap = prev if prev and prev.get("d") == hoy_str else {
                    "d": hoy_str,
                    "line": pr["line"],
                    "over": pr["over"],
                    "under": pr["under"],
                }
                nuevo[k] = ap
                if (ap["line"], ap["over"], ap["under"]) != (pr["line"], pr["over"], pr["under"]):
                    pr["mov"] = {"line": ap["line"], "over": ap["over"], "under": ap["under"]}

        for g in equipos_data.get("leagues", {}).get(liga, {}).get("next", []):
            tot = g.get("odds", {}).get("total")
            if tot:
                k = f"GAME_TOT|{liga}|{g['id']}"
                prev = ant.get(k)
                ap = prev if prev and prev.get("d") == hoy_str else {"d": hoy_str, "line": tot["line"], "over": tot["over"], "under": tot["under"]}
                nuevo[k] = ap
                if (ap["line"], ap["over"], ap["under"]) != (tot["line"], tot["over"], tot["under"]):
                    tot["mov"] = {"line": ap["line"], "over": ap["over"], "under": ap["under"]}

    os.makedirs("datos", exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(nuevo, f, separators=(",", ":"))


def main():
    pl_key = os.environ.get("PROPLINE_API_KEY", "").strip()
    oa_key = os.environ.get("THE_ODDS_API_KEY", "").strip()

    with open("sitio/data.json", encoding="utf-8") as f:
        datos = json.load(f)
    with open("sitio/equipos.json", encoding="utf-8") as f:
        equipos_data = json.load(f)

    if not pl_key and not oa_key:
        datos["momios_status"] = "Sin clave API configurada (PROPLINE_API_KEY o THE_ODDS_API_KEY). Mostrando líneas estadísticas sin momios simulados."
        print(datos["momios_status"])
        with open("sitio/data.json", "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
        return

    disp_propline = set()
    if pl_key:
        try:
            sp_list = pedir_json(PROPLINE_BASE, headers={"X-API-Key": pl_key, "User-Agent": "PropLab/3.0"})
            disp_propline = {x.get("key") for x in sp_list if isinstance(x, dict)}
        except Exception as ex:
            print("Aviso listado deportes PropLine:", ex)

    total_props_reales = 0
    total_juegos_reales = 0
    fuente_usada = "PropLine API" if pl_key else "The Odds API"

    for liga in ("NBA", "NHL", "NFL"):
        jugadores = {limpio(p["name"]): p for p in datos.get(liga, [])}
        partidos_eq = equipos_data.get("leagues", {}).get(liga, {}).get("next", [])
        if not jugadores and not partidos_eq:
            continue

        eventos = []
        if pl_key:
            dep = detectar_deporte_propline(pl_key, liga, disp_propline)
            try:
                eventos = pedir_json(
                    f"{PROPLINE_BASE}/{dep}/odds?markets=h2h,spreads,totals",
                    headers={"X-API-Key": pl_key, "User-Agent": "PropLab/3.0"},
                )
            except Exception as ex:
                print(f"Error game odds PropLine {liga}: {ex}")
        elif oa_key:
            dep = DEPORTE_KEYS[liga][0]
            try:
                eventos = pedir_json(
                    f"{ODDSAPI_BASE}/{dep}/odds?apiKey={oa_key}&regions=us,eu&markets=h2h,spreads,totals&oddsFormat=american"
                )
            except Exception as ex:
                print(f"Error game odds TheOddsAPI {liga}: {ex}")

        for ev in eventos:
            try:
                inicio = dt.datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")).astimezone(ZONA)
            except Exception:
                continue
            if not (HOY <= inicio.date() <= HOY + dt.timedelta(days=DIAS_ADELANTE)):
                continue
            dia_dm = inicio.strftime("%d/%m")
            ev_h_words = palabras_eq(ev.get("home_team", ""))
            ev_a_words = palabras_eq(ev.get("away_team", ""))

            # 1. Asignar momios reales al partido
            g_odds = extraer_game_odds(ev)
            if g_odds:
                for g in partidos_eq:
                    if g["time"][:5] == dia_dm and (palabras_eq(g["home_name"]) & ev_h_words) and (palabras_eq(g["away_name"]) & ev_a_words):
                        g["odds"] = g_odds
                        total_juegos_reales += 1
                        break

            # 2. Descargar player props reales del evento
            mkts_str = ",".join(MAPA_PROPS[liga].keys())
            ev_props_data = None
            try:
                if pl_key:
                    dep = detectar_deporte_propline(pl_key, liga, disp_propline)
                    ev_props_data = pedir_json(
                        f"{PROPLINE_BASE}/{dep}/events/{ev['id']}/odds?markets={mkts_str}",
                        headers={"X-API-Key": pl_key, "User-Agent": "PropLab/3.0"},
                    )
                elif oa_key:
                    dep = DEPORTE_KEYS[liga][0]
                    ev_props_data = pedir_json(
                        f"{ODDSAPI_BASE}/{dep}/events/{ev['id']}/odds?apiKey={oa_key}&regions=us&markets={mkts_str}&oddsFormat=american"
                    )
                time.sleep(0.35)
            except Exception as ex:
                print(f"  aviso props {liga} {ev.get('id')}: {ex}")
                continue

            if not ev_props_data:
                continue

            props_mapa = extraer_player_props(ev_props_data, MAPA_PROPS[liga])
            for (jug_norm, mkt_code), real in props_mapa.items():
                p = jugadores.get(jug_norm)
                if not p or p["time"][:5] != dia_dm:
                    continue
                prop_obj = next((x for x in p["props"] if x["m"] == mkt_code), None)
                if prop_obj:
                    prop_obj.update(real)
                    vals = [float(g[mkt_code]) for g in p["log"] if g.get("cur")]
                    prop_obj["streak_over"] = sum(1 for _ in iter(lambda: None, None))  # reset
                    s_o = s_u = 0
                    for v in vals:
                        if v > real["line"]:
                            s_o += 1
                        else:
                            break
                    for v in vals:
                        if v < real["line"]:
                            s_u += 1
                        else:
                            break
                    prop_obj["streak_over"] = s_o
                    prop_obj["streak_under"] = s_u
                    total_props_reales += 1
                else:
                    # Agregar mercado nuevo que la casa ofrece aunque no estaba precalculado
                    vals = [float(g.get(mkt_code, 0)) for g in p["log"] if g.get("cur")]
                    if vals:
                        s_o = s_u = 0
                        for v in vals:
                            if v > real["line"]:
                                s_o += 1
                            else:
                                break
                        for v in vals:
                            if v < real["line"]:
                                s_u += 1
                            else:
                                break
                        nuevo_p = {
                            "m": mkt_code,
                            "ref_line": real["line"],
                            "std": round((sum((x - sum(vals)/len(vals))**2 for x in vals)/len(vals))**0.5, 2),
                            "streak_over": s_o,
                            "streak_under": s_u,
                        }
                        nuevo_p.update(real)
                        p["props"].append(nuevo_p)
                        total_props_reales += 1

    hora_mst = dt.datetime.now(ZONA).strftime("%H:%M MST")
    datos["momios_status"] = f"{total_props_reales} player props y {total_juegos_reales} partidos con momios reales ({fuente_usada} · {hora_mst})."
    print(datos["momios_status"])

    tracking_movimiento(datos, equipos_data)

    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    with open("sitio/equipos.json", "w", encoding="utf-8") as f:
        json.dump(equipos_data, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    try:
        main()
    except Exception as ex:
        print("ERROR momios.py:", repr(ex))
