"""P1-896 : en-têtes français des feuilles de totaux de club ; « PD » (passes décisives / penalties drawn) jamais confondu."""
import pytest

from analytics import box_score
from analytics.app_bridge import team_aliases


def _read(header, cells='2', base='Equipe;Bonnet;Buts;Tirs', line='Nice;5;3;6'):
    ignored = []
    rows, errors = box_score.parse_files([('f.csv', f'{base};{header}\n{line};{cells}\n')], team_aliases('Nice', 'Lille'),
                                         ignored=ignored)
    assert not errors, errors
    return rows[0], ' '.join(ignored)


@pytest.mark.parametrize('header, key', [
    ('Buts zone plus', 'buts_sup'), ('Tirs en zone +', 'tirs_sup'), ('Buts homme en plus', 'buts_sup'), ('Buts 5m', 'buts_pen'),
    ('Penalties marqués', 'buts_pen'), ('Tirs 5 m', 'tirs_pen'), ('PDB', 'pertes'), ('Int', 'interceptions'),
    ('P. déc.', 'passes_dec'), ('Expulsions', 'exclusions'), ('Exclusions 20s', 'exclusions'), ('Exclusions 18 s', 'exclusions'),
    ('Excl 18"', 'exclusions'), ('Excl. prov.', 'excl_provoquees'), ('Penalty provoqués', 'penalties_obtenus'),
    ('Parades', 'arrets'), ('Engagements gagnés', 'sprints')])
def test_header_is_read(header, key):
    row, ignored = _read(header)
    assert row.get(key) == 2 and not ignored


@pytest.mark.parametrize('header', ['Contre-fautes', 'Balles coulées', 'Zone moins', 'BP', 'Ballons récupérés', 'Engagements'])
def test_partial_or_unclear_header_is_listed_not_guessed(header):
    row, ignored = _read(header)
    assert set(row) == {'equipe', 'joueur', 'nom', 'buts', 'tirs'} and header in ignored


def test_pd_on_a_french_sheet_is_asked_not_guessed():
    row, ignored = _read('PD')
    assert 'penalties_obtenus' not in row and 'passes_dec' not in row
    assert 'passes décisives ou penalties obtenus' in ignored


def test_pd_stays_penalties_drawn_when_clear():
    assert _read('PD', base='Team;Cap;Goals;Shots')[0]['penalties_obtenus'] == 2
    assert _read('ED;PD', '1;2')[0]['penalties_obtenus'] == 2
    row = _read('Passes décisives;PD', '1;2')[0]
    assert (row['passes_dec'], row['penalties_obtenus']) == (1, 2)


def test_combined_zone_plus_column():
    row, ignored = _read('Zone + (buts/tirs)', '2/5')
    assert (row['buts_sup'], row['tirs_sup']) == (2, 5) and not ignored
    row, ignored = _read('Zone +', '2/5')  # contenu de la colonne non annoncé : listée, jamais devinée
    assert 'buts_sup' not in row and 'Zone +' in ignored
