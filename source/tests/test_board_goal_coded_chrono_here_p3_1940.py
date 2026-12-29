"""P3-1940 : « but lu au tableau … sans but codé à moins de 20 s — but oublié au codage, ou instant vidéo du but codé à vérifier »
alors que le chrono codé d'un but codé ailleurs (instant vidéo décalé : timeline faite sur un autre fichier) est lu au tableau à ce
passage (sonde 634 `sonde_youtube_capture.py --parties 2 --xml --xml-decalage 30`). Maintenant ce but codé est nommé ; rien n'est
déplacé, le message reste « à vérifier »."""
from analytics.scoreboard_clock import board_goals_messages

from tests.test_coded_goal_vs_board_p2_1385 import NAMES, OBS, _goal


def test_goal_whose_chrono_is_read_at_the_change_is_named():
    # tableau : 2–1 → 3–1 vers 31 s, 3–1 → 3–2 entre 60 et 66 s (chrono P2 6:00 → 5:54) ; but de Lille codé à 100 s, chrono P2 5:57
    msgs = board_goals_messages([_goal(30), _goal(100, "B", chrono=357)], OBS, NAMES)
    assert msgs == ["But lu au tableau (3–1 → 3–2) entre 60 s et 66 s de vidéo, sans but codé à moins de 20 s ; le chrono codé du "
                    "but de Lille (P2 5:57, codé à 100 s de vidéo) est lu au tableau à ce moment — instant vidéo de ce but codé à "
                    "vérifier, sinon but oublié au codage."]


def test_unchanged_when_chrono_elsewhere_or_ambiguous():
    plain = ["But lu au tableau (3–1 → 3–2) entre 60 s et 66 s de vidéo, sans but codé à moins de 20 s — but oublié au codage, "
             "ou instant vidéo du but codé à vérifier."]
    # chrono codé lu ailleurs (P2 5:00 ≈ 120 s) : hypothèse inchangée
    assert board_goals_messages([_goal(30), _goal(100, "B", chrono=300)], OBS, NAMES) == plain
    # deux buts codés loin de tout passage dont le chrono tombe ici : rien n'est deviné
    assert board_goals_messages([_goal(30), _goal(100, "B", chrono=357), _goal(130, "A", chrono=358)], OBS, NAMES)[0] == plain[0]
