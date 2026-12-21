"""P1-901 : en-têtes français courants d'un journal d'actions (« Type d'action », « Bonnet n° », « Issue du tir »…)."""
import pytest

from analytics.app_bridge import merge_csv_files, team_aliases

BASE = ['Période', 'Chrono', 'Équipe', 'Bonnet', 'Action', 'Résultat', 'Situation']
VALUES = ['2', '7:00', 'Granville', '5', 'Tir', 'But', '6c5']


def _read(header, values):
    ignored = []
    text = ';'.join(header) + '\n' + ';'.join(values) + '\n'
    out = merge_csv_files([('x.csv', text.encode())], aliases=team_aliases('Granville', 'Cherbourg'), conflicts=ignored)
    return (out[1][0] if out[1] else None), str(out[2]) + str(ignored)


@pytest.mark.parametrize('col, header', [(i, h) for i, names in {
    0: ('Per.', 'N° période', '1/4 temps', 'Quart temps n°', 'Période de jeu'),
    1: ('Chronomètre', 'Horloge', 'Chrono (restant)', 'Temps au tableau'),
    2: ('Équipe concernée', 'Équipes', 'Camp'),
    3: ('Bonnet n°', 'Maillot', 'Auteure'),
    4: ("Type d'action", 'Type d’action', "Type d'évènement", 'Actions', 'Fait de jeu', 'Libellé'),
    5: ('Issue du tir', 'Résultat tir', 'Finalité', 'Résultat (tir)'),
    6: ("Type d'attaque", 'Sup/Inf', 'Contexte', 'Rapport numérique')}.items() for h in names])
def test_header_is_read(col, header):
    row, why = _read(BASE[:col] + [header] + BASE[col + 1:], VALUES)
    assert row and (row['periode'], row['chrono'], row['equipe'], row['joueur'], row['type'], row['issue'],
                    row['situation']) == (2, 420, 'A', '5', 'tir', 'but', 'superiorite'), why


def test_elapsed_between_brackets_is_elapsed():
    assert _read([BASE[0], 'Chrono (écoulé)'] + BASE[2:], VALUES)[0]['chrono'] == 60


def test_vague_header_never_replaces_nor_contradicts_the_real_column():
    row, why = _read(BASE + ['Libellé', 'Conclusion'], VALUES + ['Belle action', 'À revoir'])
    assert row and (row['type'], row['issue']) == ('tir', 'but') and 'Libellé' in why and 'Conclusion' in why
    row, _ = _read(['Libellé', 'Conclusion'] + BASE, ['Belle action', 'À revoir'] + VALUES)
    assert (row['type'], row['issue']) == ('tir', 'but')


def test_shirt_number_wins_over_the_name():
    row, _ = _read(['Joueuse', 'Maillot'] + [h for h in BASE if h != 'Bonnet'], ['Ana', '5', '2', '7:00', 'Granville', 'Tir', 'But', '6c5'])
    assert (row['joueur'], row['nom']) == ('5', 'Ana')


@pytest.mark.parametrize('header', ['Temps de jeu', 'Temps', 'Tps'])
def test_unclear_time_is_still_asked(header):
    row, why = _read([BASE[0], header] + BASE[2:], VALUES)
    assert row is None and 'chrono' in why


def test_observation_becomes_the_note_and_opposing_keeper_is_read():
    row, _ = _read(BASE + ['Observations', 'Gardien adverse'], VALUES + ['lucarne', '1'])
    assert (row['note'], row['gardienne']) == ('lucarne', '1')


@pytest.mark.parametrize('kind', ['Faute d’attaque', "Faute d'attaque", 'Balle sous l’eau', "Balle sous l'eau"])
def test_typographic_apostrophe(kind):
    row, why = _read(BASE, VALUES[:4] + [kind, '', ''])
    assert row and row['type'] == 'perte', why
