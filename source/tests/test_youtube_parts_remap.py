"""P1-122 : liste des parties YouTube modifiée après codage — les instants codés suivent leur action."""
from services import youtube_parts as yp

A = {"video_id": "a", "duration_s": 600}
B = {"video_id": "b", "duration_s": 300}
C = {"video_id": "c", "duration_s": 400}


def test_part_inserted_before_shifts_instants_of_following_videos():
    assert yp.remap([A, B], [A, C, B], 650) == (1050.0, True)   # 50 s dans b : b commence maintenant à 1000
    assert yp.remap([A, B], [A, C, B], 10) == (10, True)        # dans a : inchangé
    assert yp.remap([A, B], [B, A], 10) == (310.0, True)        # réordonné


def test_removed_video_or_unknown_new_offset_is_reported_not_kept_silently():
    assert yp.remap([A, B], [A], 650) == (650, False)
    unknown = {"video_id": "c", "duration_s": None}
    assert yp.remap([A, B], [unknown, A, B], 10) == (10, False)  # décalage de a désormais inconnu
    assert yp.remap([{"video_id": "a", "duration_s": None}], [A, B], 42) == (42, True)


def test_unanchored_instant_left_unchanged():
    assert yp.remap([A, B], [C, A, B], 2000) == (2000, True)  # au-delà des parties calées : rien à recaler


def test_remap_video_seconds_on_coding_csv():
    csv_text = "periode,chrono,type,video_s\n1,7:00,tir,12\n2,6:00,but,650\n3,5:00,tir,\n"
    out, moved, lost = yp.remap_video_seconds(csv_text, [A, B], [A, C, B])
    assert (moved, lost) == (1, 0)
    rows = out.strip().split("\n")
    assert rows[1].endswith(",12") and rows[2].endswith(",1050") and rows[3].endswith(",")
    same, moved, lost = yp.remap_video_seconds(csv_text, [A, B], [A])
    assert same == csv_text and (moved, lost) == (0, 1)
    dropped, moved, lost = yp.remap_video_seconds(csv_text, [A, B], [A], drop_lost=True)
    assert lost == 1 and dropped.strip().split("\n")[2].endswith(",but,")
    assert yp.remap_video_seconds("", [A], [B]) == ("", 0, 0)
