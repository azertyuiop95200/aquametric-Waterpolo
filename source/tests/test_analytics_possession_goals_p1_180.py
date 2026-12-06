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


def test_capped_situation_goals_from_possessions_are_explained_p1_183():
    # Lacune passage 73 : codage des seules possessions -> contre-attaque / supériorité « but » plafonnées à 0 (aucun
    # tir « but ») sans explication. Le bandeau sous le score les dénombre désormais.
    csv = HEAD + ('1,8:00,A,,possession,but,contre_attaque,,,,,\n1,7:30,B,,possession,perte,jeu_place,,,,,\n'
                  '1,7:00,A,,possession,but,superiorite,,,,,\n1,6:30,B,,possession,tir_rate,jeu_place,,,,,\n')
    rows, _ = ev.load_events(csv)
    A = ev.compute(rows)['equipes']['A']
    assert A['contre_attaques_buts'] == 0 and A['sup_buts'] == 0  # plafond P1-154 conservé
    assert A['buts_situation_hors_score'] == {'superiorite': 1, 'contre_attaque': 1}
    html, _ = generate_report(csv, team_names=('Lyon', 'Nice'))
    text = H.unescape(html)
    assert 'plafonnés aux tirs « but » codés (Lyon : 1 en supériorité et 1 en contre-attaque)' in text


def test_no_capped_note_when_shot_goals_cover_situations_p1_183():
    csv = HEAD + '1,8:00,A,,possession,but,contre_attaque,,,,,\n1,7:50,A,5,tir,but,contre_attaque,,,,,\n'
    rows, _ = ev.load_events(csv)
    assert ev.compute(rows)['equipes']['A']['buts_situation_hors_score'] == {'superiorite': 0, 'contre_attaque': 0}
    assert 'plafonnés aux tirs' not in generate_report(csv)[0]
