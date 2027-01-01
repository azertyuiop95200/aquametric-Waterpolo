"""P2-2450 (sonde 685) : tableau de totaux par équipe d'une période DÉCLARÉE sans aucune action codée (codage arrêté
en P1, parties suivantes non filmées). Avant : « buts du tableau Rouen 1 – 1 Nice, buts codés en P2 Rouen 0 – 0 Nice :
écart pour Rouen et Nice (but manquant, en trop ou mal attribué ?) — à vérifier », comme si des buts du codage
manquaient. Maintenant : « aucune action codée en P2 : période non codée, buts du tableau non contrôlés (pas un écart) »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import team_sheet_conflicts


def _kept():
    return [{"periode": "1", "_equipe": "A", "_tir": True, "_but": True},
            {"periode": "1", "_equipe": "B", "_tir": True}]


def test_declared_uncoded_period_not_called_a_gap():
    sheets = [("equipes_q1.csv", {"A": 1, "B": 0}), ("equipes_q2.csv", {"A": 1, "B": 1})]
    out = team_sheet_conflicts(sheets, _kept(), {"equipes_q1.csv": 1, "equipes_q2.csv": 2})
    assert len(out) == 1, out
    assert "aucune action codée en P2 : période non codée, buts du tableau non contrôlés (pas un écart du codage)" in out[0]
    assert "but manquant" not in out[0] and "écart pour" not in out[0]


def test_declared_coded_period_gap_still_said():
    sheets = [("equipes_q1.csv", {"A": 2, "B": 0})]
    out = team_sheet_conflicts(sheets, _kept(), {"equipes_q1.csv": 1})
    assert len(out) == 1 and "écart pour l'équipe A" in out[0] and "buts codés en P1 A 1 – 0 B" in out[0]


def test_undeclared_sheet_period_detail_says_uncoded():
    sheets = [("equipes.csv", {"A": 2, "B": 1, "periodes": {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}}})]
    out = team_sheet_conflicts(sheets, _kept(), None)
    assert len(out) == 1
    assert "P2 : feuille A 1 – 1 B, aucune action codée (période non codée, pas un écart)" in out[0]
    assert "P1 :" not in out[0]


def test_import_page_uncoded_period_table():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2450-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    actions = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:30,B,7,tir,arret\n"
    sheets = {1: "1;0", 2: "1;1", 3: "0;0", 4: "0;0"}
    files = [("actions_q1.csv", actions)] + [
        (f"equipes_q{q}.csv", f"Statistique;Rouen;Nice\nButs;{g}\n") for q, g in sheets.items()]
    data = {"team_name": "Rouen", "category": "Women", "opponent": "Nice",
            "periodes_fichiers": [f"equipes_q{q}.csv={q}" for q in sheets]}
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert ("equipes_q2.csv : tableau de totaux par équipe déclaré P2 — buts du tableau Rouen 1 – 1 Nice ; aucune action "
            "codée en P2 : période non codée") in html
    assert "buts codés en P2" not in html


def test_undeclared_sheet_gap_explained_by_uncoded_periods_p2_2452():
    """P2-2452 : tableau de mi-temps / du match (non déclaré) au-dessus du codage d'un match codé en P1 seulement."""
    out = team_sheet_conflicts([("equipes_mt.xlsx", {"A": 2, "B": 0})], _kept(), None)
    assert len(out) == 1
    assert ("écart pour l'équipe A (périodes P2, P3, P4 sans aucune action codée : leurs buts ne sont pas dans le codage, "
            "l'écart peut en venir)") in out[0]
    assert "but manquant" not in out[0]


def test_undeclared_sheet_below_coded_still_an_error_p2_2452():
    # la feuille compte MOINS que le codage : les périodes non codées ne l'expliquent pas (un score ne redescend pas)
    out = team_sheet_conflicts([("equipes.csv", {"A": 0, "B": 0})], _kept(), None)
    assert len(out) == 1 and "(but manquant, en trop ou mal attribué ?)" in out[0]


def test_undeclared_sheet_fully_coded_unchanged_p2_2452():
    kept = [{"periode": str(p), "_equipe": "B", "_tir": True} for p in range(1, 5)] + _kept()
    out = team_sheet_conflicts([("equipes.csv", {"A": 2, "B": 0})], kept, None)
    assert len(out) == 1 and "(but manquant, en trop ou mal attribué ?)" in out[0]


