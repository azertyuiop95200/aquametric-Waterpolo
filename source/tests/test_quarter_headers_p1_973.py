"""P1-973 / P1-974 : en-têtes de feuilles par joueuse écrits autrement (« Q1 Buts », « Buts 1er quart », « Q1 B ; Q1 T », quarts au-dessus, mi-temps, fractions),
et feuille à une colonne par match refusée."""
import random

import pytest

from analytics import box_score, bundle
from analytics.app_bridge import team_aliases
from analytics.quarter_columns import tidy

ALIASES = team_aliases('Granville', 'Cherbourg')


def _rows(text, name='m.csv', expected_errors=0):
    files = bundle.prepare([(name, text.encode())], ALIASES, [])
    ignored = []
    rows, errors = box_score.parse_files([(n, raw.decode()) for n, raw in files], ALIASES, ignored=ignored)
    assert len(errors) == expected_errors and ignored == [], (errors, ignored)
    return {(r['equipe'], r['joueur']): {k: v for k, v in r.items() if k in box_score.STATS} for r in rows} if not errors else errors


def _data(seed):
    r = random.Random(seed)
    out = {}
    for team in ('Granville', 'Cherbourg'):
        for cap in r.sample(range(1, 14), 6):
            shots = [r.randint(0, 4) for _ in range(4)]
            out[team, cap] = [(r.randint(0, n), n) for n in shots]
    return out


@pytest.mark.parametrize('seed', range(8))
def test_same_sheet_in_every_header_style(seed):
    data = _data(seed)

    def sheet(head, cells, title=''):
        return title + 'Équipe;Bonnet;' + head + '\n' + ''.join(f'{t};{c};' + ';'.join(cells(q)) + '\n' for (t, c), q in data.items())
    goals = {('AB'[t == 'Cherbourg'], str(c)): {'buts': sum(b for b, _ in q)} for (t, c), q in data.items()}
    both = {k: {**v, 'tirs': sum(n for _, n in q)} for (k, v), q in zip(goals.items(), data.values())}

    def g(q):
        return [str(b) for b, _ in q]
    for head in ('Q1 Buts;Q2 Buts;Q3 Buts;Q4 Buts', 'Buts 1er quart;Buts 2e quart;Buts 3e quart;Buts 4e quart', 'Buts (Q1);Buts (Q2);Buts (Q3);Buts (Q4)',
                 '1er quart - buts;2e quart - buts;3e quart - buts;4e quart - buts', 'Buts P1;Buts P2;Buts P3;Buts P4'):
        assert _rows(sheet(head, g)) == goals, head
    for head in ('Buts MT1;Buts MT2', 'Buts 1re mi-temps;Buts 2e mi-temps', 'MT1 Buts;MT2 Buts'):
        assert _rows(sheet(head, lambda q: [str(q[0][0] + q[1][0]), str(q[2][0] + q[3][0])])) == goals, head
    assert _rows(sheet('MT1;MT2', lambda q: [str(q[0][0] + q[1][0]), str(q[2][0] + q[3][0])]), 'buts.csv') == goals

    def pairs(q):
        return [str(x) for pair in q for x in pair]
    assert _rows(sheet('Q1 B;Q1 T;Q2 B;Q2 T;Q3 B;Q3 T;Q4 B;Q4 T', pairs)) == both
    assert _rows(sheet('B;T;B;T;B;T;B;T', pairs, ';;Q1;;Q2;;Q3;;Q4;\n')) == both
    assert _rows(sheet('Q1;Q2;Q3;Q4;Q1;Q2;Q3;Q4', lambda q: g(q) + [str(n) for _, n in q], ';;Buts;;;;Tirs;;;\n')) == both
    assert _rows(sheet('Q1;Q2;Q3;Q4', lambda q: [f'{b}/{n}' for b, n in q], 'Buts/Tirs\n')) == both
    assert _rows(sheet('Buts/Tirs Q1;Buts/Tirs Q2;Buts/Tirs Q3;Buts/Tirs Q4', lambda q: [f'{b}/{n}' for b, n in q])) == both


def test_fraction_columns():
    text = 'Équipe;Bonnet;Buts;Arrêts/Tirs;Passes réussies/tentées;Duels gagnés/joués\nGranville;1;0;7/12;3/4;\nCherbourg;4;2;;4/10;0/3\n'
    assert _rows(text) == {('A', '1'): {'buts': 0, 'arrets': 7, 'passes_reussies': 3, 'passes_tot': 4}, ('B', '4'): {'buts': 2, 'passes_reussies': 4, 'passes_tot': 10, 'duels_gagnes': 0, 'duels': 3}}


def test_of_which_columns():
    assert _rows('Équipe;Bonnet;Buts;dont pen.;Tirs\nA;5;3;1;6\nB;4;2;0;5\n') == {('A', '5'): {'buts': 3, 'buts_pen': 1, 'tirs': 6}, ('B', '4'): {'buts': 2, 'buts_pen': 0, 'tirs': 5}}


@pytest.mark.parametrize('text', ['Équipe;Bonnet;Nom;Q1 B;Q2 B\nA;5;Ana;1;2\n', 'Quart;Chrono;Équipe;Bonnet;Action\n1;7:30;A;5;But\n', 'Équipe;Bonnet;Buts;Tirs\nA;5;1;2\n',
                                  'Équipe;Bonnet;Buts;Passes réussies/tentées\nA;5;1;7/4\n', 'Équipe;Bonnet;Buts;Fautes perso P1;Fautes perso P2\nA;5;1;1;0\n',
                                  'Équipe;Bonnet;Buts Q1;Q1 Buts\nA;5;1;1\n'])
def test_other_sheets_are_left_alone(text):
    assert tidy(text) == text


def test_one_column_per_match_is_refused():
    text = 'Équipe;Bonnet;Nom;J1;J2;J3;Total\nGranville;5;Ana;1;0;2;3\nCherbourg;4;Zoe;1;1;0;2\n'
    rows, errors = box_score.parse_files([(n, raw.decode()) for n, raw in bundle.prepare([('buts.csv', text.encode())], ALIASES, [])], ALIASES)
    assert rows == [] and 'une colonne par match' in errors[0]
