"""P2-224 : vidéo importée en plusieurs fichiers — les extraits et candidats de la page résultat ne donnaient que
l'instant dans la vidéo assemblée (« 00:21 »), introuvable dans les fichiers du club. Chaque ligne indique maintenant
le fichier d'origine et l'instant dans ce fichier ; une fenêtre à cheval sur deux fichiers est signalée. Le résumé de
l'extrait n'est plus répété quand la note de l'extrait est identique."""
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analysis_result_clean_v2 import _with_video_part

PARTS = [{"index": 1, "name": "q1.mp4", "offset": 0.0, "duration": 20.0},
         {"index": 2, "name": "q2.mp4", "offset": 20.0, "duration": 12.0}]


def test_each_row_names_its_source_file_and_local_time():
    rows = [{"second": 8.0, "end_second": 14.0}, {"second": 21.0, "end_second": 27.0},
            {"second": 16.0, "start_second": 13.8, "end_second": 20.1}, {"second": 17.0, "end_second": 20.0}]
    out = _with_video_part(rows, PARTS)
    assert out[0]["video_part"] == {"index": 1, "name": "q1.mp4", "local_second": 8.0}
    assert out[1]["video_part"] == {"index": 2, "name": "q2.mp4", "local_second": 1.0}
    assert out[2]["video_part"]["spans_to"] == 2
    assert "spans_to" not in out[3]["video_part"]  # finit exactement à la jonction : reste dans le fichier 1
    assert "video_part" not in rows[0]  # lignes d'origine non modifiées


def test_single_file_or_unreadable_rows_are_left_alone():
    rows = [{"second": 3.0}]
    assert _with_video_part(rows, PARTS[:1]) == rows
    assert _with_video_part([{"second": "x"}, "brut"], PARTS) == [{"second": "x"}, "brut"]
    assert _with_video_part(None, PARTS) == []


def test_template_shows_the_file_and_hides_duplicate_clip_note():
    html = (Path(__file__).resolve().parents[1] / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
    assert "s.video_part.spans_to" in html and "c.video_part.index" in html
    assert "s.clip_note and s.clip_note != s.summary" in html
