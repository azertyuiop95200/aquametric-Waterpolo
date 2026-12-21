"""P1-965 / P1-966 / P2-967 : les chiffres de la PAGE du rapport, comparés à un comptage indépendant et aux exports, sur des matchs tirés au hasard."""
import csv
import html as html_
import io
import random
import re
from collections import Counter

import pytest

from analytics import events as ev
from analytics import stats_export
from analytics.cli import generate_report
from analytics.rounding import fixed

COLS = 'periode chrono equipe joueur type issue situation x y joueur2 video_s note gardienne'.split()
NAMES = {'A': 'Granville', 'B': 'Cherbourg'}


def _match(seed):
    r, out = random.Random(seed), []

    def add(p, t, team, cap, kind, issue='', situation='', x='', y='', second='', keeper=''):
        out.append(dict(zip(COLS, [p, t, team, cap, kind, issue, situation, x, y, second, '', '', keeper])))

    def cap():
        return str(r.randint(2, 13))
    for p in range(1, 5):
        t, team = 478, r.choice('AB')
        while t > 6:
            opp, end, who = 'AB'[team == 'A'], max(t - r.randint(8, 28), 1), cap()
            situation, what = r.choice(['jeu_place'] * 4 + ['contre_attaque']), r.choices(['tir', 'perte', 'excl'], [10, 4, 3])[0]
            for _ in range(r.randint(0, 2)):
                a, b = r.sample(range(2, 14), 2)
                add(p, r.randint(end, t), team, str(a), 'passe', r.choice(['reussie', 'reussie', 'ratee']), second=str(b))
            if what == 'perte':
                add(p, t, team, '', 'possession', 'perte', situation)
                add(p, end, team, who, 'perte')
                add(p, end, opp, cap(), 'interception')
            else:
                if what == 'excl':
                    add(p, t, team, '', 'possession', 'exclusion_obtenue', situation)
                    add(p, end, opp, cap(), 'exclusion', second=who)
                    t, end, situation = end, max(end - r.randint(3, 18), 1), 'superiorite'
                issue = r.choices(['but', 'arret', 'hors_cadre', 'contre', 'poteau'], [5, 5, 3, 2, 1])[0]
                add(p, t, team, '', 'possession', 'but' if issue == 'but' else 'tir_rate', situation)
                add(p, end, team, who, 'tir', issue, situation, round(r.uniform(2, 9), 1), round(r.uniform(3, 17), 1), keeper='1' if issue in ('but', 'arret') else '')
            if r.random() < .3:
                add(p, r.randint(end, t), opp, cap(), 'faute')
            t, team = end - r.randint(1, 2), opp
    return sorted(out, key=lambda e: (e['periode'], -e['chrono']))


def _csv(rows):
    return ';'.join(COLS) + '\n' + ''.join(';'.join(f'{e[c] // 60}:{e[c] % 60:02d}' if c == 'chrono' else str(e[c]) for c in COLS) + '\n' for e in rows)


def _lines(rows, names=NAMES):
    page, errors = generate_report(_csv(rows), team_names=(names['A'], names['B']))
    assert errors == []
    page = re.sub(r'<(style|script|svg).*?</\1>', '', page, flags=re.S)
    page = re.sub(r'</(tr|p|h\d|div)>', '\n', re.sub(r'</t[dh]>', ' | ', page))
    return [' '.join(x.split()) for x in html_.unescape(re.sub(r'<[^>]+>', '', page)).splitlines() if x.strip()]


def _pct(a, b):
    return f'{int(100 * a / b + .5)} %' if b else '–'


