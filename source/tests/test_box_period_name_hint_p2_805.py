"""P2-805 : feuilles par joueuse d'un classeur qui ressemblent à des feuilles de période sans que leur période soit lue
(« Joueuses P1 »…« Joueuses P4 », ou « Q1 »…« Q3 » sans Q4) : avant, réunies sans un mot comme LA feuille du match
(Dupont 1 but « sur la feuille », 4 codés : écart affiché sans cause). Maintenant un point à vérifier dit pourquoi et
comment les nommer ; rien n'est additionné ni deviné (P2-51)."""
import html as H

from tests.test_workbook_box_periods_p2_804 import ACTIONS, _box, _import


def _text(names):
    return H.unescape(_import([("Actions", ACTIONS)] + [(n, _box(1)) for n in names]))


def test_ambiguous_period_sheet_names_explained():
    html = _text([f"Joueuses P{q}" for q in range(1, 5)])
    assert "Feuilles par joueuse « Joueuses P1 », « Joueuses P2 »" in html
    assert "nommer chaque feuille du classeur Q1, Q2, Q3, Q4" in html
    assert "absente(s)" not in html
    assert "Rouen #4 : 1 but sur la feuille, 4 dans le codage" in html  # comportement inchangé : rien deviné


def test_incomplete_strict_period_sheets_name_missing_period():
    # P1-2330 : « Q1 », « Q2 », « Q3 » sont lues (ce n'était pas « période(s) non lue(s) ») : gardées comme des fichiers séparés
    # (P2-1105), le point à vérifier nomme les feuilles et la période manquante.
    html = _text(["Q1", "Q2", "Q3"])
    assert "Feuilles par joueuse « match.xlsx › Q1 », « match.xlsx › Q2 », « match.xlsx › Q3 » gardées pour P1, P2, P3" in html
    assert "manque(nt) : P4" in html
    assert "période(s) non lue(s)" not in html


def test_complete_period_sheets_and_plain_sheet_not_flagged():
    assert "période(s) non lue(s)" not in _text([f"Q{q}" for q in range(1, 5)])
    assert "période(s) non lue(s)" not in _text(["Joueuses"])


def test_helper_reads_hint_only():
    from analytics.app_bridge import period_from_name, period_hint_in_name
    assert period_hint_in_name("match.xlsx › Joueuses P2") == "2" and period_from_name("match.xlsx › Joueuses P2") is None
    assert period_hint_in_name("match.xlsx › Q1-Q2") is None and period_hint_in_name("Feuil1") is None


def test_separate_csv_files_told_to_declare_period():
    import csv
    import io
    import uuid
    from fastapi.testclient import TestClient
    from main import app

    def c(rows):
        b = io.StringIO()
        csv.writer(b).writerows(rows)
        return b.getvalue().encode()

    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p2805-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [("files", ("actions.csv", c(ACTIONS), "text/csv"))] + [
        ("files", (f"joueuses_q{q}.csv", c(_box(1)), "text/csv")) for q in range(1, 5)]
    r = client.post("/stats/import/new", files=files, data={"team_name": "Rouen", "category": "Women",
                                                            "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303
    html = H.unescape(client.get(r.headers["location"]).text)
    assert "« joueuses_q1.csv »" in html and "déclarer la période de chaque fichier au formulaire d'import" in html
