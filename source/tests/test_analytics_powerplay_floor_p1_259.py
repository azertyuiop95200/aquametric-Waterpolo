"""P1-259 : occasions de supériorité relevées au nombre de buts (exclusions adverses non codées).

Avant, 2 buts en supériorité pour 1 exclusion codée donnaient « 2/2 · 100 % » : le dénominateur relevé est un
plancher, le pourcentage réel est inconnu (≤ 100 %). Le rapport affiche « 2/≥2 · % non mesuré »."""
from analytics.cli import generate_report
from tests.test_analytics_powerplay import CSV


def test_report_tiles_and_key_points():
    html, err = generate_report(CSV, team_names=('Nice', 'Lille'))
    assert not err
    assert '2/≥2 · % non mesuré (exclusions non codées)' in html  # supériorité Lille + infériorité Nice (0/≥2)
    assert '0/≥2 · % non mesuré' in html
    assert '2/2 · 100 %' not in html
    assert '2 supériorités sur au moins 2 (exclusions non toutes codées, % non mesuré)' in html
    assert '0/1 supériorités (0 %)' in html  # Nice : 1 exclusion codée, aucun but -> mesuré


def test_complete_coding_unchanged():
    csv = CSV + "1,3:00,A,3,exclusion,,\n"  # 2e exclusion de A codée : 2 buts / 2 occasions mesurés
    html, _ = generate_report(csv, team_names=('Nice', 'Lille'))
    assert '2/2 · 100 %' in html and '% non mesuré' not in html


def test_period_table_marks_floor_p1_260():
    """P1-260 : la ligne de période du tableau « Dynamique par période » porte aussi le plancher (« 2/≥2 »)."""
    from analytics.events import compute, load_events
    rows, _ = load_events(CSV)
    S = compute(rows)
    assert S['equipes']['B']['par_periode'][1]['sup_occasions_plancher'] is True
    assert S['equipes']['A']['par_periode'][1]['sup_occasions_plancher'] is False
    html, _ = generate_report(CSV, team_names=('Nice', 'Lille'))
    assert '<td>2/≥2</td>' in html and '<td>0/1</td>' in html


def test_csv_exports_mark_floor_p1_261():
    """P1-261 : exports CSV (équipes et périodes) : occasions plancher écrites « ≥2 », jamais « 2 » comme un compte exact."""
    import csv as _csv
    import io
    from analytics.events import compute, load_events
    from analytics.stats_export import periods_csv, teams_csv
    rows, _ = load_events(CSV)
    S = compute(rows)
    S['noms'] = {'A': 'Nice', 'B': 'Lille'}
    teams = {r[0]: r[1:] for r in _csv.reader(io.StringIO(teams_csv(S)))}
    assert teams['Supériorités (occasions)'] == ['1', '≥2']
    assert teams['Infériorités (occasions)'] == ['≥2', '1']
    assert teams['Supériorité %'][1] == ''
    per = list(_csv.reader(io.StringIO(periods_csv(S))))
    col = per[0].index('sup_occasions')
    lille = [r for r in per[1:] if r[0] == 'Lille' and r[1] == '1'][0]
    nice = [r for r in per[1:] if r[0] == 'Nice' and r[1] == '1'][0]
    assert lille[col] == '≥2' and nice[col] == '1'


def test_coverage_marks_floor_partial_p1_262():
    """P1-262 : occasions de supériorité plancher -> famille « Supériorité… » « Partiel » (exclusions à compléter)."""
    from analytics import advanced
    from analytics.events import load_events
    rows, _ = load_events(CSV)
    fam = {r['famille']: r for r in advanced.coverage(rows)}['Supériorité, infériorité, transitions']
    assert fam['statut'] == 'Partiel' and 'exclusions adverses' in fam['prerequis']
    rows2, _ = load_events(CSV + "1,3:00,A,3,exclusion,,\n")
    fam2 = {r['famille']: r for r in advanced.coverage(rows2)}['Supériorité, infériorité, transitions']
    assert 'exclusions adverses' not in fam2['prerequis']
