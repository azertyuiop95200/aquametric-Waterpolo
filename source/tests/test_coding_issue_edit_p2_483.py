"""P2-483 : l'issue d'une action se corrige dans la liste de la page de codage (clic sur l'issue), parmi les issues
valides du type — les mêmes que le moteur de statistiques accepte ; passeuse décisive retirée quand un but devient
autre chose, gardienne retirée quand le tir n'est plus cadré ; rien n'est rempli d'office."""
import json
import re
from pathlib import Path

from analytics.events import BINARY_ISSUES, POSSESSION_ISSUES, SHOT_ISSUES

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _js_list(text):
    return json.loads(text.replace("'", '"'))


def test_issue_lists_match_engine():
    piss = _js_list(re.search(r"const PISS=(\[[^\]]*\]);", SRC).group(1))
    line = re.search(r"const ISSUES_OF=\{(.*)\};", SRC).group(1)
    got = {k: v for k, v in re.findall(r"(\w+):(\[[^\]]*\]|PISS\.concat\(\[[^\]]*\]\))", line)}
    assert set(_js_list(got["tir"])) == SHOT_ISSUES
    extra = _js_list(re.search(r"PISS\.concat\((\[[^\]]*\])\)", got["possession"]).group(1))
    assert set(piss) | set(extra) == POSSESSION_ISSUES
    for t, allowed in BINARY_ISSUES.items():
        assert set(_js_list(got[t])) == allowed


def test_issue_cell_handler():
    start = SRC.index("function render(){")
    block = SRC[start:SRC.index("$('#count')", start)]
    assert 'class="evIssue"' in block
    h = block[block.index("querySelector('.evIssue').onclick="):block.index("// P2-484")]
    assert "if(!ok)return" in h and "if(r===null)return" in h and "if(!ok.includes(n))" in h
    assert "was==='but'&&n!=='but'" in h and "e.joueur2=''" in h
    assert "['but','arret'].includes(n)" in h and "e.gardienne=''" in h
    assert "save()" in h
    assert "#gkA" not in h and "#gkB" not in h  # gardienne jamais remplie d'office
