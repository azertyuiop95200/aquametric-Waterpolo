"""P1-276 : 2 buts seuls d'une équipe face à un codage adverse complet (≥ 6 tirs manqués) -> tirs / réussite de cette
équipe et arrêts de la gardienne adverse non mesurés (avant : « 2/2 (100 %) » et « 0 % d'arrêts » affirmés)."""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.pool import Pool

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
ISSUES = ['but', 'arret', 'hors_cadre', 'but', 'contre', 'arret']


def _csv(b_lines):
    rows = [f'{p},{c},A,{4 + k % 5},tir,{ISSUES[k % 6]},jeu_place'
            for k, (p, c) in enumerate((p, c) for p in range(1, 5) for c in ('7:00', '5:00', '3:00'))]
    return HEAD + '\n'.join(rows + b_lines) + '\n'


TWO_GOALS = ['2,6:00,B,9,tir,but,jeu_place', '4,2:00,B,10,tir,but,jeu_place']


def _S(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return ev.compute(rows, Pool.for_category('femmes'), {'A': 'Nous', 'B': 'Eux'})


def test_two_goals_against_many_coded_misses_are_a_goals_only_sheet():
    S = _S(_csv(TWO_GOALS))
    assert S['tirs_manques_mesures_equipe'] == {'A': True, 'B': False}
    html, _ = generate_report(_csv(TWO_GOALS), team_names=('Nous', 'Eux'))
    assert '— 2/2 (100 %)</h3>' not in html and '— 2 buts</h3>' in html
    assert 'Arrêts % (buts seuls codés pour une équipe)' in html


def test_short_extract_and_balanced_coding_stay_measured():
    # Extrait : 2 buts de B, A avec seulement 2 tirs manqués -> lu tel quel (seuil non atteint).
    few = HEAD + '1,7:00,A,4,tir,arret,\n1,6:00,A,5,tir,hors_cadre,\n1,5:00,B,9,tir,but,\n1,4:00,B,10,tir,but,\n'
    assert _S(few)['tirs_manques_mesures_equipe'] == {'A': True, 'B': True}
    # Un seul but de B face au codage complet : inchangé (une action isolée reste lue telle quelle).
    assert _S(_csv(TWO_GOALS[:1]))['tirs_manques_mesures_equipe']['B'] is True
    # B a un tir manqué codé : mesurée.
    assert _S(_csv(TWO_GOALS + ['3,4:00,B,9,tir,arret,jeu_place']))['tirs_manques_mesures_equipe']['B'] is True
