"""P2-376 : colonne d'instant vidéo d'un export (« Video » 0:45, « Timecode », « Temps de la vidéo »).

Avant : listée « colonnes non lues », aucun instant vidéo -> aucun lien « ▶ » vers la vidéo / le lien YouTube dans la
liste des buts. « Video » seule n'est lue que si toutes ses valeurs sont des instants h:mm:ss / m:ss (un numéro de
partie « 1 » ou un nom de fichier n'est jamais pris pour des secondes).
"""
import pytest

from analytics.app_bridge import merge_csv_files


def _read(header, value):
    ignored = []
    text = f"Period,Chrono,Team,Cap,Action,Result,{header}\n1,7:00,A,5,Shot,Goal,{value}\n1,6:00,B,3,Shot,Saved,\n"
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("s.csv", text)], conflicts=conflicts)
    assert not errors
    return parsed[0]['video_s'], conflicts


@pytest.mark.parametrize("header,value,seconds", [
    ("Video", "0:45", 45), ("Vidéo", "1:05:10", 3910), ("Timecode", "12:30", 750),
    ("Video TC", "2:00", 120), ("Temps de la vidéo", "0:10", 10), ("Video timestamp", "95", 95),
])
def test_video_time_column_is_read(header, value, seconds):
    video_s, conflicts = _read(header, value)
    assert video_s == seconds
    assert not any(header in c for c in conflicts)


@pytest.mark.parametrize("value", ["1", "part1.mp4", "https://youtu.be/x"])
def test_loose_video_column_never_guessed(value):
    video_s, conflicts = _read("Video", value)
    assert video_s is None
    assert any('Video' in c and 'non lues' in c for c in conflicts)
