"""P3-1252 : chrono « même chrono » du journal de codage lisible en thème sombre (contraste ≥ 4,5:1)."""
import re
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _lum(hex_color):
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_same_clock_colour_contrast_in_both_themes():
    light = re.search(r"\.evClock\[data-same-clock\]\{color:#([0-9a-f]{6})", HTML).group(1)
    dark = re.search(r"prefers-color-scheme:dark\)\{\.evClock\[data-same-clock\]\{color:#([0-9a-f]{6})", HTML).group(1)
    assert _ratio(light, "ffffff") >= 4.5
    assert _ratio(dark, "1b1e22") >= 4.5 and _ratio(dark, "121417") >= 4.5