@pytest.mark.parametrize('seed', range(6))
def test_page_numbers_equal_an_independent_count_and_the_exports(seed):
    rows = _match(seed)
    lines = _lines(rows)
    other = {'A': 'B', 'B': 'A'}

    def n(team, kind, issues=None, period=None, cap=None, situation=None):
        return sum(e['equipe'] == team and e['type'] == kind and (issues is None or e['issue'] in issues) and period in (None, e['periode'])
                   and cap in (None, e['joueur']) and situation in (None, e['situation']) for e in rows)
    # Comparatif : valeur A, libellé, valeur B sur trois lignes.
    start = next(i for i, x in enumerate(lines) if x.startswith('Comparatif des équipes'))
    compared = {lines[i]: (lines[i - 1], lines[i + 1]) for i in range(start + 1, start + 60)}
    want = {'Buts': lambda T: n(T, 'tir', ['but']), 'Tirs': lambda T: n(T, 'tir'), 'Possessions': lambda T: n(T, 'possession'),
            'Réussite au tir %': lambda T: _pct(n(T, 'tir', ['but']), n(T, 'tir')), 'Exclusions obtenues': lambda T: n(other[T], 'exclusion'),
            'Pertes de balle': lambda T: n(T, 'perte'), 'Interceptions': lambda T: n(T, 'interception'), 'Contres': lambda T: n(other[T], 'tir', ['contre']),
            'Arrêts gardienne': lambda T: n(other[T], 'tir', ['arret']),
            'Supériorité %': lambda T: _pct(n(T, 'tir', ['but'], situation='superiorite'), n(T, 'possession', situation='superiorite'))}
    for label, count in want.items():
        assert compared[label] == (str(count('A')), str(count('B'))), label
    # Dynamique par période, équipe A puis équipe B.
    table = [[c.strip() for c in x.split('|')] for x in lines if re.match(r'P[1-4] \|', x) and x.count('|') == 10]
    assert len(table) == 8
    for row, (team, p) in zip(table, [(T, p) for T in 'AB' for p in range(1, 5)]):
        goals, shots, conceded, saves = n(team, 'tir', ['but'], p), n(team, 'tir', None, p), n(other[team], 'tir', ['but'], p), n(other[team], 'tir', ['arret'], p)
        assert row[:7] == [f'P{p}', *map(str, (goals, conceded, shots)), _pct(goals, shots), str(n(team, 'possession', None, p)), str(n(other[team], 'exclusion', None, p))]
        assert row[8:10] == [str(n(team, 'perte', None, p)), f'{saves}/{saves + conceded}']
    # Joueuses : page = comptage = export.
    stats = ev.compute(ev.load_events(_csv(rows))[0], None, NAMES)
    export = {(r['equipe'], r['joueuse']): r for r in csv.DictReader(io.StringIO(stats_export.players_csv(stats)))}
    players = {x.split(' | ')[0]: [c.strip() for c in x.split('|')] for x in lines if re.match(r'(Granville|Cherbourg) #\d+ \|', x) and x.count('|') == 19}
    seen = {(e['equipe'], e['joueur']) for e in rows if e['joueur']}
    assert len(export) == len(players) >= len(seen)
    for team, cap in seen:
        row, out = players[f'{NAMES[team]} #{cap}'], export[NAMES[team], cap]
        counts = {2: ('buts', n(team, 'tir', ['but'], cap=cap)), 3: ('tirs', n(team, 'tir', cap=cap)), 7: ('exclusions_commises', n(team, 'exclusion', cap=cap)),
                  9: ('interceptions', n(team, 'interception', cap=cap)), 10: ('pertes', n(team, 'perte', cap=cap)), 13: ('passes', n(team, 'passe', cap=cap)),
                  16: ('fautes_ordinaires', n(team, 'faute', cap=cap))}
        for column, (key, count) in counts.items():
            assert row[column] == out[key] == str(count), (team, cap, key)


def test_the_report_does_not_depend_on_which_team_is_entered_first():
    rows = _match(3)
    swapped = [dict(e, equipe='AB'[e['equipe'] == 'A']) for e in rows]

    def players(lines):
        return Counter(x for x in lines if re.match(r'(Granville|Cherbourg) #\d+ \|', x))
    assert players(_lines(rows)) == players(_lines(swapped, {'A': 'Cherbourg', 'B': 'Granville'}))


def test_goals_per_possession_keeps_two_decimals_in_the_export():
    text = 'periode;chrono;equipe;joueur;type;issue\n' + ''.join(f'1;{7 - i // 6}:{59 - 9 * (i % 6):02d};A;;possession;{"but" if i < 6 else "perte"}\n' for i in range(40))
    text += ''.join(f'1;7:{50 - 9 * i:02d};A;5;tir;but\n' for i in range(5)) + '1;6:55;A;5;tir;but\n'
    stats = ev.compute(ev.load_events(text)[0], None, NAMES)
    rows = {r['indicateur']: r for r in csv.DictReader(io.StringIO(stats_export.teams_csv(stats)))}
    assert rows['Possessions']['Granville'] == '40' and rows['Buts / possession']['Granville'] == '0.15'  # avant : 0.1
    assert [fixed(.125, 2), fixed(.15), fixed(.25), fixed(-1.25), fixed(2, 1)] == ['0.13', '0.2', '0.3', '-1.3', '2.0']


def _timeouts(first, second):
    text = 'periode;chrono;equipe;joueur;type;issue\n' + first + second
    return ev.after_timeouts(ev.load_events(text)[0])['A']


def test_a_shot_written_before_the_timeout_at_the_same_time_does_not_follow_it():
    shot, timeout = '1;5:00;A;5;tir;arret\n', '1;5:00;A;;temps_mort;\n'
    assert _timeouts(shot, timeout)['suivis_tir'] == 0
    assert _timeouts(timeout, shot)['suivis_tir'] == 1


def test_a_tied_passing_hub_names_the_players():
    text = 'periode;chrono;equipe;joueur;type;issue;joueur2\n1;7:00;A;4;passe;reussie;7\n1;6:50;A;7;passe;reussie;4\n1;6:40;B;2;passe;ratee;3\n'
    page = generate_report(text, team_names=('Granville', 'Cherbourg'))[0]
    assert 'Plaque tournante : égalité entre #4 et #7' in page
