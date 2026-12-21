"""P2-646 : tir qualifié par sa situation ET son issue dans la même case de type (feuilles de match World Aquatics
« Action Shot Missed », « Centre Shot Saved », « Extra Player Shot - Blocked ») et catégorie « Drive »."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_situation_shot_with_outcome_in_type_cell():
    rows, errors = _merge(
        "1,7:30,A,5,Action Shot Missed,,\n"
        "1,7:00,B,2,Centre Shot Saved,,\n"
        "1,6:30,A,10,Extra Player Shot - Blocked,,\n"
        "1,6:00,B,7,5m Shot Missed,,\n"
        "1,5:30,A,11,Counterattack Shot (Post),,\n"
        "1,5:00,B,3,Man Up Shot Saved,,\n")
    assert errors == []
    got = [(r['equipe'], r['type'], r['issue'], r['situation']) for r in rows]
    assert got == [
        ('A', 'tir', 'hors_cadre', 'jeu_place'),
        ('B', 'tir', 'arret', 'centre'),
        ('A', 'tir', 'contre', 'superiorite'),
        ('B', 'tir', 'hors_cadre', 'penalty'),
        ('A', 'tir', 'poteau', 'contre_attaque'),
        ('B', 'tir', 'arret', 'superiorite'),
    ]


def test_drive_category_is_placed_play_shot():
    rows, errors = _merge("1,7:30,A,5,Drive Goal,,\n1,7:00,B,4,Drive Shot,Saved,\n1,6:40,A,6,Drive Shot Missed,,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['situation']) for r in rows] == [
        ('tir', 'but', 'jeu_place'), ('tir', 'arret', 'jeu_place'), ('tir', 'hors_cadre', 'jeu_place')]


def test_contradictions_are_never_decided():
    # issue de la case contraire à la colonne issue ; situation de la case contraire à la colonne situation.
    rows, errors = _merge("1,7:30,A,5,Action Shot Missed,Goal,\n1,7:00,B,2,Centre Shot Saved,,superiorite\n")
    assert rows == []
    assert len(errors) == 2


def test_situation_without_shot_outcome_still_refused():
    # « Man up » + exclusion : pas une issue de tir -> rien n'est deviné.
    rows, errors = _merge("1,7:30,A,5,Man Up Exclusion,,\n1,7:00,A,5,Action Shot Turnover,,\n")
    assert rows == []
    assert len(errors) == 2


def test_technique_or_position_shot_with_outcome_in_type_cell():
    rows, errors = _merge("1,7:00,B,4,Backhand Shot Saved,,\n1,6:50,B,4,Skip Shot Missed,,\n1,6:40,A,9,Wing Shot Blocked,,\n")
    assert errors == []
    assert [(r['type'], r['issue']) for r in rows] == [('tir', 'arret'), ('tir', 'hors_cadre'), ('tir', 'contre')]
    assert 'revers' in rows[0].get('note', '') and 'rebond' in rows[1].get('note', '')


def test_turnover_with_reason_in_type_cell_and_team_timeout():
    rows, errors = _merge("1,7:00,A,4,Turnover - Bad Pass,,\n1,6:50,A,4,Turnover - shot clock,,\n"
                          "1,6:40,A,4,Perte (mauvaise passe),,\n1,6:20,B,,Team Time-out,,\n1,6:10,B,,Team Timeout,,\n")
    assert errors == []
    got = [(r['type'], r.get('issue', ''), r.get('note', '')) for r in rows]
    assert got[0] == ('perte', '', 'raison : bad pass')
    assert got[1][:2] == ('perte', 'fin_30s')
    assert got[2] == ('perte', '', 'raison : mauvaise passe')
    assert [g[0] for g in got[3:]] == ['temps_mort', 'temps_mort']


def test_turnover_followed_by_situation_or_with_issue_column_is_not_rewritten():
    rows, errors = _merge("1,7:00,A,4,Turnover - Counter,,\n1,6:50,A,4,Turnover - Bad Pass,Steal,\n")
    assert len(errors) == 2 and rows == []
