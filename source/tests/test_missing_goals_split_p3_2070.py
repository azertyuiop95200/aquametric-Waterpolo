"""P3-2070 (sonde 647 `sonde_youtube_capture.py --parties 2 --sans-but-lille --tableaux ecart --recapture courte-apres
--recapture-partie 2`) : tableau d'équipes P1 2–0, P2 0–1, tableau de score lu 1–0 en P2. La page disait « les buts qui manquent
au tableau de score ne sont pas sur le tableau d'équipes de P2 … ne les explique pas » alors que le but de Lille, lui, est sur
le tableau d'équipes de P2 et peut suivre la dernière lecture."""
from analytics.app_bridge import _sheet_periods_at_video_end

TEAM = {"doc": "tableau", 1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}


def test_un_but_explique_un_non():
    msg = _sheet_periods_at_video_end(2, {"left": 1, "right": 0}, "left", TEAM, "partie 2", 62.0)
    assert ("sur les 2 buts qui manquent au tableau de score, 1 n'est pas sur le tableau d'équipes de P2 (un but marqué à "
            "la fin de P2 après la dernière lecture ne l'explique pas) ; l'autre, sur le tableau d'équipes de P2, peut avoir "
            "été marqué après la dernière lecture).") in msg, msg
    assert "ne les explique pas" not in msg


def test_aucun_but_explique_phrase_generale():
    team = {**TEAM, 1: {"A": 3, "B": 0}, 2: {"A": 0, "B": 0}}
    msg = _sheet_periods_at_video_end(2, {"left": 1, "right": 0}, "left", team, "partie 2", 62.0)
    assert "les buts qui manquent au tableau de score ne sont pas sur le tableau d'équipes de P2" in msg, msg
    assert "peut avoir été marqué" not in msg


def test_plusieurs_buts_expliques():
    team = {**TEAM, 2: {"A": 0, "B": 2}}
    msg = _sheet_periods_at_video_end(2, {"left": 1, "right": 0}, "left", team, "partie 2", 62.0)
    assert ("sur les 3 buts qui manquent au tableau de score, 1 n'est pas sur le tableau d'équipes de P2" in msg
            and "les 2 autres, sur le tableau d'équipes de P2, peuvent avoir été marqués après la dernière lecture" in msg), msg
