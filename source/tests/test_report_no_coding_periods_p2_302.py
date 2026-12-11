"""P2-302 : rapport statistique sans aucun événement codé — « Dynamique par période » ne montre plus une ligne « P1 »
de tirets (période inventée : la vidéo peut ne couvrir que la Q2) mais « Aucune action codée (non mesuré) »."""
import re

from analytics import events as ev
from analytics import report


def _periods_section(html):
    return re.search(r'<section id="periodes">.*?</section>', html, re.S).group(0)


def test_no_coded_event_means_no_invented_period_row():
    S = ev.compute([], team_names={'A': 'Granville', 'B': 'Adv'})
    sec = _periods_section(report.build(S, events=[]))
    assert '<td>P1</td>' not in sec and 'P1' not in sec
    assert sec.count('Aucune action codée (non mesuré).') == 2


def test_coded_events_still_give_the_period_table():
    body = ''.join(f"2,{7 - i}:00,{'A' if i % 2 else 'B'},{3 + i % 5},tir,{'but' if i % 3 == 0 else 'arret'},egalite\n"
                   for i in range(8))
    events, errors = ev.load_events('periode,chrono,equipe,joueur,type,issue,situation\n' + body)
    assert not errors and len(events) == 8
    S = ev.compute(events, team_names={'A': 'Granville', 'B': 'Adv'})
    sec = _periods_section(report.build(S, events=events))
    assert 'Aucune action codée' not in sec and '<table>' in sec
