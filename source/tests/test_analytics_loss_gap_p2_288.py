"""P2-288 : perte suivie d'une nouvelle possession de la même équipe (possession adverse non codée) : hors du
dénominateur « l'adversaire marque sur x/y possessions », mais dite dans les points clés au lieu d'être tue."""
from analytics import events as ev
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
BODY = ('1,8:00,A,,possession,perte,\n1,7:50,B,,possession,,\n1,7:40,B,7,tir,but,\n'
        '1,7:30,A,,possession,perte,\n1,7:00,A,,possession,,\n1,6:50,A,4,tir,but,\n')


def test_loss_followed_by_same_team_possession_is_counted_apart():
    rows, errors = ev.load_events(HEAD + BODY)
    assert not errors
    tr = ev.compute(rows)['equipes']['A']['transitions']
    assert (tr['buts_encaisses_apres_perte'], tr['possessions_adverses_apres_perte']) == (1, 1)
    assert tr['pertes_sans_possession_adverse_codee'] == 1


def test_report_names_uncounted_loss():
    html, _ = generate_report(HEAD + BODY)
    assert 'sans possession adverse codée entre les deux' in html


def test_no_mention_when_every_loss_is_followed_by_opponent():
    body = '1,8:00,A,,possession,perte,\n1,7:50,B,,possession,,\n1,7:40,B,7,tir,but,\n'
    html, _ = generate_report(HEAD + body)
    assert 'sans possession adverse codée' not in html
