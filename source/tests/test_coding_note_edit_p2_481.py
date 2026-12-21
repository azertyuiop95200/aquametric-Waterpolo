"""P2-481 : la page de codage permet d'ajouter / modifier / retirer une note par action ; la note est envoyée avec le
codage et ressort dans la colonne note du CSV enregistré (virgule et guillemets gardés, retours à la ligne aplatis)."""
from pathlib import Path

from analytics.app_bridge import validate_payload
from analytics.events import load_events

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _render_block():
    start = SRC.index("function render(){")
    return SRC[start:SRC.index("$('#count')", start)]


def test_row_has_note_button_wired_to_save():
    block = _render_block()
    assert 'class="evNoteBtn"' in block
    assert "const[bp,bn,bd]=" in block  # ordre des boutons : revoir, note, supprimer (supprimer reste le dernier)
    handler = block[block.index("bn.onclick="):block.index("// P2-482")]
    assert "prompt(" in handler and "e.note||''" in handler
    assert "slice(0,200)" in handler and "delete e.note" in handler
    assert "save()" in handler and "render()" in handler
    assert "if(r===null)return" in handler  # « Annuler » ne touche à rien


def test_note_saved_in_csv_and_reloaded():
    payload = {"events": [
        {"periode": 1, "chrono": "7:00", "equipe": "A", "joueur": "4", "type": "perte", "issue": "",
         "note": 'mauvaise passe, "longue"'},
        {"periode": 1, "chrono": "6:30", "equipe": "B", "joueur": "7", "type": "tir", "issue": "but", "situation": "egalite"},
    ], "equipes": ["Alpha", "Beta"]}
    text, parsed, errors, _ = validate_payload(payload)
    assert not errors
    events, errs = load_events(text)
    assert not errs
    assert events[0]["note"] == 'mauvaise passe, "longue"'
    assert events[1].get("note", "") == ""
