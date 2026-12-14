"""P2-439 : valeurs de période polonaises, turques, tchèques, portugaises, hongroises, croates (« 1. kwarta »,
« 2. çeyrek », « Első negyed », « Treća četvrtina », « 3º quarto », « 2. Periode ») : lignes rejetées « période
invalide » alors que les en-têtes de ces langues étaient lus (P2-431, P2-432)."""
import pytest

from analytics.app_bridge import _period_label, merge_csv_files, period_from_name


@pytest.mark.parametrize('label,expected', [
    ('1. kwarta', '1'), ('Kwarta 2', '2'), ('Pierwsza kwarta', '1'), ('Czwarta kwarta', '4'), ('Dogrywka', '5'),
    ('1. periyot', '1'), ('2. çeyrek', '2'), ('Birinci periyot', '1'), ('Dördüncü çeyrek', '4'), ('Uzatma', '5'),
    ('1. čtvrtina', '1'), ('Třetí čtvrtina', '3'), ('2. perioda', '2'), ('Prodloužení', '5'),
    ('Primeiro quarto', '1'), ('3º quarto', '3'), ('2ª quarto', '2'), ('Prorrogação', '5'),
    ('Első negyed', '1'), ('Második negyed', '2'), ('Negyedik negyed', '4'),
    ('Prva četvrtina', '1'), ('Treća četvrtina', '3'), ('Četvrta četvrtina', '4'),
    ('1° periodo', '1'), ('Primera periodo', '1'), ('2. Periode', '2'), ('Zweite Periode', '2'), ('Eerste periode', '1'),
])
def test_more_foreign_period_labels_translated(label, expected):
    assert _period_label(label) == expected


@pytest.mark.parametrize('label', ['Kwarta', 'Periode', 'Druga', 'Quarto', 'Cuarto', '1. połowa', 'Prima metà',
                                   '2. félidő', 'Első félidő'])
def test_rank_alone_or_half_still_rejected(label):
    # rang seul ou mi-temps : jamais traduits en période (une mi-temps n'est pas une période)
    assert _period_label(label) == label


def test_file_named_after_polish_period_dates_its_rows():
    assert period_from_name('Kwarta 2.csv') == '2' and period_from_name('Első negyed.csv') == '1'


def test_polish_event_log_period_values_read():
    text = ('Kwarta;chrono;Drużyna;Czepek;Akcja;Wynik\n1. kwarta;7:00;A;5;Rzut;Bramka\n'
            '2. kwarta;6:00;B;3;Rzut;Obroniony\nDogrywka;1:00;A;7;Rzut;Bramka\n')
    csv, _r, errors, _d = merge_csv_files([('eksport.csv', text)], conflicts=[])[:4]
    assert errors == []
    assert [line.split(',')[0] for line in csv.splitlines()[1:]] == ['1', '2', '5']


@pytest.mark.parametrize('label,expected', [
    ('Δεύτερη περίοδος', '2'), ('Πρώτο τέταρτο', '1'), ('Δεύτερο τέταρτο', '2'), ('Τέταρτο τέταρτο', '4'),
    ('2ο τέταρτο', '2'),
])
def test_greek_second_period_and_quarters(label, expected):
    # « Δεύτερη » translittéré « deyteri » : seule la 2ᵉ période grecque était rejetée (P2-330)
    assert _period_label(label) == expected


def test_greek_rank_alone_rejected():
    assert _period_label('Τέταρτο') == 'Τέταρτο'
