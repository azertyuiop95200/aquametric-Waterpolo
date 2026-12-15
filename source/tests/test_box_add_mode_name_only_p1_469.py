"""P1-469 : « Ajouter » une feuille de totaux à une feuille déjà importée dont une joueuse était sans bonnet (enregistrée
joueur = nom) : avant, la même joueuse au bonnet + nom du nouveau fichier n'était jamais reliée — buts comptés deux
fois dans les totaux de l'équipe."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score


def test_stored_name_only_row_joined_with_cap_row_of_new_file():
    rows, _ = box_score.parse_files([("a.csv", "Equipe;Nom;Buts\nA;Dupont;2\nA;Martin;1\n")])
    stored = box_score.to_csv(rows)
    rows2, errors = box_score.parse_files([("feuille déjà importée", stored),
                                           ("b.csv", "Equipe;Bonnet;Nom;Buts;Exclusions\nA;7;Dupont;2;1\n")])
    assert errors == []
    assert box_score.team_totals(rows2)["A"]["buts"] == 3  # pas 5
    assert {(r["joueur"], r["nom"], r.get("exclusions")) for r in rows2} == {("7", "Dupont", 1), ("Martin", "Martin", None)}


def test_add_mode_end_to_end_never_double_counts():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1469-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("a.csv", b"equipe;nom;buts\nA;Dupont;2\nA;Martin;1\n", "text/csv"))],
                    data={"team_name": f"Metz {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Nice"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": "ajouter"}, headers={"accept": "application/json"},
                    files=[("files", ("b.csv", b"equipe;bonnet;nom;buts;exclusions\nA;7;Dupont;2;1\n", "text/csv"))])
    assert r.status_code == 200, r.text
    assert r.json()["feuille_joueuses"] == 2
