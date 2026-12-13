"""P2-363 : « Rete » / « Reti » (but, italien) et « Traversa » (barre) lus ; « Recupero » / « Recuperación » / « Ballgewinn »
(interception ou rebond ?) toujours refusés mais avec la raison (avant : « type inconnu »)."""
from analytics.app_bridge import merge_csv_files


def test_italian_goal_words_are_read():
    text = "Periodo,Tempo rimanente,Squadra,Giocatore,Azione,Esito\n1,7:00,A,4,Tiro,Rete\n1,6:00,A,5,Rete,\n1,5:00,B,3,Tiro,Traversa\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert not errors, errors
    assert [(e['type'], e['issue']) for e in parsed] == [('tir', 'but'), ('tir', 'but'), ('tir', 'poteau')]


def test_ambiguous_recoveries_are_refused_with_the_reason():
    text = "Period,Clock,Team,Cap,Event\n1,7:00,A,4,Recupero\n1,6:00,A,4,Recuperación\n1,5:00,B,3,Ballgewinn\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert not parsed and len(errors) == 3
    assert all('interception' in e and 'type inconnu' not in e for e in errors), errors
