"""P2-2674 (sonde 707 `sonde_deux_fichiers.py --duree 7:00 --lille-goal-unfilmed --code-lille 6:40 --sans-chrono --feuilles
mt-ecart --tableaux juste --xlsx classeur --sans-colonne-equipe`) : feuille par joueuse de MT1 3–1, tableau de score lu 2–1 en
P2 4:30 (suite de P2 non filmée), tableau d'équipes importé P1 1–0 + P2 1–1. Le contrôle disait « à vérifier (but marqué à la fin
de P2 après la dernière lecture, feuille ou lecture du tableau) » sans dire que le tableau d'équipes, jusqu'à la fin de P2,
compte exactement le score lu. Rien n'est corrigé."""
from analytics.app_bridge import _sheet_periods_at_video_end

SHEET = {"halves": True, 1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}
OTHER = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
OCR = {"left": 2, "right": 1}


def test_other_file_agreeing_with_board_is_said():
    msg = _sheet_periods_at_video_end(2, OCR, "left", dict(SHEET, other=OTHER), False, 270)
    assert msg.endswith(" Le tableau d'équipes de P1 à P2 compte 2–1, comme le tableau de score lu : la feuille est plutôt à "
                        "vérifier.")
    base = _sheet_periods_at_video_end(2, OCR, "left", SHEET, False, 270)
    assert msg.startswith(base)


def test_silent_when_other_disagrees_or_sides_unknown():
    base = _sheet_periods_at_video_end(2, OCR, "left", SHEET, False, 270)
    assert _sheet_periods_at_video_end(2, OCR, "left", dict(SHEET, other={**OTHER, 2: {"A": 2, "B": 1}}),
                                       False, 270) == base
    assert _sheet_periods_at_video_end(2, OCR, None, dict(SHEET, other=OTHER), False, 270) == \
        _sheet_periods_at_video_end(2, OCR, None, SHEET, False, 270)  # côtés inconnus, score non symétrique : rien
    # autre fichier qui ne couvre pas la même fin de période : rien
    assert _sheet_periods_at_video_end(2, OCR, "left", dict(SHEET, other={1: {"A": 2, "B": 1}}), False, 270) == base
