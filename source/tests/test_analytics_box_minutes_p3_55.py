"""P3-55 : temps de jeu de la feuille de totaux affiché en min:s, comme saisi (« 24:35 »), et non « 24.58 » (point
anglais, secondes illisibles). Les valeurs stockées (minutes décimales) et les contrôles ne changent pas."""
import re

from analytics import box_score

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _text(html):
    return ' '.join(re.sub(r'<[^>]+>', ' ', html).split())


def test_minutes_rendered_as_min_sec():
    sheet = "equipe,joueur,buts,minutes\nA,4,3,24:35\nA,7,2,12.5\nB,5,1,32\n"
    rows, errors = box_score.parse_files([('f.csv', sheet)])
    assert not errors
    assert {r['joueur']: r['minutes'] for r in rows} == {'4': 24.58, '7': 12.5, '5': 32}
    t = _text(box_score.render_html(rows, NAMES))
    assert 'Min (min:s)' in t
    assert 'Nice #4 3 24:35' in t and 'Nice #7 2 12:30' in t and 'Lille #5 1 32:00' in t
    assert 'Total Nice 5 37:05' in t
    assert '24.58' not in t and '12.5' not in t


def test_missing_minutes_stay_dash_and_helper():
    assert box_score.fmt_minutes(None) == '–'
    assert box_score.fmt_minutes(0) == '0:00'
    assert box_score.fmt_minutes(24.58) == '24:35'
    rows, _ = box_score.parse_files([('f.csv', "equipe,joueur,buts,minutes\nA,4,3,24:35\nA,7,2,\n")])
    assert 'Nice #7 2 –' in _text(box_score.render_html(rows, NAMES))


def test_impossible_fractional_minutes_message_readable():
    rows, _ = box_score.parse_files([('f.csv', "equipe,joueur,buts,minutes\nA,5,1,40:30\n")])
    msgs = box_score.minutes_checks(rows, NAMES)
    assert any(m.startswith('Nice #5 : 40:30 min de jeu') for m in msgs)
