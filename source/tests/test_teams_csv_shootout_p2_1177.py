"""P2-1177 : le tableur des équipes ne disait rien de la séance de tirs au but (match nul 4–4 sans vainqueur exporté).
Lignes ajoutées en fin de tableau seulement quand une séance est codée ; jamais de vainqueur non acquis (P1-1176) ni de
tirs tentés inventés quand seuls les buts sont codés (P1-258)."""
import csv
import io

from analytics import events as ev
from analytics.stats_export import teams_csv

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
MATCH = ['1,7:00,A,5,tir,but,,,,,,', '2,6:00,B,4,tir,but,,,,,,']


def _rows(shots):
    lines = MATCH + [f'5,0:00,{t},{i + 2},tir,{iss},tirs_au_but,,,,,' for i, (t, iss) in enumerate(shots)]
    rows, errors = ev.load_events(HEAD + '\n'.join(lines) + '\n')
    assert not errors
    S = ev.compute(rows, None, {'A': 'Lyon', 'B': 'Nice'})
    return {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(S)))}


def _alt(a, b):
    return [x for pair in zip([('A', i) for i in a], [('B', i) for i in b]) for x in pair]


def test_decided_shootout_is_exported():
    t = _rows(_alt(['but', 'but', 'but', 'arret'], ['but', 'arret', 'arret', 'arret']))
    assert t['Buts'] == ['1', '1']
    assert t['Tirs au but : buts'] == ['3', '1']
    assert t['Tirs au but : tirs'] == ['4', '4']
    assert t['Tirs au but : vainqueur'] == ['oui', 'non']


def test_undecided_shootout_has_no_winner():
    t = _rows(_alt(['but', 'arret', 'but', 'but'], ['but', 'but', 'poteau', 'arret']))
    assert t['Tirs au but : buts'] == ['3', '2']
    assert t['Tirs au but : vainqueur'] == ['', '']


def test_goals_only_shootout_leaves_attempts_empty():
    t = _rows([('A', 'but'), ('B', 'but'), ('A', 'but')])
    assert t['Tirs au but : buts'] == ['2', '1']
    assert t['Tirs au but : tirs'] == ['', '']
    assert t['Tirs au but : vainqueur'] == ['oui', 'non']


def test_no_shootout_no_rows():
    rows, _ = ev.load_events(HEAD + '\n'.join(MATCH) + '\n')
    text = teams_csv(ev.compute(rows, None, {'A': 'Lyon', 'B': 'Nice'}))
    assert 'Tirs au but' not in text
