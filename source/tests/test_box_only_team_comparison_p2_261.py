"""P2-261 : match dont la seule donnée est une feuille de totaux par joueuse — le « Comparatif des équipes » n'affichait
que des « – » alors que la feuille donne buts, tirs, exclusions par équipe. Il affiche maintenant ces totaux (somme des
lignes de joueuses, telle qu'importée), sans jamais les mélanger avec un codage existant."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score

BOX = "Equipe;Bonnet;Nom;Buts;Tirs;Exclusions\nLyon;4;Durand;3;5;1\nLyon;7;Petit;1;4;0\nNice;9;Blanc;4;9;2\n"
CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,arret\n"


def _cmp_values(html):
    rows = re.findall(r'<div class="cmp"><div class="l"><span>([^<]*)</span>.*?<div class="lab">([^<]*)</div>'
                      r'.*?<span>([^<]*)</span></div></div>', html)
    return {lab: (a, b) for a, lab, b in rows}


def test_comparison_from_box_rows_pure():
    rows, errors = box_score.parse_files([("f.csv", BOX)], {"lyon": "A", "nice": "B"})
    assert not errors
    html = box_score.comparison_html(rows, {"A": "Lyon", "B": "Nice"})
    v = _cmp_values(html)
    assert v["Buts"] == ("4", "4") and v["Tirs"] == ("9", "9")
    assert v["Réussite au tir %"] == ("44 %", "44 %")
    assert v["Exclusions commises"] == ("1", "2")
    assert "Min" not in v


def test_partial_shots_column_gives_no_rate_and_missing_team_is_dash():
    box = "Equipe;Bonnet;Buts;Tirs\nLyon;4;3;5\nLyon;7;1;\n"
    rows, _ = box_score.parse_files([("f.csv", box)], {"lyon": "A", "nice": "B"})
    v = _cmp_values(box_score.comparison_html(rows, {"A": "Lyon", "B": "Nice"}))
    assert v["Buts"] == ("4", "–")  # Nice absente : jamais 0
    assert "Réussite au tir %" not in v  # tirs manquants pour une joueuse : total partiel, pas de taux


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2261-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _new(client, name, content):
    r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_box_only_report_shows_sheet_comparison():
    client = _client()
    match_id = _new(client, "f.csv", BOX)
    html = client.get(f"/matches/{match_id}/statistiques").text
    sec = html[html.index('<section id="comparatif">'):]
    sec = sec[:sec.index("</section>")]
    assert 'id="cmpFeuille"' in sec
    assert sec.index('class="legend"') < sec.index('id="cmpFeuille"')
    v = _cmp_values(sec[:sec.index("Indicateurs construits sur le codage")])
    assert v["Buts"] == ("4", "4") and v["Exclusions commises"] == ("1", "2")


def test_coded_match_with_box_keeps_coding_comparison_only():
    client = _client()
    match_id = _new(client, "m.csv", CSV)
    r = client.post(f"/matches/{match_id}/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("m.csv", CSV.encode(), "text/csv")), ("files", ("f.csv", BOX.encode(), "text/csv"))],
                    data={"mode": "remplacer"})
    assert r.status_code == 200, r.text
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="cmpFeuille"' not in html
