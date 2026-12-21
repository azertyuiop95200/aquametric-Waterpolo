"""P3-93 : nombres décimaux affichés à la française (virgule) dans les gabarits qui utilisaient '%.1f' brut."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_export_media_times_use_decimal_comma():
    env = Environment(loader=FileSystemLoader(TEMPLATES))
    html = env.get_template("analysis_export_media.html").render(export_media=[
        {"title": "Pic", "start_second": 0.0, "end_second": 6.1, "second": 2.04, "note": "", "file_url": "/x.mp4"}])
    assert "0,0–6,1 s · moment repéré à 2,0 s" in html


def test_visible_decimals_are_not_left_with_a_dot():
    import re
    for name in ("analysis_export_media.html", "competitions.html", "local_match_report.html", "match_tracking.html",
                 "tracking3d_calibrate.html", "tracking3d_result.html", "tactics.html"):
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        for m in re.finditer(r"'%\.[12]f'\|format\(", text):
            # chaque décimal affiché passe par replace('.', ',') (les ancres #t= des liens ne sont pas dans ces gabarits)
            assert "replace('.', ',')" in text[m.start():m.start() + 120], (name, text[m.start():m.start() + 80])
