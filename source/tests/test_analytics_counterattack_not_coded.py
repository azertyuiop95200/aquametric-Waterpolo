"""P1-45 : contre-attaques non mesurées (« – » / vide) quand aucune possession ne porte de situation."""
from analytics import events as ev
from analytics import report, stats_export

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _S(body):
    rows, err = ev.load_events(HEAD + body)
    assert not err, err
    return ev.compute(rows)


def _team_row(S, label):
    line = next(l for l in stats_export.teams_csv(S).splitlines() if l.startswith(label + ','))
    return line.split(',')[1:]


def test_possessions_without_situation_counterattacks_not_measured():
    S = _S('1,7:30,A,5,possession,but,,,,,,\n1,7:20,A,5,tir,but,,,,,,\n1,7:00,B,3,possession,perte,,,,,,\n')
    assert S['contre_attaques_codees'] is False
    html = report.build(S)
    assert 'Contre-attaques (non codé)' in html
    assert 'contre-attaques converties</div><div class="v">–</div>' in html
    assert _team_row(S, 'Contre-attaques') == ['', '']
    assert _team_row(S, 'Possessions') == ['1', '1']


def test_possession_situations_coded_counterattacks_measured_even_zero():
    S = _S('1,7:30,A,5,possession,but,superiorite,,,,,\n1,7:20,A,5,tir,but,superiorite,,,,,\n'
           '1,7:00,B,3,possession,but,contre_attaque,,,,,\n1,6:55,B,3,tir,but,contre_attaque,,,,,\n')
    assert S['contre_attaques_codees'] is True
    html = report.build(S)
    assert 'Contre-attaques (non codé)' not in html
    assert 'contre-attaques converties</div><div class="v">1/1</div>' in html
    assert 'contre-attaques converties</div><div class="v">0/0</div>' in html
    assert _team_row(S, 'Contre-attaques') == ['0', '1']


def test_old_snapshot_without_key_keeps_previous_behaviour():
    S = _S('1,7:30,A,5,possession,but,,,,,,\n1,7:20,A,5,tir,but,,,,,,\n')
    S.pop('contre_attaques_codees')
    assert _team_row(S, 'Contre-attaques') == ['0', '0']
    assert 'Contre-attaques (non codé)' not in report.build(S)
