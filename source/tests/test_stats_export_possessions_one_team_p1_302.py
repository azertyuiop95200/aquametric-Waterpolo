"""P1-302 : exports CSV — possessions codées pour une seule équipe : l'autre avait « 0 » possession / perte (equipes.csv,
periodes.csv) alors que le rapport affiche « – » (P1-298). Fins des 30 s exportées à part (P2-209)."""
import csv
import io

from analytics.events import compute, load_events
from analytics.stats_export import periods_csv, teams_csv

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
CSV = HEAD + ("1,7:30,A,5,possession,but,\n1,7:20,A,5,tir,but,\n1,6:00,B,4,tir,but,\n1,5:00,B,6,tir,arret,\n"
              "1,4:00,A,7,tir,hors_cadre,\n1,3:30,A,7,possession,fin_30s,\n")


def _teams(S):
    return {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(S)))}


def test_teams_csv_other_team_possessions_blank():
    rows, _ = load_events(CSV)
    t = _teams(compute(rows))
    assert t['Possessions'] == ['2', '']
    assert t['Pertes de balle'] == ['0', '']
    assert t['Fins des 30 s (hors pertes)'] == ['1', '']
    assert t['Buts'] == ['1', '1']  # le reste inchangé


def test_periods_csv_other_team_possessions_blank():
    rows, _ = load_events(CSV)
    lines = list(csv.DictReader(io.StringIO(periods_csv(compute(rows)))))
    b = next(r for r in lines if r['equipe'] == 'Équipe B')
    a = next(r for r in lines if r['equipe'] == 'Équipe A')
    assert b['possessions'] == '' and b['pertes'] == ''
    assert a['possessions'] == '2' and b['buts'] == '1'


def test_loss_line_keeps_losses_known():
    rows, _ = load_events(CSV + "1,3:00,B,4,perte,,\n")
    t = _teams(compute(rows))
    assert t['Possessions'][1] == '' and t['Pertes de balle'][1] == '1'


def test_both_teams_coded_values_kept():
    rows, _ = load_events(CSV + "1,6:10,B,4,possession,but,\n")
    t = _teams(compute(rows))
    assert t['Possessions'] == ['2', '1'] and t['Pertes de balle'] == ['0', '0']
    assert t['Fins des 30 s (hors pertes)'] == ['1', '0']
