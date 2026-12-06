"""P2-130 : « Penalty » + issue de faute lu comme penalty concédé / obtenu ; issues de tir ambiguës ou absentes
refusées avec la raison (avant : « type inconnu 'penalty' », « issue de tir inconnue '' »)."""
from analytics.app_bridge import merge_csv_files

HEAD = "Quarter,Clock,Team,Cap,Event,Result,Assist\n"


def _merge(body):
    _, parsed, errors, _ = merge_csv_files([("x.csv", HEAD + body)])
    return parsed, errors


def test_penalty_with_committed_issue_is_a_conceded_penalty_of_the_row_team():
    parsed, errors = _merge("1,5:00,A,7,Penalty,Committed,\n1,4:00,B,3,Penalty,Concédé,\n")
    assert errors == []
    assert [(e['type'], e['equipe'], e['joueur'], e['issue']) for e in parsed] == [
        ('penalty_concede', 'A', '7', ''), ('penalty_concede', 'B', '3', '')]


def test_penalty_with_drawn_issue_is_a_penalty_conceded_by_the_other_team():
    parsed, errors = _merge("1,5:00,A,7,Penalty,Drawn,\n1,4:00,B,3,5m,Obtenu,\n")
    assert errors == []
    assert [(e['type'], e['equipe'], e['joueur'], e['joueur2']) for e in parsed] == [
        ('penalty_concede', 'B', '', '7'), ('penalty_concede', 'A', '', '3')]


def test_penalty_without_issue_is_refused_with_the_reason():
    parsed, errors = _merge("1,5:00,A,7,Penalty,,\n1,4:00,A,7,Penalty,Bravo,\n")
    assert parsed == [] and len(errors) == 2
    assert all('concédé ou obtenu' in e and 'type inconnu' not in e for e in errors), errors
    assert 'sans issue' in errors[0] and '« bravo »' in errors[1]


def test_drawn_penalty_with_a_provoker_already_set_stays_refused():
    # Qui est fautive ? joueur2 déjà rempli : jamais deviné (même règle que P1-139 pour les exclusions).
    parsed, errors = _merge("1,5:00,A,7,Penalty,Drawn,4\n")
    assert parsed == [] and len(errors) == 1


def test_ambiguous_or_missing_shot_issues_name_the_ambiguity():
    parsed, errors = _merge("1,5:00,A,7,Shot,Raté,\n1,4:00,A,7,Shot,Off,\n1,3:00,A,7,Shot,,\n1,2:00,A,7,Shot,Goal,\n")
    assert [(e['type'], e['issue']) for e in parsed] == [('tir', 'but')]
    assert 'ambiguë (arrêté ou hors cadre ?)' in errors[0]
    assert 'ambiguë (hors cadre ou contré ?)' in errors[1]
    assert 'issue du tir manquante' in errors[2]
    assert all('attendu : arret, but, contre, hors_cadre, poteau' in e for e in errors)


def test_penalty_shots_still_read_as_before():
    parsed, errors = _merge("1,5:00,A,7,Penalty,Goal,\n1,4:00,B,3,Penalty shot,Saved,\n")
    assert errors == []
    assert [(e['type'], e['issue'], e['situation']) for e in parsed] == [
        ('tir', 'but', 'penalty'), ('tir', 'arret', 'penalty')]
