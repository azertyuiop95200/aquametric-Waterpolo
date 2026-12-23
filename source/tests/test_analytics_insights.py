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
    assert 'Meilleure période de Équipe A : P1 (' not in text


def test_single_best_period_and_equal_periods():
    assert 'Meilleure période de Équipe A : P2 (2 buts)' in _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n2,5:00,A,4,tir,but\n')
    assert 'marque autant dans chaque période (1 but)' in _ins('1,7:00,A,4,tir,but\n2,6:00,A,4,tir,but\n')
    assert 'Meilleure période de Équipe A' not in _ins('1,7:00,A,4,tir,but\n')


def test_close_goals_share_uses_located_goals_only():
    rows, errors = ev.load_events('periode,chrono,equipe,joueur,type,issue,x,y\n'
                                  '1,7:00,A,4,tir,but,1.5,10\n1,6:00,A,4,tir,but,,\n1,5:00,A,4,tir,arret,10,10\n')
    assert not errors, errors
    text = ' '.join(insights(ev.compute(rows)))
    assert '1 des 1 buts placés sur la carte sont marqués à moins de 5 m (1 but sans position)' in text
    assert '1/2 buts' not in text


def test_possession_clock_label_is_rule_neutral_and_duration_filter_disclosed():
    from analytics.cli import generate_report
    html, _ = generate_report(HEAD + '1,7:00,A,4,possession,fin_30s\n1,6:30,B,4,possession,but\n1,6:20,B,4,tir,but\n')
    assert 'Temps de possession écoulé' in html and '30 s écoulées' not in html
    assert 'plus de 40 s exclus de la moyenne' in html


def test_tirs_non_mesures_quand_seuls_les_buts_sont_vus():
    from analytics.cli import generate_report
    rows = "periode,chrono,equipe,joueur,type,issue,situation\n" + "".join(f"1,{7-i}:00,A,{i+1},tir,but,jeu_place\n" for i in range(5)) \
        + "1,1:00,B,3,tir,arret,jeu_place\n1,0:30,B,3,tir,but,jeu_place\n"
    html, _ = generate_report(rows, team_names=("Lille", "Granville"))
    assert "réussite et cadrage non mesurés" in html and "Lille" in html
