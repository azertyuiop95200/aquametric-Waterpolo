"""P2-669 : « Rigore sbagliato », « Penalti fallado » refusés « type inconnu » alors que « Penalty raté » est lu comme
penalty non marqué (issue de la colonne, sinon refus motivé)."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _read(label, issue=''):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + f"1,7:00,A,5,{label},{issue},\n").encode())],
                                         conflicts=[])
    return [(r['type'], r['issue'], r['situation']) for r in rows], errors


def test_failed_penalty_with_issue():
    assert _read('Rigore sbagliato', 'Parato') == ([('tir', 'arret', 'penalty')], [])
    assert _read('Penalti fallado', 'Fuera') == ([('tir', 'hors_cadre', 'penalty')], [])


def test_failed_penalty_without_issue_refused_with_reason():
    for label in ('Rigore sbagliato', 'Penalti fallado'):
        rows, errors = _read(label)
        assert rows == [] and 'penalty raté' in errors[0]
    rows, errors = _read('Penalti fallado', 'Gol')  # contradiction : jamais tranchée
    assert rows == [] and errors
