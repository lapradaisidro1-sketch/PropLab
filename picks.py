"""Motor cuantitativo de predicciones y analisis narrativo:
- Descarga reportes de lesionados y suspendidos (NBA, NHL, NFL)
- Ejecuta simulacion Monte Carlo (10,000 iteraciones) con ajuste por ritmo, localia, descanso/B2B y bajas confirmadas
- Compara contra momios reales (Moneyline, Spread, Total y Player Props)
- Genera sitio/picks.json con explicaciones claras de POR QUE pasara cada resultado."""
import json
import math
import os
import random
import unicodedata
import urllib.request
import datetime as dt

ZONA = dt.timezone(dt.timedelta(hours=-7))
AHORA = dt.datetime.now(ZONA)
HOY = AHORA.date()

INJ_API = "https://site.api.espn.com/apis/site/v2/sports/{}/injuries"
RUTAS = {"NBA": "basketball/nba", "NHL": "hockey/nhl", "NFL": "football/nfl"}

NORM_TEAM = {
    "GS": "GSW", "SA": "SAS", "NO": "NOP", "NY": "NYK", "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX",
    "TB": "TBL", "NJ": "NJD", "LA": "LAK", "SJ": "SJS", "MON": "MTL",
    "JAC": "JAX"
}


def norm_eq(ab, liga):
    ab = str(ab or "").strip().upper()
    if liga == "NHL" and ab == "WAS":
        return "WSH"
    if liga == "NFL" and ab == "LA":
        return "LAR"
    return NORM_TEAM.get(ab, ab)


def limpio(texto):
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    partes = "".join(c for c in t if c.isalnum() or c == " ").split()
    return " ".join(p for p in partes if p not in ("jr", "sr", "ii", "iii", "iv"))


def media(vals):
    return sum(vals) / len(vals) if vals else 0.0


def impl_prob(amer):
    if amer is None or amer == 0:
        return None
    return 100.0 / (amer + 100.0) if amer > 0 else (-amer) / (-amer + 100.0)


def kelly_pct(prob, amer, fraccion=0.25):
    if amer is None or amer == 0 or prob <= 0 or prob >= 1:
        return 0.0
    dec = 1.0 + (amer / 100.0 if amer > 0 else 100.0 / -amer)
    b = dec - 1.0
    q = 1.0 - prob
    f = (b * prob - q) / b
    return round(max(0.0, min(0.08, f * fraccion)) * 100.0, 2)


def descargar_lesiones(liga):
    """Obtiene lesionados y suspendidos por equipo y por nombre de jugador."""
    url = INJ_API.format(RUTAS[liga])
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PropLab/3.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except Exception as ex:
        print(f"Aviso lesiones {liga}: {ex}")
        return {}, {}

    por_equipo = {}
    por_jugador = {}
    for grupo in data.get("injuries", []):
        eq_nom = grupo.get("displayName", "")
        eq_ab = norm_eq(grupo.get("abbreviation", ""), liga)
        lista = []
        for item in grupo.get("injuries", []):
            ath = item.get("athlete", {})
            nombre = ath.get("displayName", "")
            pos = (ath.get("position") or {}).get("abbreviation", "")
            status = item.get("status", "")
            det = (item.get("details") or {})
            tipo = det.get("type", "") or item.get("shortComment", "")
            st_low = status.lower()
            severidad = (
                "out" if any(w in st_low for w in ("out", "injured reserve", "ir", "suspend"))
                else "doubtful" if "doubtful" in st_low
                else "questionable" if any(w in st_low for w in ("questionable", "day-to-day", "probable"))
                else "info"
            )
            reg = {
                "name": nombre,
                "pos": pos,
                "status": status,
                "severity": severidad,
                "detail": tipo[:90],
            }
            lista.append(reg)
            por_jugador[limpio(nombre)] = reg
        if eq_ab:
            por_equipo[eq_ab] = lista
        if eq_nom:
            por_equipo[eq_nom] = lista
    return por_equipo, por_jugador


