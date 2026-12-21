"""P2-808 : un même match, écrit de dix façons (lignes mélangées, un fichier par période ou par équipe, CSV « ; » Excel
français, JSON, classeur, intitulés anglais, export réimporté, fichier en double, archive .zip), donne les MÊMES
statistiques ; et ces statistiques sont celles qu'un compte direct des lignes donne (calcul indépendant du moteur)."""
import csv
import io
import json
import os
import random
import re
import uuid
import zipfile

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx  # noqa: E402

HEAD = "periode chrono equipe joueur type issue situation x y joueur2 gardienne".split()
EN_HEAD = ["Period", "Clock", "Team", "Player", "Event", "Result", "Situation", "x", "y", "Assist", "Goalkeeper"]
EN = {"tir": "shot", "but": "goal", "arret": "saved", "hors_cadre": "missed", "contre": "blocked", "poteau": "post",
      "perte": "turnover", "interception": "steal", "penalty_concede": "penalty foul", "sprint": "sprint won", "gagne": "",
      "jeu_place": "even", "superiorite": "power play", "contre_attaque": "counterattack", "centre": "center"}
TEAMS = {"A": "Rouen", "B": "Nice"}
EXPORTS = ("statistiques", "statistiques_joueuses", "statistiques_equipes", "statistiques_periodes")


def _match(seed):
    """Match tiré au sort, plausible (possessions alternées, supériorités après exclusion, penalties, passeuses)."""
    rng, out = random.Random(seed), []
    for q in range(1, 5):
        t, team = 480, rng.choice("AB")

        def add(tm, cap, kind, issue="", sit="", x="", y="", cap2="", gk=""):
            out.append([q, f"{t // 60}:{t % 60:02d}", tm, cap, kind, issue, sit, x, y, cap2, gk])
        add(team, rng.randint(2, 7), "sprint", "gagne")
        while (t := t - rng.randint(9, 29)) >= 25:
            opp, cap, k, sit = "BA"["AB".index(team)], rng.randint(2, 12), rng.random(), "jeu_place"
            if k < .15:
                add(opp, rng.randint(2, 12), "exclusion", cap2=cap)
                sit, t = "superiorite", t - rng.randint(3, 15)
            if k < .62:
                issue = rng.choices(["but", "arret", "hors_cadre", "contre", "poteau"], [35, 30, 20, 10, 5])[0]
                if sit == "jeu_place":
                    sit = rng.choices(["jeu_place", "contre_attaque", "centre"], [7, 2, 1])[0]
                mate = rng.choice([c for c in range(2, 13) if c != cap] + [""]) if issue == "but" else ""
                add(team, cap, "tir", issue, sit, rng.randint(15, 90) / 10 + .01, rng.randint(40, 160) / 10 + .01, mate,
                    rng.choice([1, 1, 1, 13]) if issue in ("but", "arret") else "")
            elif k < .68:
                add(opp, rng.randint(2, 12), "penalty_concede", cap2=cap)
                add(team, cap, "tir", rng.choice(["but", "but", "arret"]), "penalty", gk=1)
            elif k < .85:
                add(team, cap, "perte")
            else:
                add(opp, rng.randint(2, 12), "interception")
            team = opp
    return out


def _csv(rows, sep=",", encoding="utf-8"):
    b = io.StringIO()
    csv.writer(b, delimiter=sep).writerows(rows)
    return b.getvalue().encode(encoding)


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "C", "email": f"p2808-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return c


