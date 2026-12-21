"""P2-765 : colonne équipe écrite « Équipe A » / « Team B » / « Eq. A » : lue A / B (avant : ligne rejetée)."""
from analytics.app_bridge import merge_csv_files


def _teams(cells, swapped=False):
    rows = ['periode,chrono,equipe,joueur,type,issue'] + [f'1,7:{50 - i:02d},{c},7,tir,but' for i, c in enumerate(cells)]
    _, parsed, errors, _ = merge_csv_files([('m.csv', '\n'.join(rows).encode())])
    return [p['equipe'] for p in parsed], errors


def test_team_words_with_a_letter_are_a_and_b():
    teams, errors = _teams(['Équipe A', 'equipe b', 'Team A', 'TEAM B', 'Eq. A', 'Équipe-B', 'team_a'])
    assert not errors and teams == ['A', 'B', 'A', 'B', 'A', 'B', 'A']


def test_other_team_words_are_still_refused():
    teams, errors = _teams(['Équipe C', 'Team Alpha', 'Teams A'])
    assert teams == [] and len(errors) == 3
