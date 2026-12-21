"""P1-899 / P1-900 : écritures de club françaises sondées une par une (types, chrono, période, équipe, bonnet)."""
import pytest

from analytics.app_bridge import merge_csv_files, short_team_name, team_aliases

ALIASES = team_aliases('Granville', 'Cherbourg')


def _read(kind='But', team='Granville', cap='5', period='1', clock='7:00', aliases=ALIASES):
    text = f'periode;chrono;equipe;bonnet;type\n{period};{clock};{team};{cap};{kind}\n'
    _csv, rows, errors, _dup = merge_csv_files([('x.csv', text.encode())], aliases=aliases)[:4]
    return rows, ' '.join(errors)


@pytest.mark.parametrize('kind, issue, situation', [
    ('Buts', 'but', 'jeu_place'), ('But à égalité', 'but', 'jeu_place'), ('But normal', 'but', 'jeu_place'),
    ('Tir converti', 'but', 'jeu_place'), ('Penalty transformé', 'but', 'penalty'), ('Penalty réussi', 'but', 'penalty'),
    ('But CF', 'but', 'coup_franc')])
def test_shots(kind, issue, situation):
    rows, errors = _read(kind)
    assert rows and (rows[0]['equipe'], rows[0]['joueur'], rows[0]['issue'], rows[0]['situation']) == \
        ('A', '5', issue, situation), errors


@pytest.mark.parametrize('kind, situation', [('Arrêt GB', 'jeu_place'), ('Arrêt penalty', 'penalty'), ('Arrêt sur penalty', 'penalty')])
def test_saves_belong_to_the_keeper_of_the_row(kind, situation):
    rows, errors = _read(kind, cap='1')
    assert rows and (rows[0]['equipe'], rows[0]['joueur'], rows[0]['gardienne'], rows[0]['issue'], rows[0]['situation']) == \
        ('B', '', '1', 'arret', situation), errors


@pytest.mark.parametrize('kind, want, issue', [
    ('PDB', 'perte', ''), ('Hors-jeu', 'perte', ''), ('Faute attaque', 'perte', ''), ('Fin des 28 s', 'perte', 'fin_30s'),
    ('Fin des 30 secondes', 'perte', 'fin_30s'), ('Interception défensive', 'interception', ''), ('Bloc défensif', 'contre', ''),
    ('Temps mort demandé', 'temps_mort', ''), ('Faute commise', 'faute', ''), ('Exclusion temp', 'exclusion', '')])
def test_other_actions(kind, want, issue):
    rows, errors = _read(kind)
    assert rows and (rows[0]['equipe'], rows[0]['type'], rows[0]['issue'] or '') == ('A', want, issue), errors


def test_exclusion_place_and_definitive_are_kept_in_the_note():
    assert _read('Exclusion au centre')[0][0]['note'] == 'exclusion au centre'
    assert _read('Exclusion à la pointe')[0][0]['note'] == 'exclusion à la pointe'
    assert 'définitive' in _read('Exclu définitif')[0][0]['note']


@pytest.mark.parametrize('kind, why', [
    ('PB', 'perte de balle ou passe'), ('PD', 'passe décisive ou penalty obtenu'), ('Exclusion adverse', 'provoquée'),
    ('3e faute', 'troisième faute'), ('Attaque', 'possession'), ('Interceptée', 'jamais deviné'), ('Tir détourné', 'ambiguë'),
    ('Carton jaune coach', 'carton')])
def test_unclear_words_are_refused_with_the_reason(kind, why):
    rows, errors = _read(kind)
    assert not rows and why in errors


@pytest.mark.parametrize('clock, seconds', [('7 min', 420), ("7'", 420), (':45', 45), ('7:05', 425)])
def test_clock(clock, seconds):
    rows, errors = _read(clock=clock)
    assert rows and rows[0]['chrono'] == seconds, errors


def test_period_t1():
    assert _read(period='T3')[0][0]['periode'] == _read(period='3T')[0][0]['periode'] == 3
    assert not _read(period='T5')[0]


@pytest.mark.parametrize('team, side', [('Nous', 'A'), ('Notre équipe', 'A'), ('Eux', 'B'), ('Adversaire', 'B'), ('Adv.', 'B'),
                                        ('Granville WP', 'A'), ('Cherbourg Natation Féminines', 'B')])
def test_team(team, side):
    rows, errors = _read(team=team)
    assert rows and rows[0]['equipe'] == side, errors


def test_us_and_them_without_team_names():
    assert _read(team='Nous', aliases=None)[0][0]['equipe'] == 'A'
    assert _read(team='Adversaire', aliases=None)[0][0]['equipe'] == 'B'


@pytest.mark.parametrize('team', ['Granville 2', 'US', 'GWP', 'Granville Cherbourg', 'Granville Avranches', 'Natation'])
def test_unclear_team_is_refused(team):
    assert short_team_name(team, ALIASES) is None and not _read(team=team)[0]


def test_team_really_named_adversaire_keeps_priority():
    assert _read(team='Adversaire', aliases=team_aliases('Adversaire', 'Nice'))[0][0]['equipe'] == 'A'


@pytest.mark.parametrize('cap', ['N5', 'B5', 'n 05'])
def test_cap_with_a_letter_is_the_same_player(cap):
    assert _read(cap=cap)[0][0]['joueur'] == '5'


def test_goal_on_a_lob_keeps_the_technique():
    row = _read('But sur lob')[0][0]
    assert (row['issue'], row['note']) == ('but', 'lob')


def test_one_file_per_team_named_from_the_club():
    files = [(n, b'periode;chrono;bonnet;type\n1;7:00;5;But\n') for n in ('nous.csv', 'Adversaire.csv')]
    _csv, rows, errors, _dup = merge_csv_files(files, aliases=ALIASES)[:4]
    assert sorted(r['equipe'] for r in rows) == ['A', 'B'], errors


def test_a_half_is_never_called_period_one():
    out = merge_csv_files([('1ère mi-temps.csv', b'chrono;equipe;bonnet;type\n7:00;A;5;But\n')], aliases=ALIASES)
    assert not out[1] and 'deux périodes' in str(out[2]) and 'renommer' not in str(out[2])
