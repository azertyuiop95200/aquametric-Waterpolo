"""P2-1450 : export ZIP d'une vidéo assemblée (Q1.mp4 + Q2.mp4) — sequence_manifest.csv et scoring_sequences.csv
situent aussi chaque instant dans son fichier d'origine (fichier_partie / instant_fichier_s), comme les CSV
d'événements, de candidats, d'actions et de preuves (P2-527). Avant : seulement l'instant de la vidéo assemblée."""
import csv
import io
import os
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.deep_analysis_sequences import append_sequence_manifest
from services.team_scoring_patterns import append_scoring_patterns_to_zip

PARTS = [{"index": 1, "name": "Q1.mp4", "offset": 0.0, "duration": 30.0},
         {"index": 2, "name": "Q2.mp4", "offset": 30.0, "duration": 30.0}]
CARD = {"kind": "automatic", "title": "But candidat", "second": 45.29, "start_second": 40.29, "end_second": 52.29,
        "confidence": 0.78, "confidence_label": "MOYENNE", "phase": "", "source": "rapid", "downloadable": True,
        "summary": "Bandeau 1-0 → 2-0"}
REPORT = {"team": {"goal_sequences": [{"second": 16.5, "period": 1, "phase": "", "scorer": "#5", "signature": "s",
                                       "source": "codé", "media": {}}]}, "opponent": {}}


def _rows(buffer, name):
    with zipfile.ZipFile(buffer) as archive:
        return list(csv.DictReader(io.StringIO(archive.read(f"R/04_sequences/{name}").decode())))


def _zip():
    buffer = io.BytesIO()
    zipfile.ZipFile(buffer, "w").close()
    return buffer


def test_assembled_video_locates_sequences_in_their_source_file():
    buffer = append_sequence_manifest(_zip(), [CARD], "R", PARTS)
    row = _rows(buffer, "sequence_manifest.csv")[0]
    assert (row["fichier_partie"], float(row["instant_fichier_s"])) == ("2 · Q2.mp4", 15.29)
    buffer = append_scoring_patterns_to_zip(_zip(), REPORT, "R", PARTS)
    row = _rows(buffer, "scoring_sequences.csv")[0]
    assert (row["fichier_partie"], float(row["instant_fichier_s"])) == ("1 · Q1.mp4", 16.5)


def test_single_file_or_no_parts_keeps_the_former_columns():
    for parts in (None, [], PARTS[:1]):
        assert "fichier_partie" not in _rows(append_sequence_manifest(_zip(), [CARD], "R", parts), "sequence_manifest.csv")[0]
        assert "fichier_partie" not in _rows(append_scoring_patterns_to_zip(_zip(), REPORT, "R", parts), "scoring_sequences.csv")[0]
    # Appel historique à 3 arguments : inchangé.
    assert _rows(append_sequence_manifest(_zip(), [CARD], "R"), "sequence_manifest.csv")[0]["second"] == "45.29"
