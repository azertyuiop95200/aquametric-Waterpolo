"""P2-664 : « Tir (revers) - Raté », « Tir de revers raté », « Tir de loin raté » refusés « type inconnu » alors que
« Tir - Raté » et « Tir (revers) » + issue « Raté » sont refusés AVEC la raison. Toujours refusés (arrêté ou hors cadre ?
jamais deviné), mais le motif désigne l'issue ambiguë."""
import pytest

from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _read(label, issue=''):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + f"1,7:00,A,5,{label},{issue},\n").encode())],
                                         conflicts=[])
    return rows, errors


@pytest.mark.parametrize('label', ['Tir (revers) - Raté', 'Tir revers - Raté', 'Tir de revers raté',
                                   'Tir (lob) - Manqué', 'Tir de loin raté', 'Tir en contre-attaque raté'])
def test_qualified_shot_with_ambiguous_outcome_refused_with_reason(label):
    rows, errors = _read(label)
    assert rows == [] and len(errors) == 1
    assert 'type inconnu' not in errors[0]
    assert "préciser l'issue" in errors[0] and ('« rate »' in errors[0] or '« manque »' in errors[0])


def test_same_as_issue_column():
    _, by_column = _read('Tir (revers)', 'Raté')
    _, in_type = _read('Tir (revers) - Raté')
    assert in_type == by_column


def test_clear_outcomes_unchanged():
    assert [(r['type'], r['issue'], r['note']) for r in _read('Tir (revers) - Arrêté')[0]] == [('tir', 'arret', 'revers')]
    assert [(r['type'], r['issue']) for r in _read('Backhand Shot - Missed')[0]] == [('tir', 'hors_cadre')]
    # Une issue de colonne qui contredit : jamais tranchée (refus, pas de réécriture).
    rows, errors = _read('Tir (revers) - Raté', 'But')
    assert rows == [] and errors
