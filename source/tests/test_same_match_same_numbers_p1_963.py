"""P1-963 : le MÊME match tiré au hasard, importé sous toutes ses formes (un fichier, quatre quarts, deux mi-temps, mélangé, temps écoulé, en double, Excel,
JSON, journaux côte à côte, sans temps) donne exactement les mêmes statistiques, égales à un comptage indépendant."""
import collections
import csv
import datetime
import io
import json
import random

import pytest

from analytics import bundle, untimed_journal
from analytics import events as ev
from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.stats_export import players_csv, teams_csv

NAMES = {'A': 'Granville', 'B': 'Cherbourg'}
ALIASES = team_aliases(*NAMES.values())
WORDS = {'but': ['But', 'Goal', 'But CA', 'But 6c5', 'But 6m', 'But pivot'], 'tir': ['Tir arrêté', 'Tir 6m arrêté', 'Tir hors cadre', 'Poteau', 'Tir contré'],
         'pertes': ['Perte'], 'interceptions': ['Interception'], 'exclusions_commises': ['Exclusion'], 'fautes_ordinaires': ['Faute']}
HEAD = 'Quart;Chrono;Équipe;Bonnet;Action\n'


def _match(seed):
    r, out = random.Random(seed), []
    for quarter in range(1, 5):
        t = 478
        while (t := t - r.randint(4, 28)) > 3:
            kind = r.choices(list(WORDS), [6, 12, 3, 2, 2, 3])[0]
            out.append((quarter, t, r.choice('AB'), str(r.randint(2, 13)), kind, r.choice(WORDS[kind])))
    return out


def _clock(t):
    return f'{t // 60}:{t % 60:02d}'


def _text(rows, shift=0, elapsed=False):
    head = HEAD.replace('Chrono', 'Temps écoulé') if elapsed else HEAD
    return head + ''.join(f'{q - shift};{_clock(480 - t if elapsed else t)};{NAMES[T]};{c};{w}\n' for q, t, T, c, _k, w in rows)


def _stats(files):
    files = bundle.prepare([(n, raw if isinstance(raw, bytes) else raw.encode()) for n, raw in files], ALIASES)
    _csv, rows, errors, _dup = merge_csv_files(files, aliases=ALIASES)
    assert errors == []
    stats = ev.compute(rows, None, NAMES)
    return players_csv(stats), teams_csv(stats)


def _workbook(tabs):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in tabs.items():
        sheet = book.create_sheet(name)
        sheet.append(HEAD.strip().split(';'))
        for q, t, T, c, _k, w in rows:
            sheet.append([q, datetime.time(0, t // 60, t % 60), NAMES[T], int(c), w])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _side_by_side(rows):
    blocks = [[f'{q};{_clock(t)};{c};{w}' for q, t, T, c, _k, w in rows if T == side] for side in 'AB']
    size = max(map(len, blocks))
    a, b = (block + [';;;'] * (size - len(block)) for block in blocks)
    head = 'Quart;Chrono;Bonnet;Action'
    return f'Granville;;;;;Cherbourg;;;\n{head};;{head}\n' + ''.join(f'{x};;{y}\n' for x, y in zip(a, b))


@pytest.mark.parametrize('seed', [1, 2, 11, 45, 71])  # 1, 2, 11, 45 : un quart sans contre-attaque ni supériorité écrite (tirs dits « non codés » avant)
def test_every_layout_gives_the_same_statistics(seed):
    rows = _match(seed)
    quarter = {q: [x for x in rows if x[0] == q] for q in range(1, 5)}
    halves = quarter[1] + quarter[2], quarter[3] + quarter[4]
    shuffled = random.Random(seed).sample(rows, len(rows))
    want = _stats([('m.csv', _text(rows))])
    expected = collections.defaultdict(collections.Counter)
    for _q, _t, T, cap, kind, _w in rows:
        expected[NAMES[T], cap].update(['buts', 'tirs'] if kind == 'but' else ['tirs' if kind == 'tir' else kind])
    found = {(r['equipe'], r['joueuse']): r for r in csv.DictReader(io.StringIO(want[0]))}
    for key, counts in expected.items():
        for column in ('buts', 'tirs', 'pertes', 'interceptions', 'exclusions_commises', 'fautes_ordinaires'):
            assert int(found[key][column] or 0) == counts[column], (key, column)
    layouts = {
        'quarts': [(f'Q{q}.csv', _text(quarter[q])) for q in quarter], 'mélangé': [('m.csv', _text(shuffled))], 'écoulé': [('m.csv', _text(rows, elapsed=True))],
        'en double': [('a.csv', _text(rows)), ('b.csv', _text(rows))], 'mi-temps': [('MT1.csv', _text(halves[0])), ('MT2.csv', _text(halves[1], shift=2))],
        'Excel': [('m.xlsx', _workbook({'Match': rows}))], 'Excel par quart': [('m.xlsx', _workbook({f'Q{q}': quarter[q] for q in quarter}))],
        'côte à côte': [('m.csv', _side_by_side(rows))],
        'JSON': [('m.json', json.dumps([dict(periode=q, chrono=_clock(t), equipe=NAMES[T], joueur=c, action=w) for q, t, T, c, _k, w in rows]))]}
    for name, files in layouts.items():
        assert _stats(files) == want, name
    untimed = untimed_journal.read([('m.csv', 'Quart;Équipe;Bonnet;Action\n' + ''.join(f'{q};{NAMES[T]};{c};{w}\n' for q, _t, T, c, _k, w in rows))], ALIASES)
    assert {T: untimed['equipes'][T]['buts'] for T in 'AB'} == {T: sum(x[2] == T and x[4] == 'but' for x in rows) for T in 'AB'}


def test_a_team_file_without_any_situation_is_still_said_uncoded():
    rows = [(1, 400, 'A', '5', 'but', 'But CA'), (1, 300, 'B', '4', 'but', 'But')]
    said = []
    merge_csv_files([(f'{NAMES[T]}.csv', _text([x for x in rows if x[2] == T])) for T in 'AB'], aliases=ALIASES, conflicts=said)
    assert any('sans situation codée' in c for c in said)
