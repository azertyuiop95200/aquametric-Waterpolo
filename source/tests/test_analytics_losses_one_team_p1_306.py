"""P1-306 : lignes « perte » codées pour une seule équipe, sans possession codée -> l'autre affichait « 0 perte »."""
import csv
import io

from analytics.events import compute, load_events, player_stat_measured
from analytics.report import build
from analytics.stats_export import periods_csv, players_csv, teams_csv

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
CSV = HEAD + ("1,7:20,A,5,tir,but,\n1,6:00,B,4,tir,but,\n1,5:00,B,6,tir,arret,\n1,4:30,A,7,perte,,\n"
              "1,4:00,A,7,tir,hors_cadre,\n1,3:00,A,5,perte,,\n")


def _cmp(html):
    i = html.index('id="comparatif"')
    return html[i:html.index('</section>', i)]


def test_other_team_losses_unknown_not_zero():
    rows, _ = load_events(CSV)
    S = compute(rows)
    assert S['possessions_inconnues'] == [] and S['pertes_inconnues'] == ['B']
    cmp = _cmp(build(S, events=rows))
    j = cmp.index('Pertes de balle')
    seg = cmp[j:j + 200]
    assert '<span>–</span>' in seg and '>0<' not in seg
    assert not player_stat_measured(S, 'B', ('perte',))
    assert player_stat_measured(S, 'A', ('perte',))


def test_team_with_possessions_keeps_measured_losses():
    rows, _ = load_events(CSV + "1,6:10,B,4,possession,but,\n")
    S = compute(rows)
    assert S['pertes_inconnues'] == []  # issues de possession de B codées : 0 perte mesurée


def test_both_teams_loss_lines_unchanged():
    rows, _ = load_events(CSV + "1,2:00,B,4,perte,,\n")
    assert compute(rows)['pertes_inconnues'] == []


def test_no_loss_lines_at_all_unchanged():
    rows, _ = load_events(HEAD + "1,7:20,A,5,tir,but,\n1,6:00,B,4,tir,but,\n")
    assert compute(rows)['pertes_inconnues'] == []


def test_exports_other_team_losses_blank():
    rows, _ = load_events(CSV)
    S = compute(rows)
    t = {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(S)))}
    assert t['Pertes de balle'] == ['2', '']
    b = next(r for r in csv.DictReader(io.StringIO(periods_csv(S))) if r['equipe'] == 'Équipe B')
    assert b['pertes'] == ''
    assert players_csv(S)  # export individuel toujours produit
