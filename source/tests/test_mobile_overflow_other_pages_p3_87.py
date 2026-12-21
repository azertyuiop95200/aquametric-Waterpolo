"""P3-87 (passage 182, Chromium 390 px) : /player-intelligence (415 px), /national-teams (768), /scouting (414) et
/transfer-watch (719) débordaient : grilles à colonne min-content, tableau défilant portant lui-même min-width:680px."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "static" / "simple.css").read_text(encoding="utf-8")


def _mobile_block():
    m = re.search(r"/\* P3-87.*?\*/\s*(@media\(max-width:900px\)\{.*\}\})", CSS, re.S)
    assert m, "bloc mobile P3-87 absent de simple.css (dernière feuille chargée)"
    return m.group(1)


def test_scroll_containers_no_longer_force_their_own_width():
    assert ".transfer-table,.roster-table,.coverage-table{min-width:0!important}" in _mobile_block()


def test_grids_can_shrink_to_phone_width():
    block = _mobile_block()
    assert ".aq-page,.intel-grid,.scout-grid{grid-template-columns:minmax(0,1fr)!important}" in block
    assert ".intel-card{grid-template-columns:45px minmax(0,1fr)!important}" in block


def test_simple_css_is_loaded_last():
    base = (Path(__file__).resolve().parents[1] / "templates" / "base.html").read_text(encoding="utf-8")
    links = re.findall(r"static/([a-z0-9_-]+\.css)", base)
    assert links[-1] == "simple.css"
