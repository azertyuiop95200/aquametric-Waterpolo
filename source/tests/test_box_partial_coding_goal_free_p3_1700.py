"""P3-1700 (lacune du passage 609) : feuille du match entier + feuilles de période, P3 / P4 sans action codée mais sans aucun
but sur leurs feuilles de période : l'avis « une partie de ces écarts peut venir de ces périodes » ne précisait pas que les
écarts de BUTS, eux, n'en viennent pas (dit plus bas par « aucun but sur leurs feuilles de période »). Désormais précisé dans
l'avis ; sans feuilles de période (ou périodes avec des buts) : inchangé."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score
from analytics import events as ev
from analytics.app_bridge import team_aliases

SHEET = "Equipe;Bonnet;Buts;Tirs\nNice;5;3;4\nLille;4;1;2\n"
NAMES = {"A": "Nice", "B": "Lille"}
CODED = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n"
STOP_P2 = {"period": 2, "clock": 390.0, "second": 199.8, "later_periods": [3, 4]}


def _render(goal_free, video_end=None):
    rows, _ = box_score.parse_files([("feuille.csv", SHEET)], team_aliases("Nice", "Lille"))
    coded, _ = ev.load_events(CODED)
    msgs = box_score.compare_with_coding(rows, coded, NAMES)
    assert msgs
    html = box_score.render_html(rows, NAMES, msgs, ev.missing_regular_periods(coded), video_end=video_end,
                                 goal_free=goal_free)
    return html.split('id="boxPartialCoding">')[1].split("</p>")[0]


def test_toutes_les_periodes_sans_but_precisees():
    note = _render([3, 4], STOP_P2)
    assert note.startswith("Périodes 3, 4 sans événement codé, non filmées (vidéo arrêtée en P2)"), note
    assert note.endswith(" Aucun but sur les feuilles de période de P3, P4 : les écarts de buts ne viennent pas de ces "
                         "périodes, seuls ceux des autres statistiques peuvent en venir."), note
    note = _render([3, 4])
    assert "codage incomplet. Aucun but sur les feuilles de période de P3, P4" in note, note


def test_une_partie_seulement():
    note = _render([4], STOP_P2)
    assert note.endswith(" Aucun but sur la feuille de période de P4 : les écarts de buts ne viennent pas de cette "
                         "période."), note


def test_inchange_sans_feuilles_de_periode():
    for gf in (None, [], [1], ["x"]):
        assert "Aucun but" not in _render(gf, STOP_P2), gf


def test_periodes_sans_but_lues_sur_les_feuilles():
    from match_stats_routes import _goal_free_periods
    sheets = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 1}}
    assert _goal_free_periods([3, 4], sheets, False) == [3]
    assert _goal_free_periods([3, 4], {3: {"A": 0, "B": None}}, False) == []
    assert _goal_free_periods([3, 4], {}, False) == []
    assert _goal_free_periods([3, 4], {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}, True) == [3, 4]
    assert _goal_free_periods([2, 3], {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}, True) == [3]


def test_feuilles_de_mi_temps_nommees_p3_1811():
    """P3-1811 (sonde 621) : feuilles par joueuse de MI-TEMPS (MT1.csv / MT2.csv) : « la feuille de mi-temps de MT2 (P3, P4) »,
    pas « les feuilles de période de P3, P4 » (aucun fichier de P3 ni de P4 n'a été importé)."""
    rows, _ = box_score.parse_files([("feuille.csv", SHEET)], team_aliases("Nice", "Lille"))
    coded, _ = ev.load_events(CODED)
    msgs = box_score.compare_with_coding(rows, coded, NAMES)
    html = box_score.render_html(rows, NAMES, msgs, ev.missing_regular_periods(coded), video_end=STOP_P2,
                                 goal_free=[3, 4], goal_free_halves=True)
    note = html.split('id="boxPartialCoding">')[1].split("</p>")[0]
    assert note.endswith(" Aucun but sur la feuille de mi-temps de MT2 (P3, P4) : les écarts de buts ne viennent pas de ces "
                         "périodes, seuls ceux des autres statistiques peuvent en venir."), note
    assert "feuilles de période" not in note
