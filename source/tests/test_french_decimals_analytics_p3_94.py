"""P3-94 : décimaux à la virgule dans les messages et tableaux du rapport statistique (« x=9,2 m », « 2,5 »)."""
from analytics.box_score import comparison_html
from analytics.report import cmp_row, g
from analytics.scoreboard_clock import _fr as fr_clock


def test_helpers_virgule():
    assert g(2.5) == "2,5" and g(3) == "3" and g(3.0) == "3"
    assert fr_clock(12.5) == "12,5"


def test_cmp_row_par_defaut_a_la_francaise():
    html = cmp_row("Exclusions par période", 2.5, 1.25)
    assert "2,5" in html and "1,25" in html and "2.5" not in html


def test_reussite_feuille_virgule():
    rows = [{"equipe": "A", "joueur": "4", "buts": 1, "tirs": 3}, {"equipe": "B", "joueur": "7", "buts": 2, "tirs": 2}]
    html = comparison_html(rows, {"A": "Nous", "B": "Eux"})
    assert "33 %" in html


def test_penalty_loin_du_point_virgule():
    from analytics.consistency import checks
    from analytics.pool import Pool
    from analytics.events import load_events
    loaded = load_events("periode,chrono,equipe,joueur,type,issue,situation,x,y\n1,5:00,A,4,tir,but,penalty,9.2,2.1\n")
    ev = loaded[0] if isinstance(loaded, tuple) else loaded
    msgs = " ".join(map(str, checks(ev, Pool())))
    assert "x=9,2 m" in msgs and "y=2,1 m" in msgs and "9.2" not in msgs
