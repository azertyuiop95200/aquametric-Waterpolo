"""P1-310 : feuille sans aucun tir codé (fautes seules, codage vide) -> arrêts par période inconnus (« – »), jamais
« 0/0 » (les tirs et buts de la même ligne étaient déjà « – » : P1-244)."""
import re

from analytics.cli import generate_report

FOULS = ('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,exclusion,,\n1,5:00,B,2,exclusion,,\n'
         '2,4:00,A,6,penalty_concede,,\n3,3:00,B,2,exclusion,,\n4,1:00,B,2,exclusion,,\n4,0:40,A,1,temps_mort,,\n')
SHOTS = ('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,arret,jeu_place\n'
         '1,6:00,B,2,tir,but,jeu_place\n2,5:00,A,4,tir,but,jeu_place\n')


def _periods(html):
    sec = html[html.index('id="periodes"'):]
    return sec[:sec.index('</section>')]


def test_fouls_only_period_table_has_no_zero_saves():
    html, errors = generate_report(FOULS)
    assert not errors
    sec = _periods(html)
    assert not re.search(r'<td>\d+/\d+</td>', sec)
    assert 'Arrêts' in sec


def test_coded_shots_keep_period_saves():
    html, errors = generate_report(SHOTS)
    assert not errors
    assert re.search(r'<td>1/1</td>', _periods(html))  # arrêt de la gardienne B sur le tir cadré de A en P1


def _section(html, sid):
    sec = html[html.index(f'id="{sid}"'):]
    return sec[:sec.index('</section>')]


def test_p1_311_no_shot_coded_shot_section_says_not_coded():
    html, _ = generate_report(FOULS)
    tirs = _section(html, 'tirs')
    assert 'id="tirsNonCodes"' in tirs and '0/0' not in tirs and '<svg' not in tirs
    sit = _section(html, 'situations')
    assert 'au moins un but suit' not in sit and 'aucun tir codé' in sit
    assert 'Aucun tir codé : buts et tirs par situation non mesurés.' in sit


def test_p1_311_shots_coded_keep_shot_map():
    html, _ = generate_report(SHOTS)
    assert 'id="tirsNonCodes"' not in html and '<svg' in _section(html, 'tirs')


def test_p1_311_goal_after_foul_unknown_without_shots():
    html, _ = generate_report(FOULS)
    i = html.index('id="listeExclusions"')
    table = html[i:html.index('</table>', i)]
    assert '<td>non</td>' not in table and '<td>oui</td>' not in table
    assert table.count('<td>–</td>') >= 5


def test_p1_311_goal_after_foul_kept_with_shots():
    csv = SHOTS + '2,6:00,B,3,exclusion,,\n2,5:50,A,4,tir,but,superiorite\n'
    html, _ = generate_report(csv)
    i = html.index('id="listeExclusions"')
    assert '<td>oui</td>' in html[i:html.index('</table>', i)]


def test_p1_311_key_points_say_no_shot_coded():
    html, _ = generate_report(FOULS)
    cles = _section(html, 'cles')
    assert 'buts en supériorité non mesurés (aucun tir codé).' in cles


POSS = ('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,,possession,perte,jeu_place\n'
        '1,6:30,B,,possession,fin_30s,jeu_place\n2,5:00,A,,possession,tir_rate,jeu_place\n'
        '2,4:00,B,,possession,perte,jeu_place\n3,3:00,A,,possession,exclusion_obtenue,jeu_place\n')


def test_p1_312_possessions_without_shots_show_unknown_goals_and_shots():
    html, errors = generate_report(POSS)
    assert not errors
    sec = _section(html, 'possessions')
    assert 'buts encaissés juste après une perte</div><div class="v">–/1' in sec
    assert 'tirs / possession</div><div class="v">– (tirs non codés)' in sec
    assert 'id="momentTir"' not in html


def test_p1_312_possessions_with_shots_keep_values():
    csv = POSS + '4,2:00,A,,possession,but,jeu_place\n4,1:55,A,4,tir,but,jeu_place\n'
    html, _ = generate_report(csv)
    assert 'id="momentTir"' in html
    assert '– (tirs non codés)' not in html
