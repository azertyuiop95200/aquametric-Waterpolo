"""P3-1961 (sonde 636, `sonde_deux_fichiers.py --doublon xml2 --feuilles ecart --sup-trou`) : feuilles par période « P1 : Granville
2 buts sur la feuille de P1, 1 codé » et « P2 : Granville 1 but sur la feuille de P2, 2 codés » dites comme deux écarts sans lien,
alors qu'ils se compensent (même total) : un but compté dans la période voisine. Dit, avec le but codé le plus proche du
changement de période."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}


def _goal(p, chrono, team="A"):
    return {"periode": p, "chrono": chrono, "type": "tir", "issue": "but", "equipe": team}


EVENTS = [_goal(1, 60), _goal(2, 475), _goal(2, 320, "B"), _goal(2, 290)]


def test_ecarts_qui_se_compensent_dits_avec_le_but_au_changement_de_periode():
    goals = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
    out = period_goal_checks(goals, EVENTS, NAMES)
    assert out[0].startswith("P1 : Granville 2 buts sur la feuille de P1, 1 codé"), out
    assert out[1].startswith("P2 : Granville 1 but sur la feuille de P2, 2 codés"), out
    assert out[2] == ("P1 et P2 : écarts de Granville qui se compensent (1 but de plus sur la feuille en P1, 1 de moins en P2, "
                      "même total) : but compté dans l'autre période sur la feuille ou au codage ? ; but de Granville codé "
                      "P2 7:55, le plus proche du changement de période, à vérifier."), out
    assert out[3].startswith("P3, P4 sans action codée"), out


def test_sens_inverse_tableau_et_mi_temps():
    goals = {1: {"A": 0, "B": 0}, 2: {"A": 3, "B": 1}}
    out = period_goal_checks(goals, EVENTS, NAMES, doc="tableau")
    assert ("P1 et P2 : écarts de Granville qui se compensent (1 but de plus au tableau d'équipes en P2, 1 de moins en P1, "
            "même total) : but compté dans l'autre période au tableau d'équipes ou au codage ? ; but de Granville codé P1 1:00, "
            "le plus proche du changement de période, à vérifier.") in out, out
    ev = [_goal(1, 100), _goal(2, 30), _goal(3, 400)]
    out = period_goal_checks({1: {"A": 3, "B": 0}, 2: {"A": 0, "B": 0}}, ev, NAMES, halves=True)
    assert any(o.startswith("MT1 et MT2 : écarts de Granville qui se compensent (1 but de plus sur la feuille en MT1, 1 de "
                            "moins en MT2") and "codé P3 6:40" in o for o in out), out


def test_rien_quand_ecarts_ne_se_compensent_pas():
    for goals in ({1: {"A": 2, "B": 0}, 2: {"A": 2, "B": 1}},  # écart en P1 seulement
                  {1: {"A": 3, "B": 0}, 2: {"A": 1, "B": 1}},  # +2 / −1
                  {1: {"A": 1, "B": 0}, 2: {"A": 2, "B": 1}}):  # aucun écart
        assert not any("se compensent" in o for o in period_goal_checks(goals, EVENTS, NAMES)), goals
