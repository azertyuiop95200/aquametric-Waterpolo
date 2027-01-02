"""P3-2773 (sonde 717 `sonde_deux_fichiers.py --sup-trou --code-lille 6:30 --feuilles ecart --tableaux ecart --xlsx classeur
--duree 7:00`, page résultat) : « Buts des feuilles de P1 à P2 : 3–1, comme le tableau à ce moment ; aucun but des feuilles de
P3, P4. Le tableau d'équipes de P1 à P2 compte 3–1, comme le tableau de score lu : la feuille est plutôt à vérifier. » — la
feuille compte déjà comme le tableau lu : rien n'accuse la feuille. La phrase n'est gardée que si la feuille s'en écarte."""
from analytics.app_bridge import _sheet_periods_at_video_end

SHEET = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
OTHER = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
OCR = {"left": 3, "right": 1}


def test_sheet_agreeing_with_board_not_blamed():
    base = _sheet_periods_at_video_end(2, OCR, "left", SHEET, False, 270)
    assert "comme le tableau à ce moment" in base, base
    msg = _sheet_periods_at_video_end(2, OCR, "left", dict(SHEET, other=OTHER), False, 270)
    assert msg == base
    assert "plutôt à vérifier" not in msg


def test_sheet_differing_still_blamed():
    sheet = {**SHEET, 1: {"A": 3, "B": 0}}
    msg = _sheet_periods_at_video_end(2, OCR, "left", dict(sheet, other=OTHER), False, 270)
    assert msg.endswith("Le tableau d'équipes de P1 à P2 compte 3–1, comme le tableau de score lu : la feuille est plutôt à "
                        "vérifier."), msg
