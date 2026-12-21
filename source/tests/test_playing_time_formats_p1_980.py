"""P1-980 : temps de jeu écrit « 24'35 », « 24'35'' », « 24 min 35 », « 24m35s », « 24' », ou durée de tableur « 0:24:35 », ou « 24:35:00 » (« 24:35 » tapé dans un tableur, lu 24 h 35) : avant, toute la ligne de la
joueuse était refusée, ses buts compris (score « – – – »). Lu ; « 7:75 », « 24h35 », « 1:02:30 » restent refusés avec la raison."""
import pytest

from analytics import box_score


@pytest.mark.parametrize('cell', ["24'35", "24’35''", '24\'35"', '24 min 35', '24 min 35 s', '24m35', '24min35s', '24:35', '0:24:35', '00:24:35', '24:35:00'])
def test_written_forms_read(cell):
    rows, errors = box_score.parse_files([('f.csv', f'equipe,joueur,buts,temps de jeu\nA,5,2,{cell}\n')])
    assert not errors and rows[0]['minutes'] == 24.58 and rows[0]['buts'] == 2


@pytest.mark.parametrize('cell', ["24'", '24 min'])
def test_whole_minutes(cell):
    rows, errors = box_score.parse_files([('f.csv', f'equipe,joueur,buts,temps de jeu\nA,5,2,{cell}\n')])
    assert not errors and rows[0]['minutes'] == 24


@pytest.mark.parametrize('cell', ['7:75', '24h35', '1:02:30', '60:00:00', "24'75", 'beaucoup'])
def test_still_refused(cell):
    rows, errors = box_score.parse_files([('f.csv', f'equipe,joueur,buts,temps de jeu\nA,5,2,{cell}\n')])
    assert not rows and 'min:s' in errors[0]


def test_quarters_in_other_forms_added():
    text = "equipe,joueur,buts,temps de jeu Q1,temps de jeu Q2,temps de jeu Q3,temps de jeu Q4\nA,5,2,8',7'30,6 min,7m15\n"
    rows, errors = box_score.parse_files([('f.csv', text)])
    assert not errors and rows[0]['minutes'] == 28.75
