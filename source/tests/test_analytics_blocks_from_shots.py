"""P1-46 : contres d'équipe = max(lignes « contre », tirs adverses d'issue « contre »), jamais la somme ni 0."""
import csv
import io
import re

from analytics import events as ev
from analytics import report, stats_export

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _S(body):
    rows, err = ev.load_events(HEAD + body)
    assert not err, err
    return ev.compute(rows)


def _row(html, label):
    m = re.search(r'<tr><td>' + re.escape(label) + r'</td><td>(.*?)</td><td>(.*?)</td></tr>', html)
    assert m, label
    return m.groups()


def _teams(S):
    return {r[0]: r[1:] for r in csv.reader(io.StringIO(stats_export.teams_csv(S)))}


def test_blocked_shots_without_block_lines_count_for_defending_team():
    S = _S('1,7:00,A,4,tir,contre,,,,,,\n1,6:00,A,5,tir,contre,,,,,,\n1,5:00,B,2,tir,but,,,,,,\n')
    assert S['equipes']['B']['contres'] == 2 and S['equipes']['A']['contres'] == 0
    assert S['contres_mesures'] is True
    html = report.build(S)
    assert _row(html, 'Contres') == ('0', '2')
    assert 'Contres (non codé)' not in html
    assert _teams(S)['Contres'] == ['0', '2']


def test_same_block_coded_twice_is_not_double_counted():
    S = _S('1,7:00,A,4,tir,contre,,,,,,\n1,7:00,B,3,contre,,,,,,,\n')
    B = S['equipes']['B']
    assert (B['contres'], B['contres_lignes'], B['contres_tirs']) == (1, 1, 1)
    assert B['discipline']['actions_defensives'] == 1
    S2 = _S('1,7:00,A,4,tir,contre,,,,,,\n1,6:00,A,4,tir,contre,,,,,,\n1,7:00,B,3,contre,,,,,,,\n')
    assert S2['equipes']['B']['contres'] == 2 and S2['equipes']['B']['discipline']['actions_defensives'] == 2


def test_no_block_anywhere_stays_not_coded():
    S = _S('1,7:00,A,4,tir,but,,,,,,\n')
    assert S['contres_mesures'] is False
    html = report.build(S)
    assert _row(html, 'Contres') == ('–', '–')
    assert _teams(S)['Contres'] == ['', '']


def test_defensive_actions_shown_when_blocks_come_only_from_shots():
    """P2-60 : contres mesurés par les seuls tirs d'issue « contre » → « Actions défensives » affiche le total (avant : « – »),
    comme quand des lignes « contre » sont codées ; rien de défensif codé → toujours « – »."""
    S = _S('1,7:00,A,4,tir,contre,,,,,,\n1,6:00,A,5,tir,contre,,,,,,\n1,5:00,B,2,tir,but,,,,,,\n')
    html = report.build(S)
    assert _row(html, 'Actions défensives (interc. + contres + duels gagnés)') == ('0 (hors interceptions, duels : non codés)',
                                                                                   '2 (hors interceptions, duels : non codés)')  # P1-160
    html2 = report.build(_S('1,7:00,A,4,tir,but,,,,,,\n'))
    assert _row(html2, 'Actions défensives (interc. + contres + duels gagnés)') == ('–', '–')
