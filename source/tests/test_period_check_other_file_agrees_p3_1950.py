"""P3-1950 (sonde du passage 635 : `sonde_un_fichier_pause.py --q3-codage --feuilles mt-ecart --tableaux mt-juste`) : « MT1 :
Granville 3 buts sur la feuille de MT1, 2 codés » sans dire que le tableau d'équipes de MT1, importé pour le même match,
compte 2 buts pour Granville, comme le codage (l'écart vient alors plutôt de la feuille). Désormais : l'autre fichier est
nommé quand il concorde avec le codage."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}


def _goal(team, period):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": 60}


EVENTS = [_goal("A", 1), _goal("B", 2), _goal("A", 2)]
SHEET = {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}


def test_tableau_d_equipes_concordant_nomme_sur_la_feuille():
    msgs = period_goal_checks(SHEET, EVENTS, NAMES, halves=True, other={1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}})
    assert msgs[0].startswith("MT1 : Granville 3 buts sur la feuille de MT1, 2 codés (le tableau d'équipes de MT1 en "
                              "compte 2, comme le codage) (feuille de la mi-temps comparée"), msgs


def test_feuille_concordante_nommee_sur_le_tableau():
    msgs = period_goal_checks(SHEET, EVENTS, NAMES, halves=True, doc="tableau", other={1: {"A": 2, "B": 1}})
    assert msgs[0].startswith("MT1 : Granville 3 buts au tableau d'équipes de MT1, 2 codés (la feuille par joueuse de MT1 en "
                              "compte 2, comme le codage) (tableau de la mi-temps"), msgs


def test_autre_fichier_different_ou_absent_rien():
    for other in (None, {1: {"A": 3, "B": 1}}, {1: {"A": None, "B": 1}}, {2: {"A": 0, "B": 0}}):
        msgs = period_goal_checks(SHEET, EVENTS, NAMES, halves=True, other=other)
        assert msgs[0].startswith("MT1 : Granville 3 buts sur la feuille de MT1, 2 codés (feuille de la mi-temps"), (other, msgs)


def test_decoupage_different_ignore():
    from match_stats_routes import _other_period_goals
    assert _other_period_goals({1: {"A": 2, "B": 1}, "doc": "tableau", "halves": True}, False) is None
    assert _other_period_goals({1: {"A": 2, "B": 1}, "doc": "tableau", "halves": True}, True) == {1: {"A": 2, "B": 1}}
    assert _other_period_goals(None, True) is None
