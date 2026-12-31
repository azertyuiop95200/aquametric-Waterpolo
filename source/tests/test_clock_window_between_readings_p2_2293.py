"""P2-2293 (sonde 669 `sonde_un_fichier_pause.py --duree 8 --pause 20 --pause-board blank --tm-vide 12 --tm-exclusion
--tm-decalage 3 --sans-chrono --dater --feuilles juste --tableaux ecart`) : temps mort de Lille codé (journal sans chrono, daté
par le tableau) pendant le bandeau masqué : lectures Q2 7:41 à 128,9 s puis Q2 7:38 à 143,9 s. La ligne était rejetée « aucune
lecture du tableau à moins de 8 s avant ET après 133 s », alors que le chrono à 133 s est forcément entre 7:38 et 7:41."""
from analytics.app_bridge import _board_clock
from analytics.scoreboard_clock import clock_at, clock_window_at

READ = [(119.1, 2, 470), (123.9, 2, 466), (128.9, 2, 461), (143.9, 2, 458), (145.6, 2, 456), (148.9, 2, 453)]


def test_window_of_three_seconds_dates_the_line():
    assert clock_at(133, READ)[0] is None  # règle générale inchangée
    assert clock_window_at(133, READ) == (2, 459.5, 458.0, 461.0)
    row = {"video_s": "133", "type": "temps_mort"}
    assert _board_clock(row, list(READ)) is None
    assert row["periode"] == "2" and row["chrono"] == "7:40"
    assert "chrono situé entre 7:38 et 7:41" in row["note"] and "± 1,5 s" in row["note"]


def test_no_window_when_too_wide_unconfirmed_other_period_or_part_boundary():
    wide = [(119.1, 2, 470), (123.9, 2, 466), (128.9, 2, 461), (143.9, 2, 452), (145.6, 2, 450), (148.9, 2, 447)]
    assert clock_window_at(133, wide) is None  # 9 s de chrono possibles : rien n'est daté
    assert clock_window_at(133, READ[2:]) is None  # lecture d'avant sans voisine qui la confirme
    other = READ[:3] + [(143.9, 3, 458), (145.6, 3, 456), (148.9, 3, 453)]
    assert clock_window_at(133, other) is None  # changement de période entre les deux lectures
    assert clock_window_at(133, READ, part_offsets=[0, 140]) is None  # jonction de deux fichiers vidéo entre les deux
    row = {"video_s": "133"}
    assert _board_clock(row, list(wide)).startswith("période/chrono non lus au tableau")


# P2-2295 (sonde 669 `sonde_deux_fichiers.py --duree 8:00 --q2-fige 20 --q2-start 300 --sup-trou --sans-chrono --dater
# --feuilles mt-ecart --tableaux ecart`) : but du journal à 91 s, au début du fichier 2 (commence à 90 s), première lecture
# de ce fichier Q2 4:56 à 93,09 s : rejeté « instant au début de la partie 2 … non daté », alors que le chrono y est entre
# 4:56 et 4:58 et que la période ne peut pas changer en 2 s.
EDGE = [(79.4, 1, 10), (89.9, 1, 0), (93.09, 2, 296), (96.3, 2, 293), (99.6, 2, 290)]


def test_instant_just_before_first_reading_of_a_part_is_dated():
    assert clock_window_at(91, EDGE, part_offsets=[0, 90]) == (2, 297.0, 296.0, 298.09000000000003)
    row = {"video_s": "91", "type": "tir", "issue": "but"}
    assert _board_clock(row, list(EDGE), part_offsets=[0, 90]) is None
    assert row["periode"] == "2" and row["chrono"] == "4:57"
    assert "chrono situé entre 4:56 et 4:58 (au bord d'une partie vidéo" in row["note"]


def test_edge_not_dated_when_far_unconfirmed_or_without_part_boundary():
    assert clock_window_at(89.5 + 0.1, EDGE, part_offsets=[0, 89.5]) is None  # 3,5 s avant la 1re lecture : trop loin
    assert clock_window_at(91, EDGE[:3], part_offsets=[0, 90]) is None  # 1re lecture sans voisine qui la confirme
    assert clock_window_at(91, EDGE) is None  # même fichier : vrai changement de période autour de l'instant
    # après la dernière lecture d'une partie : fin de période possible dans la fenêtre → rien
    end = [(80.0, 1, 10), (85.0, 1, 6), (88.0, 1, 1), (93.0, 2, 470), (96.0, 2, 467)]
    assert clock_window_at(89.9, end, part_offsets=[0, 90]) is None
    end_ok = [(80.0, 1, 40), (85.0, 1, 35), (88.0, 1, 32), (93.0, 2, 470), (96.0, 2, 467)]
    assert clock_window_at(89.5, end_ok, part_offsets=[0, 90]) == (1, 31.2, 30.5, 32.0)
