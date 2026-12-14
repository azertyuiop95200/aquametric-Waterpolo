"""P2-429 : exports roumains — fichier entier refusé avant ; équivalences sans ambiguïté seulement."""
from analytics.app_bridge import merge_csv_files


def _run(text):
    csv, _rows, errors = merge_csv_files([('meci.csv', text)], conflicts=[])[:3]
    return [line.split(',') for line in csv.splitlines()[1:]], errors


def test_romanian_export_read():
    rows, errors = _run('Sfert;Timp rămas;Echipă;Cască;Nume;Acțiune;Rezultat;Situație\n'
                        '1;7:32;A;5;Ana Popescu;Aruncare;Gol;Superioritate\n1;6:10;B;3;Ioana Ilie;Aruncare;Apărat;\n'
                        '2;5:00;A;7;Maria Pop;Eliminare;;\n2;4:00;B;9;Elena Ţurcanu;Aruncare;Pe lângă;Contraatac\n'
                        '3;3:00;A;4;Irina Stan;Aruncare;Bară;Inferioritate\n')
    assert errors == []
    assert [r[:7] for r in rows] == [
        ['1', '7:32', 'A', '5', 'tir', 'but', 'superiorite'], ['1', '6:10', 'B', '3', 'tir', 'arret', ''],
        ['2', '5:00', 'A', '7', 'exclusion', '', ''], ['2', '4:00', 'B', '9', 'tir', 'hors_cadre', 'contre_attaque'],
        ['3', '3:00', 'A', '4', 'tir', 'poteau', 'inferiorite']]
    assert rows[3][13] == 'Elena Ţurcanu'


def test_romanian_time_column_ambiguous():
    rows, errors = _run('Sfert;Timp;Echipă;Jucător;Acțiune;Rezultat\n1;7:00;A;5;Aruncare;Gol\n')
    assert rows == [] and 'ne dit pas lequel' in str(errors)
