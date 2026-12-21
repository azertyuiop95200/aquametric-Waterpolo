"""P2-498 : feuille de totaux — fautes ordinaires lues (export de l'appli « fautes_ordinaires », « Ordinary fouls »),
affichées et comparées au codage quand il nomme la fautive ; « Fautes » / « Fouls » seuls restent non lus (ambigus)."""
from analytics.app_bridge import team_aliases
from analytics.box_score import compare_with_coding, parse_files, render_html, teams_csv

ALIASES = team_aliases("Granville", "Lille")
NAMES = {"A": "Granville", "B": "Lille"}


def _parse(text, ignored=None):
    return parse_files([("f.csv", text)], aliases=ALIASES, ignored=ignored)


def _events(text):
    from analytics.events import load_events
    return load_events(text)[0]


def test_ordinary_fouls_read_and_shown():
    ignored = []
    rows, errors = _parse("Equipe,Bonnet,Buts,Fautes ordinaires\nGranville,4,2,3\nGranville,5,0,\nLille,7,1,1\n", ignored)
    assert not errors and not ignored, (errors, ignored)
    by = {(r["equipe"], r["joueur"]): r for r in rows}
    assert by[("A", "4")]["fautes_ord"] == 3 and "fautes_ord" not in by[("A", "5")]  # case vide = non renseignée
    assert "Fautes ord." in render_html(rows, NAMES)
    assert "Fautes ordinaires,3,1" in teams_csv(rows, NAMES)


def test_english_and_app_export_headers():
    for header in ("Ordinary fouls", "fautes_ordinaires", "Fautes simples"):
        rows, errors = _parse(f"Equipe,Bonnet,Buts,{header}\nGranville,4,2,3\n")
        assert not errors and rows[0]["fautes_ord"] == 3, header


def test_ambiguous_fouls_header_not_read():
    for header in ("Fautes", "Fouls"):
        ignored = []
        rows, _ = _parse(f"Equipe,Bonnet,Buts,{header}\nGranville,4,2,3\n", ignored)
        assert "fautes_ord" not in rows[0], header
        assert ignored, header  # colonne signalée « non lue », jamais devinée
    # P2-514 : « Fautes personnelles » est lue, mais comme fautes PERSONNELLES (jamais comme fautes ordinaires)
    rows, _ = _parse("Equipe,Bonnet,Buts,Fautes personnelles\nGranville,4,2,3\n")
    assert "fautes_ord" not in rows[0] and rows[0]["fautes_perso"] == 3


CODED = ("periode,chrono,equipe,joueur,type,issue\n"
         "1,7:00,A,4,tir,but\n1,6:00,A,4,faute,\n1,5:00,A,4,faute,\n1,4:00,B,7,tir,but\n")


def test_coding_comparison_on_fouls():
    rows, _ = _parse("Equipe,Bonnet,Buts,Fautes ordinaires\nGranville,4,1,2\nLille,7,1,\n")
    assert compare_with_coding(rows, _events(CODED), NAMES) == []
    rows, _ = _parse("Equipe,Bonnet,Buts,Fautes ordinaires\nGranville,4,1,3\nLille,7,1,\n")
    msgs = compare_with_coding(rows, _events(CODED), NAMES)
    assert any("3 fautes ord. sur la feuille, 2 dans le codage" in m for m in msgs), msgs


def test_fouls_not_compared_when_coding_has_no_named_foul():
    rows, _ = _parse("Equipe,Bonnet,Buts,Fautes ordinaires\nGranville,4,1,2\nLille,7,1,4\n")
    coded = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,4:00,B,7,tir,but\n"
    assert not any("faute" in m for m in compare_with_coding(rows, _events(coded), NAMES))


def test_player_page_shows_ordinary_fouls_p2_499():
    import re
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2499-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    sheet = f"Equipe,Bonnet,Nom,Buts,Exclusions,Fautes ordinaires\n{team},3,Alice Martin,2,1,4\nSète,9,X,4,0,2\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        team_id = db.get(Match, match_id).team_id
    assert "Fautes ord." in client.get(f"/matches/{match_id}/statistiques").text
    client.post(f"/teams/{team_id}/players", data={"name": "Alice Martin", "cap_number": "3"}, follow_redirects=False)
    pid = re.findall(r'href="/players/(\d+)"', client.get(f"/teams/{team_id}").text)[0]
    html = client.get(f"/players/{pid}").text
    sec = html[html.index('id="codedHistory"'):]
    sec = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", sec[:sec.index("</tbody>")]))
    assert "Fautes ord." in sec
    # Buts 2, Tirs –, Tirs cadrés –, Passes déc. –, Excl. provoquées –, Excl. commises 1, Fautes ord. 4
    assert "feuille de totaux importée 2 – – – – 1 4 " in sec, sec
