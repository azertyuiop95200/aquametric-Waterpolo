"""P1-975 : compte rendu ou message « Granville 4 - 2 Cherbourg / Buteuses Granville : Ana (3), Léa » -> buts par joueuse ; rien au moindre doute."""
import pytest

from analytics import box_score
from analytics.app_bridge import team_aliases
from analytics.free_text import convert

ALIASES = team_aliases('Granville', 'Cherbourg')
WANT = {('A', 'Ana'): 3, ('A', 'Léa'): 1, ('B', 'Zoé'): 2}


def _goals(text):
    flat = convert(text, ALIASES)
    if flat is None:
        return None, []
    gaps = []
    rows, errors = box_score.parse_files([('m.txt', flat)], ALIASES, total_checks=gaps)
    assert errors == []
    return {(r['equipe'], r['joueur']): r['buts'] for r in rows}, gaps


@pytest.mark.parametrize('text', [
    'Buteuses Granville : Ana (3), Léa (1)\nButeuses Cherbourg : Zoé (2)\n', '20/12/2026\nGranville 4 - 2 Cherbourg (1-0, 1-1, 1-1, 1-0)\nButeuses Granville : Ana (3), Léa\nButeuses Cherbourg : Zoé (2).\n',
    'Granville 4 - 2 Cherbourg\nButs : Ana 3, Léa ; Zoé 2\n', 'Granville (4) : Ana 3, Léa\nCherbourg (2) : Zoé 2\n', 'Granville 4-2 Cherbourg\nGranville : Ana x3 et Léa\nCherbourg : Zoé (2)\n',
    'Buteuses\nGranville : Ana, Léa, Ana, Ana\nCherbourg : Zoé, Zoé\n', 'Granville : Ana (3 buts), Léa (1 but)\nCherbourg : Zoé (2 buts)\n'])
def test_scorers_are_read(text):
    assert _goals(text) == (WANT, [])


def test_caps_and_a_result_that_does_not_match():
    assert _goals('Buteuses\nGranville : 5 (3 buts), n°7 Léa (1)\nCherbourg : 4 Zoé 2\n')[0] == {('A', '5'): 3, ('A', '7'): 1, ('B', '4'): 2}
    goals, gaps = _goals('Granville 5 - 2 Cherbourg\nButeuses Granville : Ana (3), Léa\nButeuses Cherbourg : Zoé (2)\n')
    assert goals == WANT and len(gaps) == 1 and 'buts 5 sur la ligne Total, 4' in gaps[0]


@pytest.mark.parametrize('text', [
    'Granville : Ana 3, Léa 1\nCherbourg : Zoé 2\n',  # bonnets ou buts ?
    'Buteuses\nGranville : 3 Ana, 1 Léa\nCherbourg : 2 Zoé\n', 'Exclusions Granville : Ana 3, Léa 1\nExclusions Cherbourg : Zoé 2\n', 'Buteuses Granville : Ana 3, Ana 2\n',
    'Buteuses Lille : Ana 3\n', 'Buteuses Granville : Ana 3 dont 1 penalty\n', 'Granville 4 - 2 Cherbourg\nGranville : Ana 3\nCherbourg : Zoé 2\n', 'Granville 4 - 2 Cherbourg\n'])
def test_doubtful_lines_are_not_read(text):
    assert _goals(text)[0] is None
