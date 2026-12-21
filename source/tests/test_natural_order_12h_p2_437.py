"""P2-437 : parties vidéo nommées avec une heure sur 12 h (WhatsApp, enregistrement d'écran Mac en anglais) — « 1.10 PM »
rangé avant « 11.55 AM » et « 12.50 PM » avant : match filmé autour de midi assemblé dans le désordre."""
import random

import pytest

from services.natural_order import natural_key


@pytest.mark.parametrize('names', [
    ['WhatsApp Video 2026-12-14 at 11.55.00 AM.mp4', 'WhatsApp Video 2026-12-14 at 12.50.03 PM.mp4',
     'WhatsApp Video 2026-12-14 at 1.10.44 PM.mp4', 'WhatsApp Video 2026-12-14 at 10.02.00 PM.mp4'],
    ['Screen Recording 2026-12-14 at 12.05.00 AM.mov', 'Screen Recording 2026-12-14 at 9.58.00 AM.mov',
     'Screen Recording 2026-12-14 at 10.20.00 AM.mov', 'Screen Recording 2026-12-14 at 12.00.00 PM.mov'],
    ['match 11:40 am.mp4', 'match 12:20 pm.mp4', 'match 1:05 p.m..mp4'],
])
def test_twelve_hour_clock_sorted_chronologically(names):
    for seed in range(5):
        shuffled = names[:]
        random.Random(seed).shuffle(shuffled)
        assert sorted(shuffled, key=natural_key) == names


@pytest.mark.parametrize('names', [
    ['Q1.mp4', 'Q2.mp4', 'Q10.mp4'],
    ['WhatsApp Video 2026-12-14 at 09.55.00.mp4', 'WhatsApp Video 2026-12-14 at 13.10.44.mp4'],
    ['match 3 am.mp4', 'match 3 bm.mp4'],
])
def test_other_names_unchanged(names):
    assert sorted(reversed(names), key=natural_key) == names


def test_keys_stay_comparable():
    sorted(['a 1.10 PM.mp4', 'a.mp4', 'GX010042.MP4', 'Q1.mp4', 'b 1.10.mp4'], key=natural_key)
