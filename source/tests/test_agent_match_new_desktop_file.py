"""Import de fichier(s) vidéo aussi depuis le mode ordinateur (agent P0-6)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_desktop_panel_offers_link_or_multiple_files():
    html = (ROOT / "templates" / "match_new.html").read_text(encoding="utf-8")
    desktop = html.split('id="desktopModePanel"', 1)[1].split('id="phoneModePanel"', 1)[0]
    assert 'id="desktopSource"' in desktop and 'value="file"' in desktop
    assert 'id="desktopVideoFile"' in desktop and 'name="video_file"' in desktop and "multiple" in desktop
    assert 'id="desktopFileSubmit" formaction="/matches" formenctype="multipart/form-data"' in desktop
    phone = html.split('id="phoneModePanel"', 1)[1]
    assert 'id="phoneVideoFile" type="file" name="video_file" multiple' in phone


def test_mode_script_enables_only_the_active_source():
    js = (ROOT / "static" / "analysis-input-mobile.js").read_text(encoding="utf-8")
    assert "desktopFileInput.disabled = !desktopFile" in js
    assert "desktopUrl.disabled = !desktopLink" in js
    assert "$('desktopFileSubmit').disabled = !desktopFile" in js
    assert "'desktopFileSubmit' : 'desktopAnalyzeSubmit'" in js
