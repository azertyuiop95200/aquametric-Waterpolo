"""P2-486 : position d'un tir déjà codé corrigée depuis la liste de la page de codage (bouton ⌖ puis clic sur le
demi-bassin) ; le tir en cours de saisie n'est pas touché, clic hors de l'eau refusé, Échap annule, zone notée gardée."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _render():
    start = SRC.index("function render(){")
    return SRC[start:SRC.index("$('#count')", start)]


def test_position_button_only_for_shots_and_action_buttons_unchanged():
    block = _render()
    assert "e.type==='tir'?` <button class=\"evPos\"" in block
    # les boutons revoir / note / supprimer restent lus dans la DERNIÈRE cellule (le bouton ⌖ est dans la cellule type)
    assert "const[bp,bn,bd]=tr.lastElementChild.querySelectorAll('button');" in block
    assert "st.repos=e;" in block and "if(st.repos===e){st.repos=null;" in block


def test_pool_click_corrects_pending_shot_without_touching_current_entry():
    h = SRC[SRC.index("P.onclick=e=>{"):SRC.index("function msg(")]
    rep = h[h.index("if(st.repos){"):h.index("st.shot=")]
    assert "if(!st.ev.includes(t))" in rep            # action supprimée entre-temps
    assert "if(sy<10||sy>10+10*S||sx<0||sx>340)" in rep  # clic hors de l'eau refusé
    assert "t.x=nx;t.y=ny;render();save();" in rep and rep.rstrip().endswith("return}")
    assert "st.shot" not in rep and "'#mk'" not in rep  # le tir en cours de saisie et son repère restent intacts
    assert "t.zone" in rep and "delete t.zone" not in rep


def test_escape_cancels_position_correction():
    assert "if(e.key==='Escape'&&st.repos){st.repos=null;" in SRC
    assert "shot:null,repos:null," in SRC
