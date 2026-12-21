"""P2-427 : exports tchèques / slovaques (UTF-8 ou Windows-1250) — fichier entier refusé avant."""
import pytest

from analytics.app_bridge import _decode_bytes, merge_csv_files

CZECH = ('Čtvrtina;Zbývající čas;Družstvo;Číslo;Jméno;Akce;Výsledek;Situace\n'
         '1;7:32;A;5;Jiří Dvořák;Střela;Branka;Přesilovka\n1;6:10;B;3;Petr Novák;Střela;Zákrok;\n'
         '2;5:00;A;7;Tomáš Řehoř;Vyloučení;;\n2;4:00;B;9;Ondřej Šťastný;Střela;Vedle;Protiútok\n'
         '3;3:00;A;4;Věra Měšťanová;Ztráta míče;;\n3;2:00;B;2;Eva Křížová;Střela;Tyč;Oslabení\n')


@pytest.mark.parametrize('enc', ['utf-8', 'cp1250'])
def test_czech_export_read_with_names(enc):
    csv, _rows, errors = merge_csv_files([('zapas.csv', _decode_bytes(CZECH.encode(enc)))], conflicts=[])[:3]
    assert errors == []
    rows = [line.split(',') for line in csv.splitlines()[1:]]
    assert [r[:7] for r in rows] == [
        ['1', '7:32', 'A', '5', 'tir', 'but', 'superiorite'], ['1', '6:10', 'B', '3', 'tir', 'arret', ''],
        ['2', '5:00', 'A', '7', 'exclusion', '', ''], ['2', '4:00', 'B', '9', 'tir', 'hors_cadre', 'contre_attaque'],
        ['3', '3:00', 'A', '4', 'perte', '', ''], ['3', '2:00', 'B', '2', 'tir', 'poteau', 'inferiorite']]
    assert [r[13] for r in rows] == ['Jiří Dvořák', 'Petr Novák', 'Tomáš Řehoř', 'Ondřej Šťastný', 'Věra Měšťanová',
                                     'Eva Křížová']


def test_danish_norwegian_italian_never_read_as_windows_1250():
    for text in ('Søren Høeg;Jørgensen;Bjørn;Frøya;Høiberg;Løe\n', 'così lunedì più Nicolò Gallì Pellegrinì\n',
                 'Mørk;Sørensen;Kjær;Nørgaard;Østergård\n'):
        assert _decode_bytes(text.encode('cp1252')) == text


def test_ambiguous_czech_words_still_refused():
    csv, _rows, errors = merge_csv_files([('x.csv', 'periode;Čas;equipe;joueur;type;issue\n1;7:00;A;5;tir;but\n')],
                                         conflicts=[])[:3]
    assert csv.count('\n') <= 1 and 'ne dit pas lequel' in str(errors)
