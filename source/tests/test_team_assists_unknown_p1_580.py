"""P1-580 : passes décisives d'une équipe inconnues -> ligne d'équipe vide dans le tableur, pas « 0 ».

Une équipe dont aucun but (hors penalty) ne porte la passeuse et sans passe codée a des passes décisives inconnues
(P1-105) : les colonnes joueuses étaient déjà vides, mais la ligne « Passes décisives » du tableur équipes (et donc le
cumul de saison) écrivait 0.
"""
import csv
import io

from analytics import events as ev
from analytics.pool import Pool
from analytics.stats_export import players_csv, teams_csv

CSV = """periode,chrono,equipe,joueur,type,issue,situation,joueur2
1,7:00,A,5,tir,but,jeu_place,
1,4:50,A,7,tir,but,superiorite,9
1,2:00,B,3,tir,but,contre_attaque,
2,6:00,A,5,tir,arret,jeu_place,
2,4:58,B,4,tir,but,penalty,
"""


def _stats(text=CSV):
    rows, errors = ev.load_events(text)
    assert errors == []
    return ev.compute(rows, Pool.for_category('femmes'), {'A': 'Alpha', 'B': 'Beta'})


def _team_row(S, label):
    return next(r for r in csv.reader(io.StringIO(teams_csv(S))) if r[0] == label)


def test_team_with_unknown_assists_is_blank_not_zero():
    S = _stats()
    assert S['passes_dec_inconnues'] == ['B']
    assert _team_row(S, 'Passes décisives') == ['Passes décisives', '1', '']


def test_team_row_agrees_with_player_columns():
    S = _stats()
    rows = list(csv.DictReader(io.StringIO(players_csv(S))))
    beta = [r['passes_decisives'] for r in rows if r['equipe'] == 'Beta']
    assert beta and all(v == '' for v in beta)
    alpha = {r['joueuse']: r['passes_decisives'] for r in rows if r['equipe'] == 'Alpha'}
    assert alpha['9'] == '1'


def test_known_zero_assists_stay_zero():
    # Beta ne marque qu'un penalty (aucune passe décisive possible) : 0 mesuré, pas inconnu.
    S = _stats(CSV.replace("1,2:00,B,3,tir,but,contre_attaque,\n", ""))
    assert S['passes_dec_inconnues'] == []
    assert _team_row(S, 'Passes décisives') == ['Passes décisives', '1', '0']


def test_season_totals_skip_unknown_assists():
    from services.team_season_stats import _rows
    assert _rows(_stats())['passes_decisives'] == (1, None)
