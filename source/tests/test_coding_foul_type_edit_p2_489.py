"""P2-489 : faute mal typée (faute ordinaire / exclusion / penalty concédé) corrigée sur place dans la liste de codage
(clic sur le type) ; les autres types ne changent pas (champs attendus différents) ; vers « faute ordinaire », la joueuse
qui a provoqué est retirée ; note de faute grave gardée mais signalée."""
from pathlib import Path

from analytics.events import TYPES

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _handler():
    start = SRC.index("function render(){")
    block = SRC[start:SRC.index("$('#count')", start)]
    assert 'class="evType"' in block
    return block[block.index("querySelector('.evType').onclick="):block.index("// P2-481")]


def test_only_foul_types_and_all_known_by_engine():
    assert "const FOUL_TYPES=['faute','exclusion','penalty_concede'];" in SRC
    assert {"faute", "exclusion", "penalty_concede"} <= TYPES
    h = _handler()
    assert "if(!FOUL_TYPES.includes(e.type)||ev.target.closest('button'))return" in h  # bouton ⌖ des tirs non capté


def test_handler_rules():
    h = _handler()
    assert "if(r===null)return" in h and "if(!n){msg('Type refusé" in h
    assert "n==='faute'&&e.joueur2" in h and "e.joueur2=''" in h
    assert "à revoir" in h and "delete e.note" not in h and "e.note=" not in h
    for field in ("video_s", "e.issue", "e.equipe", "e.joueur=", "e.situation"):
        assert field not in h
