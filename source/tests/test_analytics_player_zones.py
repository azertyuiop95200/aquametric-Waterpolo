"""P2-38 : tirs localisés par joueuse et par zone."""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.pool import Pool

HEAD = 'periode,chrono,equipe,joueur,type,issue,x,y\n'
BODY = '1,7:00,A,4,tir,but,1.5,10\n1,6:00,A,4,tir,arret,1.6,10\n1,5:00,A,4,tir,arret,,\n1,4:00,A,,tir,but,1.5,10\n'


def test_zones_count_only_located_shots_with_shooter():
    rows, errors = ev.load_events(HEAD + BODY)
    assert not errors, errors
    d = ev.compute(rows)['tirs_joueuse_zone']
    zone = Pool().shot_zone(1.5, 10, 'gauche')
    assert d == {('A', '4'): {zone: dict(tirs=2, buts=1)}}


def test_report_table_and_absence():
    html, _ = generate_report(HEAD + BODY)
    assert 'id="tirsJoueuseZone"' in html and '1/2' in html.split('id="tirsJoueuseZone"')[1].split('</table>')[0]
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but,,\n')
    assert 'id="tirsJoueuseZone"' not in html


def test_goalkeeper_saves_by_situation():
    """P2-39 : arrêts / tirs cadrés subis par gardienne et par situation."""
    body = ('periode,chrono,equipe,joueur,type,issue,situation,gardienne\n'
            '1,7:00,A,4,tir,but,superiorite,1\n1,6:00,A,5,tir,arret,superiorite,1\n1,5:00,A,5,tir,arret,,1\n'
            '1,4:00,A,5,tir,hors_cadre,,1\n')
    rows, errors = ev.load_events(body)
    assert not errors, errors
    g = ev.compute(rows)['gardiennes_situation'][('B', '1')]
    assert g == {'superiorite': dict(cadres=2, arrets=1), 'jeu_place': dict(cadres=1, arrets=1)}
    html, _ = generate_report(body)
    part = html.split('id="gardiennes"')[1].split('</table>')[0]
    assert 'Jeu placé (6c6) 1/1 · Supériorité (6c5) 1/2' in part
