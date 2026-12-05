"""Import : situation entre parenthèses dans le type (« Goal (6x5) », « Tir [CA] ») (P2-95)."""
from analytics.app_bridge import merge_csv_files


def _rows(body, header="periode,chrono,equipe,joueur,type,issue,situation\n"):
    _, parsed, errors, _ = merge_csv_files([("m.csv", header + body)])
    return parsed, errors


def test_situation_in_brackets_is_split_from_the_type():
    parsed, errors = _rows("1,7:00,A,5,Goal (6x5),,\n1,6:00,B,3,Tir [CA],arret,\n2,5:00,A,4,Exclusion (power play),,\n"
                           "2,4:00,B,2,Goal (penalty),,penalty\n")
    assert not errors, errors
    got = [(e['type'], e['issue'], e['situation']) for e in parsed]
    assert got == [('tir', 'but', 'superiorite'), ('tir', 'arret', 'contre_attaque'), ('exclusion', '', 'superiorite'),
                   ('tir', 'but', 'penalty')]


def test_contradictory_or_unknown_bracket_is_rejected_not_guessed():
    parsed, errors = _rows("1,7:00,A,5,Goal (6x5),,5c6\n1,6:00,A,5,Goal (left arm),,\n")
    assert parsed == [] and len(errors) == 2
