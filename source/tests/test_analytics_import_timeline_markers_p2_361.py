"""P2-361 : repères de timeline (début / fin de période, mi-temps), remplacements sans sens, arrêts de jeu et séance de
tirs au but codée comme type : refusés avec la raison (avant : « type inconnu ») ; « 6 on 5 » / « 5 on 6 » en type = tir
dans cette situation (l'issue vient de la colonne issue, comme « 6v5 »)."""
from analytics.app_bridge import merge_csv_files


def _import(rows):
    return merge_csv_files([("x.csv", "Period,Clock,Team,Cap,Event,Result\n" + rows)])


def test_timeline_markers_and_stoppages_are_refused_with_the_reason():
    _, parsed, errors, _ = _import("1,8:00,,,Start of period,\n1,0:00,,,Fin de période,\n2,0:00,,,Half time,\n"
                                   "1,5:00,A,4,Injury,\n1,4:50,B,,Shot clock reset,\n1,4:00,A,4,Turnover,\n")
    assert [e['type'] for e in parsed] == ['perte']
    assert len(errors) == 5 and not any('type inconnu' in e for e in errors), errors
    assert all('repère' in e for e in errors[:3]) and all('arrêt de jeu' in e for e in errors[3:])


def test_substitution_without_direction_is_never_guessed():
    _, parsed, errors, _ = _import("1,5:00,A,4,Substitution,\n1,4:00,A,1,Goalkeeper change,\n")
    assert not parsed and len(errors) == 2 and all('entrée ou sortie' in e for e in errors), errors


def test_shootout_as_type_explains_the_period_column():
    _, parsed, errors, _ = _import("1,5:00,A,4,Penalty shootout,Goal\n")
    assert not parsed and 'TAB' in errors[0] and 'type inconnu' not in errors[0]
    _, parsed, errors, _ = _import("TAB,,A,4,Tir,but\n")  # la bonne écriture reste acceptée, hors score du match
    assert not errors and parsed[0]['situation'] == 'tirs_au_but'


def test_man_up_written_on_as_type_is_a_shot_in_that_situation():
    _, parsed, errors, _ = _import("1,5:00,A,4,6 on 5,Goal\n1,4:00,B,7,5 on 6,Saved\n1,3:00,A,4,6 on 5,\n")
    assert [(e['type'], e['issue'], e['situation']) for e in parsed] == [
        ('tir', 'but', 'superiorite'), ('tir', 'arret', 'inferiorite')]
    assert len(errors) == 1 and 'sans issue' in errors[0]  # sans issue : jamais deviné
