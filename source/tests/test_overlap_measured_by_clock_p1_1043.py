"""P1-1043 (reste de P1-1013) : deux vidéos d'un même match qui se recouvrent : le recouvrement est MESURÉ par le chrono
du tableau lu aux deux bouts et dit dans le rapport ; rien n'est affirmé sans lectures concordantes."""
from services.youtube_parts import aggregate_captures, measured_overlap
from tests.test_goals_across_video_parts_p1_865 import _capture


def _clocked(start, end, *, step=6, frozen=None):
    """Lectures de ``start`` à ``end`` (instants du match) : période 1, chrono 8:00 qui décroît ; ``frozen`` = (a, b) :
    chrono arrêté entre a et b (temps mort)."""
    out = []
    for t in range(start + 2, end, step):
        game = t
        if frozen and t >= frozen[0]:
            game = frozen[0] if t < frozen[1] else t - (frozen[1] - frozen[0])
        clk = max(0, 480 - game)
        out.append({"second": float(t - start), "home_score": 0, "away_score": 0, "ocr_confidence": .9,
                    "period": 1, "clock_seconds": clk, "raw_text": "ROUEN 0 - 0 NICE"})
    return out


def test_overlap_of_40_s_is_measured_and_said():
    # vidéo 1 : 0–300 s ; vidéo 2 reprise à 260 s (placée à 300 s dans la chronologie : 40 s de recouvrement)
    auto = aggregate_captures([_capture(1, 0.0, _clocked(0, 300)), _capture(2, 300.0, _clocked(260, 470))], 2)["automatic"]
    assert auto["overlaps"] == [{"parts": [1, 2], "seconds": 40.0}]
    assert any("reprend environ 40 s avant la fin de la vidéo 1" in str(x) for x in auto["limitations"])


def test_videos_that_follow_each_other_have_no_overlap():
    auto = aggregate_captures([_capture(1, 0.0, _clocked(0, 300)), _capture(2, 300.0, _clocked(300, 470))], 2)["automatic"]
    assert "overlaps" not in auto
    assert not any("Recouvrement mesuré" in str(x) for x in auto["limitations"])


def test_frozen_clock_alone_is_never_taken_for_an_overlap():
    # le chrono reste arrêté sur la jonction (temps mort) : la même valeur lue des deux côtés ne prouve rien
    before = [{"second": float(t), "period": 1, "clock_seconds": 200} for t in range(250, 300, 6)]
    after = [{"second": float(t), "period": 1, "clock_seconds": 200} for t in range(300, 340, 6)]
    assert measured_overlap(before, after) is None


def test_too_few_or_discordant_readings_are_not_enough():
    a = [{"second": 10.0, "period": 1, "clock_seconds": 100}, {"second": 16.0, "period": 1, "clock_seconds": 94}]
    b = [{"second": 50.0, "period": 1, "clock_seconds": 100}, {"second": 56.0, "period": 1, "clock_seconds": 94}]
    assert measured_overlap(a, b) is None  # 2 paires seulement
    a3 = a + [{"second": 22.0, "period": 1, "clock_seconds": 88}, {"second": 28.0, "period": 2, "clock_seconds": 82}]
    b3 = b + [{"second": 200.0, "period": 1, "clock_seconds": 88}, {"second": 300.0, "period": 2, "clock_seconds": 82}]
    assert measured_overlap(a3, b3) is None  # écarts discordants (lectures fausses) : rien affirmé
    # chrono qui ne se lit pas (période absente) : rien
    assert measured_overlap([dict(r, period=None) for r in a3], b3) is None


def test_overlap_with_timeout_inside_is_still_measured():
    rows1 = _clocked(0, 300, frozen=(270, 290))
    rows2 = _clocked(250, 470, frozen=(270, 290))
    for r in rows2:
        r["second"] = r["second"]  # instants de la vidéo 2
    auto = aggregate_captures([_capture(1, 0.0, rows1), _capture(2, 300.0, rows2)], 2)["automatic"]
    assert auto["overlaps"] == [{"parts": [1, 2], "seconds": 50.0}]
