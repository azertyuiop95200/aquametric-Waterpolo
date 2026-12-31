"""P3-2433 (lacune 682) : `/api/matches/{id}/performance` donnait un `statboard` tout à 0 pour 0 événement vérifié, sans dire qu'il
n'était pas mesuré."""


def test_statboard_sans_evenement_dit_non_mesure():
    from services.performance_intelligence import _statboard
    board = _statboard([])
    assert board["measured"] is False and board["events_counted"] == 0


def test_statboard_avec_evenements_mesure():
    from types import SimpleNamespace
    from services.performance_intelligence import _statboard
    board = _statboard([SimpleNamespace(event_type="goal"), SimpleNamespace(event_type="shot_off_target")])
    assert board["measured"] is True and board["events_counted"] == 2 and board["goals"] == 1 and board["shots"] == 2
