"""P1-128 : penalties exclus des zones de tir, de la distance moyenne et des constats « à moins de 5 m »."""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.report import insights

CSV = ('periode,chrono,equipe,joueur,type,issue,situation,x,y\n'
       '1,7:00,A,4,tir,but,penalty,5,10\n'
       '1,6:00,A,4,tir,but,penalty,5,10\n'
       '1,5:00,A,7,tir,but,jeu_place,9,10\n'
       '1,4:00,A,7,tir,arret,jeu_place,9,10\n')


def _stats():
    rows, errors = ev.load_events(CSV)
    assert not errors, errors
    return ev.compute(rows)


def test_team_zones_and_distance_exclude_penalties():
    A = _stats()['equipes']['A']
    assert A['par_zone'] == {'+8 m': dict(tirs=2, buts=1, pct=50.0)}
    assert A['distance_tir_moy'] == 9.0
    # Les penalties restent comptés dans la situation et dans le total.
    assert A['par_situation']['penalty']['buts'] == 2 and A['buts'] == 3


def test_player_zones_exclude_penalties():
    d = _stats()['tirs_joueuse_zone']
    assert ('A', '4') not in d and d[('A', '7')] == {'+8 m': dict(tirs=2, buts=1)}


def test_close_goals_insight_not_inflated_by_penalties():
    text = ' '.join(insights(_stats()))
    assert '0/1 buts localisés marqués à moins de 5 m, hors 2 penalty(s)' in text
    assert 'non localisé' not in text


def test_report_discloses_penalty_exclusion():
    html, _ = generate_report(CSV)
    assert 'Penalties exclus des zones' in html and '(hors penalty)' in html
