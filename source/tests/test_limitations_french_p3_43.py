"""P3-43 : limites des analyses automatiques affichées en français dans le rapport principal, même pour
les analyses déjà enregistrées en anglais par les moteurs historiques (capture accélérée, images capturées)."""
import re
from pathlib import Path

from services.limitation_labels import LIMITATIONS_FR, limitation_fr, limitations_fr

ROOT = Path(__file__).resolve().parents[1]
ENGLISH = re.compile(r"\b(the|is|are|remain|remains|stay|require|requires|never|uses|instead|not|were|by|accelerates|reuses)\b")


def _limitation_literals():
    for path in list((ROOT / "services").glob("*.py")) + list(ROOT.glob("*.py")):
        src = path.read_text(encoding="utf-8")
        for block in re.findall(r"limitations_json=json\.dumps\(\[(.*?)\]", src, flags=re.S):
            for text in re.findall(r'"((?:[^"\\]|\\.)+)"', block):
                yield path.name, text


def test_every_english_limitation_has_french_label():
    missing = [(name, text) for name, text in _limitation_literals()
               if ENGLISH.search(text) and "{" not in text and text not in LIMITATIONS_FR]
    assert not missing, missing


def test_translation_keeps_unknown_text_and_dedupes():
    fr = limitation_fr("Unsupported fields remain unmeasured rather than being silently set to zero.")
    assert fr.startswith("Les champs non pris en charge restent non mesurés")
    assert limitation_fr("Texte libre.") == "Texte libre."
    assert limitation_fr(None) is None
    both = limitations_fr([
        "Player identity requires side + visual track; duplicated cap numbers are never merged automatically.",
        "Player identity requires side plus visual track; duplicate cap numbers are never merged automatically.",
        "Autre limite.",
    ])
    assert len(both) == 2 and both[1] == "Autre limite."


def test_french_labels_keep_candidate_wording():
    """Les traductions restent des limites (« à vérifier », « non mesuré »), jamais des affirmations."""
    for en, fr in LIMITATIONS_FR.items():
        assert not ENGLISH.search(fr), fr
        if "candidate" in en:
            assert "candidat" in fr, fr
        if "unmeasured" in en:
            assert "non mesur" in fr, fr


def test_snapshot_payloads_translate_limitations():
    src = (ROOT / "services" / "analysis_product.py").read_text(encoding="utf-8")
    assert '_limitations_fr(_safe_json(vision.limitations_json, []))' in src
    assert '_limitations_fr(_safe_json(auto.limitations_json, []))' in src


def test_secondary_pages_translate_limitations():
    """P3-49 : page « analyse automatique » (main.py, autonomy.html) et espace d'analyse (rapid_analysis_routes)."""
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "limitations=_limitations_fr(limitations)" in main
    rapid = (ROOT / "rapid_analysis_routes.py").read_text(encoding="utf-8")
    assert "auto_limitations = limitations_fr(raw_limits)" in rapid