def simular_partido(liga, h_log, a_log, h_bajas_out, a_bajas_out, spread_line=None, total_line=None, n_sim=10000):
    """Simulacion Monte Carlo de 10,000 escenarios con eficiencia ponderada, localia, descanso y bajas."""
    rng = random.Random(42)
    h_r, a_r = h_log[:12], a_log[:12]
    h_l5, a_l5 = h_log[:5], a_log[:5]

    # Eficiencia ofensiva y defensiva ponderada (60% L12 + 40% L5)
    h_off = 0.6 * media([j["f"] for j in h_r]) + 0.4 * media([j["f"] for j in h_l5])
    h_def = 0.6 * media([j["a"] for j in h_r]) + 0.4 * media([j["a"] for j in h_l5])
    a_off = 0.6 * media([j["f"] for j in a_r]) + 0.4 * media([j["f"] for j in a_l5])
    a_def = 0.6 * media([j["a"] for j in a_r]) + 0.4 * media([j["a"] for j in a_l5])

    # Splits de localia/visita
    h_home = [j for j in h_log if j["home"]][:12]
    a_away = [j for j in a_log if not j["home"]][:12]
    if len(h_home) >= 4:
        h_off = 0.75 * h_off + 0.25 * media([j["f"] for j in h_home])
        h_def = 0.75 * h_def + 0.25 * media([j["a"] for j in h_home])
    if len(a_away) >= 4:
        a_off = 0.75 * a_off + 0.25 * media([j["f"] for j in a_away])
        a_def = 0.75 * a_def + 0.25 * media([j["a"] for j in a_away])

    exp_h = (h_off + a_def) / 2.0
    exp_a = (a_off + h_def) / 2.0

    # Ajuste por ventaja de localia, fatiga B2B y bajas confirmadas (OUT / IR / Suspendido)
    b2b_h = False
    b2b_a = False
    if h_log:
        dias_h = (HOY - dt.date.fromisoformat(h_log[0]["d"])).days
        if dias_h == 1:
            b2b_h = True
    if a_log:
        dias_a = (HOY - dt.date.fromisoformat(a_log[0]["d"])).days
        if dias_a == 1:
            b2b_a = True

    if liga == "NBA":
        exp_h += 1.4
        exp_a -= 1.4
        if b2b_h:
            exp_h -= 1.8
        if b2b_a:
            exp_a -= 2.2
        # Cada baja confirmada resta impacto ofensivo neto (~1.3 pts por baja de rotacion)
        exp_h -= min(6.5, h_bajas_out * 1.3)
        exp_a -= min(6.5, a_bajas_out * 1.3)
        sd_team = 11.2
    elif liga == "NFL":
        exp_h += 1.1
        exp_a -= 1.1
        exp_h -= min(4.5, h_bajas_out * 0.9)
        exp_a -= min(4.5, a_bajas_out * 0.9)
        sd_team = 9.8
    else:  # NHL
        exp_h += 0.14
        exp_a -= 0.14
        if b2b_h:
            exp_h -= 0.15
        if b2b_a:
            exp_a -= 0.20
        exp_h = max(1.4, exp_h - min(0.65, h_bajas_out * 0.14))
        exp_a = max(1.4, exp_a - min(0.65, a_bajas_out * 0.14))
        sd_team = 0.0

    wins_h = 0
    cover_h = 0
    over_cnt = 0
    sum_h = 0.0
    sum_a = 0.0

    if liga in ("NBA", "NFL"):
        for _ in range(n_sim):
            # Factor de ritmo compartido en el partido
            pace_shock = rng.gauss(0.0, 3.8 if liga == "NBA" else 2.5)
            sh = max(0.0, rng.gauss(exp_h + pace_shock, sd_team))
            sa = max(0.0, rng.gauss(exp_a + pace_shock, sd_team))
            sum_h += sh
            sum_a += sa
            if sh > sa:
                wins_h += 1
            elif sh == sa and rng.random() < 0.5:
                wins_h += 1
            if spread_line is not None and (sh + spread_line) > sa:
                cover_h += 1
            if total_line is not None and (sh + sa) > total_line:
                over_cnt += 1
    else:
        # NHL: Poisson discreto + resolucion OT/Shootout
        def sample_poisson(lam):
            L = math.exp(-max(0.2, lam))
            k = 0
            p = 1.0
            while p > L:
                k += 1
                p *= rng.random()
            return k - 1

        for _ in range(n_sim):
            sh = sample_poisson(exp_h)
            sa = sample_poisson(exp_a)
            if sh == sa:
                # Tiempo extra / shootout ligeramente favorable al local (52%)
                if rng.random() < 0.52:
                    sh += 1
                else:
                    sa += 1
            sum_h += sh
            sum_a += sa
            if sh > sa:
                wins_h += 1
            if spread_line is not None and (sh + spread_line) > sa:
                cover_h += 1
            if total_line is not None and (sh + sa) > total_line:
                over_cnt += 1

    proj_h = round(sum_h / n_sim, 1)
    proj_a = round(sum_a / n_sim, 1)
    p_home = round(wins_h / n_sim, 4)
    p_away = round(1.0 - p_home, 4)
    p_cover_h = round(cover_h / n_sim, 4) if spread_line is not None else None
    p_over = round(over_cnt / n_sim, 4) if total_line is not None else None

    return {
        "proj_h": proj_h,
        "proj_a": proj_a,
        "proj_total": round(proj_h + proj_a, 1),
        "proj_margin": round(proj_h - proj_a, 1),
        "p_home": p_home,
        "p_away": p_away,
        "p_cover_h": p_cover_h,
        "p_cover_a": round(1.0 - p_cover_h, 4) if p_cover_h is not None else None,
        "p_over": p_over,
        "p_under": round(1.0 - p_over, 4) if p_over is not None else None,
        "b2b_h": b2b_h,
        "b2b_a": b2b_a,
    }


