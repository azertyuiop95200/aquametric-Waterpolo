"""P2-438 : « Prolongation » / « Overtime » / « Penalties » / « Tirs au but » à côté de « Q1 … Q4 » ou « Quart 1 … 4 » :
rangés AVANT les quart-temps (ordre alphabétique) — assemblés en tête du match, périodes et instants faux."""
import random

import pytest

from services.natural_order import natural_key


@pytest.mark.parametrize('names', [
    ['Q1.mp4', 'Q2.mp4', 'Q3.mp4', 'Q4.mp4', 'Prolongation.mp4', 'Tirs au but.mp4'],
    ['Quart 1.mp4', 'Quart 4.mp4', 'Prolongation 1.mp4', 'Prolongation 2.mp4', 'Séance de tirs au but.mp4'],
    ['Quarter 4.mp4', 'Overtime 1.mp4', 'Overtime 2.mp4', 'Penalties.mp4'],
    ['Match Nice Q4.mp4', 'Match Nice extra time.mp4', 'Match Nice shootout.mp4'],
    ['4e période.mp4', 'prolongations.mp4', 'shoot-out.mp4'],
])
def test_overtime_and_shootout_after_quarters(names):
    for seed in range(5):
        shuffled = names[:]
        random.Random(seed).shuffle(shuffled)
        assert sorted(shuffled, key=natural_key) == names


@pytest.mark.parametrize('names', [
    ['penalty 1.mp4', 'penalty 2.mp4'],  # clips d'actions : mot singulier non concerné
    ['prolongateur.mp4', 'q1.mp4'],  # mot entier seulement
])
def test_other_words_unchanged(names):
    assert sorted(reversed(names), key=natural_key) == names
