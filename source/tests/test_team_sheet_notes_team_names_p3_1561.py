"""P3-1561 (sonde du passage 589 : vidéo en deux parties qui se recouvrent, exclusion du passage commun codée deux fois,
tableaux de totaux par équipe déclarés par période) : les contrôles du tableau s'écrivaient avec le code interne des
équipes (« équipe A : Buts en supériorité 2 > Exclusions commises de l'équipe B 1 », « buts du tableau A 3 – 0 B … écart
pour l'équipe A ») alors que tout le rapport nomme les équipes. Désormais leurs noms."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import team_sheet


def test_named_notes_replaces_team_codes():
    notes = ["équipe A : Buts en supériorité 2 > Exclusions commises de l'équipe B 1 (un but met fin à l'exclusion)",
             "P2 — équipe B : 3 buts pour 2 tirs (buts > tirs)", "1 sprint de trop"]
    out = team_sheet.named_notes(notes, {"A": "Granville", "B": "Lille"})
    assert out[0] == "Granville : Buts en supériorité 2 > Exclusions commises de Lille 1 (un but met fin à l'exclusion)"
    assert out[1] == "P2 — Lille : 3 buts pour 2 tirs (buts > tirs)" and out[2] == notes[2]
    assert team_sheet.named_notes(notes, None) == notes


def test_import_conflict_of_declared_period_sheet_named():
    from match_stats_routes import _overlap_team_names
    note = ("equipes_q1.csv : tableau de totaux par équipe déclaré P1 — buts du tableau A 3 – 0 B, buts codés en P1 "
            "A 2 – 0 B : écart pour l'équipe A et B (but manquant, en trop ou mal attribué ?) — à vérifier")
    out = _overlap_team_names([note, "Partie2.csv, ligne 3 : équipe A inconnue"], ("Granville", "Lille"))
    assert ("buts du tableau Granville 3 – 0 Lille, buts codés en P1 Granville 2 – 0 Lille : écart pour Granville et "
            "Lille (but") in out[0]
    assert out[1] == "Partie2.csv, ligne 3 : équipe A inconnue"  # autre message : inchangé


def test_report_section_names_teams():
    from match_stats_routes import _team_sheet_section
    sheet = {"A": {"buts": 2, "buts_sup": 2}, "B": {"buts": 1, "exclusions": 1}, "periodes": {},
             "verifier": team_sheet.checks({"A": {"buts": 2, "buts_sup": 2}, "B": {"buts": 1, "exclusions": 1}})}
    html = _team_sheet_section(sheet, ("Granville", "Lille"), None)
    assert "Granville : Buts en supériorité 2 &gt; Exclusions commises de Lille 1" in html
    assert "équipe A" not in html and "équipe B" not in html
