"""P3-18 : « (1 tir) » et « sur 1 possession » au singulier dans les points clés."""
import html as H
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _text(csv):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', H.unescape(generate_report(csv)[0])))


def test_single_located_shot_and_single_possession_are_singular():
    csv = HEAD + '1,7:00,A,5,possession,perte,jeu_place,,,,,\n1,6:00,A,5,tir,but,jeu_place,3,10,,,\n'
    text = _text(csv)
    assert '(1 tir)' in text and '(1 tirs)' not in text
    assert 'sur 1 possession)' in text and 'sur 1 possessions' not in text


def test_several_shots_and_possessions_stay_plural():
    rows = [f'1,{7 - i}:00,A,5,possession,perte,jeu_place,,,,,' for i in range(3)]
    rows += [f'1,{7 - i}:30,A,5,tir,{"but" if i == 0 else "arret"},jeu_place,3,10,,,' for i in range(3)]
    text = _text(HEAD + '\n'.join(rows) + '\n')
    assert '(3 tirs)' in text and 'sur 3 possessions)' in text
