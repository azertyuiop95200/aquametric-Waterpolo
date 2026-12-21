"""P2-284 (passage 181, relecture Chromium 390 px) : la liste des matchs (tableau de 8 colonnes non enveloppé, page de
804 px) et la page « Coder le match » (colonne de grille 1fr sans minmax(0, …), 428 px) débordaient sur mobile."""
from pathlib import Path

TPL = Path(__file__).resolve().parents[1] / "templates"


def test_matches_table_scrolls_inside_wrapper():
    s = (TPL / "matches.html").read_text(encoding="utf-8")
    assert '<div class="table-wrap" id="matchesTable"><table>' in s
    assert s.index('id="matchesTable"') < s.index('</table></div>')


def test_coding_grid_column_can_shrink_on_mobile():
    s = (TPL / "match_coding.html").read_text(encoding="utf-8")
    assert '@media(max-width:980px){.wrap{grid-template-columns:minmax(0,1fr)}}' in s
