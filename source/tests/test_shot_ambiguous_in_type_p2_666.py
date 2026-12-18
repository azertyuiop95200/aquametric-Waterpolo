"""P2-666 : « Shot - Missed or saved », « Tir 6c5 - Raté », « Shot - Off », « Tiro - Fallado » refusés « type inconnu »
alors que la même issue dans sa colonne est refusée AVEC la raison. Toujours refusés (jamais devinés)."""
import pytest

from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _read(label, issue=''):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + f"1,7:00,A,5,{label},{issue},\n").encode())],
                                         conflicts=[])
    return rows, errors


@pytest.mark.parametrize('label,word', [
    ('Shot - Missed or saved', 'missed_or_saved'), ('Tir 6c5 - Raté', 'rate'), ('Tir (6c5) raté', 'rate'),
    ('Tir - Raté - CA', 'rate'), ('Shot - Off', 'off'), ('Tiro - Fallado', 'fallado'), ('Tiro sbagliato', 'sbagliato'),
])
def test_ambiguous_outcome_in_type_refused_with_reason(label, word):
    rows, errors = _read(label)
    assert rows == [] and len(errors) == 1
    assert f'issue de tir « {word} » ambiguë' in errors[0]


def test_issue_column_spanish_miss_refused_with_reason():
    rows, errors = _read('Tiro', 'Fallado')
    assert rows == [] and 'ambiguë (arrêté ou hors cadre ?)' in errors[0]


def test_clear_outcomes_unchanged():
    assert [(r['type'], r['issue']) for r in _read('Shot - Missed')[0]] == [('tir', 'hors_cadre')]
    assert [(r['type'], r['issue']) for r in _read('Shot - Saved')[0]] == [('tir', 'arret')]
    assert [(r['type'], r['issue']) for r in _read('Tir - Raté', 'Arrêté')[0]] == [('tir', 'arret')]