def forma_txt(log):
    return "".join("G" if j["f"] > j["a"] else "P" for j in log[:5])


def construir_narrativa(liga, g, h_t, a_t, sim, h_injs, a_injs):
    unidad = "goles" if liga == "NHL" else "puntos"
    h_nom, a_nom = h_t["name"], a_t["name"]
    ganador = h_nom if sim["p_home"] >= sim["p_away"] else a_nom
    prob_gan = max(sim["p_home"], sim["p_away"])
    marcador = (
        f"{h_nom} {round(sim['proj_h'])} - {round(sim['proj_a'])} {a_nom}"
        if liga in ("NBA", "NFL")
        else f"{h_nom} {sim['proj_h']:.1f} - {sim['proj_a']:.1f} {a_nom}"
    )

    h_l10 = h_t["log"][:10]
    a_l10 = a_t["log"][:10]
    h_home = [j for j in h_t["log"] if j["home"]][:10]
    a_away = [j for j in a_t["log"] if not j["home"]][:10]

    partes = []
    if prob_gan >= 0.66:
        partes.append(f"Ventaja sólida para {ganador} ({prob_gan:.0%} en 10,000 simulaciones), con marcador proyectado {marcador}.")
    elif prob_gan >= 0.56:
        partes.append(f"Ligera inclinación hacia {ganador} ({prob_gan:.0%}), proyectando {marcador}.")
    else:
        partes.append(f"Duelo muy cerrado ({prob_gan:.0%} para {ganador}), proyección {marcador}; conviene buscar valor en hándicap o totales.")

    partes.append(
        f"{h_nom} (racha {forma_txt(h_t['log'])}) anota {media([j['f'] for j in h_l10]):.1f} y recibe {media([j['a'] for j in h_l10]):.1f} {unidad} en L10 "
        f"({sum(j['f'] > j['a'] for j in h_home)}-{sum(j['f'] < j['a'] for j in h_home)} en casa)."
    )
    partes.append(
        f"{a_nom} (racha {forma_txt(a_t['log'])}) promedia {media([j['f'] for j in a_l10]):.1f} a favor y {media([j['a'] for j in a_l10]):.1f} en contra "
        f"({sum(j['f'] > j['a'] for j in a_away)}-{sum(j['f'] < j['a'] for j in a_away)} de visita)."
    )

    if sim["b2b_h"]:
        partes.append(f"Alerta fatiga: {h_nom} jugó ayer (back-to-back), lo que suele reducir su eficiencia ofensiva.")
    if sim["b2b_a"]:
        partes.append(f"Alerta fatiga: {a_nom} viene de jugar ayer (back-to-back) y viaja con menos descanso.")

    h_out = [x["name"] for x in h_injs if x["severity"] == "out"]
    a_out = [x["name"] for x in a_injs if x["severity"] == "out"]
    h_q = [x["name"] for x in h_injs if x["severity"] in ("doubtful", "questionable")]
    a_q = [x["name"] for x in a_injs if x["severity"] in ("doubtful", "questionable")]

    if h_out:
        partes.append(f"Bajas confirmadas en {h_nom}: {', '.join(h_out[:5])} (redistribuye volumen ofensivo en el quinteto/línea titular).")
    if a_out:
        partes.append(f"Bajas confirmadas en {a_nom}: {', '.join(a_out[:5])}.")
    if h_q or a_q:
        dudas = [f"{n} ({h_nom})" for n in h_q[:3]] + [f"{n} ({a_nom})" for n in a_q[:3]]
        partes.append(f"En duda (revisar antes del inicio): {', '.join(dudas)}.")

    h2h = [j for j in h_t["log"] if j["opp"] == g["away"]][:5]
    if h2h:
        partes.append(f"Serie directa reciente: {h_nom} ganó {sum(j['f'] > j['a'] for j in h2h)} de los últimos {len(h2h)} enfrentamientos.")

    # Evaluacion de mercados reales
    odds = g.get("odds", {})
    recomendaciones = []
    if "h2h" in odds:
        for side, nm, p_mod, am, bk in (
            ("home", h_nom, sim["p_home"], odds["h2h"]["home"], odds["h2h"]["home_book"]),
            ("away", a_nom, sim["p_away"], odds["h2h"]["away"], odds["h2h"]["away_book"]),
        ):
            imp = impl_prob(am)
            if imp:
                edge = (p_mod - imp) * 100
                if edge >= 3.0:
                    recomendaciones.append({
                        "market": "Moneyline",
                        "pick": f"{nm} ML",
                        "odds": am,
                        "book": bk,
                        "model_prob": round(p_mod * 100, 1),
                        "imp_prob": round(imp * 100, 1),
                        "edge": round(edge, 1),
                        "kelly": kelly_pct(p_mod, am),
                    })
    if "spread" in odds and sim["p_cover_h"] is not None:
        sp = odds["spread"]
        for side, nm, ln, p_mod, am, bk in (
            ("home", h_nom, sp["home_line"], sim["p_cover_h"], sp["home_odds"], sp["home_book"]),
            ("away", a_nom, sp["away_line"], sim["p_cover_a"], sp["away_odds"], sp["away_book"]),
        ):
            imp = impl_prob(am)
            if imp:
                edge = (p_mod - imp) * 100
                if edge >= 2.5:
                    recomendaciones.append({
                        "market": "Hándicap",
                        "pick": f"{nm} {ln:+.1f}",
                        "odds": am,
                        "book": bk,
                        "model_prob": round(p_mod * 100, 1),
                        "imp_prob": round(imp * 100, 1),
                        "edge": round(edge, 1),
                        "kelly": kelly_pct(p_mod, am),
                    })
    if "total" in odds and sim["p_over"] is not None:
        tot = odds["total"]
        for side, lbl, p_mod, am, bk in (
            ("over", f"Over {tot['line']}", sim["p_over"], tot["over"], tot["over_book"]),
            ("under", f"Under {tot['line']}", sim["p_under"], tot["under"], tot["under_book"]),
        ):
            imp = impl_prob(am)
            if imp:
                edge = (p_mod - imp) * 100
                if edge >= 2.5:
                    recomendaciones.append({
                        "market": "Total",
                        "pick": lbl,
                        "odds": am,
                        "book": bk,
                        "model_prob": round(p_mod * 100, 1),
                        "imp_prob": round(imp * 100, 1),
                        "edge": round(edge, 1),
                        "kelly": kelly_pct(p_mod, am),
                    })

    recomendaciones.sort(key=lambda x: -x["edge"])
    return marcador, " ".join(partes), recomendaciones


