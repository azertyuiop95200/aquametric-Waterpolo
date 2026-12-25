"""P1-1405 : séance de tirs au but où une équipe n'a AUCUN tir codé : elle était affichée « 0/0 » (zéro tir tenté,
impossible : les équipes tirent en alternance) -> « 0/– » et une note le dit. Séance codée alors que le score du match
n'est pas à égalité : l'en-tête affirmait « vainqueur : … » (la cohérence signalait déjà la contradiction) -> vainqueur
non affirmé, ni dans l'en-tête ni dans le tableur."""
import re

from analytics.cli import generate_report
from analytics.events import shootout_summary
from analytics.stats_export import _shootout_rows

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
TIED = ['1,7:00,A,5,tir,but,,,,,,', '2,6:00,B,4,tir,but,,,,,,']
NOT_TIED = TIED + ['3,5:00,A,6,tir,but,,,,,,']


def _report(match, shots):
    rows = match + [f'5,0:00,{t},{i + 2},tir,{iss},tirs_au_but,,,,,' for i, (t, iss) in enumerate(shots)]
    html, errors = generate_report(HEAD + '\n'.join(rows) + '\n', team_names=('Lyon', 'Nice'))
    assert not errors
    return re.search(r'<p class="sub" id="tirsAuBut"[^>]*>(.*?)</p>', html, re.S).group(1), html


def test_team_without_any_coded_shot_is_unknown_not_zero():
    so = shootout_summary([dict(equipe='A', issue='but', joueur='4')])
    assert so['tirs_mesures'] == {'A': False, 'B': False}
    banner, _ = _report(TIED, [('A', 'but')])
    assert '0/0' not in banner and '1/– – 0/–' in banner
    assert 'Aucun tir de la séance codé pour Nice' in banner


def test_team_without_shots_but_misses_coded_for_the_other():
    banner, _ = _report(TIED, [('A', 'but'), ('A', 'arret'), ('A', 'but')])
    assert '2/3 – 0/–' in banner and 'vainqueur : Lyon' not in banner


def test_shootout_with_untied_match_score_names_no_winner():
    shots = [('A', 'but'), ('B', 'arret'), ('A', 'but'), ('B', 'arret'), ('A', 'but'), ('B', 'arret')]
    banner, html = _report(NOT_TIED, shots)
    assert 'vainqueur : Lyon' not in banner
    assert 'Lyon devant, vainqueur non affirmé : le score codé du match est 2–1' in banner
    assert "pas d'égalité" in html


def test_tied_match_keeps_winner_and_export():
    shots = [('A', 'but'), ('B', 'arret'), ('A', 'but'), ('B', 'arret'), ('A', 'but'), ('B', 'arret')]
    banner, _ = _report(TIED, shots)
    assert 'vainqueur : Lyon' in banner


def test_export_winner_blank_when_match_not_tied():
    so = shootout_summary([dict(equipe='A', issue='but'), dict(equipe='B', issue='arret')] * 3)
    S = {'tirs_au_but': so, 'equipes': {'A': {'buts': 2}, 'B': {'buts': 1}}}
    assert _shootout_rows(S)[2] == ['Tirs au but : vainqueur', '', '']
    S['equipes']['B']['buts'] = 2
    assert _shootout_rows(S)[2] == ['Tirs au but : vainqueur', 'oui', 'non']
