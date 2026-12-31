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
