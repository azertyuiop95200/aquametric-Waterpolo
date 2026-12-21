"""P2-487 : issue d'un tir corrigée en but / arrêt depuis la liste de codage → passeuse décisive et gardienne adverse
DEMANDÉES (comme à la saisie d'un tir) au lieu de rester vides ; jamais remplies d'office, Annuler / vide = inconnue."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _handler():
    start = SRC.index("function render(){")
    block = SRC[start:SRC.index("$('#count')", start)]
    return block[block.index("querySelector('.evIssue').onclick="):block.index("// P2-484")]


def test_asks_assist_only_for_new_open_play_goal():
    h = _handler()
    assert "n==='but'&&was!=='but'&&!e.joueur2&&e.situation!=='penalty'&&+e.periode!==9" in h
    assert "prompt(q,'')" in h  # proposé vide : rien n'est rempli d'office


def test_asks_keeper_only_when_on_target_and_unknown():
    h = _handler()
    assert "['but','arret'].includes(n)&&!e.gardienne" in h
    assert "#gkA" not in h and "#gkB" not in h
    assert "/^[0-9A-Za-z]{1,4}$/" in h and "ignoré" in h
