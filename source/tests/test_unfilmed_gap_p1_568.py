"""P1-568 : morceau du match absent de la vidéo entre deux lectures de la MÊME période (deux fichiers / parties qui ne
se suivent pas, coupure de diffusion ou de capture). Le chrono de période ne peut pas avancer plus vite que la vidéo :
« Q2 5:00 » à 120 s puis « Q2 3:00 » à 130 s = 2 min de jeu en 10 s de vidéo. Avant, un but marqué pendant ce morceau
était compté comme but VU, avec une fenêtre vidéo (120–130 s) qui ne le montre pas.
"""
from services.autonomous_engine import build_auto_summary, infer_candidates
from services.scoreboard_ocr import parse_scoreboard_text


def r(second, text):
    return {"second": float(second), "ocr_confidence": 0.9, **parse_scoreboard_text(text)}


def _goals(cands):
    return [c for c in cands if c.event_type.startswith("goal_candidate")]


def _windows(cands):
    return [c for c in cands if c.event_type.startswith("score_change_window")]


PART1 = [r(0, "Q2 7:00 CNM 3-2 GWP"), r(20, "Q2 6:40 CNM 3-2 GWP"), r(60, "Q2 6:00 CNM 3-2 GWP"),
         r(120, "Q2 5:00 CNM 3-2 GWP")]


def test_goal_scored_in_missing_footage_is_not_counted_but_kept_as_window():
    rows = PART1 + [r(130, "Q2 3:00 CNM 4-2 GWP"), r(140, "Q2 2:50 CNM 4-2 GWP"), r(160, "Q2 2:30 CNM 4-2 GWP")]
    cands = infer_candidates(rows, [])
    assert _goals(cands) == []
    [window] = _windows(cands)
    assert window.evidence["before"] == [3, 2] and window.evidence["after"] == [4, 2]
    gap = window.evidence["unfilmed_gap"]
    assert gap["clock_before"] == 300 and gap["clock_after"] == 180 and gap["video_elapsed_s"] == 10.0
    assert gap["missing_play_s"] == 110.0
    assert "absentes de la vidéo" in window.summary and "non compté" in window.summary
    assert "5:00" in window.summary and "3:00" in window.summary
    assert window.evidence["counting_rule"] == "not counted as a confirmed goal"
    assert build_auto_summary(rows, [], cands)["goal_candidates"] == 0


def test_away_goal_in_missing_footage_also_not_counted():
    rows = PART1 + [r(130, "Q2 3:00 CNM 3-3 GWP"), r(140, "Q2 2:50 CNM 3-3 GWP"), r(160, "Q2 2:30 CNM 3-3 GWP")]
    cands = infer_candidates(rows, [])
    assert _goals(cands) == [] and len(_windows(cands)) == 1


def test_continuous_footage_with_stopped_clock_still_counts_the_goal():
    # Chrono arrêté longtemps (exclusion, temps mort) puis reprise : rien ne manque, le but reste compté.
    rows = PART1 + [r(150, "Q2 5:00 CNM 3-2 GWP"), r(180, "Q2 4:40 CNM 4-2 GWP"), r(190, "Q2 4:30 CNM 4-2 GWP"),
                    r(200, "Q2 4:20 CNM 4-2 GWP")]
    cands = infer_candidates(rows, [])
    [goal] = _goals(cands)
    assert "unfilmed_gap" not in goal.evidence and "absentes" not in goal.summary


def test_clock_running_at_video_speed_with_sparse_readings_still_counts():
    # Lectures espacées (110 s de vidéo, 100 s de chrono) : rien ne manque.
    rows = PART1 + [r(230, "Q2 3:20 CNM 4-2 GWP"), r(240, "Q2 3:10 CNM 4-2 GWP"), r(250, "Q2 3:00 CNM 4-2 GWP")]
    assert len(_goals(infer_candidates(rows, []))) == 1


def test_small_excess_within_tolerance_still_counts():
    # 25 s de chrono pour 10 s de vidéo : sous la tolérance (OCR, arrondis), le but reste compté.
    rows = PART1 + [r(130, "Q2 4:35 CNM 4-2 GWP"), r(140, "Q2 4:25 CNM 4-2 GWP"), r(150, "Q2 4:15 CNM 4-2 GWP")]
    assert len(_goals(infer_candidates(rows, []))) == 1


