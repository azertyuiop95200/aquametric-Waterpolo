"""P1-180 : codage des seules possessions (issues « but », « tir_rate ») sans lignes de tir."""
import html as H

from analytics import events as ev
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
POSS_ONLY = HEAD + ('1,8:00,A,,possession,but,jeu_place,,,,,\n1,7:30,B,,possession,tir_rate,jeu_place,,,,,\n'
                    '1,7:00,A,,possession,tir_rate,jeu_place,,,,,\n1,6:30,B,,possession,perte,jeu_place,,,,,\n')


def test_possession_goals_without_shot_lines_are_announced_under_the_score():
    html, _ = generate_report(POSS_ONLY, team_names=('Lyon', 'Nice'))
    text = H.unescape(html)
    assert 'id="butsPossessions"' in html and 'en comptent davantage : 1 – 0' in text
    assert 'Tirs (non codé)' in text  # jamais « Tirs 0 » quand aucune ligne de tir n'est codée


def test_per_possession_ratios_use_possession_outcomes_as_a_floor():
    rows, _ = ev.load_events(POSS_ONLY)
    S = ev.compute(rows)
    A = S['equipes']['A']
    assert A['buts_par_possession'] == 0.5 and A['tirs_par_possession'] == 1.0
    assert S['equipes']['B']['tirs_par_possession'] == 0.5
    assert A['buts_possessions_sans_tir'] == 1 and S['equipes']['B']['buts_possessions_sans_tir'] == 0


def test_no_banner_when_shot_goals_match_possession_goals():
    csv = HEAD + '1,8:00,A,,possession,but,jeu_place,,,,,\n1,7:45,A,5,tir,but,jeu_place,,,,,\n'
    html, _ = generate_report(csv)
    assert 'butsPossessions' not in html
    rows, _ = ev.load_events(csv)
    assert ev.compute(rows)['equipes']['A']['buts_par_possession'] == 1.0
