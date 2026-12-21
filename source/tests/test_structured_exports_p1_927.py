"""P1-927 : exports JSON / XML rangés (équipes > joueuses, quarts > actions, score par quart, JSON ligne à ligne)."""
import json

import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.structured import convert, flatten_unread
from analytics.team_sheet import read_team_sheet

ALIASES = team_aliases('Granville', 'Cherbourg')
ANA, LEA = {'number': 5, 'name': 'Ana', 'goals': 3, 'shots': 5}, {'number': 4, 'name': 'Léa', 'goals': 1, 'shots': 4}


def _flat(doc, name='s.json'):
    raw = (doc if isinstance(doc, str) else json.dumps(doc, ensure_ascii=False)).encode()
    return flatten_unread([(name, raw)], ALIASES)[0][1].decode()


@pytest.mark.parametrize('doc', [
    [{'team': 'Granville', **ANA}, {'team': 'Cherbourg', **LEA}],
    {'home': {'name': 'Granville', 'players': [ANA]}, 'away': {'name': 'Cherbourg', 'players': [LEA]}},
    {'teams': [{'name': 'Granville', 'goals': 3, 'players': [ANA]}, {'name': 'Cherbourg', 'players': [LEA]}]},
    {'Granville': [ANA], 'Cherbourg': [LEA]},
    {'match': {'homeTeam': {'name': 'Granville', 'players': [{'capNumber': 5, 'firstName': 'Ana', 'stats': {'goals': 3, 'shots': 5}}]},
               'awayTeam': {'name': 'Cherbourg', 'players': [{'player': {'number': 4, 'name': 'Léa'}, 'stats': {'goals': 1, 'shots': 4}}]}}},
    '<m><team name="Granville"><player number="5" name="Ana" goals="3" shots="5"/></team><team name="Cherbourg"><player number="4" name="Léa" '
    'goals="1" shots="4"/></team></m>'])
def test_totals_by_player(doc):
    rows, errors = box_score.parse_files([('s', _flat(doc, 's.xml' if isinstance(doc, str) else 's.json'))], ALIASES)
    assert not errors and [(r['equipe'], r['joueur'], r['nom'], r['buts'], r['tirs']) for r in rows] == [('A', '5', 'Ana', 3, 5), ('B', '4', 'Léa', 1, 4)]


GOAL, FOUL = {'clock': '7:30', 'player': 5, 'type': 'goal'}, {'clock': '7:00', 'player': 4, 'type': 'exclusion'}


@pytest.mark.parametrize('doc', [
    {'periods': [{'number': 1, 'events': [{'team': 'Granville', **GOAL}, {'team': 'Cherbourg', **FOUL}]}, {'number': 2, 'events': []}]},
    {'Granville': [{'quarter': 1, **GOAL}], 'Cherbourg': [{'quarter': 1, **FOUL}]},
    '\n'.join(json.dumps({'period': 1, 'team': t, **e}) for t, e in (('Granville', GOAL), ('Cherbourg', FOUL))),
    '<m><event period="1" clock="7:30" team="Granville" player="5" type="goal"/><event period="1" clock="7:00" team="Cherbourg" player="4" type="exclusion"/></m>',
    '<m><period number="1"><event><clock>7:30</clock><team>Granville</team><player>5</player><type>goal</type></event><event><clock>7:00</clock>'
    '<team>Cherbourg</team><player>4</player><type>exclusion</type></event></period></m>'])
def test_actions(doc):
    rows = merge_csv_files([('s.json', _flat(doc, 's.xml' if str(doc).startswith('<') else 's.json'))], aliases=ALIASES)[1]
    assert [(r['periode'], r['chrono'], r['equipe'], r['joueur'], r['type'], r['issue']) for r in rows] == [
        (1, 450.0, 'A', '5', 'tir', 'but'), (1, 420.0, 'B', '4', 'exclusion', '')]


def test_team_totals_and_score_by_quarter():
    sheet = read_team_sheet(_flat({'Granville': {'goals': 10, 'shots': 25}, 'Cherbourg': {'goals': 6, 'shots': 22}}), ALIASES)
    assert (sheet['A'], sheet['B']) == ({'buts': 10, 'tirs': 25}, {'buts': 6, 'tirs': 22})
    doc = {'home': 'Granville', 'away': 'Cherbourg', 'quarters': [{'home': a, 'away': b} for a, b in ((2, 1), (3, 1), (1, 2), (4, 2))]}
    sheet = read_team_sheet(_flat(doc), ALIASES)
    assert (sheet['A']['buts'], sheet['B']['buts'], sheet['periodes'][4]) == (10, 6, {'A': 4, 'B': 2})


def test_files_already_read_and_unsafe_files_are_left_alone():
    fine = json.dumps([{'period': 1, 'team': 'Granville', **GOAL}]).encode()
    assert flatten_unread([('s.json', fine), ('s.csv', b'{x')], ALIASES) == [('s.json', fine), ('s.csv', b'{x')]
    bomb = b'<!DOCTYPE m [<!ENTITY a "aa">]><m><player number="5" goals="3" shots="5"/></m>'
    for raw in (bomb, b'{"a": ', b'[' * 5000, b'<html><body>x</body></html>', b'{"a": 1}'):
        assert convert(raw, ALIASES) is None
