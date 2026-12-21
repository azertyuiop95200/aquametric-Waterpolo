"""P2-330 : libellés de période multilingues (« 1. Viertel », « 2de kwart », « 1-я четверть », « Primo tempo »…)."""
import pytest

from analytics.app_bridge import _period_label, merge_csv_files, period_from_name


@pytest.mark.parametrize('label,expected', [
    ('1. Viertel', '1'), ('Viertel 3', '3'), ('Erstes Viertel', '1'), ('Viertes Viertel', '4'),
    ('2. negyed', '2'), ('3. četvrtina', '3'), ('Kwart 2', '2'), ('2de kwart', '2'), ('Derde kwart', '3'),
    ('1er cuarto', '1'), ('Segundo cuarto', '2'), ('Cuarto cuarto', '4'), ('4° tempo', '4'), ('Primo tempo', '1'),
    ('1-я четверть', '1'), ('Четверть 2', '2'), ('1η περίοδος', '1'), ('Τρίτη περίοδος', '3'),
    ('Verlängerung', '5'), ('Verlängerung 2', '6'), ('Prórroga', '5'),
])
def test_foreign_period_labels_translated(label, expected):
    assert _period_label(label) == expected


@pytest.mark.parametrize('label', ['Cuarto', 'Viertel', 'tempo', 'Halbzeit', '1. Halbzeit', '2ª parte', 'Quarto'])
def test_ambiguous_or_half_labels_kept_for_rejection(label):
    # rang seul (quart ou quatrième ?) et mi-temps : jamais traduits en période
    assert _period_label(label) == label


def test_existing_labels_unchanged():
    for label, expected in (('Q3', '3'), ('4e', '4'), ('Deuxième période', '2'), ('Prol. 2', '6'), ('3rd', '3')):
        assert _period_label(label) == expected


def test_file_named_after_foreign_period_dates_its_rows():
    assert period_from_name('2. Viertel.csv') == '2' and period_from_name('match.xlsx › 3° tempo') == '3'


def test_event_log_with_german_period_values_read():
    text = 'Viertel;chrono;Mannschaft;Spieler;Aktion;Ergebnis\n1. Viertel;7:00;A;5;Schuss;Tor\n' \
           '2. Viertel;6:00;B;3;Schuss;gehalten\nVerlängerung;1:00;A;7;Schuss;Tor\n'
    csv, _r, errors, _d = merge_csv_files([('export.csv', text)], conflicts=[])[:4]
    assert errors == []
    assert [line.split(',')[0] for line in csv.splitlines()[1:]] == ['1', '2', '5']