def _stats(client, files):
    """Import -> les 4 exports CSV (lignes triées, « 6.0 » = « 6 », issue facultative du sprint retirée)."""
    r = client.post("/stats/import/new", files=[("files", (n, d, "application/octet-stream")) for n, d in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:1500]
    mid = re.search(r"/matches/(\d+)", r.headers["location"]).group(1)
    out = {n: client.get(f"/matches/{mid}/{n}.csv").content.decode("utf-8-sig") for n in EXPORTS}
    same = {n: sorted(re.sub(r"(?<=,)(\d+)\.0(?=,)", r"\1", line).replace(",sprint,gagne,", ",sprint,,")
                      for line in text.splitlines()) for n, text in out.items()}
    return out, same


def _shapes(ev, own_export):
    base = [HEAD] + ev
    english = [[e[0], e[1], TEAMS[e[2]], e[3], *(EN.get(v, v) for v in e[4:7]), *e[7:]] for e in ev]
    mixed = ev[:]
    random.Random(9).shuffle(mixed)
    quarters = [(f"Q{q}.csv", _csv([HEAD[1:]] + [e[1:] for e in ev if e[0] == q])) for q in (3, 1, 4, 2)]
    pack = io.BytesIO()
    with zipfile.ZipFile(pack, "w") as z:
        for name, data in quarters:
            z.writestr(f"match/{name}", data)
    return {
        "lignes mélangées": [("m.csv", _csv([HEAD] + mixed))],
        "un fichier par période": quarters,
        "archive .zip": [("m.zip", pack.getvalue())],
        "json": [("m.json", json.dumps([dict(zip(HEAD, e)) for e in ev]).encode())],
        "excel français": [("m.csv", _csv(base, ";", "cp1252"))],
        "anglais": [("m.csv", _csv([EN_HEAD] + english))],
        "classeur": [("m.xlsx", _xlsx([("Feuil1", base)]))],
        "classeur, une feuille par période": [("m.xlsx", _xlsx(
            [(f"Q{q}", [EN_HEAD[1:]] + [e[1:] for e in english if e[0] == q]) for q in range(1, 5)]))],
        "un fichier par équipe": [(f"{n}.csv", _csv([EN_HEAD] + [e for e in english if e[2] == n])) for n in TEAMS.values()],
        "fichier choisi deux fois": [("m.csv", _csv(base)), ("m copie.csv", _csv(base))],
        "export réimporté": [("codage.csv", own_export)],
    }


@pytest.mark.parametrize("seed", [1, 2])
def test_same_statistics_whatever_the_file_shape(client, seed):
    ev = _match(seed)
    out, ref = _stats(client, [("m.csv", _csv([HEAD] + ev))])
    assert len(ref["statistiques"]) == len(ev) + 1
    for shape, files in _shapes(ev, out["statistiques"].encode()).items():
        got = _stats(client, files)[1]
        for name in EXPORTS:
            assert got[name] == ref[name], (shape, name)


@pytest.mark.parametrize("seed", [3, 4, 5])
def test_statistics_equal_a_direct_count_of_the_rows(client, seed):
    ev = [dict(zip(HEAD, e)) for e in _match(seed)]
    out, _ = _stats(client, [("m.csv", _csv([HEAD] + _match(seed)))])
    rows = {n: list(csv.DictReader(io.StringIO(out[n]))) for n in EXPORTS}
    teams = {r["indicateur"]: r for r in rows["statistiques_equipes"]}
    players = {(r["equipe"], r["joueuse"]): r for r in rows["statistiques_joueuses"]}
    periods = {(r["equipe"], r["periode"]): r for r in rows["statistiques_periodes"]}

    def n(**want):
        return sum(all(e[k] in v if isinstance(v, tuple) else e[k] == v for k, v in want.items()) for e in ev)

    def check(what, got, want):
        assert abs(float(got or 0) - want) < .051, (what, got, want)
    for t, o in ("AB", "BA"):
        name, on = TEAMS[t], ("but", "arret")
        shots, goals = n(equipe=t, type="tir"), n(equipe=t, type="tir", issue="but")
        faced, saves = n(equipe=o, type="tir", issue=on), n(equipe=o, type="tir", issue="arret")
        for label, want in {
                "Buts": goals, "Tirs": shots, "Réussite au tir %": 100 * goals / shots,
                "Tirs cadrés": n(equipe=t, type="tir", issue=on), "Arrêts": saves, "Arrêts %": 100 * saves / faced,
                "Pertes de balle": n(equipe=t, type="perte"), "Interceptions": n(equipe=t, type="interception"),
                "Contres": n(equipe=o, type="tir", issue="contre"), "Exclusions commises": n(equipe=t, type="exclusion"),
                "Penalties obtenus": n(equipe=o, type="penalty_concede"),
                "Buts en supériorité": n(equipe=t, type="tir", issue="but", situation="superiorite"),
                "Buts en contre-attaque": n(equipe=t, type="tir", issue="but", situation="contre_attaque"),
                "Passes décisives": goals - n(equipe=t, type="tir", issue="but", joueur2="")}.items():
            check((name, label), teams[label][name], want)
        for cap in range(1, 14):
            row = players.get((name, str(cap)), {})
            for column, want in {
                    "buts": n(equipe=t, type="tir", issue="but", joueur=cap), "tirs": n(equipe=t, type="tir", joueur=cap),
                    "passes_decisives": n(equipe=t, type="tir", issue="but", joueur2=cap),
                    "exclusions_commises": n(equipe=t, type="exclusion", joueur=cap),
                    "exclusions_provoquees": n(equipe=o, type="exclusion", joueur2=cap),
                    "penalties_obtenus": n(equipe=o, type="penalty_concede", joueur2=cap),
                    "pertes": n(equipe=t, type="perte", joueur=cap),
                    "gardienne_arrets": n(equipe=o, type="tir", issue="arret", gardienne=cap),
                    "gardienne_buts_encaisses": n(equipe=o, type="tir", issue="but", gardienne=cap)}.items():
                check((name, cap, column), row.get(column), want)
        for q in range(1, 5):
            for column, want in {"buts": n(equipe=t, type="tir", issue="but", periode=q),
                                 "encaisses": n(equipe=o, type="tir", issue="but", periode=q),
                                 "tirs": n(equipe=t, type="tir", periode=q),
                                 "arrets": n(equipe=o, type="tir", issue="arret", periode=q)}.items():
                check((name, q, column), periods[name, str(q)][column], want)
