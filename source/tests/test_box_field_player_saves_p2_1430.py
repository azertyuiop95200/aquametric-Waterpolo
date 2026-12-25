"""P2-1430 : feuille de totaux — arrêts / buts encaissés (colonnes de gardienne) sur une joueuse de champ : signalés
« à vérifier » quand c'est sûr (gardienne 1 / 13 de l'équipe aussi renseignée, ou ≥ 3 joueuses de champ concernées) ;
jamais corrigés ni retirés. Avant : acceptés sans un mot."""
from analytics.app_bridge import team_aliases
from analytics.box_score import keeper_checks, parse_files

NAMES = {"A": "Lille", "B": "Nice"}
ALIASES = team_aliases("Lille", "Nice")


def _rows(body):
    rows, errors = parse_files([("f.csv", "Équipe,Bonnet,Buts,Arrêts,Buts encaissés\n" + body)], aliases=ALIASES)
    assert not errors
    return rows


def test_field_player_with_saves_flagged_when_regular_keeper_present():
    rows = _rows("Lille,1,0,8,6\nLille,7,2,3,0\nLille,9,1,0,0\nNice,1,0,5,9\nNice,4,3,0,0\n")
    assert len(rows) == 5
    msgs = keeper_checks(rows, NAMES)
    assert len(msgs) == 1 and msgs[0].startswith("Lille : arrêts / buts encaissés de gardienne sur une joueuse de champ (#7 (3 arrêts))"), msgs
    assert "à vérifier" in msgs[0]


def test_shifted_column_three_field_players_flagged_without_regular_keeper():
    rows = _rows("Nice,2,1,1,0\nNice,4,0,2,0\nNice,6,2,0,1\n")
    msgs = keeper_checks(rows, NAMES)
    assert len(msgs) == 1 and msgs[0].startswith("Nice : arrêts / buts encaissés de gardienne sur des joueuses de champ (#2 (1 arrêt), #4") \
        and "#6 (1 but encaissé)" in msgs[0], msgs


def test_regular_keepers_and_uncertain_numbering_not_flagged():
    assert keeper_checks(_rows("Lille,1,0,8,6\nLille,13,0,2,1\nLille,7,2,0,0\nNice,15,0,4,3\n"), NAMES) == []
    # Une seule joueuse « #2 » avec des arrêts, aucune gardienne 1 / 13 : numérotation propre à la compétition possible.
    assert keeper_checks(_rows("Lille,2,0,8,6\nLille,7,2,0,0\n"), NAMES) == []
    # Bonnet hors 1–14 : déjà signalé par cap_checks (P2-1416), pas ici.
    assert keeper_checks(_rows("Lille,1,0,8,6\nLille,21,0,3,0\n"), NAMES) == []


def test_warning_shown_in_report():
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1430-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    sheet = "Équipe,Bonnet,Buts,Arrêts,Buts encaissés\nLille,1,0,8,6\nLille,7,2,3,0\nNice,1,0,5,9\nNice,4,3,0,0\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": "Lille", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "de gardienne sur une joueuse de champ" in page
