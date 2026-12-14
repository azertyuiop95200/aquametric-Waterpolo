"""P3-425 : « Importer » de la barre du journal de codage atteignable au clavier (vrai bouton, pas un <u> dans un label)."""
import re
from pathlib import Path

TPL = Path(__file__).resolve().parents[1] / "templates" / "match_coding.html"


def test_import_is_a_keyboard_button_wired_to_the_file_input():
    html = TPL.read_text(encoding="utf-8")
    assert re.search(r'<button type="button" id="impBtn"[^>]*>Importer</button>', html)
    assert "<u style=\"cursor:pointer\">Importer</u>" not in html
    field = re.search(r'<input type="file" id="imp"[^>]*>', html).group(0)
    assert "hidden" in field and 'aria-label="' in field
    assert "$('#impBtn').onclick=()=>$('#imp').click();" in html
