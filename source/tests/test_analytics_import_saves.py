"""Import : arrêt codé comme type sur la ligne de la gardienne (« Save », « Arrêt », « Parade ») (P2-94)."""
from analytics.app_bridge import merge_csv_files
from analytics.events import compute


def _rows(body, header="periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne\n"):
    _, parsed, errors, _ = merge_csv_files([("m.csv", header + body)])
    return parsed, errors


def _shots(parsed):
    return [(e['equipe'], e['joueur'], e['issue'], e['gardienne'], e['situation']) for e in parsed if e['type'] == 'tir']


def test_save_alone_becomes_saved_shot_of_other_team_with_unknown_shooter():
    parsed, errors = _rows("1,7:00,A,1,Save,,,,\n2,5:00,B,13,Arrêt,,penalty,,\n3,4:00,A,1,Parade,arrêt,,,\n")
    assert not errors, errors
    assert _shots(parsed) == [('B', '', 'arret', '1', 'jeu_place'), ('A', '', 'arret', '13', 'penalty'),
                              ('B', '', 'arret', '1', 'jeu_place')]


def test_save_with_man_up_or_down_situation_is_not_guessed():
    parsed, errors = _rows("2,5:00,B,13,Arrêt,,6c5,,\n")
    assert parsed == [] and len(errors) == 1 and 'gardienne ou de la tireuse' in errors[0]


def test_save_with_matching_saved_shot_completes_it_without_double_count():
    parsed, errors = _rows("1,7:00,B,9,tir,arret,,,\n1,7:00,A,1,Save,,,,\n1,6:00,A,1,Save,,,,\n")
    assert not errors, errors
    assert _shots(parsed) == [('B', '9', 'arret', '1', 'jeu_place'), ('B', '', 'arret', '1', 'jeu_place')]
    stats = compute(parsed)
    assert sum(1 for e in parsed if e['type'] == 'tir') == 2
    assert stats is not None


def test_save_order_does_not_matter_and_same_goalkeeper_is_not_double_counted():
    parsed, errors = _rows("1,7:00,A,1,Save,,,,\n1,7:00,B,9,tir,arret,,,\n1,5:00,B,8,tir,arret,,,1\n1,5:00,A,1,Save,,,,\n")
    assert not errors, errors
    assert _shots(parsed) == [('B', '9', 'arret', '1', 'jeu_place'), ('B', '8', 'arret', '1', 'jeu_place')]


def test_save_by_another_goalkeeper_than_the_coded_shot_is_listed_not_counted():
    parsed, errors = _rows("1,5:00,B,8,tir,arret,,,13\n1,5:00,A,1,Save,,,,\n")
    assert _shots(parsed) == [('B', '8', 'arret', '13', 'jeu_place')]
    assert len(errors) == 1 and 'à vérifier' in errors[0]


def test_save_with_contradictory_issue_or_second_player_is_rejected():
    parsed, errors = _rows("1,7:00,A,1,Save,but,,,\n1,6:00,A,1,Save,,,5,\n")
    assert parsed == [] and len(errors) == 2
