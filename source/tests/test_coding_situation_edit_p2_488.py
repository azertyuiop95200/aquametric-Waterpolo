"""P2-488 : situation de jeu d'un tir / d'une possession corrigée sur place dans la liste de codage (clic sur la
situation) parmi les situations du moteur (+ « non codée »), tirs au but exclus ; tir passé en penalty = passeuse
décisive retirée (jamais de passe décisive sur penalty)."""
import re
from pathlib import Path

from analytics.events import NOT_CODED, SITUATIONS

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _handler():
    start = SRC.index("function render(){")
    block = SRC[start:SRC.index("$('#count')", start)]
    assert 'class="evSit"' in block
    return block[block.index("querySelector('.evSit').onclick="):block.index("// P2-481")]


def test_page_situations_match_engine():
    sit = set(re.findall(r"(\w+):'[^']*'", re.search(r"const SIT=\{([^}]*)\};", SRC).group(1)))
    assert set(sit) - {"tirs_au_but"} == set(SITUATIONS)
    h = _handler()
    assert "filter(k=>k!=='tirs_au_but').concat(['non_codee'])" in h and NOT_CODED == "non_codee"


def test_handler_scope_and_penalty_assist_rule():
    h = _handler()
    assert "if(!['tir','possession'].includes(e.type)||e.periode==9)return" in h
    assert "if(r===null)return" in h and "if(!n){msg('Situation refusée" in h
    assert "e.type==='tir'&&n==='penalty'&&e.joueur2" in h and "e.joueur2=''" in h
    assert "save()" in h
    for field in ("video_s", "e.issue", "e.equipe", "e.x"):
        assert field not in h
