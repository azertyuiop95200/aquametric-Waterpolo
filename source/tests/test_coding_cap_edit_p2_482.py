"""P2-482 : un bonnet mal saisi se corrige dans la liste des actions de la page de codage (clic sur le bonnet) sans
supprimer l'action : instant vidéo, position, issue gardés ; nom importé de l'ancien bonnet retiré ; bonnet vide
refusé pour les types qui en exigent un (même liste que la saisie)."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _render_block():
    start = SRC.index("function render(){")
    return SRC[start:SRC.index("$('#count')", start)]


def test_cap_cell_editable_and_validated():
    block = _render_block()
    assert 'class="evCap"' in block
    handler = block[block.index("querySelector('.evCap').onclick="):block.index("// P2-483")]
    assert "prompt(" in handler and "if(r===null)return" in handler
    assert "/^[0-9A-Za-z]{0,4}$/" in handler
    assert "CAP_REQUIRED.includes(e.type)" in handler
    assert "delete e.nom" in handler and "save()" in handler
    # seuls le bonnet (et le nom qui lui était lié) changent
    for field in ("video_s", "issue", "e.x", "e.y", "periode", "chrono"):
        assert field not in handler


def test_same_required_list_for_entry_and_correction():
    assert SRC.count("const CAP_REQUIRED=") == 1
    add = SRC[SRC.index("function add(k){"):]
    add = add[:add.index("\n", add.index("CAP_REQUIRED.includes(type)"))]
    assert "CAP_REQUIRED.includes(type)&&!st.cap" in add
