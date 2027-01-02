"""P2-2690 (sonde 709) : écart de buts feuille par joueuse / codage (« Lille : 0 but sur la feuille importée, 1 dans le
codage. ») alors que le tableau de score lu par la vidéo montre ce but codé : le dire (la feuille est plutôt à vérifier)."""
from analytics.box_score import board_confirms_goal_gaps

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, home, away, period, clock):
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93}


def _readings():
    # P3 filmée de 209 s à 245 s : 2–1 puis 3–1 entre 233,2 s et 236,4 s.
    return [_obs(t, 3 if t > 234 else 2, 1, 3, int(478 - (t - 209.2)))
            for t in (209.2, 213.2, 217.2, 221.2, 225.2, 229.2, 233.2, 236.4, 240.4, 244.4)]


def _goal(team, period, chrono, video_s):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": chrono, "video_s": video_s}


def test_sheet_below_coding_board_shows_the_goal():
    gaps = ["Granville : 0 but sur la feuille importée, 1 dans le codage."]
    out = board_confirms_goal_gaps(gaps, [_goal("A", 3, 450, 235)], NAMES, _readings(), "left")
    assert out == ["Granville : 0 but sur la feuille importée, 1 dans le codage — le tableau de score lu par la vidéo "
                   "montre ce but codé en P3 (2–1 → 3–1 entre 233,2 s et 236,4 s de la vidéo) : la feuille est plutôt à "
                   "vérifier."]
    # Deux buts codés, un seul vu au tableau : dit, sans conclure sur la feuille.
    two = board_confirms_goal_gaps(["Granville : 1 but sur la feuille importée, 2 dans le codage."],
                                   [_goal("A", 3, 450, 235), _goal("A", 1, 60, 30)], NAMES, _readings(), "left")
    assert "montre un de ces buts codés en P3" in two[0] and "plutôt à vérifier" not in two[0]


def test_unchanged_without_proof():
    gaps = ["Granville : 0 but sur la feuille importée, 1 dans le codage."]
    events = [_goal("A", 3, 450, 235)]
    assert board_confirms_goal_gaps(gaps, events, NAMES, _readings(), None) == gaps  # côté du bandeau non prouvé
    assert board_confirms_goal_gaps(gaps, events, NAMES, _readings(), "right") == gaps  # le bandeau montre l'autre équipe
    assert board_confirms_goal_gaps(gaps, events, NAMES, [], "left") == gaps
    above = ["Granville : 2 buts sur la feuille importée, 1 dans le codage."]  # feuille au-dessus du codage
    assert board_confirms_goal_gaps(above, events, NAMES, _readings(), "left") == above
