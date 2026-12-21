"""P1-902 : feuilles de totaux de club — « Nb buts », « N° de bonnet », « Nous / Adversaire »… (avant : buts et tirs non lus)."""
import pytest

from analytics import box_score
from analytics.app_bridge import team_aliases


def _read(header, line):
    ignored = []
    rows, errors = box_score.parse_files([('f.csv', f'{header}\n{line}\n')], team_aliases('Granville', 'Cherbourg'), ignored=ignored)
    return rows, errors, ' '.join(ignored)


@pytest.mark.parametrize('goals, shots', [('Nb buts', 'Nb tirs'), ('Nombre de buts', 'Nombre de tirs'), ('Total buts', 'Total tirs'),
                                          ('But(s)', 'Tir(s)'), ('Buts (total)', 'Tirs (total)'), ('Nbre de buts', 'Nbre tirs')])
def test_goals_and_shots(goals, shots):
    rows, errors, ignored = _read(f'Équipe;Bonnet;{goals};{shots}', 'Granville;5;3;6')
    assert not errors and not ignored and (rows[0]['joueur'], rows[0]['buts'], rows[0]['tirs']) == ('5', 3, 6)


@pytest.mark.parametrize('cap', ['N° de bonnet', 'N° bonnet', 'Bonnet n°', 'Num. bonnet', 'Numéro de bonnet', 'Maillot', 'N°'])
def test_cap_column_identifies_the_player_next_to_the_name(cap):
    rows, errors, ignored = _read(f'Équipe;{cap};Joueuse;Buts;Tirs', 'Granville;5;Ana;3;6')
    assert not errors and not ignored and (rows[0]['joueur'], rows[0]['nom']) == ('5', 'Ana')


def test_exact_column_wins_and_nothing_is_doubled():
    rows, errors, ignored = _read('Équipe;Bonnet;Buts;Total buts;Tirs', 'Granville;5;3;9;6')
    assert not errors and rows[0]['buts'] == 3 and 'Total buts' in ignored
    rows, errors, ignored = _read('Équipe;Bonnet;N° de bonnet;Buts;Tirs', 'Granville;5;8;3;6')
    assert not errors and rows[0]['joueur'] == '5' and 'N° de bonnet' in ignored


@pytest.mark.parametrize('header, key', [
    ('Arrêts GB', 'arrets'), ("Nombre d'arrêts", 'arrets'), ('Interc.', 'interceptions'), ('Ballons volés', 'interceptions'),
    ('Pertes de balles', 'pertes'), ('Contres défensifs', 'contres'), ('Exclusion prov.', 'excl_provoquees'),
    ('Penalties commis', 'penalties_concedes'), ('Buts en sup', 'buts_sup'), ('Buts 6c5', 'buts_sup'), ('Buts H+', 'buts_sup'),
    ('PDé', 'passes_dec'), ('Tps de jeu', 'minutes')])
def test_other_headers(header, key):
    rows, errors, ignored = _read(f'Équipe;Bonnet;Buts;Tirs;{header}', 'Granville;5;3;6;2')
    assert not errors and not ignored and rows[0][key] == 2


@pytest.mark.parametrize('header', ['BP', 'BE', 'Exclusions subies', 'Fautes', 'Engagements', 'Tirs ratés', '% buts', 'Moyenne buts'])
def test_unclear_header_is_listed_not_guessed(header):
    rows, errors, ignored = _read(f'Équipe;Bonnet;Buts;Tirs;{header}', 'Granville;5;3;6;2')
    assert header in ignored and set(rows[0]) == {'equipe', 'joueur', 'nom', 'buts', 'tirs'}


@pytest.mark.parametrize('team, side', [('Nous', 'A'), ('Adversaire', 'B'), ('Granville WP', 'A')])
def test_team_seen_from_the_club(team, side):
    assert _read('Équipe;Bonnet;Buts;Tirs', f'{team};5;3;6')[0][0]['equipe'] == side


def test_unknown_team_is_still_refused():
    rows, errors, _ = _read('Équipe;Bonnet;Buts;Tirs', 'Avranches;5;3;6')
    assert not rows and 'inconnue' in errors[0]


@pytest.mark.parametrize('header', ['Period,Clock,Team,Player,Event,Result,Assist', 'Periodo,Tiempo restante,Equipo,Gorro,Acción,Gol',
                                    'Period,Time,Team,Player,Event,Result,Assist'])
def test_play_by_play_in_another_language_is_not_a_totals_sheet(header):
    assert not box_score.is_box_score(header + '\n1,7:00,A,5,Shot,Goal,7\n')
    assert box_score.is_box_score('Squadra,Calottina,Gol,Assist\nA,5,3,1\n')


def test_blocks_and_files_named_from_the_club():
    al = team_aliases('Granville', 'Cherbourg')
    rows, errors = box_score.parse_files([('feuille.csv', 'Nous\nBonnet;Buts\n5;3\nAdversaire\n5;2\n')], al)
    assert not errors and [(r['equipe'], r['buts']) for r in rows] == [('A', 3), ('B', 2)]
    rows, errors = box_score.parse_files([('nous.csv', 'Bonnet;Buts\n5;3\n'), ('adversaire.csv', 'Bonnet;Buts\n5;2\n')], al)
    assert not errors and [(r['equipe'], r['buts']) for r in rows] == [('A', 3), ('B', 2)]
