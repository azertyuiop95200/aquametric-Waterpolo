"""P2-1506 : buts codés SANS instant vidéo (période + chrono : fichier de stats, capture d'un lien) jamais confrontés au
score lu au tableau (P2-1385 : but codé quand le tableau ne bouge pas ; P2-1386 : but lu sans but codé proche) : seuls
les buts avec ``video_s`` l'étaient. Ils sont désormais situés au premier passage de leur chrono au tableau lu."""
from analytics.scoreboard_clock import board_goals_messages, coded_goals_vs_board

from tests.test_coded_goal_vs_board_p2_1385 import NAMES, OBS

# OBS : période 2, chrono 7:00 − t (lecture toutes les 6 s) ; 2–1 → 3–1 (gauche) à ~31 s, 3–1 → 3–2 (droite) à ~61 s


def _untimed(team, chrono, typ="tir", issue="but"):
    return {"type": typ, "issue": issue, "situation": "jeu_place", "equipe": team, "periode": 2, "chrono": chrono,
            "video_s": None}


def test_untimed_goal_where_the_board_never_changes_is_flagged():
    goals = [_untimed("A", 390), _untimed("B", 359), _untimed("A", 240)]  # 6:30 (≈ 30 s), 5:59 (≈ 61 s), 4:00 (≈ 180 s)
    msgs = coded_goals_vs_board(goals, OBS, NAMES, placed_goals=True)
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("Granville but codé P2 04:00 (≈ ")
    assert ("s de vidéo d'après le chrono lu au tableau) ; le tableau lu affiche 3–2 sans changement" in msgs[0]
            and "but, période ou chrono codés à vérifier." in msgs[0])
    assert coded_goals_vs_board(goals, OBS, NAMES) == []  # contrat P2-1385 inchangé par défaut


def test_many_untimed_goals_off_the_board_never_called_a_video_shift():
    goals = [_untimed("A", c) for c in (300, 270, 240, 210)] + [_untimed("A", 390)]
    msgs = coded_goals_vs_board(goals, OBS, NAMES, placed_goals=True)
    assert msgs and all("synchronisation" not in m for m in msgs) and len(msgs) == 4


def test_board_goal_without_coded_goal_in_an_untimed_coding():
    rows = [_untimed("A", 400, "faute", ""), _untimed("A", 390), _untimed("B", 300, "faute", "")]
    msgs = board_goals_messages(rows, OBS, NAMES, placed_goals=True)
    assert len(msgs) == 1 and msgs[0].startswith("But lu au tableau (3–1 → 3–2)"), msgs
    assert board_goals_messages(rows, OBS, NAMES) == []
    # les deux buts codés : rien
    assert board_goals_messages(rows + [_untimed("B", 359)], OBS, NAMES, placed_goals=True) == []
