"""P2-1479 : capture d'un lien YouTube + fichier de stats sans instant vidéo (sonde du passage 553) : les 5 lignes codées
restaient « sans instant vidéo, à la fin » de la chronologie unifiée, loin des buts candidats lus au tableau, alors que
le tableau donnait période et chrono toutes les 2 à 8 s. Elles sont placées au premier instant où le tableau affiche
leur période et leur chrono, fenêtre écrite, « à vérifier » ; rien n'est écrit dans le codage ; rien sans lectures
encadrantes proches ou compatibles.
"""
from analytics.scoreboard_clock import video_second_at
from services.unified_timeline import unified_timeline

# (seconde vidéo, période, chrono restant) — chrono qui tourne de 8:00 (480) puis s'arrête à 7:45 (465) de 16 à 20 s
READINGS = [(0.0, 1, 480), (4.0, 1, 476), (8.0, 1, 472), (12.0, 1, 468), (16.0, 1, 465), (20.0, 1, 465),
            (24.0, 1, 461), (40.0, 1, 445), (44.0, 1, 441)]


def test_instant_au_premier_passage_du_chrono():
    running = video_second_at(1, 470, READINGS)  # entre 8 s (472) et 12 s (468)
    assert running["low"] <= 10.0 <= running["high"] and running["high"] - running["low"] <= 2.5
    stopped = video_second_at(1, 465, READINGS)  # chrono arrêté à 7:45 de 16 à 20 s : l'action a lieu quand il s'arrête
    assert 12.0 < stopped["second"] <= 16.0 and stopped["high"] <= 16.0


def test_rien_sans_lectures_proches_ou_compatibles():
    assert video_second_at(1, 450, READINGS) is None  # 24 s → 40 s : trou de 16 s
    assert video_second_at(2, 470, READINGS) is None  # autre période
    assert video_second_at(1, 481, READINGS) is None  # avant la 1re lecture
    jumpy = [(0.0, 1, 480), (2.0, 1, 470)]  # chrono qui descend plus vite que la vidéo : mal lu
    assert video_second_at(1, 475, jumpy) is None
    twice = READINGS + [(100.0, 1, 472), (104.0, 1, 468)]  # même passage filmé deux fois, loin : ambigu
    assert video_second_at(1, 470, sorted(twice)) is None
    assert video_second_at(1, "x", READINGS) is None


def test_chronologie_place_les_lignes_codees_sans_instant():
    coded = [dict(periode=1, chrono="07:50", equipe="A", joueur="7", type="tir", issue="but"),
             dict(periode=1, chrono="07:30", equipe="B", joueur="4", type="faute", issue=""),
             dict(periode=1, chrono="07:48", equipe="B", joueur="5", type="tir", issue="arret", video_s=3.0),
             dict(periode="TAB", chrono="00:00", equipe="A", joueur="2", type="tir", issue="but")]
    candidates = [dict(second=11.0, event_type="goal_candidate_home", confidence_label="LOW", summary="but lu")]
    ut = unified_timeline(coded=coded, candidates=candidates, names={"A": "Granville", "B": "Lille"},
                          board_readings=READINGS)
    rows = ut["rows"]
    goal = next(r for r in rows if r["who"] == "7")
    assert goal["second"] is not None and 9.0 <= goal["second"] <= 11.0
    assert "situé d'après le chrono lu au tableau" in goal["detail"] and "à vérifier" in goal["detail"]
    assert rows.index(goal) < rows.index(next(r for r in rows if r["source"] != "codé"))
    coded_with_time = next(r for r in rows if r["who"] == "5")
    assert coded_with_time["second"] == 3.0 and "tableau" not in coded_with_time["detail"]
    assert ut["untimed"] == 2  # faute 7:30 (trou de lectures) et tir au but : jamais placés
    plain = unified_timeline(coded=coded, names={"A": "Granville", "B": "Lille"})
    assert plain["untimed"] == 3
