"""P1-222 : instant vidéo (video_s) négatif refusé à l'import au lieu d'un lien « ▶ -1:30 » dans le rapport."""
from analytics.app_bridge import merge_csv_files
from analytics.events import load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,video_s\n"


def test_negative_video_s_line_rejected_with_clear_message():
    text, rows, errors, _ = merge_csv_files([("a.csv", HEAD + "1,7:00,A,5,tir,but,-30\n1,6:00,B,3,tir,but,95\n")])
    assert [r["video_s"] for r in rows] == [95.0]
    assert len(errors) == 1 and "video_s négatif" in errors[0] and "ligne 2" in errors[0]


def test_negative_video_s_with_unit_and_comma_rejected():
    _, errors = load_events(HEAD + "1,7:00,A,5,tir,but,\"-3,5 s\"\n")
    assert errors and "video_s négatif" in errors[0]


def test_zero_and_positive_video_s_kept():
    rows, errors = load_events(HEAD + "1,7:00,A,5,tir,but,0\n1,6:00,A,5,tir,arret,12.5\n")
    assert not errors
    assert [r["video_s"] for r in rows] == [0.0, 12.5]


def test_part_relative_video_s_validated_after_offset():
    # Partie 2 décalée de 600 s : 30 s dans la partie = 630 s ; un instant négatif dans la partie reste refusé.
    text = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n1,7:00,A,5,tir,but,30,2\n1,6:00,A,5,tir,but,-700,2\n"
    _, rows, errors, _ = merge_csv_files([("a.csv", text)], part_offsets=[0, 600])
    assert [r["video_s"] for r in rows] == [630.0]
    assert any("video_s négatif" in e for e in errors)
