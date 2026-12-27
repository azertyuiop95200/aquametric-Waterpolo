"""P1-1526 : but marqué pendant un morceau absent de la vidéo (2ᵉ fichier commencé en cours de Q2, bandeau 1–0 → 1–1 au
saut ; sonde du passage 570). Le contrôle du score disait « Le codage s'arrête avec la vidéo : des buts des moments
filmés manquent au codage » et le contrôle des buts « but oublié au codage », alors que ce but ne se voit pas : codage
juste pour les moments filmés. C'est dit maintenant (sous l'hypothèse de durée quand elle est supposée)."""
from analytics.app_bridge import score_check, unfilmed_goal_pieces
from analytics.scoreboard_clock import board_goals_messages, video_jump_between

ASSUMED = {"assumed_period_starts": [{"kind": "period_start", "period": 1, "clock_after": 356, "score_before": [1, 0],
                                      "score_after": [1, 1], "assumed_length": 480}], "unfilmed_gaps": []}
OCR = {"left": 2, "right": 1, "second": 179.8}


def test_ecart_explique_par_le_but_non_filme():
    pieces = unfilmed_goal_pieces(ASSUMED)
    assert pieces[0]["label"] == "début de Q2 (si les périodes durent 8:00) → Q2 5:56"
    check = score_check({"A": 2, "B": 0}, OCR, missing_periods=[3, 4], a_side="left", unfilmed_pieces=pieces)
    assert check["status"] == "partiel" and check["unfilmed_goals"] == 1
    assert check["message"].startswith("Le score codé (2–0) correspond aux buts marqués pendant la vidéo si les périodes "
                                       "durent 8:00 (durée non réglée) : le tableau affiche 2–1 à 180 s, dont le but marqué "
                                       "pendant un morceau absent de la vidéo (début de Q2 (si les périodes durent 8:00) → "
                                       "Q2 5:56, score lu 1–0 avant, 1–1 après)")


def test_morceau_prouve_et_ecarts_non_expliques():
    proven = {"unfilmed_gaps": [{"period": 2, "clock_before": 300, "clock_after": 180, "score_before": [1, 0],
                                 "score_after": [1, 1]}]}
    pieces = unfilmed_goal_pieces(proven)
    msg = score_check({"A": 2, "B": 0}, OCR, a_side="left", unfilmed_pieces=pieces)["message"]
    assert "(Q2 5:00 → 3:00, score lu" in msg and "si les périodes durent" not in msg
    # Mauvaise équipe (côtés prouvés) ou un but filmé manquant en plus : écart inchangé.
    assert score_check({"A": 1, "B": 1}, OCR, a_side="left", unfilmed_pieces=pieces)["status"] == "ecart"
    assert score_check({"A": 1, "B": 0}, OCR, a_side="left", unfilmed_pieces=pieces)["status"] == "ecart"
    assert unfilmed_goal_pieces({"unfilmed_gaps": [dict(proven["unfilmed_gaps"][0], score_after=[1, 0])]}) == []


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


def test_but_lu_au_saut_de_la_video():
    obs = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.9, 1, 0, 1, 0)]
    obs += [_obs(93.1 + 4 * k, 2, 356 - 4 * k, 1 if k < 15 else 2, 1) for k in range(20)]
    assert video_jump_between(obs, 89.9, 93.1) == ("P1 0:00 puis P2 5:56 en 3,2 s de vidéo : début de P2 non filmé si "
                                                   "les périodes durent plus de 5:59")
    events = [{"type": "tir", "issue": "but", "equipe": "A", "video_s": 30.0, "periode": 1, "chrono": 60},
              {"type": "tir", "issue": "but", "equipe": "A", "video_s": 155.0, "periode": 2, "chrono": 290}]
    [msg] = board_goals_messages(events, obs)
    assert "à un saut de la vidéo (P1 0:00 puis P2 5:56" in msg and "le but a pu être marqué pendant ce morceau" in msg
    # Vraie reprise de Q2 (7:58) : pas de saut.
    obs2 = obs[:24] + [dict(o, clock_seconds=o["clock_seconds"] + 122) for o in obs[24:]]
    assert video_jump_between(obs2, 89.9, 93.1) is None
