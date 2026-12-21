"""P2-327 : exports allemands, hongrois, croates/serbes, néerlandais — équivalences sans ambiguïté seulement."""
from analytics.app_bridge import ISSUE_SYNONYMS, TYPE_SYNONYMS, merge_csv_files


def _rows(text, name='export.csv'):
    csv, _rows, errors, _dup = merge_csv_files([(name, text)], conflicts=[])[:4]
    return [line.split(',')[:6] for line in csv.splitlines()[1:]], errors


def test_german_export_read():
    rows, errors = _rows('Viertel;Restzeit;Mannschaft;Spieler;Aktion;Ergebnis\n'
                         '1;7:32;A;5;Schuss;Tor\n1;6:10;B;3;Wurf;gehalten\n2;5:00;A;7;Hinausstellung;\n'
                         '2;4:00;B;9;Schuss;daneben\n3;3:00;A;4;Schuss;Pfosten\n3;2:00;B;2;Ballverlust;\n')
    assert errors == []
    assert rows == [['1', '7:32', 'A', '5', 'tir', 'but'], ['1', '6:10', 'B', '3', 'tir', 'arret'],
                    ['2', '5:00', 'A', '7', 'exclusion', ''], ['2', '4:00', 'B', '9', 'tir', 'hors_cadre'],
                    ['3', '3:00', 'A', '4', 'tir', 'poteau'], ['3', '2:00', 'B', '2', 'perte', '']]


def test_hungarian_croatian_dutch_values():
    for typ, iss, want in (('Lövés', 'Gól', ('tir', 'but')), ('Lövés', 'Védés', ('tir', 'arret')),
                           ('Kiállítás', '', ('exclusion', '')), ('Šut', 'Obrana', ('tir', 'arret')),
                           ('Isključenje', '', ('exclusion', '')), ('Schot', 'Redding', ('tir', 'arret')),
                           ('Schot', 'Naast', ('tir', 'hors_cadre')), ('Uitsluiting', '', ('exclusion', ''))):
        rows, errors = _rows(f'periode;chrono;equipe;joueur;type;issue\n1;7:00;A;5;{typ};{iss}\n')
        assert errors == [], (typ, iss, errors)
        assert tuple(rows[0][4:6]) == want


def test_headers_hungarian_and_cap_columns():
    rows, errors = _rows('Negyed;chrono;Csapat;Sapka_ignored;Játékos;Esemény;Eredmény\n1;7:00;B;x;5;Lövés;Kapufa\n')
    assert errors == []
    assert rows[0][:6] == ['1', '7:00', 'B', '5', 'tir', 'poteau']
    rows, errors = _rows('Periodo;chrono;Equipo;Gorro;Accion;Resultado\n1;7:00;A;5;Tiro;Gol\n')
    assert errors == [] and rows[0][3] == '5'


def test_ambiguous_words_still_refused():
    """Penalty (tir ou faute ?) et « ballon gagné » (interception ou rebond ?) : jamais devinés."""
    for word in ('Strafwurf', 'Ötméteres', 'Peterac', 'Strafworp', 'Penalti', 'Rigore'):
        rows, errors = _rows(f'periode;chrono;equipe;joueur;type;issue\n1;7:00;A;5;{word};\n')
        # P2-369 : toujours refusé (tir, faute concédée ou obtenue ?), désormais avec la raison, comme « penalty » seul.
        assert rows == [] and 'sans issue' in str(errors) and 'concédé ou obtenu' in str(errors), word
    # P2-363 : « Ballgewinn » toujours refusé, désormais avec la raison (interception ou rebond ?)
    rows, errors = _rows('periode;chrono;equipe;joueur;type;issue\n1;7:00;A;5;Ballgewinn;\n')
    assert rows == [] and 'interception' in str(errors) and 'rebond' in str(errors)


def test_ambiguous_time_column_gets_hint():
    for col in ('Zeit', 'Idő', 'Vrijeme', 'Tijd', 'Minuto'):
        rows, errors = _rows(f'periode;{col};equipe;joueur;type;issue\n1;7:00;A;5;tir;but\n')
        assert rows == [] and 'ne dit pas lequel' in str(errors), col


def test_no_existing_entry_overridden():
    assert TYPE_SYNONYMS['shot'] == 'tir' and ISSUE_SYNONYMS['gol'] == 'but' and ISSUE_SYNONYMS['parade'] == 'arret'
