"""P2-783 : bonnet « 1A » / « 1a » / « 1-A » (gardienne remplaçante, feuilles US) = une seule joueuse « 1A » ;
P2-784 : marque de gardienne collée au bonnet (« 13GK ») = bonnet 13."""
from analytics import app_bridge, events as ev
from analytics.pool import Pool


def _players(caps):
    lines = ["periode,chrono,equipe,bonnet,type,issue"]
    lines += [f"1,{7 - i}:00,A,{cap},tir,but" for i, cap in enumerate(caps)]
    csv_text, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", "\n".join(lines).encode())])
    assert not errors
    loaded, _ = ev.load_events(csv_text)
    S = ev.compute(loaded, Pool.for_category("femmes", None), {"A": "X", "B": "Y"})
    return [r["joueur"] for r in rows], S["joueuses"]


def test_lettered_cap_spellings_are_one_player():
    caps, players = _players(["1A", "1a", "1-A", "01-a", "1B"])
    assert caps == ["1A", "1A", "1A", "1A", "1B"]
    assert players[("A", "1A")]["buts"] == 4
    assert ("A", "1B") in players and ("A", "1a") not in players


def test_lettered_cap_stays_distinct_from_plain_cap():
    caps, players = _players(["1", "1A", "1 A", "7C"])
    # « 1 A » (espace : équipe A ?) n'est pas deviné ; « 7C » reste la capitaine 7 (P1-393).
    assert caps == ["1", "1A", "1 A", "7"]
    assert players[("A", "1")]["buts"] == 1 and players[("A", "1A")]["buts"] == 1


def test_glued_goalie_mark_is_the_cap():
    caps, players = _players(["13GK", "13gk", "13", "1GB"])
    assert caps == ["13", "13", "13", "1"]
    assert players[("A", "13")]["buts"] == 3
