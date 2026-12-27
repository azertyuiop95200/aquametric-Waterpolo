"""P2-1528 : deux fichiers vidéo, le 2ᵉ commencé à Q2 6:00, durée de période RÉGLÉE à 7:00, but de Lille pendant le début de
Q2 non filmé (sonde du passage 571, `tools/sonde_deux_fichiers.py --duree 7:00 --lille-goal-unfilmed`). Les messages
P1-1525 / P1-1526 restaient au conditionnel « si les périodes durent plus de 5:59 » alors que la durée était réglée : le
morceau manquant est sûr. Il est affirmé maintenant ; durée non réglée : inchangé (tests P1-1525 / P1-1526 intacts)."""
from analytics.scoreboard_clock import board_goals_messages, video_jump_between
from services.autonomous_engine import infer_candidates


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _match(q2_start, q1_last_clock=0):
    q1 = [_obs(s, 1, max(q1_last_clock, 90 - s), 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)]
    q1.append(_obs(89.9, 1, q1_last_clock, 1, 0))
    return q1 + [_obs(93.1 + 4 * k, 2, q2_start - 4 * k, 1, 1) for k in range(10)]


def _across(cands):
    return [c for c in cands if c.evidence.get("time_precision") == "score_bracket_across_period_end"]


def test_fenetre_de_but_affirme_le_debut_non_filme():
    [cand] = _across(infer_candidates(_match(356), [], period_s=420))
    assert ("Q2 dès 5:56, 3,2 s de vidéo plus tard (saut de la vidéo) : le début de Q2 n'est pas filmé (environ 61 s de "
            "jeu, périodes de 7:00) et le but a pu y être marqué") in cand.summary
    assert "si les périodes durent" not in cand.summary and cand.evidence["unfilmed_jump"] is True
    [end] = _across(infer_candidates(_match(356, q1_last_clock=70), [], period_s=420))
    assert "fin de Q1 et début de Q2 absents de la vidéo (périodes de 7:00)" in end.summary
    # Durée réglée à 6:00 : Q2 lue dès 5:56 = vraie reprise, but à la sirène (plus de « peut-être non filmé »).
    [real] = _across(infer_candidates(_match(356), [], period_s=360))
    assert "unfilmed_jump" not in real.evidence and "but probable à la sirène" in real.summary


def test_controle_des_buts_lus_affirme_le_morceau():
    obs = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.9, 1, 0, 1, 0)]
    obs += [_obs(93.1 + 4 * k, 2, 356 - 4 * k, 1 if k < 15 else 2, 1) for k in range(20)]
    assert video_jump_between(obs, 89.9, 93.1, period_s=420) == ("P1 0:00 puis P2 5:56 en 3,2 s de vidéo : début de P2 "
                                                                 "non filmé (environ 61 s de jeu, périodes de 7:00)")
    assert video_jump_between(obs, 89.9, 93.1, period_s=360) is None
    events = [{"type": "tir", "issue": "but", "equipe": "A", "video_s": 30.0, "periode": 1, "chrono": 60},
              {"type": "tir", "issue": "but", "equipe": "A", "video_s": 155.0, "periode": 2, "chrono": 290}]
    msgs = board_goals_messages(events, obs, period_s=420)
    assert any("début de P2 non filmé (environ 61 s de jeu, périodes de 7:00)" in m for m in msgs)
    # Sans durée réglée : conditionnel inchangé (P1-1526).
    assert any("si les périodes durent plus de 5:59" in m for m in board_goals_messages(events, obs))
