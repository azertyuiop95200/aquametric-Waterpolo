"""P1-305 : pertes codées pour une seule équipe (lignes « perte » et possessions de A seulement) : les joueuses de B
affichaient « 0 » perte (tableau individuel, joueuses.csv) alors que la perte d'équipe de B est « – » (P1-298)."""
import csv
import io

from analytics.events import compute, load_events
from analytics.report import build
from analytics.stats_export import players_csv

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
CSV = HEAD + ("1,7:30,A,5,possession,but,\n1,7:20,A,5,tir,but,\n1,6:00,B,4,tir,but,\n1,5:00,B,6,tir,arret,\n"
              "1,4:00,A,7,tir,hors_cadre,\n1,3:00,A,7,perte,,\n")


def _players(S):
    return {(r['equipe'], r['joueuse']): r for r in csv.DictReader(io.StringIO(players_csv(S)))}


def test_other_team_player_losses_unknown():
    rows, _ = load_events(CSV)
    S = compute(rows)
    assert S['pertes_inconnues'] == ['B']
    p = _players(S)
    assert p[('Équipe B', '4')]['pertes'] == '' and p[('Équipe A', '7')]['pertes'] == '1'
    assert p[('Équipe A', '5')]['pertes'] == '0'
    assert build(S, events=rows)  # rendu sans erreur


def test_other_team_with_possessions_keeps_player_losses():
    rows, _ = load_events(CSV + "1,2:00,B,4,possession,tir_rate,\n")
    S = compute(rows)
    assert S['pertes_inconnues'] == []
    assert _players(S)[('Équipe B', '4')]['pertes'] == '0'
