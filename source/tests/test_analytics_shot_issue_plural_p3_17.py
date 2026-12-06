"""P3-17 : accord des issues de tir sous la carte (« 1 contré », « 4 poteaux »)."""
import html as H

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def test_shot_issue_summary_agrees_in_number():
    csv = HEAD + ''.join(f'1,{7 - i}:00,A,5,tir,poteau,jeu_place,,,,,\n' for i in range(4))
    csv += '1,2:00,A,5,tir,contre,jeu_place,,,,,\n1,1:00,A,5,tir,but,jeu_place,,,,,\n'
    text = H.unescape(generate_report(csv)[0])
    assert '4 poteaux · 1 contré · 1 but ·' in text
    assert '4 poteau ' not in text and '1 contrés' not in text


def test_shot_choice_goal_count_agrees_in_number():
    rows = ['1,7:00,A,5,tir,but,jeu_place,3,10,,,'] + [f'1,{6 - i}:00,A,5,tir,arret,jeu_place,9,10,,,' for i in range(4)]
    rows += [f'1,{6 - i}:30,B,4,tir,{"but" if i % 2 else "arret"},jeu_place,3,10,,,' for i in range(6)]
    text = H.unescape(generate_report(HEAD + '\n'.join(rows) + '\n')[0])
    assert '<b>Choix de tir</b> : 1 but pour' in text and '1 buts pour' not in text