def main():
    with open("sitio/data.json", encoding="utf-8") as f:
        jug_data = json.load(f)
    with open("sitio/equipos.json", encoding="utf-8") as f:
        eq_data = json.load(f)

    partidos_analisis = []
    for liga in ("NBA", "NHL", "NFL"):
        por_eq, por_jug = descargar_lesiones(liga)
        # Marcar lesiones en jugadores e impacto en companeros
        for p in jug_data.get(liga, []):
            reg = por_jug.get(limpio(p["name"]))
            if reg:
                p["inj"] = reg["status"]
                p["inj_severity"] = reg["severity"]
                p["inj_detail"] = reg["detail"]
            for imp_item in p.get("imp", []):
                r_comp = por_jug.get(limpio(imp_item["name"]))
                if r_comp:
                    imp_item["status"] = r_comp["status"]
                    imp_item["out"] = r_comp["severity"] == "out"

        lg_obj = eq_data.get("leagues", {}).get(liga, {})
        teams = lg_obj.get("teams", {})
        for g in lg_obj.get("next", []):
            h_t = teams.get(g["home"])
            a_t = teams.get(g["away"])
            if not h_t or not a_t or len(h_t["log"]) < 4 or len(a_t["log"]) < 4:
                continue
            h_injs = por_eq.get(g["home"]) or por_eq.get(g["home_name"]) or []
            a_injs = por_eq.get(g["away"]) or por_eq.get(g["away_name"]) or []
            g["injuries"] = {"home": h_injs, "away": a_injs}

            h_out_cnt = sum(1 for x in h_injs if x["severity"] == "out")
            a_out_cnt = sum(1 for x in a_injs if x["severity"] == "out")
            sp_line = g.get("odds", {}).get("spread", {}).get("home_line")
            tot_line = g.get("odds", {}).get("total", {}).get("line")

            sim = simular_partido(liga, h_t["log"], a_t["log"], h_out_cnt, a_out_cnt, sp_line, tot_line)
            marcador, narrativa, recs = construir_narrativa(liga, g, h_t, a_t, sim, h_injs, a_injs)
            prob_top = max(sim["p_home"], sim["p_away"])
            conf = "Alta" if prob_top >= 0.66 else "Media" if prob_top >= 0.56 else "Parejo"

            pick_obj = {
                "id": g["id"],
                "league": liga,
                "time": g["time"],
                "iso": g["iso"],
                "day_offset": g.get("day_offset", 0),
                "home": g["home"],
                "away": g["away"],
                "home_name": h_t["name"],
                "away_name": a_t["name"],
                "home_rec": h_t.get("record", ""),
                "away_rec": a_t.get("record", ""),
                "winner": h_t["name"] if sim["p_home"] >= sim["p_away"] else a_t["name"],
                "win_prob": round(prob_top * 100, 1),
                "confidence": conf,
                "score": marcador,
                "sim": sim,
                "odds": g.get("odds", {}),
                "injuries": {"home": h_injs, "away": a_injs},
                "narrative": narrativa,
                "value_bets": recs,
            }
            g["pick"] = pick_obj
            partidos_analisis.append(pick_obj)

    partidos_analisis.sort(key=lambda x: (x["day_offset"], -x["win_prob"]))
    picks_salida = {
        "updated": AHORA.strftime("%Y-%m-%d %H:%M MST"),
        "matches": partidos_analisis,
    }

    with open("sitio/data.json", "w", encoding="utf-8") as f:
        json.dump(jug_data, f, ensure_ascii=False, separators=(",", ":"))
    with open("sitio/equipos.json", "w", encoding="utf-8") as f:
        json.dump(eq_data, f, ensure_ascii=False, separators=(",", ":"))
    with open("sitio/picks.json", "w", encoding="utf-8") as f:
        json.dump(picks_salida, f, ensure_ascii=False, separators=(",", ":"))
    print(f"picks.json generado con {len(partidos_analisis)} partidos analizados.")


if __name__ == "__main__":
    main()
