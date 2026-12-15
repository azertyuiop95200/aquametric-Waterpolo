"""P2-463 : feuille de totaux sans bonnets (nom seul) ou bonnet « - » / vide avec un nom écrit.

Avant : ligne rejetée « bonnet / joueuse manquant » (une feuille sans colonne bonnet ne s'importait pas du tout) ; deux
joueuses au bonnet « - » étaient confondues, la 2e rejetée « déjà présente » et ses buts perdus des totaux."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score


def test_dash_caps_with_names_are_distinct_players():
    rows, errors = box_score.parse_files([("f.csv", "equipe;joueur;nom;buts;tirs\nA;-;Dupont;2;4\nA;-;Martin;1;3\n"
                                                    "A;;Durand;1;1\nA;?;-;1;1\n")])
    assert {r["joueur"] for r in rows} == {"Dupont", "Martin", "Durand"}
    assert box_score.team_totals(rows)["A"]["buts"] == 4
    assert errors == ["f.csv, ligne 5 : bonnet / joueuse manquant."]  # ni bonnet ni nom : toujours refusée


def test_name_only_sheet_is_a_box_score():
    text = "Nom;Buts;Tirs\nDupont;2;4\nMartin;1;3\n"
    assert box_score.is_box_score(text)
    rows, errors = box_score.parse_files([("A.csv", text)])
    assert errors == [] and [r["joueur"] for r in rows] == ["Dupont", "Martin"]


def test_same_name_with_and_without_cap_never_counted_twice():
    rows, errors = box_score.parse_files([("f.csv", "equipe;joueur;nom;buts;tirs\nA;7;Dupont;2;4\n"),
                                          ("g.csv", "equipe;nom;buts;exclusions\nA;Dupont;2;1\nA;Martin;0;2\n")])
    assert errors == []
    assert box_score.team_totals(rows)["A"]["buts"] == 2  # pas 4
    seven = next(r for r in rows if r["joueur"] == "7")
    assert seven["exclusions"] == 1
    rows, errors = box_score.parse_files([("g.csv", "equipe;nom;buts\nA;Dupont;3\n"),
                                          ("f.csv", "equipe;joueur;nom;buts;tirs\nA;7;Dupont;2;4\n")])
    assert [r["joueur"] for r in rows] == ["7"] and rows[0]["buts"] == 2
    assert len(errors) == 1 and "valeurs différentes" in errors[0]


def test_name_shared_by_two_caps_not_guessed():
    rows, errors = box_score.parse_files([("f.csv", "equipe;joueur;nom;buts\nA;7;Dupont;2\nA;9;Dupont;1\n"),
                                          ("g.csv", "equipe;nom;exclusions\nA;Dupont;1\n")])
    assert box_score.team_totals(rows)["A"] == {"buts": 3}
    assert any("plusieurs bonnets" in e for e in errors)


def test_name_only_sheet_import_end_to_end():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2463-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    text = "equipe;nom;buts;tirs\nA;Dupont;2;4\nA;Martin;1;3\nB;Leroy;1;5\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", text.encode(), "text/csv"))],
                    data={"team_name": f"Metz {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Nice"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "Dupont" in page and "Martin" in page and "Leroy" in page


def test_player_page_says_no_cap_for_name_only_row():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match, Player
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2463b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    text = "equipe;nom;buts;tirs\nA;Dupont;2;4\nB;Leroy;1;5\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", text.encode(), "text/csv"))],
                    data={"team_name": f"Metz {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Nice"},
                    follow_redirects=False)
    with SessionLocal() as db:
        m = db.get(Match, int(r.headers["location"].split("/")[2]))
        p = Player(team_id=m.team_id, name="Dupont", cap_number=7)
        db.add(p)
        db.commit()
        pid = p.id
    page = client.get(f"/players/{pid}").text
    assert "Sans bonnet dans ce match (n° 7 dans l’effectif), rapproché par le nom" in page
    assert "Bonnet Dupont" not in page
