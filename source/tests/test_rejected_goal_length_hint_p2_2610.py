"""P2-2610 (lacune 700, sonde `sonde_deux_fichiers.py --duree 7:00 --q2-start 468 --tableaux juste`) : but de Lille codé
« P2 7:08 » rejeté à l'import (« chrono invalide (période de 7:00) ») alors que le tableau lu affiche « Q2 7:44 » : le
contrôle du score disait « le recoder (période, chrono) avant de conclure à un but oublié » — recoder le même chrono aurait
été refusé de même ; c'est la durée réglée du match qu'il faut corriger (P1-2573)."""
import match_stats_routes as msr
from analytics.app_bridge import rejected_goals_note

NAMES = {"A": "Granville", "B": "Lille"}
ECART = {"status": "ecart", "message": "Écart à vérifier : le tableau affiche 2–1 à 180 s."}


def test_note_points_to_the_period_length():
    got = rejected_goals_note(ECART, {"A": 2, "B": 0}, {"left": 2, "right": 1}, "left", {"B": 1}, NAMES,
                              board_longer="P2 7:44")
    assert ("1 but de Lille rejeté au dernier import, non compté dans le score codé : il peut expliquer exactement l'écart "
            "avec le tableau — le tableau lu affiche P2 7:44, plus que la durée de période réglée : corriger d'abord la "
            "durée de période du match, puis réimporter le fichier — son chrono codé est sans doute juste.") in got["message"]
    assert "recoder" not in got["message"]
    # sans durée contredite : inchangé
    plain = rejected_goals_note(ECART, {"A": 2, "B": 0}, {"left": 2, "right": 1}, "left", {"B": 1}, NAMES)
    assert "le recoder (période, chrono) avant de conclure à un but oublié." in plain["message"]


def test_hint_only_when_every_rejected_goal_is_a_too_long_chrono(monkeypatch):
    diag = {"period": 2, "clock": 464}
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: diag if key == "period_length_contradicted" else None)
    too_long = {"type": "tir", "issue": "but", "equipe": "B", "periode": "2", "chrono": "7:08",
                "error": "ligne 4 : chrono invalide (période de 7:00)"}
    monkeypatch.setattr(msr, "_rejected_goal_rows", lambda match, coding: [too_long])
    assert msr._rejected_goals_board_longer(None, None, None) == "P2 7:44"
    other = dict(too_long, error="ligne 5 : instant non daté")
    monkeypatch.setattr(msr, "_rejected_goal_rows", lambda match, coding: [too_long, other])
    assert msr._rejected_goals_board_longer(None, None, None) == ""  # une autre cause : conseil général gardé
    monkeypatch.setattr(msr, "_rejected_goal_rows", lambda match, coding: [too_long])
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: None)
    assert msr._rejected_goals_board_longer(None, None, None) == ""  # tableau non contradictoire


def test_board_goal_check_says_the_length_is_too_short():
    """Contrôle des buts codés avec le tableau (P2-2604) : le but rejeté pour un chrono trop long est lu au tableau avec ce
    chrono — la durée réglée est trop courte ; autre cause de rejet : « corriger la cause du rejet, ou le recoder »."""
    from tests.test_rejected_goal_on_board_p2_2604 import EVENTS, REJ, _obs
    from analytics.scoreboard_clock import board_goals_messages
    m = [x for x in board_goals_messages(EVENTS, _obs(), NAMES, placed_goals=True, rejected=REJ) if "1–0 → 1–1" in x]
    assert m and ("sans doute ce but — le tableau affiche ce chrono : la durée de période réglée est sans doute trop courte "
                  "(la corriger, puis réimporter le fichier ; recoder le même chrono serait refusé de même).") in m[0]
    other = [dict(REJ[0], error="Q2.xml, ligne 2 : équipe inconnue")]
    m2 = [x for x in board_goals_messages(EVENTS, _obs(), NAMES, placed_goals=True, rejected=other) if "1–0 → 1–1" in x]
    assert m2 and "corriger la cause du rejet, ou le recoder." in m2[0]
