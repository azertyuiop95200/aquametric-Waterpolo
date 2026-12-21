"""P2-480 : la liste des actions de la page de codage montre la note codée (raison d'une perte importée…), échappée."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def test_render_row_shows_escaped_note():
    row = SRC[SRC.index("function render(){"):]
    row = row[:row.index("\n", row.index("tr.innerHTML="))]
    assert "e.note?" in row and "esc(e.note)" in row and 'class="evNote"' in row
