"""P2-662 : arrêt en espagnol / italien (« Parada », « Parata »), zone extérieure espagnole / italienne (« Tiro - Exterior -
Parado », « Gol - Exterior », « Tiro da fuori ») et complément français entre parenthèses (« Interception (balle) »,
« Temps mort (équipe) ») : avant « type inconnu ». « Tiro - Fuera » reste un tir hors cadre."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_spanish_italian_saves():
    rows, errors = _merge("1,7:00,A,1,Parada,,\n1,6:00,B,13,Parata,,\n1,5:00,A,1,Parada portero,,\n")
    assert errors == []
    assert [(r['equipe'], r['type'], r['issue']) for r in rows] == [('B', 'tir', 'arret'), ('A', 'tir', 'arret'),
                                                                   ('B', 'tir', 'arret')]


def test_spanish_italian_outside_zone():
    rows, errors = _merge("1,7:00,A,5,Tiro - Exterior - Parado,,\n1,6:00,A,6,Gol - Exterior,,\n"
                          "1,5:00,A,7,Tiro da fuori,hors cadre,\n1,4:00,A,8,Tiro - Fuera,,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r.get('zone', '')) for r in rows] == [
        ('tir', 'arret', 'extérieur'), ('tir', 'but', 'extérieur'), ('tir', 'hors_cadre', 'extérieur'),
        ('tir', 'hors_cadre', '')]


def test_outside_shot_without_outcome_refused_with_reason():
    rows, errors = _merge("1,7:00,A,5,Tiro exterior,,\n")
    assert rows == [] and len(errors) == 1 and 'sans issue' in errors[0]


def test_french_bracket_complements():
    rows, errors = _merge("1,7:00,A,5,Interception (balle),,\n1,6:00,B,,Temps mort (équipe),,\n")
    assert errors == []
    assert [(r['equipe'], r['type']) for r in rows] == [('A', 'interception'), ('B', 'temps_mort')]
