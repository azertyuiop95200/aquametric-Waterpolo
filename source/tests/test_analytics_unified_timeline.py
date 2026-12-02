"""Vue unique codage + événements vérifiés + candidats vidéo (P2-6). Test pur, sans base."""
from services.unified_timeline import unified_timeline, SOURCE_CANDIDATE, SOURCE_CODED, SOURCE_VERIFIED


def test_sources_are_sorted_by_video_second_and_keep_their_label():
    out = unified_timeline(
        coded=[dict(periode=1, chrono="07:00", equipe="A", joueur="4", type="tir", issue="but", situation="", video_s=95.0),
               dict(periode=1, chrono="06:00", equipe="B", joueur="7", type="tir", issue="but", situation="", video_s=None)],
        verified=[dict(second=40.0, event_type="goal", player="Léa", perspective="for", note="")],
        candidates=[dict(second=60.0, event_type="shot", confidence_label="faible", summary="tir possible")],
        video_actions=[dict(second=10.0, label="Passe", side="against", identity="Bonnet 5", confidence=0.4,
                            counted=False, clip_url="/clip/x")],
        names={"A": "Nous", "B": "Eux"})
    rows = out["rows"]
    assert [r["source"] for r in rows] == [SOURCE_CANDIDATE, SOURCE_VERIFIED, SOURCE_CANDIDATE, SOURCE_CODED, SOURCE_CODED]
    assert [r["video_time"] for r in rows] == ["00:10", "00:40", "01:00", "01:35", ""]
    assert rows[0]["url"] == "/clip/x" and "non comptée" in rows[0]["detail"]
    assert rows[3]["team"] == "Nous" and rows[3]["match_time"] == "P1 07:00" and rows[4]["team"] == "Eux"
    assert out["counts"] == {SOURCE_CODED: 2, SOURCE_VERIFIED: 1, SOURCE_CANDIDATE: 2}
    assert out["untimed"] == 1 and out["sources"] == 3 and not out["truncated"]


def test_nothing_is_merged_or_invented():
    out = unified_timeline(coded=[dict(periode=1, chrono="07:00", equipe="A", type="tir", issue="but", video_s=12)],
                           candidates=[dict(second=12, event_type="shot")])
    assert out["total"] == 2  # même instant, deux sources : deux lignes, aucune fusion automatique
    assert unified_timeline()["rows"] == [] and unified_timeline()["sources"] == 0


def test_truncation_and_bad_seconds():
    out = unified_timeline(candidates=[dict(second=i, event_type="x") for i in range(5)] + [dict(second="?", event_type="y")],
                           max_rows=3)
    assert out["total"] == 6 and out["truncated"] and len(out["rows"]) == 3 and out["untimed"] == 1
