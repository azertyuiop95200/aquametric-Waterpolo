"""P1-821 : cases « donnée absente » écrites par pandas, R ou Excel = cases vides (jamais une joueuse « nan »).
P1-822 : chiffre en exposant ou cerclé dans une case bonnet : le rapport reste consultable."""
import os
import re
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,gardienne,video_s,note,nom,nom_gardienne,nom_joueur2"


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "C", "email": f"p1821-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return c


def _import(client, data, name="m.csv", team="Rouen"):
    r = client.post("/stats/import/new", files=[("files", (name, data.encode(), "application/octet-stream"))],
                    data={"team_name": team, "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:800]
    return re.search(r"/matches/(\d+)", r.headers["location"]).group(1)


def _csv(word):
    w = ",".join([word] * 10)
    return (f"{HEAD}\n1,7:00,A,3,tir,but,{w}\n1,6:30,A,{word},tir,arret,{w}\n1,6:20,B,3,exclusion,{word},{w}\n"
            "1,6:00,B,5,tir,arret,jeu_place,3,9,,1,,,,,\n")


def _coded(client, mid):
    return client.get(f"/matches/{mid}/statistiques.csv").text


@pytest.mark.parametrize("word", ["nan", "NaN", "<NA>", "NA", "#N/A", "#N/D"])
def test_missing_cells_are_empty_cells(client, word):
    want = _coded(client, _import(client, _csv("")))
    assert want.count("\n") == 5
    assert _coded(client, _import(client, _csv(word))) == want


def test_json_nan_written_by_python(client):
    row = '{"periode":1,"chrono":"%s","equipe":"A","joueur":%s,"type":"tir","issue":"but","x":NaN,"y":NaN,"joueur2":NaN}'
    mid = _import(client, "[" + row % ("7:00", "3") + "," + row % ("6:00", "NaN") + "]", "m.json")
    text = _coded(client, mid)
    assert text.count("tir,but") == 2 and "nan" not in text.lower()


def test_player_sheet_with_missing_cells(client):
    sheet = "equipe,joueur,nom,buts,tirs,arrets,exclusions\nRouen,1,{w},0,0,7,{w}\nRouen,2,{w},3,5,{w},1\nNice,4,{w},2,{w},{w},1\n"
    pages = [client.get(f"/matches/{_import(client, sheet.format(w=w))}/statistiques").text for w in ("", "NaN", "#N/D")]
    score = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", p)) for p in pages]
    assert all("Rouen 3 – 2 Nice" in s for s in score), score[1][:600]


def test_names_and_team_that_look_like_a_marker_are_kept(client):
    data = "periode,chrono,equipe,joueur,type,issue\n1,7:00,NA,Nan,tir,but\n1,6:00,Nice,Na,tir,but\n"
    text = _coded(client, _import(client, data, team="NA"))
    assert ",A,Nan,tir,but" in text and ",B,Na,tir,but" in text


@pytest.mark.parametrize("cap", ["²", "7²", "①"])
def test_superscript_digit_in_cap_does_not_break_the_report(client, cap):
    mid = _import(client, f"periode,chrono,equipe,joueur,type,issue,joueur2,gardienne\n1,7:00,A,{cap},tir,but,{cap},{cap}\n"
                          "1,6:00,B,5,tir,arret,,1\n")
    for page in ("statistiques", "analysis/report.html", "statistiques_joueuses.csv", "statistiques_equipes.csv"):
        assert client.get(f"/matches/{mid}/{page}").status_code == 200, page