def test_half_sheet_gap_in_coded_half_not_blamed_on_uncoded_periods_p2_2452():
    """Sonde 685 (`sonde_un_fichier_pause.py --sans-bandeau --xlsx classeur --feuilles ecart --tableaux mt-ecart`) : tableau
    par mi-temps (Granville 3 en MT1, 0 en MT2), P1–P2 codées (2 – 1), P3–P4 non codées : l'écart est dans la 1re
    mi-temps, entièrement codée — il n'est PAS expliqué par les périodes non codées."""
    kept = [{"periode": "1", "_equipe": "A", "_tir": True, "_but": True},
            {"periode": "2", "_equipe": "A", "_tir": True, "_but": True},
            {"periode": "2", "_equipe": "B", "_tir": True, "_but": True}]
    sheet = {"A": 3, "B": 1, "mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}}
    out = team_sheet_conflicts([("equipes.xlsx", sheet)], kept, None)
    assert len(out) == 1
    assert "écart pour l'équipe A (but manquant, en trop ou mal attribué ?)" in out[0]
    assert "par période — MT1 (P1–P2) : feuille A 3 – 1 B, codé A 2 – 1 B" in out[0]
    assert "l'écart peut en venir" not in out[0]


def test_half_sheet_gap_in_uncoded_half_p2_2452():
    sheet = {"A": 2, "B": 0, "mi_temps": {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 0}}}
    out = team_sheet_conflicts([("equipes.xlsx", sheet)], _kept(), None)
    assert len(out) == 1
    assert "l'écart peut en venir" in out[0]
    assert "MT2 (P3–P4) : feuille A 1 – 0 B, aucune action codée (mi-temps non codée, pas un écart)" in out[0]


def test_declared_half_with_one_uncoded_quarter_p2_2454():
    sheets = [("MT1.csv", {"A": 2, "B": 0})]
    out = team_sheet_conflicts(sheets, _kept(), {"MT1.csv": (1, 2)})
    assert len(out) == 1
    assert ("buts codés en MT1 (P1–P2) A 1 – 0 B : écart pour l'équipe A (P2 sans aucune action codée : ses buts ne sont "
            "pas dans le codage, l'écart peut en venir)") in out[0]
    # tableau SOUS le codage : toujours une erreur possible du codage ou du fichier
    out = team_sheet_conflicts([("MT1.csv", {"A": 0, "B": 0})], _kept(), {"MT1.csv": (1, 2)})
    assert "(but manquant, en trop ou mal attribué ?)" in out[0]


def test_import_half_rows_form_checked_per_half_p2_2455():
    """Forme « 1re mi-temps ; 3 ; 1 » importée avec les actions (P1–P2 codées 2 – 1, P3–P4 non codées) : l'écart de la
    1re mi-temps, entièrement codée, n'est pas mis sur le compte des périodes non codées."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2455-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    actions = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n2,06:30,A,7,tir,but\n"
               "2,05:00,B,5,tir,but\n")
    files = [("actions.csv", actions),
             ("equipes.csv", "Statistique;Rouen;Nice\n1re mi-temps;3;1\n2e mi-temps;0;0\nButs;3;1\n")]
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert "MT1 (P1–P2) : feuille Rouen 3 – 1 Nice, codé Rouen 2 – 1 Nice" in html
    assert "écart pour Rouen (but manquant, en trop ou mal attribué ?)" in html
    assert "l'écart peut en venir" not in html


def test_long_team_sheet_note_not_cut_in_import_notice_p2_2456():
    """Sonde 685 : le point à vérifier d'un tableau par mi-temps avec son détail dépassait 400 caractères et s'affichait
    coupé en plein mot (« feuille Granville 2 – 1 Li »)."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2456-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    actions = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:00,B,5,tir,but\n"
    files = [("actions.csv", actions),
             ("equipes_mt.csv", "Statistique;Granville MT1;Granville MT2;Lille MT1;Lille MT2\nButs;2;0;1;0\n")]
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert "MT1 (P1–P2) : feuille Granville 2 – 1 Lille, codé Granville 1 – 1 Lille (P2 sans action codée) — à vérifier" in html
