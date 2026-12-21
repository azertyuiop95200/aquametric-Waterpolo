"""P1-91 : la 3D du tir n'invente pas la tireuse d'un tir non localisé."""
from analytics.pool import Pool
from analytics.shot_context import snapshots

FRAME = dict(t=10.0, players=[dict(team="A", x=18.0, y=10.0), dict(team="A", x=22.5, y=7.0),
                              dict(team="B", x=19.0, y=11.0), dict(team="B", x=24.4, y=10.0, gk=True)])
SHOT = dict(type="tir", equipe="A", joueur="4", issue="arret", situation="jeu_place", x=7.0, y=10.0,
            periode=1, chrono=400.0, video_s=10.0)
ATTACK = {"A": "droite", "B": "gauche"}


def test_localized_shot_is_placed():
    snaps = snapshots([SHOT], [FRAME], Pool(), ATTACK)
    assert len(snaps) == 1 and snaps[0]["shooter"] is FRAME["players"][0]


def test_unlocalized_shot_is_not_placed_on_the_deepest_player():
    assert snapshots([dict(SHOT, x=None, y=None)], [FRAME], Pool(), ATTACK) == []
    assert snapshots([dict(SHOT, y=None)], [FRAME], Pool(), ATTACK) == []


def test_shot_without_video_time_or_frame_close_enough_is_ignored():
    assert snapshots([dict(SHOT, video_s=None)], [FRAME], Pool(), ATTACK) == []
    assert snapshots([dict(SHOT, video_s=11.0)], [FRAME], Pool(), ATTACK) == []


def test_space_and_options_unmeasured_without_tracked_field_opponent():
    """P1-109 : sans adversaire de champ suivie, ni « libre de 99 m » ni options inventées."""
    from analytics.shot_context import summary
    frame = dict(t=10.0, players=[dict(team="A", x=18.0, y=10.0), dict(team="A", x=22.5, y=9.0),
                                  dict(team="B", x=24.4, y=10.0, gk=True)])
    snaps = snapshots([SHOT], [frame], Pool(), ATTACK)
    assert len(snaps) == 1 and snaps[0]["espace_tireuse"] is None and snaps[0]["options"] == []
    sm = summary(snaps)
    assert sm["espace_moyen_tireuse"] is None and sm["tirs_sans_adversaire"] == 1 and sm["tirs_avec_option"] == 0
    # Avec une adversaire suivie : mesuré.
    snaps = snapshots([SHOT], [FRAME], Pool(), ATTACK)
    assert snaps[0]["espace_tireuse"] is not None and summary(snaps)["tirs_sans_adversaire"] == 0
