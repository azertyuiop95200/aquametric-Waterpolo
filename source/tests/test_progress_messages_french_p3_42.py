"""P3-42 : messages de progression des moteurs d'analyse (passage rapide, capture accélérée, images capturées)
en français et décimales à la virgule — ils s'affichent sur la page de progression et le rapport."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ("rapid_match_analysis.py", "mosaic_match_analysis.py", "live_frame_match_analysis.py")
ENGLISH = re.compile(r"\b(complete|started|samples|observations from|probes|Turbo analysis|Fast|Focused OCR|Targeted OCR)\b")


def _messages(src):
    for m in re.finditer(r"message\s*=\s*\(?\s*((?:f?\"[^\"\n]*\"\s*)+)\)?", src):
        yield m.group(1)


def test_job_messages_are_french():
    for name in FILES:
        src = (ROOT / "services" / name).read_text(encoding="utf-8")
        msgs = list(_messages(src))
        assert msgs, name
        for msg in msgs:
            text = re.sub(r"\{[^}]*\}", "", msg)  # code interpolé hors champ
            assert not ENGLISH.search(text), (name, msg)
            assert ":.1f}" not in msg, (name, msg)


def test_minutes_use_french_decimals():
    rapid = (ROOT / "services" / "rapid_match_analysis.py").read_text(encoding="utf-8")
    mosaic = (ROOT / "services" / "mosaic_match_analysis.py").read_text(encoding="utf-8")
    assert "{dec(source_duration_seconds / 60)} min de vidéo" in rapid
    assert "{dec(source_duration / 60)} min de vidéo" in mosaic
    # P3-66 : forme accordée au nombre (« 0 moment candidat », « 3 moments candidats »).
    accorded = "nb(len(candidates), 'moment candidat', 'moments candidats')} à vérifier"
    assert accorded in rapid and accorded in mosaic
