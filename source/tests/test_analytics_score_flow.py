"""P2-33 : déroulé du score (en tête, égalisations, plus grand écart, temps passé en tête) calculé sur le codage."""
from analytics import events as ev
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ev.compute(rows)


def test_lead_changes_ties_and_time_in_lead():
    d = _S('1,7:00,A,4,tir,but\n1,5:00,B,7,tir,but\n2,6:00,B,7,tir,but\n')['deroule_score']
    assert d['changements_en_tete'] == 1 and d['egalisations'] == 1
    assert d['ecart_max'] == {'A': 1, 'B': 1}
    t = d['temps']
    assert (t['egalite'], t['A'], t['B'], t['total']) == (480.0, 120.0, 360.0, 960.0)


def test_no_goal_means_nothing_to_show():
    assert _S('1,7:00,A,4,tir,arret\n')['deroule_score'] is None
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,arret\n')
    assert 'id="derouleScore"' not in html


def test_report_shows_flow_and_largest_lead():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n1,6:00,A,5,tir,but\n1,5:00,A,4,tir,but\n2,4:00,B,7,tir,but\n')
    assert 'id="derouleScore"' in html and '0 changement(s)' in html and '+3 pour' in html
    assert 'égalité 1:00' in html


def test_shootout_goals_do_not_change_the_flow():
    rows, errors = ev.load_events('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,4,tir,but,\n'
                                  '5,0:00,B,7,tir,but,tirs_au_but\n5,0:00,B,8,tir,but,tirs_au_but\n')
    assert not errors, errors
    d = ev.compute(rows)['deroule_score']
    assert d['ecart_max'] == {'A': 1, 'B': 0} and d['changements_en_tete'] == 0


def test_last_minute_goals_per_period():
    d = _S('1,0:40,A,4,tir,but\n1,1:00,B,7,tir,but\n2,1:01,B,7,tir,but\n2,0:05,A,4,tir,but\n')['deroule_score']
    assert d['derniere_minute'] == {'A': 2, 'B': 1}
