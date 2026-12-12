"""Construye sitio/equipos.json exclusivamente para NBA, NHL y NFL
(solo estadisticas y calendario de HOY hasta +2 dias en Hermosillo MST, sin momios de ESPN)."""
import json
import os
import time
import urllib.request
import datetime as dt

ESPN = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard?dates={}&limit=500"
LIGAS = {
    "NBA": "basketball/nba",
    "NHL": "hockey/nhl",
    "NFL": "football/nfl",
}
ZONA = dt.timezone(dt.timedelta(hours=-7))
AHORA = dt.datetime.now(ZONA)
HOY = AHORA.date()
DIAS_ADELANTE = 2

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


def bajar(url):
    for intento in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PropLab/3.0"})
            with urllib.request.urlopen(req, timeout=35) as r:
                return json.load(r)
        except Exception:
            if intento == 2:
                raise
            time.sleep(2)


def meses(atras=14, adelante=1):
    base = HOY.year * 12 + HOY.month - 1
    return [f"{m // 12}{m % 12 + 1:02d}" for m in range(base - atras, base + adelante + 1)]


def numero(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


def procesar_liga(nombre, ruta):
    eventos, fallos = {}, 0
    for mes in meses():
        try:
            for e in bajar(ESPN.format(ruta, mes)).get("events", []):
                eventos[e["id"]] = e
        except Exception as ex:
            fallos += 1
            print("  aviso", nombre, mes, ex)
    if not eventos:
        raise RuntimeError(f"sin eventos ({fallos} meses con error)")

    equipos, proximos, temporada = {}, [], 0
    for e in sorted(eventos.values(), key=lambda x: x["date"]):
        if e.get("season", {}).get("type") not in (2, 3, 5):
            continue
        comp = e["competitions"][0]
        lados = {c["homeAway"]: c for c in comp.get("competitors", [])}
        if set(lados) != {"home", "away"}:
            continue
        inicio = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone(ZONA)
        estado = e["status"]["type"]
        nom = {k: norm_eq(v["team"].get("abbreviation", v["team"].get("displayName")), nombre) for k, v in lados.items()}
        full = {k: v["team"].get("displayName", nom[k]) for k, v in lados.items()}
        rec = {k: (v.get("records") or [{}])[0].get("summary", "") for k, v in lados.items()}

        if estado.get("state") != "post" and HOY <= inicio.date() <= HOY + dt.timedelta(days=DIAS_ADELANTE):
            proximos.append({
                "id": str(e["id"]),
                "league": nombre,
                "home": nom["home"],
                "away": nom["away"],
                "home_name": full["home"],
                "away_name": full["away"],
                "home_rec": rec["home"],
                "away_rec": rec["away"],
                "time": inicio.strftime("%d/%m %H:%M"),
                "iso": inicio.isoformat(),
                "day_offset": (inicio.date() - HOY).days,
                "odds": {},
                "injuries": {"home": [], "away": []},
            })

        if not estado.get("completed"):
            continue
        anio = e.get("season", {}).get("year", inicio.year)
        temporada = max(temporada, anio)
        for yo, otro in (("home", "away"), ("away", "home")):
            f = numero(lados[yo].get("score"))
            a = numero(lados[otro].get("score"))
            if f is None or a is None:
                continue
            j = {
                "d": inicio.date().isoformat(),
                "opp": nom[otro],
                "home": yo == "home",
                "f": f,
                "a": a,
                "y": anio,
            }
            t = equipos.setdefault(nom[yo], {"name": full[yo], "abbr": nom[yo], "record": rec[yo], "log": []})
            if rec[yo]:
                t["record"] = rec[yo]
            t["log"].append(j)

    for t in equipos.values():
        for j in t["log"]:
            j["cur"] = j.pop("y") == temporada
        t["log"] = t["log"][::-1][:50]

    proximos.sort(key=lambda p: p["iso"])
    return {"teams": equipos, "next": proximos}


def main():
    datos = {
        "updated": AHORA.strftime("%Y-%m-%d %H:%M MST"),
        "updated_date": HOY.isoformat(),
        "window_days": DIAS_ADELANTE,
        "errors": [],
        "leagues": {},
    }
    for nombre, ruta in LIGAS.items():
        try:
            datos["leagues"][nombre] = procesar_liga(nombre, ruta)
            print(nombre, len(datos["leagues"][nombre]["teams"]), "equipos,", len(datos["leagues"][nombre]["next"]), "partidos en 3 dias")
        except Exception as ex:
            datos["errors"].append(f"{nombre}: {ex}")
            datos["leagues"][nombre] = {"teams": {}, "next": []}
            print("ERROR", nombre, repr(ex))

    os.makedirs("sitio", exist_ok=True)
    with open("sitio/equipos.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