def test_single_misread_clock_after_the_jump_does_not_demote_the_goal():
    # « 4:50 » mal lu « 1:50 » sur la seule lecture du nouveau score, la suivante (4:40) le dément : pas de coupure.
    rows = PART1 + [r(130, "Q2 1:50 CNM 4-2 GWP"), r(140, "Q2 4:40 CNM 4-2 GWP"), r(150, "Q2 4:30 CNM 4-2 GWP")]
    cands = infer_candidates(rows, [])
    assert all("unfilmed_gap" not in c.evidence and "absentes" not in c.summary for c in cands)


def test_single_misread_clock_before_the_jump_does_not_demote_the_goal():
    # « 4:58 » mal lu « 7:58 » juste avant le but, la lecture précédente (5:00 à 120 s) le dément.
    rows = PART1 + [r(122, "Q2 7:58 CNM 3-2 GWP"), r(130, "Q2 4:50 CNM 4-2 GWP"), r(140, "Q2 4:40 CNM 4-2 GWP"),
                    r(150, "Q2 4:30 CNM 4-2 GWP")]
    cands = infer_candidates(rows, [])
    assert all("unfilmed_gap" not in c.evidence for c in cands)


def test_gap_without_corroborating_neighbour_keeps_previous_behaviour():
    # Une seule lecture après la jonction : coupure non corroborée, comportement inchangé (but compté).
    rows = PART1 + [r(130, "Q2 3:00 CNM 4-2 GWP")]
    cands = infer_candidates(rows, [])
    assert all("unfilmed_gap" not in c.evidence for c in cands)


def test_gap_without_score_change_creates_nothing():
    rows = PART1 + [r(130, "Q2 3:00 CNM 3-2 GWP"), r(140, "Q2 2:50 CNM 3-2 GWP"), r(150, "Q2 2:40 CNM 3-2 GWP")]
    cands = infer_candidates(rows, [])
    assert _goals(cands) == [] and _windows(cands) == []


def test_later_goal_after_the_gap_is_counted_normally():
    rows = PART1 + [r(130, "Q2 3:00 CNM 4-2 GWP"), r(140, "Q2 2:50 CNM 4-2 GWP"), r(160, "Q2 2:30 CNM 4-2 GWP"),
                    r(180, "Q2 2:10 CNM 4-3 GWP"), r(190, "Q2 2:00 CNM 4-3 GWP"), r(200, "Q2 1:50 CNM 4-3 GWP")]
    cands = infer_candidates(rows, [])
    [goal] = _goals(cands)
    assert goal.evidence["after"] == [4, 3] and "unfilmed_gap" not in goal.evidence
    assert len(_windows(cands)) == 1


def test_double_speed_capture_is_not_taken_for_missing_footage():
    # Capture d'onglet accélérée ×2 lue avant remise à l'échelle : 2 s de jeu par seconde de capture, rien ne manque.
    # Chrono arrêté autour des deux lectures (faute) : chacune est corroborée par sa voisine.
    rows = [r(0, "Q2 7:00 CNM 3-2 GWP"), r(55, "Q2 5:00 CNM 3-2 GWP"), r(60, "Q2 5:00 CNM 3-2 GWP"),
            r(100, "Q2 3:40 CNM 4-2 GWP"), r(105, "Q2 3:40 CNM 4-2 GWP"), r(115, "Q2 3:20 CNM 4-2 GWP")]
    # Lu à l'échelle 1 : 80 s de jeu en 40 s de capture = coupure ; à l'échelle 2 (vraie vitesse) : rien ne manque.
    assert _goals(infer_candidates(rows, [])) == []
    assert len(_goals(infer_candidates(rows, [], time_scale=2.0))) == 1


def test_double_speed_capture_still_detects_a_real_gap():
    rows = [r(0, "Q2 7:00 CNM 3-2 GWP"), r(10, "Q2 6:40 CNM 3-2 GWP"), r(30, "Q2 6:00 CNM 3-2 GWP"),
            r(60, "Q2 5:00 CNM 3-2 GWP"), r(65, "Q2 3:00 CNM 4-2 GWP"), r(70, "Q2 2:50 CNM 4-2 GWP"),
            r(80, "Q2 2:30 CNM 4-2 GWP")]
    [window] = _windows(infer_candidates(rows, [], time_scale=2.0))
    assert window.evidence["unfilmed_gap"]["video_elapsed_s"] == 10.0
