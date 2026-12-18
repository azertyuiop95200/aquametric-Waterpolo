"""P2-661 : perte de balle par dépassement des 30 s, quelle que soit l'écriture (« Turnover - 30s », « Perte (30 s) »,
« Pérdida - 30 segundos », « Shot clock violation », « 30 sec violation ») = perte d'issue fin_30s. Avant : fin_30s pour
« Turnover (30s) », note « raison : 30 s » pour « Perte (30 s) », raison PERDUE pour « Turnover - 30s ». Le rapport
détaille ces pertes sous « Pertes de balle » (comprises dedans)."""
import re

from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events
from analytics.report import build

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    conflicts = []
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=conflicts)
    return rows, errors, conflicts


def test_all_shot_clock_spellings_read_as_fin_30s():
    labels = ['Turnover - 30s', 'Turnover (30s)', 'Turnover 30s', 'Turnover - 30 sec', 'Perte (30 s)', 'Perte - 30 s',
              'Perte (30 secondes)', 'Pérdida - 30 segundos', 'Shot clock violation', '30 secondes', '30 sec violation',
              'Turnover - Shot clock']
    body = ''.join(f'1,{7 - i // 2}:{"30" if i % 2 else "00"},A,5,{lab},,\n' for i, lab in enumerate(labels))
    rows, errors, conflicts = _merge(body)
    assert errors == []
    assert [(r['type'], r['issue'], r.get('note', '')) for r in rows] == [('perte', 'fin_30s', '')] * len(labels)
    assert not any('issue non utilisée' in c for c in conflicts)


def test_issue_column_30_s_on_turnover():
    rows, errors, _ = _merge("1,7:00,A,5,Perte,30 s,\n1,6:00,A,5,Turnover,Shot clock,\n")
    assert errors == []
    assert [(r['type'], r['issue']) for r in rows] == [('perte', 'fin_30s'), ('perte', 'fin_30s')]


def test_other_reasons_unchanged():
    rows, errors, _ = _merge("1,7:00,A,5,Turnover - Bad pass,,\n1,6:00,A,5,Perte,mauvaise passe,\n1,5:00,A,5,Turnover,,\n")
    assert errors == []
    assert [(r['issue'], r.get('note', '')) for r in rows] == [
        ('', 'raison : bad pass'), ('', 'raison : mauvaise passe'), ('', '')]


def _row(html, label):
    i = html.index('id="comparatif"')
    cmp = html[i:html.index('</section>', i)]
    div = next(d for d in cmp.split('<div class="cmp">') if f'>{label}</div>' in d)
    return re.findall(r'<span>([^<]*)</span>', div)


def test_report_details_shot_clock_turnovers():
    rows, _ = load_events(HEADER + "1,7:00,A,5,perte,fin_30s,\n1,6:00,A,6,perte,,\n1,5:00,B,4,perte,,\n"
                          "1,4:00,B,4,tir,but,\n1,3:00,A,5,tir,arret,\n")
    S = compute(rows)
    assert S['equipes']['A']['pertes'] == 2 and S['equipes']['A']['pertes_30s'] == 1
    html = build(S, events=rows)
    assert _row(html, 'Pertes de balle') == ['2', '1']
    assert _row(html, 'dont dépassements des 30 s') == ['1', '0']


def test_report_dash_for_team_without_turnover_lines():
    rows, _ = load_events(HEADER + "1,7:00,A,5,perte,fin_30s,\n1,4:00,B,4,tir,but,\n1,3:00,A,5,tir,arret,\n")
    html = build(compute(rows), events=rows)
    assert _row(html, 'dont dépassements des 30 s') == ['1', '–']


def test_no_row_without_shot_clock_turnover():
    rows, _ = load_events(HEADER + "1,7:00,A,5,perte,,\n1,4:00,B,4,tir,but,\n")
    assert 'dépassements des 30 s' not in build(compute(rows), events=rows)


def test_teams_csv_shot_clock_turnovers():
    import csv
    import io
    from analytics.stats_export import teams_csv
    rows, _ = load_events(HEADER + "1,7:00,A,5,perte,fin_30s,\n1,6:00,A,6,perte,,\n1,4:00,B,4,tir,but,\n")
    table = {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(compute(rows)).lstrip('\ufeff')))}
    label = next(k for k in table if k.startswith('dont dépassements des 30 s'))
    assert table[label] == ['1', '']
