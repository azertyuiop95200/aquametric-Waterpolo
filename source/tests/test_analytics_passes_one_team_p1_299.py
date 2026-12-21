"""P1-299 : passes codées pour une seule équipe -> les joueuses de l'autre affichaient « 0 » passe / « 0 » reçue."""
from analytics.events import compute, load_events, player_stat_measured
from analytics.report import build

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"
CSV = HEAD + ("1,7:30,A,5,passe,reussie,,7\n1,7:20,A,5,passe,ratee,,\n1,7:00,A,5,tir,but,,\n1,6:00,B,4,tir,but,,\n"
              "2,5:00,B,6,tir,arret,,\n3,4:00,A,7,tir,hors_cadre,,\n")


def _row(html, label):
    i = html.index(label, html.index('Reçues</th>'))
    return html[i:html.index('</tr>', i)]


def test_other_team_passes_unknown_not_zero():
    rows, _ = load_events(CSV)
    S = compute(rows)
    assert S['passes_inconnues'] == ['B']
    assert not player_stat_measured(S, 'B', ('passe',))
    assert not player_stat_measured(S, 'B', ('passe',), received=True)
    assert player_stat_measured(S, 'A', ('passe',)) and player_stat_measured(S, 'A', ('passe',), received=True)
    html = build(S, events=rows)
    b = _row(html, 'Équipe B #4')
    assert 'data-v="0"' not in b  # passes, reçues : « – » ; avant : 0 / 0
    a7 = _row(html, 'Équipe A #7')
    assert '<td data-v="1">1</td>' in a7  # reçue codée pour l'équipe A : toujours comptée


def test_both_teams_passes_unchanged():
    rows, _ = load_events(CSV + "2,4:30,B,4,passe,reussie,,6\n")
    S = compute(rows)
    assert S['passes_inconnues'] == []
    assert player_stat_measured(S, 'B', ('passe',))


def test_no_passes_at_all_unchanged():
    rows, _ = load_events(HEAD + "1,7:00,A,5,tir,but,,\n1,6:00,B,4,tir,but,,\n")
    S = compute(rows)
    assert S['passes_inconnues'] == [] and not player_stat_measured(S, 'B', ('passe',))


def test_stats_export_dash_for_other_team():
    from analytics import stats_export
    rows, _ = load_events(CSV)
    S = compute(rows)
    assert not stats_export._player_measured(S, 'B', 'passes', {'passe'})
    assert not stats_export._player_measured(S, 'B', 'passes_recues', {'passe'})
    assert stats_export._player_measured(S, 'A', 'passes', {'passe'})
