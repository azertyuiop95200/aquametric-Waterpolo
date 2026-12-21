"""Exports espagnols / italiens (Nacsport, feuilles de clubs) — P2-137."""
from analytics.app_bridge import merge_csv_files, team_aliases


def test_spanish_export_is_read():
    raw = ("Periodo;Tiempo restante;Equipo;Jugador;Acción;Resultado;Situación;Asistencia\n"
           "1;5:32;Lyon;7;Tiro;Gol;Superioridad;9\n"
           "1;5:01;Nice;4;Tiro;Parada;;\n"
           "2;6:40;Nice;3;Expulsión;;;\n"
           "2;6:10;Lyon;5;Pérdida;;;\n").encode('utf-8')
    _, parsed, errors, _ = merge_csv_files([('partido.csv', raw)], aliases=team_aliases('Lyon', 'Nice'))
    assert not errors, errors
    got = sorted((e['periode'], e['equipe'], e['joueur'], e['type'], e['issue'], e['situation'], e['joueur2'])
                 for e in parsed)
    assert (1, 'A', '7', 'tir', 'but', 'superiorite', '9') in got
    assert (1, 'B', '4', 'tir', 'arret', '', '') in [g[:5] + ('' if g[5] in ('', 'jeu_place') else g[5], g[6]) for g in got]
    assert any(g[3] == 'exclusion' and g[1] == 'B' for g in got) and any(g[3] == 'perte' for g in got)


def test_italian_export_is_read():
    raw = ("Periodo,Tempo rimanente,Squadra,Giocatrice,Azione,Esito\n"
           "1,7:10,Lyon,6,Tiro,Palo\n"
           "1,6:50,Nice,2,Tiro,Fuori\n").encode('utf-8')
    _, parsed, errors, _ = merge_csv_files([('partita.csv', raw)], aliases=team_aliases('Lyon', 'Nice'))
    assert not errors, errors
    assert sorted((e['equipe'], e['issue']) for e in parsed) == [('A', 'poteau'), ('B', 'hors_cadre')]


def test_ambiguous_tiempo_column_is_explained_not_guessed():
    raw = "Periodo;Tiempo;Equipo;Acción\n1;5:32;Lyon;Tiro\n".encode('utf-8')
    _, parsed, errors, _ = merge_csv_files([('partido.csv', raw)], aliases=team_aliases('Lyon', 'Nice'))
    assert not parsed
    assert 'chrono' in errors[0] and 'ne dit pas lequel' in errors[0], errors
