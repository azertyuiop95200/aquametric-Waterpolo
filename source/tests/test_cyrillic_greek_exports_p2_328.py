"""P2-328 : exports serbes (cyrillique), russes et grecs — translittération au lieu d'effacement."""
from analytics.app_bridge import ISSUE_SYNONYMS, TYPE_SYNONYMS, merge_csv_files
from analytics.translit import fold_ascii


def _rows(text, conflicts=None):
    csv, _r, errors, _d = merge_csv_files([('export.csv', text)], conflicts=conflicts if conflicts is not None else [])[:4]
    return [line.split(',')[:6] for line in csv.splitlines()[1:]], errors


def test_fold_ascii_transliterates_instead_of_erasing():
    assert fold_ascii('Шут') == fold_ascii('Šut') == 'sut'
    assert fold_ascii('Петровић') == 'petrovic' and fold_ascii('Ђорђе') == 'djordje'
    assert fold_ascii('Действие') == 'dejstvie'
    assert fold_ascii('Σουτ') == 'sout' and fold_ascii('Απόκρουση') == 'apokrousi'
    assert fold_ascii('Élodie Lövés') == 'elodie loves'  # comportement latin inchangé


def test_serbian_cyrillic_export_read():
    rows, errors = _rows('Четвртина;chrono;Екипа;Играч;Акција;Исход\n'
                         '1;7:00;A;5;Шут;Гол\n1;6:00;B;3;Шут;Одбрана\n2;5:00;A;7;Искључење;\n')
    assert errors == []
    assert rows == [['1', '7:00', 'A', '5', 'tir', 'but'], ['1', '6:00', 'B', '3', 'tir', 'arret'],
                    ['2', '5:00', 'A', '7', 'exclusion', '']]


def test_russian_export_read():
    rows, errors = _rows('Четверть;chrono;Команда;Игрок;Действие;Результат\n'
                         '1;7:00;A;5;Бросок;Гол\n1;6:00;B;3;Бросок;Сейв\n2;5:00;A;7;Удаление;\n'
                         '2;1:00;B;7;Бросок;Штанга\n3;4:00;B;2;Бросок;Мимо\n')
    assert errors == []
    assert [r[4:6] for r in rows] == [['tir', 'but'], ['tir', 'arret'], ['exclusion', ''], ['tir', 'poteau'],
                                      ['tir', 'hors_cadre']]


def test_greek_export_read():
    rows, errors = _rows('Περίοδος;chrono;Ομάδα;Παίκτης;Ενέργεια;Αποτέλεσμα\n'
                         '1;7:00;A;5;Σουτ;Γκολ\n1;6:00;B;3;Σουτ;Απόκρουση\n2;5:00;A;4;Αποβολή;\n2;4:00;B;2;Σουτ;Άουτ\n')
    assert errors == []
    assert [r[4:6] for r in rows] == [['tir', 'but'], ['tir', 'arret'], ['exclusion', ''], ['tir', 'hors_cadre']]


def test_ambiguous_still_refused_with_readable_value():
    rows, errors = _rows('periode;chrono;equipe;joueur;type;issue\n1;7:00;A;5;Пенальти;\n')
    # avant : « type inconnu '' » ; P2-369 : « penalti » lu comme « penalty », toujours refusé seul, avec la raison.
    assert rows == [] and 'sans issue' in str(errors) and 'concédé ou obtenu' in str(errors)
    for col in ('Время', 'Χρόνος'):
        rows, errors = _rows(f'periode;{col};equipe;joueur;type;issue\n1;7:00;A;5;tir;but\n')
        assert rows == [] and 'ne dit pas lequel' in str(errors), col


def test_two_different_cyrillic_names_are_a_conflict():
    """Avant : « Петровић » et « Јокић » se normalisaient tous deux en « » -> conflit de nom jamais signalé."""
    conflicts = []
    _rows('periode;chrono;equipe;joueur;nom;type;issue\n1;7:00;A;5;Петровић;tir;but\n1;6:00;A;5;Јокић;tir;arret\n',
          conflicts)
    assert any('Петровић' in c and 'Јокић' in c for c in conflicts)


def test_no_existing_entry_overridden():
    assert TYPE_SYNONYMS['gol'] == 'but' and ISSUE_SYNONYMS['out'] == 'hors_cadre' and TYPE_SYNONYMS['sut'] == 'tir'
