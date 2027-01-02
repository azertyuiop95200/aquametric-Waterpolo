"""P3-2730 (lacune 712) : section « Tableau de totaux par équipe importé » — « Buts : Granville 3 dans le tableau, 2 sur la feuille
par joueuse (1 but de cette équipe sans joueuse sur la feuille) » affirmé même quand le codage compte aussi 2 buts, comme la
feuille : ce but « sans joueuse » n'est codé nulle part, le tableau peut aussi se tromper. Désormais dit."""
import html as _h
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import team_sheet  # noqa: E402

SHEET = {"A": {"buts": 3}, "B": {"buts": 1}, "verifier": []}
ROWS = [{"equipe": "A", "numero": "4", "buts": 1}, {"equipe": "A", "numero": "7", "buts": 1},
        {"equipe": "B", "numero": "9", "buts": 1}]
NAMES = {"A": "Granville", "B": "Lille"}


def test_codage_comme_la_feuille_dit():
    out = team_sheet.box_gaps(SHEET, ROWS, NAMES, more_goals=True, coded={"A": 2, "B": 1})
    assert out == ["Buts : Granville 3 dans le tableau, 2 sur la feuille par joueuse (1 but de cette équipe sans joueuse sur la "
                   "feuille) — mais le codage en compte aussi 2, comme la feuille : but absent du codage aussi, ou tableau à "
                   "vérifier"], out


def test_codage_comme_le_tableau_ou_absent_inchange():
    base = ["Buts : Granville 3 dans le tableau, 2 sur la feuille par joueuse (1 but de cette équipe sans joueuse sur la feuille)"]
    assert team_sheet.box_gaps(SHEET, ROWS, NAMES, more_goals=True, coded={"A": 3, "B": 1}) == base
    assert team_sheet.box_gaps(SHEET, ROWS, NAMES, more_goals=True) == base


def test_section_de_la_page_statistiques():
    from match_stats_routes import _team_sheet_section
    events = [{"periode": 1, "type": "tir", "issue": "but", "equipe": "A"}] * 2 + [
        {"periode": 1, "type": "tir", "issue": "but", "equipe": "B"}]
    html = _h.unescape(_team_sheet_section(SHEET, ("Granville", "Lille"), {"A": 2, "B": 1}, events, box_rows=ROWS))
    assert "mais le codage en compte aussi 2, comme la feuille" in html, html
