"""P1-313 : codage partiel sans aucun tir (passes seules, contres seuls…) -> passes décisives « – » par joueuse
(aucun but connu à attribuer, avant « 0 ») et couverture des tirs « – (aucun tir codé) » au lieu de « 0/0 »."""
import re

from analytics.cli import generate_report
from analytics.events import compute, load_events, player_stat_measured

HDR = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2\n'
PASSES = (HDR + '1,7:00,A,5,passe,reussie,,,,6\n1,6:00,B,2,passe,ratee,,,,3\n'
          '2,5:00,A,4,passe,reussie,,,,5\n3,4:00,B,3,passe,reussie,,,,2\n')
WITH_SHOT = PASSES + '3,2:00,A,4,tir,arret,jeu_place,,,\n'


def _players(html):
    i = html.index('<th>Passes déc.</th>')
    return html[i:html.index('</table>', i)]


def _row(table, label):
    i = table.index(label)
    return re.findall(r'<td[^>]*>(.*?)</td>', table[i:table.index('</tr>', i)])


def test_passes_without_shots_assists_not_measured():
    html, errors = generate_report(PASSES)
    assert not errors
    cells = _row(_players(html), 'Équipe A #5')
    assert cells[4] == '–'  # Min, Buts, Tirs, %, Passes déc.
    assert 'Tirs localisés</td><td>– (aucun tir codé)' in html
    assert 'Tirs avec tireuse identifiée</td><td>– (aucun tir codé)' in html
    q = html[html.index('id="qualite"'):]
    assert '0/0' not in q[:q.index('</section>')]


def test_passes_with_shot_assists_measured_zero():
    html, _ = generate_report(WITH_SHOT)
    assert _row(_players(html), 'Équipe A #5')[4] == '0'
    assert 'Tirs localisés</td><td>0/1' in html


def test_snapshot_flag():
    events, errs = load_events(PASSES)
    assert not errs
    S = compute(events)
    assert S['passes_dec_mesurees'] is False
    assert not player_stat_measured(S, 'A', (), assist=True)
