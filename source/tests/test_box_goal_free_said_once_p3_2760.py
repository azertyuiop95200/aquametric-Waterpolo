"""P3-2760 (sonde 716 `sonde_deux_fichiers.py --chevauchement --feuilles juste --tableaux mt-ecart --xlsx fichiers`) : section
« Feuille de match importée » : « Aucun but sur les feuilles de période de P3, P4 : les écarts de buts ne viennent pas de ces
périodes. » (avis P3-1700) puis, quelques lignes plus bas, « P3, P4 sans action codée : aucun but sur leurs feuilles de période
(les écarts de buts ne viennent pas de ces périodes). » : la même précision dite deux fois. La ligne du contrôle période par
période est retirée quand l'avis couvre déjà toutes ses périodes ; sinon, gardée."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score
from analytics import events as ev
from analytics.app_bridge import team_aliases

SHEET = "Equipe;Bonnet;Buts;Tirs\nNice;5;3;4\nLille;4;1;2\n"
NAMES = {"A": "Nice", "B": "Lille"}
CODED = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n"
STOP_P2 = {"period": 2, "clock": 390.0, "second": 199.8, "later_periods": [3, 4]}
GAP = "P1 : Nice 2 buts sur la feuille de P1, 1 codé (feuille de la période comparée aux buts codés de cette période)."
SILENT = ("P3, P4 sans action codée : aucun but sur leurs feuilles de période (les écarts de buts ne viennent pas de ces "
          "périodes).")


def _html(goal_free, warnings, halves=False):
    rows, _ = box_score.parse_files([("feuille.csv", SHEET)], team_aliases("Nice", "Lille"))
    coded, _ = ev.load_events(CODED)
    msgs = box_score.compare_with_coding(rows, coded, NAMES)
    return box_score.render_html(rows, NAMES, msgs, ev.missing_regular_periods(coded), list(warnings), video_end=STOP_P2,
                                 goal_free=goal_free, goal_free_halves=halves)


def test_precision_dite_une_seule_fois():
    html = _html([3, 4], [GAP, SILENT])
    assert "Aucun but sur les feuilles de période de P3, P4" in html
    assert "sans action codée : aucun but" not in html, html
    assert GAP in html
    silent_mt = "MT2 sans action codée : aucun but sur sa feuille de mi-temps (les écarts de buts ne viennent pas de cette mi-temps)."
    html = _html([3, 4], [GAP, silent_mt], halves=True)
    assert "Aucun but sur la feuille de mi-temps de MT2 (P3, P4)" in html
    assert "MT2 sans action codée" not in html, html


def test_ligne_gardee_si_l_avis_ne_couvre_pas_tout():
    html = _html([4], [GAP, SILENT])
    assert "Aucun but sur la feuille de période de P4" in html
    assert "P3, P4 sans action codée : aucun but" in html, html
    html = _html(None, [GAP, SILENT])
    assert "P3, P4 sans action codée : aucun but" in html
    assert box_score._drop_silent_covered([GAP, SILENT], [3, 4]) == [GAP]
    assert box_score._drop_silent_covered(None, [3]) == []
