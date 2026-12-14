"""P2-440 : parties vidéo nommées par un rang en toutes lettres d'une autre langue (« Primo / Secondo tempo »,
« Erstes / Zweites Viertel », « Első / Második negyed », « Первая / Вторая четверть »…) ou « Verlängerung » / « Rigori » :
l'ordre alphabétique les assemblait dans le désordre (« Primo, Quarto, Secondo, Terzo ») — périodes et instants faux."""
import random

import pytest

from services.natural_order import natural_key


@pytest.mark.parametrize('names', [
    ['Primo tempo.mp4', 'Secondo tempo.mp4', 'Terzo tempo.mp4', 'Quarto tempo.mp4', 'Tempi supplementari.mp4',
     'Rigori.mp4'],
    ['Primer cuarto.mp4', 'Segundo cuarto.mp4', 'Tercer cuarto.mp4', 'Cuarto cuarto.mp4', 'Prórroga.mp4'],
    ['Cuarto 1.mp4', 'Cuarto 2.mp4', 'Cuarto 3.mp4', 'Cuarto 4.mp4'],
    ['Primeiro quarto.mp4', 'Segundo quarto.mp4', 'Terceiro quarto.mp4', 'Quarto quarto.mp4'],
    ['Erstes Viertel.mp4', 'Zweites Viertel.mp4', 'Drittes Viertel.mp4', 'Viertes Viertel.mp4', 'Verlängerung.mp4',
     'Fünfmeterwerfen.mp4'],
    ['Eerste kwart.mp4', 'Tweede kwart.mp4', 'Derde kwart.mp4', 'Vierde kwart.mp4', 'Strafworpen.mp4'],
    ['Első negyed.mp4', 'Második negyed.mp4', 'Harmadik negyed.mp4', 'Negyedik negyed.mp4', 'Hosszabbítás.mp4'],
    ['Prva četvrtina.mp4', 'Druga četvrtina.mp4', 'Treća četvrtina.mp4', 'Četvrta četvrtina.mp4', 'Peterci.mp4'],
    ['Pierwsza kwarta.mp4', 'Druga kwarta.mp4', 'Trzecia kwarta.mp4', 'Czwarta kwarta.mp4', 'Dogrywka.mp4'],
    ['Birinci çeyrek.mp4', 'İkinci çeyrek.mp4', 'Üçüncü çeyrek.mp4', 'Dördüncü çeyrek.mp4', 'Uzatma.mp4'],
    ['Первая четверть.mp4', 'Вторая четверть.mp4', 'Третья четверть.mp4', 'Четвёртая четверть.mp4'],
    ['Πρώτη περίοδος.mp4', 'Δεύτερη περίοδος.mp4', 'Τρίτη περίοδος.mp4', 'Τέταρτη περίοδος.mp4'],
])
def test_foreign_ordinal_parts_in_match_order(names):
    for seed in range(5):
        shuffled = names[:]
        random.Random(seed).shuffle(shuffled)
        assert sorted(shuffled, key=natural_key) == names


@pytest.mark.parametrize('names', [
    ['Q1.mp4', 'Q2.mp4', 'Q10.mp4'],
    ['Première période.mp4', 'Deuxième période.mp4'],
    ['primavera.mp4', 'q1.mp4'],  # mot entier seulement
    ['IMG_0001.MOV', 'IMG_0002.MOV'],
])
def test_existing_orders_unchanged(names):
    assert sorted(reversed(names), key=natural_key) == names
