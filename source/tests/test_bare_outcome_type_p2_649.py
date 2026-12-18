"""P2-649 : issue de tir seule dans la case type. « Off target », « Scored », « Bar » = tir de la joueuse de la ligne
(sans ambiguïté, comme « Wide » / « Missed » / « Crossbar ») ; « Saved » / « Blocked » seuls = refus avec la raison
(tireuse ou gardienne / défenseuse ?), jamais « type inconnu » ni deviné."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_unambiguous_bare_outcomes_are_shots_of_the_row_player():
    rows, errors = _merge("1,7:00,A,5,Off target,,\n1,6:30,B,3,Scored,,superiorite\n1,6:00,A,9,Bar,,\n")
    assert errors == []
    assert [(r['equipe'], r['joueur'], r['type'], r['issue'], r['situation']) for r in rows] == [
        ('A', '5', 'tir', 'hors_cadre', 'jeu_place'), ('B', '3', 'tir', 'but', 'superiorite'),
        ('A', '9', 'tir', 'poteau', 'jeu_place')]


def test_saved_or_blocked_alone_refused_with_reason():
    rows, errors = _merge("1,7:00,A,5,Saved,,\n1,6:30,B,3,Blocked,,\n")
    assert rows == []
    assert len(errors) == 2 and all('type inconnu' not in e and 'jamais deviné' in e for e in errors)
    assert 'gardienne' in errors[0] and 'défenseuse' in errors[1]


def test_shot_with_saved_or_blocked_issue_still_read():
    rows, errors = _merge("1,7:00,A,5,Shot,Saved,\n1,6:30,B,3,Shot Blocked,,\n1,6:00,A,4,Blocked Shot,,\n")
    assert errors == []
    assert [(r['type'], r['issue']) for r in rows] == [('tir', 'arret'), ('tir', 'contre'), ('contre', '')]
