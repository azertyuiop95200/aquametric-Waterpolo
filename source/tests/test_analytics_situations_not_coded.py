"""P1-41 : supériorité / infériorité sans exclusion ni situation codée = « – » (non mesuré), jamais « 0/0 »."""
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _row(html, label):
    m = re.search(r'<tr><td>' + re.escape(label) + r'</td><td>(.*?)</td><td>(.*?)</td></tr>', html)
    assert m, label
    return m.groups()


def test_no_situation_no_exclusion_shows_dash():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but,\n1,6:00,B,2,tir,arret,\n')
    assert 'supériorité</div><div class="v">–</div>' in html
    assert 'infériorité défendue</div><div class="v">–</div>' in html
    assert 'supériorité</div><div class="v">0/0' not in html
    assert _row(html, 'Buts encaissés en infériorité') == ('–', '–')
    assert 'Supériorité % (non codé)' in html
    assert 'id="situationsNonCodees"' in html


def test_coded_exclusions_make_superiority_measured():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but,\n1,6:00,B,2,exclusion,,\n')
    assert 'supériorité</div><div class="v">0/1' in html
    assert _row(html, 'Buts encaissés en infériorité') == ('0', '0')
    assert 'Supériorité % (non codé)' not in html
    assert 'id="situationsNonCodees"' not in html


def test_coded_power_play_goal_makes_superiority_measured():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but,superiorite\n')
    assert 'supériorité</div><div class="v">1/1' in html
    assert _row(html, 'Buts encaissés en infériorité') == ('0', '1')


def test_stats_export_leaves_uncoded_situations_empty():
    import csv
    import io
    from analytics.events import compute, load_events
    from analytics.stats_export import teams_csv
    rows, err = load_events(HEAD + '1,7:00,A,4,tir,but,\n')
    assert not err
    t = {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(compute(rows))))}
    assert t['Supériorités (occasions)'] == ['', ''] and t['Buts encaissés en infériorité'] == ['', '']
    rows, _ = load_events(HEAD + '1,7:00,A,4,tir,but,\n1,6:00,B,2,exclusion,,\n')
    t = {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(compute(rows))))}
    assert t['Supériorités (occasions)'] == ['1', '0']


def test_coverage_family_follows_situations_codees():
    # P1-44 : exclusions codées sans colonne situation -> supériorité mesurée (P1-41) ET famille « Mesuré ».
    from analytics.advanced import coverage
    from analytics import events as ev
    head = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
    rows, err = ev.load_events(head + '1,7:00,A,5,exclusion,,,,,,,\n1,6:50,B,3,tir,but,,,,,,\n')
    assert not err
    S = ev.compute(rows)
    fam = {r['famille']: r['statut'] for r in coverage(rows)}
    assert S['situations_codees'] is True
    assert fam['Supériorité, infériorité, transitions'] == 'Mesuré'
    rows2, _ = ev.load_events(head + '1,6:50,B,3,tir,but,,,,,,\n')
    assert ev.compute(rows2)['situations_codees'] is False
    assert {r['famille']: r['statut'] for r in coverage(rows2)}['Supériorité, infériorité, transitions'] == 'Non mesuré'
