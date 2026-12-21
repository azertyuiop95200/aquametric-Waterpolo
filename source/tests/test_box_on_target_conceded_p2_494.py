"""P2-494 : feuille de totaux — tirs cadrés (buts ≤ cadrés ≤ tirs) et buts encaissés de la gardienne lus, affichés et
contrôlés ; avant, colonnes « non lues ». « GA » seul reste non lu (ambigu avec « G/A » = buts/tirs)."""
from analytics.app_bridge import team_aliases
from analytics.box_score import comparison_html, parse_files, render_html, teams_csv

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text, ignored=None):
    return parse_files([("f.csv", text)], aliases=ALIASES, ignored=ignored)


def test_on_target_and_goals_against_read_and_shown():
    text = ("Equipe,Bonnet,Buts,Tirs,Tirs cadrés,Arrêts,Buts encaissés\n"
            "Granville,4,2,5,3,,\nGranville,1,0,0,0,6,4\nLille,7,3,6,5,,\nLille,1,,,,4,2\n")
    ignored = []
    rows, errors = _parse(text, ignored)
    assert not errors and not ignored, (errors, ignored)
    by = {(r["equipe"], r["joueur"]): r for r in rows}
    assert by[("A", "4")]["tirs_cadres"] == 3 and by[("A", "1")]["buts_encaisses"] == 4
    assert "buts_encaisses" not in by[("A", "4")]  # case vide = non renseignée, jamais 0
    html = render_html(rows, NAMES)
    assert "Tirs cadrés" in html and "Buts encaissés" in html
    assert "Tirs cadrés" in comparison_html(rows, NAMES)
    csv_text = teams_csv(rows, NAMES)
    assert "Tirs cadrés,3,5" in csv_text and "Buts encaissés (gardienne),4,2" in csv_text


def test_english_synonyms():
    rows, errors = _parse("Team,Cap,Goals,Shots,SOG,Saves,Goals against\nGranville,1,,,,5,3\nGranville,3,1,4,2,,\n")
    assert not errors
    by = {r["joueur"]: r for r in rows}
    assert by["1"]["buts_encaisses"] == 3 and by["3"]["tirs_cadres"] == 2


def test_inconsistent_on_target_rejected_never_corrected():
    rows, errors = _parse("Equipe,Bonnet,Buts,Tirs,Tirs cadrés\nGranville,4,3,5,2\nGranville,5,1,2,3\nGranville,6,1,3,2\n")
    assert [r["joueur"] for r in rows] == ["6"]
    assert any("buts ≤ tirs cadrés" in e for e in errors) and any("tirs cadrés ≤ tirs" in e for e in errors)


def test_inconsistent_on_target_across_two_files_rejected():
    rows, errors = parse_files([("buts.csv", "Equipe,Bonnet,Buts,Tirs\nGranville,4,3,5\n"),
                                ("cadres.csv", "Equipe,Bonnet,Tirs cadrés\nGranville,4,2\n")], aliases=ALIASES)
    assert rows[0].get("tirs_cadres") is None
    assert any("tirs cadrés" in e for e in errors)


def test_bare_ga_column_not_read():
    ignored = []
    rows, errors = _parse("Equipe,Bonnet,Buts,GA\nGranville,1,0,3\n", ignored)
    assert "buts_encaisses" not in rows[0]
    assert any("GA" in i for i in ignored)


def test_conceded_checks_flag_mismatch_only():
    from analytics.box_score import conceded_checks
    ok = ("Equipe,Bonnet,Buts,Tirs,Tirs cadrés,Arrêts,Buts encaissés\n"
          "Granville,4,2,5,3,,\nGranville,1,0,0,0,2,3\nLille,7,3,6,5,,\nLille,1,0,0,0,1,2\n")
    rows, _ = _parse(ok)
    assert conceded_checks(rows, NAMES) == []
    bad = ok.replace("Granville,1,0,0,0,2,3", "Granville,1,0,0,0,3,1").replace("Lille,1,0,0,0,1,2", "Lille,1,0,0,0,4,2")
    rows, _ = _parse(bad)
    msgs = conceded_checks(rows, NAMES)
    assert any("Granville : buts encaissés par les gardiennes 1, buts de Lille 3" in m for m in msgs)
    assert any("4 arrêts + 2 buts encaissés pour 3 tirs cadrés de Granville" in m for m in msgs)


def test_conceded_checks_silent_when_opponent_goals_partial():
    from analytics.box_score import conceded_checks
    rows, _ = _parse("Equipe,Bonnet,Buts,Buts encaissés\nGranville,1,,5\nLille,7,3,\nLille,8,,\n")
    assert conceded_checks(rows, NAMES) == []  # une ligne de Lille sans buts : total adverse inconnu


def test_report_shows_columns_and_conceded_warning():
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2494-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    sheet = ("Equipe,Bonnet,Buts,Tirs,Tirs cadrés,Arrêts,Buts encaissés\n"
             "Granville,4,2,5,3,0,0\nGranville,1,0,0,0,2,1\nLille,7,3,6,5,0,0\nLille,1,0,0,0,1,2\n")
    data = {"team_name": "Granville", "category": "Women", "opponent": "Lille"}
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))], data=data,
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{match_id}/statistiques").text
    assert "Tirs cadrés" in page and "Buts encaissés" in page
    assert "buts encaissés par les gardiennes 1, buts de Lille 3" in page


