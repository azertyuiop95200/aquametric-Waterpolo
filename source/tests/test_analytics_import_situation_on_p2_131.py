"""P2-131 : situations « 6 on 5 » / « 5 vs 6 » / « 5 contre 5 », exclusion avec remplacement (EWS), issue « 20s » d'une
exclusion (avant : lignes rejetées ou issue « 20s » gardée dans le codage)."""
from analytics.app_bridge import merge_csv_files

HEAD = "Period,Clock,Team,Cap,Event,Result,Situation\n"


def _merge(body):
    _, parsed, errors, _ = merge_csv_files([("x.csv", HEAD + body)])
    return parsed, errors


def test_on_vs_contre_situations_are_read_like_6c5():
    parsed, errors = _merge("1,7:00,A,4,Shot,Saved,6 on 5\n1,6:00,A,4,Shot,Goal,5 vs 6\n1,5:00,A,4,Shot,Goal,5 contre 5\n"
                            "1,4:00,B,2,Shot,Missed,6 vs. 4\n1,3:00,B,2,Shot,Missed,4 against 6\n")
    assert errors == []
    assert [e['situation'] for e in parsed] == ['superiorite', 'inferiorite', 'jeu_place', 'superiorite', 'inferiorite']


def test_unknown_numbers_stay_refused():
    parsed, errors = _merge("1,7:00,A,4,Shot,Saved,7 on 5\n")
    assert parsed == [] and 'situation inconnue' in errors[0]


def test_exclusion_with_substitution_is_an_exclusion_of_the_row_team_with_a_note():
    parsed, errors = _merge("1,7:00,A,4,Exclusion with substitution,,\n1,6:00,B,9,EWS,,\n")
    assert errors == []
    assert [(e['type'], e['equipe'], e['joueur'], e['note']) for e in parsed] == [
        ('exclusion', 'A', '4', 'exclusion avec remplacement'), ('exclusion', 'B', '9', 'exclusion avec remplacement')]


def test_misconduct_alone_is_not_translated():
    parsed, errors = _merge("1,7:00,A,4,Misconduct,,\n")
    assert parsed == [] and 'inconduite' in errors[0]  # refusée, raison donnée (P2-133)


def test_exclusion_duration_in_issue_column_is_cleared():
    parsed, errors = _merge("1,7:00,A,4,Exclusion,20s,\n1,6:00,A,5,Exclusion,20 sec,\n1,5:00,A,6,Exclusion,Drawn,\n")
    assert errors == []
    assert [(e['type'], e['issue'], e['equipe']) for e in parsed] == [
        ('exclusion', '', 'A'), ('exclusion', '', 'A'), ('exclusion', '', 'B')]
