"""Constats du rapport : pas de « meilleure période » inventée en cas d'égalité."""
from analytics import events as ev
from analytics.report import insights

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _ins(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ' '.join(insights(ev.compute(rows)))


def test_tied_best_periods_are_all_named():
    text = _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n3,5:00,A,4,tir,arret\n')
    assert 'P1 et P2 à égalité (1 but chacune)' in text
    assert 'Meilleure période d\'Équipe A : P1 (' not in text


def test_single_best_period_and_equal_periods():
    assert 'Meilleure période d\'Équipe A : P2 (2 buts)' in _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n2,5:00,A,4,tir,but\n')
    assert 'marque autant dans chaque période (1 but)' in _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n')
    assert 'Meilleure période d\'Équipe A' not in _ins('1,7:00,A,4,tir,but\n')


def test_close_goals_share_uses_located_goals_only():
    rows, errors = ev.load_events('periode,chrono,equipe,joueur,type,issue,x,y\n'
                                  '1,7:00,A,4,tir,but,1.5,10\n1,6:00,A,4,tir,but,,\n1,5:00,A,4,tir,arret,10,10\n')
    assert not errors, errors
    text = ' '.join(insights(ev.compute(rows)))
    assert '1/1 buts localisés marqués à moins de 5 m (1 but non localisé)' in text
    assert '1/2 buts' not in text


def test_possession_clock_label_is_rule_neutral_and_duration_filter_disclosed():
    from analytics.cli import generate_report
    html, _ = generate_report(HEAD + '1,7:00,A,4,possession,fin_30s\n1,6:30,B,4,possession,but\n1,6:20,B,4,tir,but\n')
    assert 'Temps de possession écoulé' in html and '30 s écoulées' not in html
    assert 'plus de 40 s exclus de la moyenne' in html


def test_longest_run_wording_for_single_goals():
    # P3-5 : une « série » d'un seul but n'est pas écrite « 1 buts consécutifs ».
    from analytics import events as ev, report
    rows, err = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n'
                               '1,6:00,B,2,tir,but\n2,5:00,A,4,tir,but\n2,4:00,A,5,tir,but\n')
    assert not err
    text = ' '.join(report.insights(ev.compute(rows)))
    assert '1 buts consécutifs' not in text
    assert 'jamais deux buts de suite' in text and '2 buts consécutifs' in text


def test_team_name_elision_p3():
    from analytics.report import de
    assert de("Aix") == "d'Aix" and de("Équipe B") == "d'Équipe B" and de("Granville") == "de Granville"
    assert de("<x>") == "de &lt;x&gt;"
