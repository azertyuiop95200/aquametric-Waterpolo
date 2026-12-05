"""Import : en-têtes d'exports courants (« Phase », « Q », « # », « Goalie ») et « 5m penalty », « Hit post » (P2-96)."""
from analytics.app_bridge import merge_csv_files, team_aliases


def _rows(text):
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)], aliases=team_aliases('Granville', 'Rouen'))
    return parsed, errors


def test_phase_column_is_read_as_situation_instead_of_silently_ignored():
    parsed, errors = _rows("Period,Clock,Team,Cap,Event,Result,Phase\n1,7:45,Granville,5,Shot,Goal,6v5\n"
                           "1,7:10,Rouen,3,Shot,Saved,Even\n")
    assert not errors, errors
    assert [e['situation'] for e in parsed] == ['superiorite', 'jeu_place']


def test_short_period_and_cap_number_headers_and_goalie_column():
    parsed, errors = _rows("Q,Clock,Team,#,Player,Action,Result,Goalie\n1,7:45,Granville,5,Martin,Shot,Saved,13\n")
    assert not errors, errors
    e = parsed[0]
    assert (e['periode'], e['equipe'], e['joueur'], e['gardienne']) == (1, 'A', '5', '13')


def test_five_metre_penalty_and_hit_post_wordings():
    parsed, errors = _rows("Period,Clock,Team,Cap,Event,Result\n1,7:40,Granville,5,5m Penalty,Goal\n"
                           "1,7:30,Rouen,3,Shot,Hit post\n")
    assert not errors, errors
    assert [(e['type'], e['issue'], e['situation']) for e in parsed] == [('tir', 'but', 'penalty'),
                                                                        ('tir', 'poteau', 'jeu_place')]


def test_minutes_and_seconds_in_two_columns_are_explained_not_guessed():
    parsed, errors = _rows("Period,Min,Sec,Team,Cap,Event\n1,7,45,Granville,5,Goal\n")
    assert parsed == [] and 'deux colonnes' in errors[0]
