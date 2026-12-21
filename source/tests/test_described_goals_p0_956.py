"""P0-956 : but ou tir décrit en toutes lettres (« But 6m », « But poste 2 ») : avant, « type inconnu » et le but manquait au score."""
import pytest

from analytics.app_bridge import merge_csv_files, team_aliases

ALIASES = team_aliases('Granville', 'Cherbourg')


def _one(action, extra='', cells=''):
    _text, rows, errors, _dup = merge_csv_files([('a.csv', f'Quart;Chrono;Équipe;Bonnet;Action{extra}\n1;7:00;Granville;5;{action}{cells}\n')], aliases=ALIASES)
    return (rows[0] if rows else None), ' '.join(errors)


@pytest.mark.parametrize('action, issue, situation, zone, note', [
    ('But 6m', 'but', 'jeu_place', '', '6m'), ('But poste 2', 'but', 'jeu_place', '', 'poste 2'), ('But pivot', 'but', 'jeu_place', 'pointe', ''),
    ('But aile droite', 'but', 'jeu_place', 'aile', 'aile droite'), ('But lucarne', 'but', 'jeu_place', '', 'lucarne'), ('But +1', 'but', 'superiorite', '', ''),
    ('But 6 m direct', 'but', 'coup_franc', '', '6 m'), ('But contre-attaque 2c1', 'but', 'contre_attaque', '', '2c1'), ('Tir 6m arrêté', 'arret', 'jeu_place', '', '6m'),
    ('Tir pivot hors cadre', 'hors_cadre', 'jeu_place', 'pointe', ''), ('À côté', 'hors_cadre', 'jeu_place', '', '')])
def test_described_shots_are_counted(action, issue, situation, zone, note):
    row, why = _one(action)
    assert row, why
    assert (row['type'], row['issue'], row['situation'], row.get('zone') or '', row.get('note') or '') == ('tir', issue, situation, zone, note)


@pytest.mark.parametrize('action, said', [
    ('But Ana', "N'EST PAS compté"), ('But 2', "N'EST PAS compté"), ('But adverse', "N'EST PAS compté"), ('But csc', "N'EST PAS compté"), ('But annulé', 'refusé'),
    ('Tir 6m', 'sans issue'), ('Manqué', "préciser l'issue"), ('BP', 'jamais devinée'), ('Jaune', 'carton')])
def test_what_is_not_understood_is_refused_with_the_reason(action, said):
    row, why = _one(action)
    assert row is None and said in why


def test_other_columns_are_respected():
    row, _ = _one('Tir 6m', ';Issue', ';arrêté')
    assert (row['issue'], row['note']) == ('arret', '6m')
    row, _ = _one('But 6m', ';Issue', ';arrêté')
    assert row is None  # contradictoire : jamais tranché
    row, _ = _one('But pivot', ';Zone', ';aile')
    assert row is None
