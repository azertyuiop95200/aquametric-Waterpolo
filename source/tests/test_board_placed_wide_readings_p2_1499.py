"""P2-1499 : analyse d'un fichier vidéo : lectures du tableau toutes les ~12,6 s (sonde du passage 562, Q2 7:41 à 138,8 s
puis 7:28 à 151,4 s). Une exclusion codée à P2 7:40 sans instant vidéo restait « – » (lectures à plus de 8 s l'une de
l'autre), alors que le chrono avait couru sans arrêt entre elles (13 s de chrono pour 12,6 s de vidéo) : l'instant est
borné à une fenêtre certaine étroite. Un chrono arrêté entre les deux lectures (fenêtre large) : toujours rien.
"""
from analytics.scoreboard_clock import video_second_at

READINGS = [(126.2, 2, 473), (138.8, 2, 461), (151.4, 2, 448), (164.0, 2, 436)]


def test_lectures_espacees_chrono_qui_court():
    r = video_second_at(2, 460, READINGS)  # P2 7:40
    assert r is not None and 138.8 <= r["low"] <= r["second"] <= r["high"] <= 151.4
    assert r["high"] - r["low"] <= 3.0 and 139.0 <= r["second"] <= 141.0


def test_chrono_arrete_entre_deux_lectures_espacees():
    stopped = [(126.2, 2, 473), (138.8, 2, 466), (151.4, 2, 460)]  # 6 s de chrono pour 12,6 s de vidéo
    assert video_second_at(2, 463, stopped) is None
    far = [(100.0, 2, 473), (116.0, 2, 457)]  # 16 s d'écart : trop loin, même chrono qui court
    assert video_second_at(2, 465, far) is None


def test_clock_at_entre_lectures_espacees():
    from analytics.scoreboard_clock import clock_at
    p, c, why = clock_at(145.0, READINGS)  # 6,2 s après 7:41, chrono qui court : 7:35
    assert why is None and p == 2 and abs(c - 455) <= 1.0
    stopped = [(126.2, 2, 473), (138.8, 2, 466), (151.4, 2, 460)]
    assert clock_at(147.0, stopped)[0] is None  # chrono arrêté puis relancé entre deux lectures espacées
    assert clock_at(108.5, [(100.0, 2, 473), (117.0, 2, 456)])[0] is None  # 17 s d'écart
