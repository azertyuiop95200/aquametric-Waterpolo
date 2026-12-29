"""P3-1900 (lacune 629) : fin de période non lue au tableau parce que la partie du lien qui la contient est capturée trop
court (P2-1731) : « (fin de période non lue au tableau : pas encore capturée, partie 1 du lien capturée seulement sur
0:49) ». Hors du passage (ou sans partie courte) : inchangé."""
from analytics.scoreboard_clock import period_sheets_vs_board
from tests.test_board_behind_sheets_next_period_p2_1721 import NAMES, OBS, P

PENDING = [{"from_s": 49.0, "to_s": 90.0, "txt": "partie 1 du lien capturée seulement sur 0:49"}]


def test_fin_de_periode_pas_encore_capturee():
    out = period_sheets_vs_board(P, OBS, a_side="left", names=NAMES, pending=PENDING)
    assert out[0].startswith("P1 (fin de période non lue au tableau : pas encore capturée, partie 1 du lien capturée "
                             "seulement sur 0:49) : tableau lu ensuite en P2 1:30 (90 s de vidéo) Granville 1–0 Lille"), out
    team = period_sheets_vs_board(P, OBS, a_side="left", names=NAMES, source="tableau", pending=PENDING)
    assert team[0].startswith("P1 (fin de période non lue au tableau : pas encore capturée, partie 1"), team


def test_passage_ailleurs_ou_absent_inchange():
    base = period_sheets_vs_board(P, OBS, a_side="left", names=NAMES)
    assert period_sheets_vs_board(P, OBS, a_side="left", names=NAMES, pending=[]) == base
    # passage avant la dernière lecture de P1 (49 s) : ne contient pas la fin de P1 non lue
    early = [{"from_s": 10.0, "to_s": 20.0, "txt": "partie 1 du lien capturée seulement sur 0:10"}]
    assert period_sheets_vs_board(P, OBS, a_side="left", names=NAMES, pending=early) == base
    # passage après la lecture suivante (partie 2) : inchangé
    late = [{"from_s": 150.0, "to_s": 180.0, "txt": "partie 2 du lien capturée seulement sur 1:00"}]
    assert period_sheets_vs_board(P, OBS, a_side="left", names=NAMES, pending=late) == base
    assert base[0].startswith("P1 (fin de période non lue au tableau) : ")
