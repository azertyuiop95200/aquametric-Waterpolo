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


def test_capture_of_a_part_follows_its_video_when_the_list_changes():
    """P1-125 : la capture d'onglet d'une partie suit SA vidéo (numéro + décalage), vidéo retirée = détachée."""
    assert yp.remap_capture([A, B], [A, C, B], 2) == (3, 1000.0)   # b passe en partie 3, début à 1000 s
    assert yp.remap_capture([A, B], [B, A], 2) == (1, 0.0)         # réordonné
    assert yp.remap_capture([A, B], [A], 2) == (0, None)           # vidéo retirée : détachée
    assert yp.remap_capture([A, B], [A, B], 5) == (0, None)        # partie inconnue de l'ancienne liste
    unknown = {"video_id": "c", "duration_s": None}
    assert yp.remap_capture([A, B], [A, unknown, B], 2) == (3, None)  # début de b désormais inconnu


def test_capture_offset_uses_stored_value_or_current_list_never_a_guess():
    assert yp.capture_offset([A, B], 2, 600.0) == 600.0
    assert yp.capture_offset([A, B], 2, -1) == 600.0               # non calée à l'enregistrement, calée maintenant
    unknown = {"video_id": "c", "duration_s": None}
    assert yp.capture_offset([A, unknown, B], 3, -1) is None       # toujours pas calée
    assert yp.capture_offset([A, B], 0, 0.0) is None               # détachée
