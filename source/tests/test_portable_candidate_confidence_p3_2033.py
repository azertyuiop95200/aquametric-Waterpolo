"""P3-2033 (sonde 643) : rapport portable (« Télécharger le rapport (HTML) », .zip), liste des candidats automatiques :
« · confiance Confiance modérée (0,85) » (mot répété : le libellé français commence déjà par « Confiance »). Maintenant
« · Confiance modérée (0,85) » ; un libellé inconnu garde « confiance … » ; sans libellé : « confiance 0,85 »."""
import re
from pathlib import Path

from analysis_result_clean_v2 import TEMPLATES


def _candidates_line():
    text = (Path(__file__).resolve().parent.parent / "templates" / "analysis_report_portable.html").read_text()
    return re.search(r"\{% for e in snapshot\.automatic\.candidates %\}.*?\{% endfor %\}", text).group(0)


def _render(**cand):
    tpl = TEMPLATES.env.from_string(_candidates_line())
    base = {"second": 32.1, "event_type": "goal_candidate_home", "confidence": 0.85, "summary": "Bandeau 0-0 → 1-0"}
    return tpl.render(snapshot={"automatic": {"candidates": [dict(base, **cand)]}})


def test_french_label_not_repeated():
    html = _render(confidence_label="MODERATE")
    assert "confiance Confiance" not in html and "· Confiance modérée (0,85) :" in html


def test_unknown_label_and_missing_label():
    assert "· confiance douteuse (0,85) :" in _render(confidence_label="douteuse")
    assert "· confiance 0,85 :" in _render()
