"""P2-2783 (sonde 718 `sonde_un_fichier_pause.py --pause 30 --q3-codage --q3-oubli --feuilles ecart --tableaux mt-ecart
--xlsx fichiers --duree 8`) : feuilles par joueuse de P1 à P4 (aucun but en P3, P4) ET tableau d'équipes importé. La page
résultat disait « les buts marqués ensuite n'ont pas été filmés, le total de la feuille n'est donc pas vérifié » : la clé
« other » (tableau d'équipes joint, P2-2674) faisait échouer en silence le contrôle P3-1780 (« d'après les feuilles de P3, P4,
aucun but n'est marqué après P2 »). Même chose pour P3-1810 (mi-temps).

P3-2782 (même sonde et `sonde_youtube_capture.py --parties 2 --sans-but-lille --feuilles ecart --tableaux mt-ecart --xml
--xml-decalage 3 --xlsx classeur --duree 8`) : tableau lu en retard sur la feuille de P1 alors que le codage de P1 compte
comme lui : « la feuille est plutôt à vérifier » (page résultat, rapport exporté ; comme la page Statistiques)."""
from analytics.app_bridge import _sheet_periods_at_video_end, score_check

OCR = {"left": 2, "right": 1, "second": 120.0}
Q = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
END = {"period": 2, "clock": 390.0, "second": 120.0, "later_periods": [3, 4]}


def _msg(q):
    return score_check({"A": 3, "B": 1}, OCR, source="feuille", a_side="left", video_end=END, sheet_period_goals=q)["message"]


def test_none_after_kept_with_other_file_and_coding():
    base = _msg(Q)
    assert "d'après les feuilles de P3, P4, aucun but n'est marqué après P2" in base
    with_other = _msg({**Q, "other": {"halves": True, 1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}})
    assert "d'après les feuilles de P3, P4, aucun but n'est marqué après P2" in with_other, with_other
    assert "les buts marqués ensuite n'ont pas été filmés" not in with_other
    with_coded = _msg({**Q, "coded": {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}}})
    assert "d'après les feuilles de P3, P4, aucun but n'est marqué après P2" in with_coded


def test_half_none_after_kept_with_other_file():
    halves = {"halves": True, 1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}
    end = {"period": 1, "clock": 100.0, "second": 120.0, "later_periods": [2, 3, 4]}
    ocr = {"left": 2, "right": 1, "second": 120.0}
    base = score_check({"A": 3, "B": 1}, ocr, source="feuille", a_side="left", video_end=end, sheet_period_goals=halves)
    other = score_check({"A": 3, "B": 1}, ocr, source="feuille", a_side="left", video_end=end,
                        sheet_period_goals={**halves, "other": {1: {"A": 2, "B": 0}}})
    assert base["message"] == other["message"]


def test_coding_agrees_with_late_board():
    goals = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}}
    start = {"left": 1, "right": 0, "clock": 90}
    base = _sheet_periods_at_video_end(2, {"left": 1, "right": 1}, "left", goals, False, 0, start)
    assert base.endswith("compte déjà moins de buts que la feuille de P1."), base
    msg = _sheet_periods_at_video_end(2, {"left": 1, "right": 1}, "left",
                                      {**goals, "coded": {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}}}, False, 0, start)
    assert msg == base + " Le codage compte aussi 1–0 jusqu'à la fin de P1, comme ce tableau : la feuille est plutôt à vérifier."
    # Codage différent du tableau, P1 non codée, côtés non prouvés : inchangé.
    assert _sheet_periods_at_video_end(2, {"left": 1, "right": 1}, "left",
                                       {**goals, "coded": {1: {"A": 0, "B": 0}}}, False, 0, start) == base
    assert _sheet_periods_at_video_end(2, {"left": 1, "right": 1}, "left",
                                       {**goals, "coded": {2: {"A": 1, "B": 1}}}, False, 0, start) == base
    blind = _sheet_periods_at_video_end(2, {"left": 1, "right": 1}, None, goals, False, 0, start)
    assert _sheet_periods_at_video_end(2, {"left": 1, "right": 1}, None,
                                       {**goals, "coded": {1: {"A": 1, "B": 0}}}, False, 0, start) == blind
