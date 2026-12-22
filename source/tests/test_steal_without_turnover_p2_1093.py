"""P2-1093 : interceptions codées tantôt avec la perte de balle adverse au même instant, tantôt sans : perte oubliée probable, signalée
(« Pertes de balle » adverses peut-être sous-comptées), jamais corrigée. Une équipe qui ne code jamais les deux ensemble n'est pas signalée."""
from analytics import events as ev
from analytics.consistency import checks

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
NAMES = {'A': 'Nice', 'B': 'Lille'}


def _rows(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return rows


def _said(rows):
    return [m for m in checks(rows, names=NAMES) if 'interception' in m and 'perte' in m]


def test_mixed_pairing_is_said():
    rows = _rows('1,7:00,A,5,interception,,,,,,,\n1,7:00,B,3,perte,,,,,,,\n'
                 '1,5:00,A,6,interception,,,,,,,\n1,4:58,B,2,perte,,,,,,,\n'
                 '2,3:00,A,5,interception,,,,,,,\n')
    said = _said(rows)
    assert len(said) == 1 and 'Nice : 1 interception codée sans perte de balle de Lille' in said[0] and 'P2 03:00' in said[0]
    assert '2 autres sont codées avec elle' in said[0] and "rien n'est ajouté" in said[0]
    S = ev.compute(rows)
    assert S['equipes']['A']['interceptions'] == 3 and S['equipes']['B']['pertes'] == 2 and any('1 interception codée sans perte' in m for m in S['coherence'])  # rien n'est corrigé


def test_all_paired_or_never_paired_is_not_said():
    paired = '1,7:00,A,5,interception,,,,,,,\n1,7:01,B,3,perte,,,,,,,\n2,3:00,B,4,interception,,,,,,,\n2,3:00,A,8,perte,,,,,,,\n'
    assert _said(_rows(paired)) == []
    never = '1,7:00,A,5,interception,,,,,,,\n1,4:00,B,3,perte,,,,,,,\n2,3:00,A,4,interception,,,,,,,\n'
    assert _said(_rows(never)) == []
    # même instant mais autre période : pas une paire
    other = '1,7:00,A,5,interception,,,,,,,\n1,7:00,B,3,perte,,,,,,,\n2,7:00,A,5,interception,,,,,,,\n3,7:00,B,3,perte,,,,,,,\n'
    assert len(_said(_rows(other))) == 1
