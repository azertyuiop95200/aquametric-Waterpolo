"""P2-1412 : ligne dédoublée à la lecture (brutalité, « Exclusion + penalty ») puis refusée : un seul motif, pas deux."""
from analytics.app_bridge import merge_csv_files


def _errors(text):
    return merge_csv_files([('j.csv', text)])[2]


def test_rejected_brutality_row_is_reported_once():
    errors = _errors("periode,chrono,equipe,joueur,type\n2,7:00,Away,4,Brutality\n1,6:00,A,3,Brutality\n")
    assert len(errors) == 1 and errors[0].startswith('j.csv, ligne 2 :')


def test_rejected_exclusion_plus_penalty_row_is_reported_once():
    errors = _errors("periode,chrono,equipe,joueur,type\n2,7:00,Away,4,Exclusion + penalty\n")
    assert len(errors) == 1 and errors[0].startswith('j.csv, ligne 2 :')


def test_two_rejected_lines_keep_two_reasons_and_valid_brutality_is_split():
    csv_text, _rows, errors, _dup = merge_csv_files([('j.csv', "periode,chrono,equipe,joueur,type\n"
                                                      "1,6:00,A,3,Brutality\n2,7:00,Away,4,Exclusion\n"
                                                      "2,6:00,Away,5,Exclusion\n")])[:4]
    assert [e.split(' : ')[0] for e in errors] == ['j.csv, ligne 3', 'j.csv, ligne 4']
    lines = csv_text.strip().splitlines()[1:]
    assert [line.split(',')[4] for line in lines] == ['exclusion', 'penalty_concede']
