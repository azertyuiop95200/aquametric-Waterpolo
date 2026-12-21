"""P1-258 : séance de tirs au but codée avec ses seuls buts.

Avant, une feuille de buteuses de la séance (3 buts pour A, 2 pour B, aucun tir manqué) donnait « Tirs au but :
3/3 – 2/2 », une séance parfaite impossible : la perdante d'une séance conclue a toujours manqué au moins un tir.
"""
from analytics.cli import generate_report
from analytics.events import compute, load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,jeu_place\n1,6:00,B,7,tir,but,jeu_place\n"

GOALS_ONLY = HEAD + """TAB,,A,5,tir,but,
TAB,,B,7,tir,but,
TAB,,A,4,tir,but,
TAB,,B,8,tir,but,
TAB,,A,3,tir,but,
"""

LOSER_GOALS_ONLY = HEAD + """TAB,,A,5,tir,but,
TAB,,A,4,tir,arret,
TAB,,A,3,tir,but,
TAB,,A,2,tir,but,
TAB,,B,7,tir,but,
TAB,,B,8,tir,but,
"""

COMPLETE = HEAD + """TAB,,A,5,tir,but,
TAB,,B,7,tir,arret,
TAB,,A,4,tir,but,
TAB,,B,8,tir,but,
TAB,,A,3,tir,but,
TAB,,B,9,tir,hors_cadre,
"""


def _so(csv):
    rows, err = load_events(csv)
    assert not err
    return compute(rows)['tirs_au_but']


def test_goals_only_shootout_attempts_unknown():
    so = _so(GOALS_ONLY)
    assert so['A']['buts'] == 3 and so['B']['buts'] == 2 and so['vainqueur'] == 'A'
    assert so['tirs_mesures']['A'] is False and so['tirs_mesures']['B'] is False
    assert so['gardiennes']['A']['arrets'] is None and so['gardiennes']['B']['arrets'] is None


def test_report_shows_dash_not_perfect_shootout():
    html, err = generate_report(GOALS_ONLY, team_names=('Nice', 'Lille'))
    assert not err
    assert 'Tirs au but : 3/– – 2/–' in html
    line = html.split('id="tirsAuBut"', 1)[1].split('</p>', 1)[0]
    assert '3/3' not in line and '2/2' not in line
    assert 'Tirs manqués non codés pour Nice et Lille' in html


def test_loser_without_miss_only_loser_unknown():
    so = _so(LOSER_GOALS_ONLY)  # A gagne 3–2 avec un tir arrêté codé ; B (perdante) sans tir manqué
    assert so['vainqueur'] == 'A'
    assert so['tirs_mesures']['A'] is True and so['tirs_mesures']['B'] is False
    # arrêts de la gardienne de A (tirs de B) inconnus ; ceux de la gardienne de B (tirs de A) mesurés
    assert so['gardiennes']['A']['arrets'] is None
    assert so['gardiennes']['B']['arrets'] == 1
    html, _ = generate_report(LOSER_GOALS_ONLY, team_names=('Nice', 'Lille'))
    assert 'Tirs au but : 3/4 – 2/–' in html


def test_complete_shootout_unchanged():
    so = _so(COMPLETE)
    assert so['tirs_mesures']['A'] is True and so['tirs_mesures']['B'] is True
    html, _ = generate_report(COMPLETE, team_names=('Nice', 'Lille'))
    assert 'Tirs au but : 3/3 – 1/3' in html and 'Tirs manqués non codés' not in html
