"""P3-2472 : points d'import trop longs (avis gardé en session) coupés au caractère, en plein mot
(« … feuille Granville 2 – 1 Li ») : désormais coupés à la fin d'un mot, avec « … », sans dépasser la limite."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_clip_word_boundary():
    from match_stats_routes import _clip
    text = "par période — MT1 (P1–P2) : feuille Granville 2 – 1 Lille, codé Granville 2 – 1 Lille " * 20
    out = _clip(text, 400)
    assert len(out) <= 400 and out.endswith(" …")
    assert text.startswith(out[:-2])
    assert text[len(out) - 2] in " ,;:—–-("  # fin d'un mot
    assert _clip("court", 400) == "court"
    assert _clip("", 10) == ""


def test_clip_never_cuts_inside_word():
    from match_stats_routes import _clip
    text = " ".join(["Granville"] * 100)
    out = _clip(text, 100)
    assert out[:-2].split(" ")[-1] == "Granville"
