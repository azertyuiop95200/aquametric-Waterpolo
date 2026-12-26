"""P2-1505 : but codé pour la mauvaise équipe SANS instant vidéo (période + chrono : fichier de stats, capture d'un
lien) jamais contrôlé par P2-1387 (seuls les buts avec ``video_s`` l'étaient). Sonde du passage 563 : but de Granville
(gauche du bandeau, P1 0:30) codé pour Lille → seul « Écart à vérifier … des buts manquent ou sont attribués à la
mauvaise équipe », sans dire lequel."""
from analytics.scoreboard_clock import coded_goal_team_mismatch

from tests.test_coded_goal_vs_board_p2_1385 import NAMES, OBS

# OBS : période 2, chrono 7:00 − t ; 2–1 → 3–1 (gauche) à ~31 s, 3–1 → 3–2 (droite) à ~61 s


def _untimed(team, chrono):
    return {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": team, "periode": 2, "chrono": chrono,
            "video_s": None}


def test_untimed_goal_for_the_wrong_team_is_flagged():
    msgs = coded_goal_team_mismatch([_untimed("B", 390), _untimed("B", 359)], OBS, "left", NAMES)
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("Lille but codé à P2 6:30 (≈ ")
    assert ("s de vidéo d'après le chrono lu au tableau) ; au même moment le tableau montre un but de Granville "
            "(2–1 → 3–1 entre 30 s et 36 s) — équipe du but à vérifier.") in msgs[0]


def test_untimed_goal_of_the_right_team_or_not_placed_says_nothing():
    assert coded_goal_team_mismatch([_untimed("A", 390), _untimed("B", 359)], OBS, "left", NAMES) == []
    # chrono jamais lu au tableau (autre période) : non situé, rien n'est affirmé
    other = {**_untimed("B", 390), "periode": 3}
    assert coded_goal_team_mismatch([other], OBS, "left", NAMES) == []
    assert coded_goal_team_mismatch([_untimed("B", 390)], OBS, None, NAMES) == []
