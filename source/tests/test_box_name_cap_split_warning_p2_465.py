"""P2-465 : une équipe désignée par des noms SANS bonnet dans un fichier et par des bonnets SANS nom dans un autre.

Aucun moyen sûr de relier ces lignes : si ce sont les mêmes joueuses, les totaux d'équipe comptent double. Avant, rien
n'était signalé. Maintenant : point à vérifier (aucune ligne retirée ni devinée), affiché au bandeau d'import."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score

NAMES = "equipe;nom;buts\nA;Dupont;2\nA;Martin;1\n"
CAPS = "equipe;bonnet;buts;tirs\nA;7;2;4\nA;9;1;3\n"


def test_names_in_one_file_caps_in_another_are_flagged_not_merged():
    warnings = []
    rows, errors = box_score.parse_files([("noms.csv", NAMES), ("bonnets.csv", CAPS)], warnings=warnings,
                                         names={"A": "Metz", "B": "Nice"})
    assert errors == []
    assert len(rows) == 4  # rien n'est deviné ni retiré
    assert len(warnings) == 1
    w = warnings[0]
    assert w.startswith("Metz : 2 joueuses désignées par leur nom seul (noms.csv) et 2 par leur bonnet seul (bonnets.csv)")
    assert "comptées deux fois" in w and "colonnes données des deux côtés : buts" in w


def test_single_file_mixing_names_and_caps_is_not_flagged():
    warnings = []
    box_score.parse_files([("f.csv", "equipe;bonnet;nom;buts\nA;;Dupont;2\nA;7;;1\n")], warnings=warnings)
    assert warnings == []


def test_no_warning_when_caps_carry_names_or_other_team():
    warnings = []
    box_score.parse_files([("noms.csv", NAMES), ("b.csv", "equipe;bonnet;nom;buts\nA;7;Leroy;2\nB;9;;1\n")],
                          warnings=warnings)
    assert warnings == []  # bonnets nommés (équipe A) ; bonnets sans nom seulement chez B, sans nom seul chez B


def test_name_matched_to_cap_in_other_file_not_flagged():
    warnings = []
    rows, _ = box_score.parse_files([("f.csv", "equipe;bonnet;nom;buts\nA;7;Dupont;2\nA;9;;1\n"),
                                     ("g.csv", "equipe;nom;exclusions\nA;Dupont;1\n")], warnings=warnings)
    assert warnings == [] and len(rows) == 2  # Dupont relié au bonnet 7 : plus de ligne au nom seul


def test_import_banner_shows_the_warning():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2465-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new",
                    files=[("files", ("noms.csv", NAMES.encode(), "text/csv")),
                           ("files", ("bonnets.csv", CAPS.encode(), "text/csv"))],
                    data={"team_name": f"Metz {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Nice"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert 'id="boxNameCapChecks"' in page
    assert "comptées deux fois" in page
