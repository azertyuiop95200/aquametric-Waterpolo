"""P2-2670 (sonde 707 `sonde_un_fichier_pause.py --pause 45 --sans-bandeau --tm-decalage 3 --q3-codage --feuilles q3
--tableaux ecart --xlsx classeur-equipes --duree 7`) : le but de Lille codé « P2 7:20 » est rejeté à l'import (chrono invalide,
périodes réglées à 7:00). Tableau d'équipes et feuille de P2 : « P2 : Lille 1 but au tableau d'équipes de P2, 0 codé » sans
dire que le but rejeté de cette période explique l'écart (l'en-tête, lui, le disait). Rien n'est compté."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1},
          {"type": "tir", "issue": "but", "equipe": "A", "periode": 2}]
PER = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}}
REJ = [{"type": "tir", "issue": "but", "equipe": "B", "periode": "2", "chrono": "7:20",
        "error": "codage existant, ligne 3 : chrono invalide (période de 7:00)"}]


def _p2(**kw):
    return next(m for m in period_goal_checks(PER, EVENTS, NAMES, doc="tableau", **kw) if m.startswith("P2"))


def test_rejected_goal_explains_period_gap():
    assert _p2(rejected=REJ) == (
        "P2 : Lille 1 but au tableau d'équipes de P2, 0 codé — le but de Lille codé P2 7:20, rejeté au dernier import "
        "(chrono invalide (période de 7:00) ; non compté), explique cet écart (corriger la cause du rejet, ou le recoder) "
        "(tableau de la période comparé aux buts codés de cette période).")


def test_unchanged_without_matching_rejection():
    plain = "P2 : Lille 1 but au tableau d'équipes de P2, 0 codé (tableau de la période comparé aux buts codés de cette période)."
    assert _p2() == plain
    assert _p2(rejected=[dict(REJ[0], periode="1")]) == plain  # autre période
    assert _p2(rejected=[dict(REJ[0], equipe="A")]) == plain  # autre équipe
    assert _p2(rejected=REJ * 2) == plain  # plus de buts rejetés que l'écart : rien n'est affirmé


def test_partial_and_halves():
    per = {2: {"A": 1, "B": 2}, 1: {"A": 1, "B": 0}}
    msg = next(m for m in period_goal_checks(per, EVENTS, NAMES, rejected=REJ) if m.startswith("P2"))
    assert "rejeté au dernier import (chrono invalide (période de 7:00) ; non compté), en explique 1 sur 2" in msg
    halves = {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
    msg = next(m for m in period_goal_checks(halves, EVENTS, NAMES, halves=True, rejected=REJ) if m.startswith("MT1"))
    assert "le but de Lille codé P2 7:20, rejeté au dernier import" in msg and "explique cet écart" in msg


def test_period_without_coded_action():
    per = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 0}, 3: {"A": 0, "B": 1}}
    rej = [dict(REJ[0], periode="3", chrono="8:10")]
    msg = next(m for m in period_goal_checks(per, EVENTS, NAMES, rejected=rej) if m.startswith("P3"))
    assert msg == ("P3 : Lille 1 but sur la feuille de P3 — le but de Lille codé P3 8:10, rejeté au dernier import (chrono "
                   "invalide (période de 7:00) ; non compté), explique cet écart (corriger la cause du rejet, ou le recoder), "
                   "non codé(s) (aucune action codée dans cette période).")
