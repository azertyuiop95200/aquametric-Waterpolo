"""P2-246 : match importé en plusieurs fichiers vidéo — la chronologie unifiée et la chronologie codée n'indiquaient que
l'instant dans la vidéo assemblée (« 00:35 »), introuvable dans les fichiers du club. Chaque ligne placée indique
maintenant le fichier d'origine et l'instant dans ce fichier ; une ligne sans instant ne reçoit aucune partie."""
from types import SimpleNamespace

import analysis_result_clean_v2 as page

PARTS = [{"index": 1, "name": "Periode 1.mp4", "offset": 0.0, "duration": 30.0},
         {"index": 2, "name": "Periode 2.mp4", "offset": 30.0, "duration": 31.0}]
CODED = [dict(periode=1, chrono="07:40", equipe="A", joueur="4", type="tir", issue="but", video_s=5.0),
         dict(periode=2, chrono="07:30", equipe="A", joueur="4", type="tir", issue="but", video_s=35.0),
         dict(periode=2, chrono="06:00", equipe="B", joueur="9", type="tir", issue="arret", video_s=None)]


def _timeline(monkeypatch, parts):
    monkeypatch.setattr(page, "_video_parts", lambda match: parts)
    monkeypatch.setattr(page, "_linked_auto_actions", lambda db, match: [])
    return page._unified_timeline({}, {"timeline": CODED, "names": {"A": "Granville", "B": "Rouen"}},
                                  None, SimpleNamespace(id=1))


def test_rows_show_source_file_and_local_instant(monkeypatch):
    rows = _timeline(monkeypatch, PARTS)["rows"]
    assert rows[0]["video_part"]["index"] == 1 and abs(rows[0]["video_part"]["local_second"] - 5) < 0.01
    assert rows[1]["video_part"]["index"] == 2 and abs(rows[1]["video_part"]["local_second"] - 5) < 0.01
    assert rows[1]["second"] == 35.0  # l'instant du match (liens) n'est pas modifié


def test_untimed_row_and_single_file_get_no_part(monkeypatch):
    rows = _timeline(monkeypatch, PARTS)["rows"]
    assert "video_part" not in rows[2]
    assert all("video_part" not in r for r in _timeline(monkeypatch, PARTS[:1])["rows"])
