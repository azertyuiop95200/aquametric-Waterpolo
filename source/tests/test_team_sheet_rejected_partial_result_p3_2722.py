"""P3-2722 (lacune 711) : page résultat et rapport exporté, tableau d'équipes importé 3 – 1, buts codés 2 – 0, 1 but de
Lille rejeté à l'import : « but manquant, en trop ou mal attribué ? » alors que ce but explique exactement l'écart de Lille
(la page Statistiques le disait depuis P3-2711)."""
import os
import re
from types import SimpleNamespace

import jinja2

import analysis_result_clean_v2 as res

NAMES = {"A": "Granville", "B": "Lille"}
PARTIAL = ("1 but de Lille rejeté à l’import, non compté (à recoder) : il explique l’écart de Lille ; Granville : but "
           "manquant, en trop ou mal attribué ?")


def _src(name):
    return open(os.path.join(os.path.dirname(res.__file__), "templates", name), encoding="utf-8").read()


def _result(rejected, coded, goals=(3, 1)):
    frag = re.search(r'<p id="teamSheetWithCoding".*?</p>', _src("analysis_result_clean_v2.html"), re.S).group(0)
    tpl = jinja2.Environment().from_string("{% if stats_summary and team_sheet %}" + frag + "{% endif %}")
    return tpl.render(match=SimpleNamespace(id=1), stats_summary={"score": {"A": coded[0], "B": coded[1]}, "names": NAMES},
                      team_sheet={"goals": {"A": goals[0], "B": goals[1]}, "rejected_goals": rejected})


def _portable(rejected, coded, goals=(3, 1)):
    src = _src("analysis_report_portable.html")
    frag = re.search(r'\{% if ts.score_check and .*?</p>\{% endif %\}', src, re.S).group(0)
    tpl = jinja2.Environment().from_string("{% set ts = team_sheet_report %}" + frag)
    return tpl.render(stats_summary={"score": {"A": coded[0], "B": coded[1]}, "names": NAMES},
                      team_sheet_report={"goals": {"A": goals[0], "B": goals[1]}, "rejected_goals": rejected,
                                         "score_check": {"message": "ok"}})


def test_but_rejete_explique_l_ecart_d_une_equipe():
    for render in (_result, _portable):
        out = render({"A": 0, "B": 1}, (2, 0))
        assert PARTIAL in out, render.__name__
        assert "tout l’écart" not in out


def test_autres_cas_inchanges():
    for render in (_result, _portable):
        assert "tout l’écart" in render({"A": 1, "B": 0}, (2, 1))  # P2-2681
        out = render({"A": 0, "B": 2}, (2, 0))  # plus de buts rejetés que l'écart : rien n'est conclu
        assert "l’écart de" not in out and "mal attribué ?" in out
        out = render(None, (2, 0))
        assert "rejeté" not in out and "mal attribué ?" in out
