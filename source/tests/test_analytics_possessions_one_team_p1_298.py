"""P1-298 : possessions codées pour une seule équipe -> l'autre affichait « 0 possession » (comparatif, périodes, tuiles)."""
import re

from analytics.events import compute, load_events
from analytics.report import build

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
CSV = HEAD + ("1,7:30,A,5,possession,but,\n1,7:20,A,5,tir,but,\n1,6:00,B,4,tir,but,\n1,5:00,B,6,tir,arret,\n"
              "1,4:00,A,7,tir,hors_cadre,\n")


def test_other_team_possessions_unknown_not_zero():
    rows, _ = load_events(CSV)
    S = compute(rows)
    assert S['possessions_inconnues'] == ['B']
    html = build(S, events=rows)
    cmp = html[html.index('id="comparatif"'):html.index('</section>', html.index('id="comparatif"'))]
    row = re.search(r'Possessions.{0,400}', cmp, re.S).group(0)
    assert '>0<' not in row.split('Buts / possession')[0]
    assert 'possNonCodees' in html and '– (non codées)' in html
    assert S['pertes_inconnues'] == ['B']
    j = cmp.index('Pertes de balle')
    assert '<span>–</span>' in cmp[j:j + 200]  # pertes de B : ne pouvaient venir que des possessions non codées


def test_loss_lines_keep_losses_known():
    rows, _ = load_events(CSV + "1,3:00,B,4,perte,,\n")
    S = compute(rows)
    assert S['possessions_inconnues'] == ['B'] and S['pertes_inconnues'] == []


def test_both_teams_coded_unchanged():
    rows, _ = load_events(CSV + "1,6:10,B,4,possession,but,\n")
    S = compute(rows)
    assert S['possessions_inconnues'] == []
    assert 'possNonCodees' not in build(S, events=rows)


def test_no_possession_lines_at_all_unchanged():
    rows, _ = load_events(HEAD + "1,7:20,A,5,tir,but,\n1,6:00,B,4,tir,but,\n")
    assert compute(rows)['possessions_inconnues'] == []