def test_season_box_values_include_on_target():
    from services.team_season_stats import _box_values
    rows, _ = _parse("Equipe,Bonnet,Buts,Tirs,Tirs cadrés\nGranville,4,2,5,3\nGranville,5,1,2,1\n")
    assert _box_values(rows, "A")["cadres"] == (4, None)
    rows, _ = _parse("Equipe,Bonnet,Buts,Tirs,Tirs cadrés\nGranville,4,2,5,3\nGranville,5,1,2,\n")
    assert "cadres" not in _box_values(rows, "A")  # une ligne sans la colonne : total partiel, non mesuré


def _events(text):
    from analytics.events import load_events
    return load_events(text)[0]


CODED = ("periode,chrono,equipe,joueur,type,issue,gardienne\n"
         "1,7:00,A,4,tir,but,1\n1,6:00,A,4,tir,arret,1\n1,5:00,A,4,tir,hors_cadre,\n"
         "1,4:00,B,7,tir,but,1\n1,3:00,B,7,tir,arret,1\n")


def test_coding_comparison_on_target_and_conceded():
    from analytics.box_score import compare_with_coding
    sheet = ("Equipe,Bonnet,Buts,Tirs,Tirs cadrés,Arrêts,Buts encaissés\n"
             "Granville,4,1,3,2,,\nGranville,1,0,0,0,1,1\nLille,7,1,2,2,,\nLille,1,0,0,0,1,1\n")
    rows, errors = _parse(sheet)
    assert not errors
    assert compare_with_coding(rows, _events(CODED), NAMES) == []
    wrong = sheet.replace("Granville,4,1,3,2", "Granville,4,1,3,3").replace("Lille,1,0,0,0,1,1", "Lille,1,0,0,0,1,2")
    rows, _ = _parse(wrong)
    msgs = compare_with_coding(rows, _events(CODED), NAMES)
    assert "Granville 4 : 3 tirs cadrés sur la feuille, 2 dans le codage." in " ".join(msgs) or \
        any("3 tirs cadrés sur la feuille, 2 dans le codage" in m for m in msgs), msgs
    assert any("2 buts encaissés sur la feuille, 1 dans le codage" in m for m in msgs), msgs


def test_conceded_not_compared_when_a_goal_lacks_goalkeeper():
    from analytics.box_score import compare_with_coding
    coded = CODED + "2,7:00,B,7,tir,but,\n"  # but de Lille sans gardienne notée
    rows, _ = _parse("Equipe,Bonnet,Buts,Buts encaissés\nGranville,1,0,2\nLille,7,2,\n")
    assert not any("encaissé" in m for m in compare_with_coding(rows, _events(coded), NAMES))


def test_player_page_shows_on_target_and_conceded():
    import re
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2496-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    sheet = ("Equipe,Bonnet,Nom,Buts,Tirs,Tirs cadrés,Arrêts,Buts encaissés\n"
             f"{team},1,Zoé Gardienne,0,0,0,7,4\n{team},3,Alice Martin,2,5,3,,\nSète,9,X,4,14,11,,\n")
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        team_id = db.get(Match, int(r.headers["location"].split("/")[2])).team_id
    for name, cap in (("Zoé Gardienne", "1"), ("Alice Martin", "3")):
        client.post(f"/teams/{team_id}/players", data={"name": name, "cap_number": cap}, follow_redirects=False)
    page = client.get(f"/teams/{team_id}").text
    texts = {}
    for pid in set(re.findall(r'href="/players/(\d+)"', page)):
        html = client.get(f"/players/{pid}").text
        sec = html[html.index('id="codedHistory"'):]
        sec = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", sec[:sec.index("</tbody>")]))
        texts["gk" if "Zoé" in html else "field"] = sec
    assert "Tirs cadrés" in texts["field"] and "Buts encaissés (gardienne)" in texts["gk"]
    # Buts 2, Tirs 5, Tirs cadrés 3 ; gardienne : arrêts 7, buts encaissés 4
    assert "feuille de totaux importée 2 5 3 " in texts["field"], texts["field"]
    assert " 7 4 – " in texts["gk"], texts["gk"]


def test_save_rate_only_when_both_columns_complete():
    from analytics.box_score import save_rate
    rows, _ = _parse("Equipe,Bonnet,Buts,Arrêts,Buts encaissés\nGranville,1,0,6,2\nGranville,13,0,1,1\n"
                     "Granville,4,3,,\nLille,1,0,5,\n")
    assert save_rate(rows, "A") == 70  # 7 arrêts / 10 cadrés subis ; joueuse de champ sans les colonnes ignorée
    assert save_rate(rows, "B") is None  # buts encaissés non fournis : jamais 100 %
    html = comparison_html(rows, NAMES)
    assert "Arrêts %" in html and "70 %" in html
    assert "Arrêts %,70," in teams_csv(rows, NAMES)
