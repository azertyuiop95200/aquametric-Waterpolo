"""P2-2673 (sonde 707 `sonde_un_fichier_pause.py --pause 60 --pause-board blank --q3-codage --reimport-after-parts --feuilles
q12 --tableaux mt-juste --xlsx fichiers --duree 7`) : le but de Lille « P2 7:20 » rejeté à la fois comme « codage existant,
ligne 3 » et « Match.xml, ligne 3 » (fichier réimporté) : « Dont 3 buts (Granville 1, Lille 2) » et deux liens « Coder à la
main : P2 7:20 Lille #9 tir but » pour un seul but. Deux lignes identiques d'un même fichier restent comptées."""
from analytics.app_bridge import rejected_shots, same_rejected_action

GOAL = {"periode": "2", "chrono": "7:20", "equipe": "B", "joueur": "9", "type": "tir", "issue": "but"}
OTHER = dict(GOAL, periode="3", chrono="7:30", equipe="A", joueur="4")
ERRS = ["codage existant, ligne 3 : chrono invalide (période de 7:00)",
        "Match.xml, ligne 3 (action n° 2, début 190 s) : chrono invalide (période de 7:00)",
        "Match.xml, ligne 5 (action n° 4, début 270 s) : chrono invalide (période de 7:00)"]
SINK = {"codage existant, ligne 3 :": GOAL, "Match.xml, ligne 3 (action n° 2, début 190 s) :": GOAL,
        "Match.xml, ligne 5 (action n° 4, début 270 s) :": OTHER}


def test_same_action_two_sources_counted_once():
    out = rejected_shots(ERRS, SINK)
    assert out["B"]["tirs"] == 1 and out["B"]["buts"] == 1
    assert out["A"]["tirs"] == 1


def test_same_file_duplicate_lines_kept():
    seen = {}
    assert not same_rejected_action("Match.xml, ligne 3 : x", GOAL, seen)
    assert not same_rejected_action("Match.xml, ligne 4 : x", GOAL, seen)  # même fichier : doublon du fichier, gardé
    assert same_rejected_action("codage existant, ligne 2 : x", GOAL, seen)
    assert not same_rejected_action("Match.xml, ligne 9 : x", OTHER, seen)
