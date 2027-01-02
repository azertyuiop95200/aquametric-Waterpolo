"""P3-2840 (sonde 724) : avis d'import d'un tableau d'équipes de période déclarée SOUS le codage (« buts du tableau
Granville 0 – 0 Lille, buts codés en P3 Granville 1 – 0 Lille : écart pour Granville (but manquant, en trop ou mal
attribué ?) ») alors que le tableau de score lu par la vidéo montre ce but codé : le dire (tableau d'équipes plutôt à
vérifier)."""
from analytics.box_score import board_confirms_team_sheet_period_gap

NAMES = {"A": "Granville", "B": "Lille"}
CHECK = ("equipes_q3.csv : tableau de totaux par équipe déclaré P3 — buts du tableau Granville 0 – 0 Lille, buts codés "
         "en P3 Granville 1 – 0 Lille : écart pour Granville (but manquant, en trop ou mal attribué ?) — à vérifier")


def _obs(second, home, away, period, clock):
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93}


def _readings():
    return [_obs(t, 3 if t > 234 else 2, 1, 3, int(478 - (t - 209.2)))
            for t in (209.2, 213.2, 217.2, 221.2, 225.2, 229.2, 233.2, 236.4, 240.4, 244.4)]


def _goal(team, period, chrono, video_s):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": chrono, "video_s": video_s}


def test_period_sheet_below_coding_board_shows_the_goal():
    out = board_confirms_team_sheet_period_gap([CHECK, "autre point"], [_goal("A", 3, 450, 235)], NAMES, _readings(),
                                               "left")
    assert out == [CHECK[:-len(" — à vérifier")] + " — pour Granville, le tableau de score lu par la vidéo montre ce but "
                   "codé en P3 (2–1 → 3–1 entre 233,2 s et 236,4 s de la vidéo) : le tableau d'équipes est plutôt à "
                   "vérifier — à vérifier", "autre point"]
    # Deux buts codés en P3, un seul vu au tableau : dit, sans conclure sur le tableau d'équipes.
    two = CHECK.replace("Granville 1 – 0 Lille : écart", "Granville 2 – 0 Lille : écart")
    out = board_confirms_team_sheet_period_gap([two], [_goal("A", 3, 450, 235), _goal("A", 3, 470, 212)], NAMES,
                                               _readings(), "left")
    assert "montre un de ces buts codés en P3" in out[0] and "plutôt à vérifier" not in out[0]


def test_unchanged_without_proof():
    events = [_goal("A", 3, 450, 235)]
    assert board_confirms_team_sheet_period_gap([CHECK], events, NAMES, _readings(), None) == [CHECK]
    assert board_confirms_team_sheet_period_gap([CHECK], events, NAMES, _readings(), "right") == [CHECK]
    assert board_confirms_team_sheet_period_gap([CHECK], events, NAMES, [], "left") == [CHECK]
    above = CHECK.replace("buts du tableau Granville 0 – 0", "buts du tableau Granville 2 – 0")  # tableau au-dessus
    assert board_confirms_team_sheet_period_gap([above], events, NAMES, _readings(), "left") == [above]
