"""P1-239 : joueuse exclue pour le reste du match (3e faute personnelle, brutalité, exclusion avec remplacement) sans
« sortie » codée : avant, son temps de jeu courait jusqu'à la fin du match et son +/- comptait les buts suivants."""
import pytest

from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.events import compute, load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _stats(body):
    events, errors = load_events(HEAD + body)
    assert not errors
    return compute(events)['joueuses']


def test_third_personal_foul_stops_playing_time_and_plus_minus():
    P = _stats("1,8:00,A,5,entree,,\n1,8:00,A,6,entree,,\n"
               "1,6:00,A,5,exclusion,,\n1,5:00,A,5,penalty_concede,,\n1,4:00,A,5,exclusion,,\n"
               "2,5:00,B,9,tir,but,jeu_place\n")
    assert P[('A', '5')]['minutes'] == pytest.approx(4.0)   # 8:00 -> 4:00 en P1, pas jusqu'à la fin de P2
    assert P[('A', '5')]['plus_moins'] == 0                 # but adverse marqué après son exclusion définitive
    assert P[('A', '6')]['minutes'] == pytest.approx(16.0)  # coéquipière non concernée
    assert P[('A', '6')]['plus_moins'] == -1


def test_two_fouls_keep_her_in_the_water_and_coded_exit_still_wins():
    P = _stats("1,8:00,A,5,entree,,\n1,6:00,A,5,exclusion,,\n1,5:00,A,5,exclusion,,\n2,5:00,B,9,tir,but,jeu_place\n")
    assert P[('A', '5')]['minutes'] == pytest.approx(16.0) and P[('A', '5')]['plus_moins'] == -1
    P = _stats("1,8:00,A,5,entree,,\n1,6:00,A,5,exclusion,,\n1,5:00,A,5,exclusion,,\n1,4:00,A,5,exclusion,,\n"
               "1,3:40,A,5,sortie,,\n2,5:00,B,9,tir,but,jeu_place\n")
    assert P[('A', '5')]['minutes'] == pytest.approx(4.0)


def test_brutality_alone_is_a_definitive_exclusion():
    _, rows, errors, _ = merge_csv_files([("m.csv", (
        "periode,chrono,equipe,joueur,type,issue\n1,8:00,A,5,entree,\n1,2:00,A,5,brutality,\n"
        "2,5:00,B,9,tir,but\n").encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    P = compute(events)['joueuses']
    assert P[('A', '5')]['minutes'] == pytest.approx(6.0)
    assert P[('A', '5')]['plus_moins'] == 0


def test_actions_after_brutality_are_flagged_p1_240():
    from analytics.consistency import checks
    _, rows, errors, _ = merge_csv_files([("m.csv", (
        "periode,chrono,equipe,joueur,type,issue\n1,6:00,A,5,brutality,\n2,5:00,A,5,tir,but\n"
        "1,5:00,B,7,exclusion_with_substitution,\n1,4:00,B,7,sortie,\n").encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    msgs = checks(events, names={'A': 'Nice', 'B': 'Lille'})
    flagged = [m for m in msgs if 'reste du match' in m]
    assert len(flagged) == 1 and 'Nice #5' in flagged[0] and 'brutalité' in flagged[0] and 'P1 06:00' in flagged[0]


def test_substitute_after_third_foul_is_not_an_eighth_player_p1_241():
    from analytics.consistency import checks
    starters = "".join(f"1,8:00,A,{n},entree,,\n" for n in range(1, 8))
    body = starters + ("1,6:00,A,5,exclusion,,\n1,5:00,A,5,exclusion,,\n1,4:00,A,5,exclusion,,\n1,3:40,A,9,entree,,\n"
                       "1,3:00,A,5,sortie,,\n")
    events, errors = load_events(HEAD + body)
    assert not errors
    msgs = checks(events, names={'A': 'Nice', 'B': 'Lille'})
    assert not any('joueuses en jeu' in m or 'sans entrée préalable' in m for m in msgs), msgs
    # Sans 3e faute, la même entrée reste une 8e joueuse (signalée).
    events, _ = load_events(HEAD + starters + "1,3:40,A,9,entree,,\n")
    assert any('8 joueuses en jeu' in m for m in checks(events, names={'A': 'Nice', 'B': 'Lille'}))


def test_brutality_fills_the_definitive_exclusion_column_p2_194():
    from analytics.events import fouls_by_player_period
    from analytics.report import player_fouls_table
    _, rows, errors, _ = merge_csv_files([("m.csv", (
        "periode,chrono,equipe,joueur,type,issue\n1,6:00,A,5,brutality,\n2,5:00,A,4,exclusion,\n").encode())])
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    d = fouls_by_player_period(events)
    assert d[('A', '5')]['definitive'] == (1, 360) and d[('A', '4')]['definitive'] is None
    S = compute(events)
    html = player_fouls_table(S)
    assert 'Exclusion définitive' in html and 'P1 06:00' in html
