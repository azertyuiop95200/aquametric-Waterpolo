"""P2-804 : classeur « Actions » + feuilles par joueuse « Q1 »…« Q4 » (une par période). Leur période ne peut pas être
déclarée au formulaire (une déclaration par fichier) : avant, les 4 feuilles identiques étaient réunies comme LA feuille
du match (Dupont 1 but, 4 codés : écarts faux). Maintenant la période est lue dans le nom strict de la feuille quand les
feuilles du classeur couvrent P1–P4, et elles sont additionnées comme des feuilles de période déclarées (P2-516)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx  # noqa: E402

HEAD = ["periode", "chrono", "equipe", "joueur", "type", "issue"]
ACTIONS = [HEAD] + [[q, "07:00", "A", 4, "tir", "but"] for q in range(1, 5)] + [
    [q, "06:30", "B", 7, "tir", "arret"] for q in range(1, 5)]


def _box(goals):
    return [["Equipe", "Bonnet", "Nom", "Buts", "Tirs"], ["Rouen", 4, "Dupont", goals, goals],
            ["Rouen", 5, "Martin", 0, 1], ["Nice", 7, "Durand", 0, 1]]


def _import(sheets):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2804-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.xlsx", _xlsx(sheets), "application/octet-stream"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client.get(r.headers["location"]).text


def _sheet_section(html):
    sec = html[html.index("Feuille de match importée"):]
    return sec[:sec.index("</section>")]


def test_period_box_sheets_named_q1_q4_summed():
    html = _import([("Actions", ACTIONS)] + [(f"Q{q}", _box(1)) for q in range(1, 5)])
    sec = _sheet_section(html)
    assert "Dupont" in sec and "Total Rouen" in sec
    assert "1 but sur la feuille" not in html  # avant : feuilles de période prises pour la feuille du match
    assert "Rouen #4 : 1 but sur la feuille, 4 dans le codage" not in html


def test_incomplete_period_names_unchanged():
    """Q1–Q3 seulement : rien n'est additionné (une période manquante n'est jamais comptée zéro).
    P1-2330 : avant, feuilles réunies comme LA feuille du match et comparées au codage des 4 périodes (« Rouen #4 : 1 but sur
    la feuille, 4 dans le codage » : écart faux, la feuille ne couvre que P1). Maintenant, comme des fichiers séparés
    « Q1.csv » … « Q3.csv » (P2-1105) : périodes gardées, P4 manquante dite, la feuille de P1 comparée au seul codage de P1."""
    html = _import([("Actions", ACTIONS)] + [(f"Q{q}", _box(1)) for q in range(1, 4)])
    assert "Rouen #4 : 1 but sur la feuille, 4 dans le codage" not in html
    assert "manque(nt) : P4" in html
    assert "feuille comparée aux seules actions codées en P1" in html
