"""P2-1429 : un duel codé « gagné » (ou « perdu ») pour les deux équipes au même instant n'était pas signalé : un duel
gagné par l'une est perdu par l'autre."""
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.consistency import checks
from analytics.events import load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}


def _msgs(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", ("periode,chrono,equipe,joueur,type,issue,situation\n" + body).encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    return [m for m in checks(events, names=NAMES) if "par les deux équipes au même instant" in m]


def test_duel_won_by_both_teams_flagged():
    msgs = _msgs("1,5:00,A,5,duel,gagne,\n1,5:00,B,3,duel,gagne,\n1,3:00,A,5,duel,perdu,\n1,2:59,B,3,duel,perdu,\n")
    assert len(msgs) == 1 and '2 duels codés' in msgs[0] and '« gagné »' in msgs[0] and 'Nice #5' in msgs[0] and 'Lille #3' in msgs[0] and 'P1 05:00' in msgs[0], msgs


def test_consistent_duels_not_flagged():
    assert not _msgs("1,5:00,A,5,duel,gagne,\n1,5:00,B,3,duel,perdu,\n")
    assert not _msgs("1,5:00,A,5,duel,gagne,\n1,4:50,B,3,duel,gagne,\n")
    assert not _msgs("1,5:00,A,5,duel,gagne,\n2,5:00,B,3,duel,gagne,\n")
    assert not _msgs("1,5:00,A,5,duel,gagne,\n1,5:00,A,3,duel,gagne,\n")
