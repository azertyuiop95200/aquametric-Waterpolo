"""P1-1525 : deux fichiers vidéo, le 2ᵉ commencé en cours de Q2 (Q2 5:56, 3 s de vidéo après Q1 0:00), bandeau 1–0 → 1–1
au saut (sonde du passage 570). La fenêtre à vérifier disait « but probable à la sirène » et l'« instant affiné par la
vision » tombait à la jonction des fichiers : le but a pu être marqué pendant le début de Q2 non filmé. Elle le dit
maintenant (sous condition de durée, jamais affirmé) et l'instant n'est plus affiné."""
from services.autonomous_engine import infer_candidates


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _match(q2_start, q1_last_clock=0, both=False):
    q1 = [_obs(s, 1, max(q1_last_clock, 90 - s), 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)]
    q1.append(_obs(89.9, 1, q1_last_clock, 1, 0))
    after = (2, 1) if both else (1, 1)
    q2 = [_obs(93.1 + 4 * k, 2, q2_start - 4 * k, *after) for k in range(10)]
    return q1 + q2


def _across(cands):
    return [c for c in cands if c.evidence.get("time_precision") == "score_bracket_across_period_end"]


def test_saut_de_la_video_dit_et_instant_non_affine():
    [cand] = _across(infer_candidates(_match(356), []))
    assert "but probable à la sirène" not in cand.summary
    assert ("Mais Q1 est lue pour la dernière fois à 0:00 et Q2 dès 5:56, 3,2 s de vidéo plus tard (saut de la vidéo) : "
            "si les périodes durent plus de 5:59, le début de Q2 n'est pas filmé et le but a pu y être marqué, hors de la "
            "vidéo (pas forcément à la sirène) : instant non affiné, à vérifier.") in cand.summary
    assert cand.evidence["unfilmed_jump"] is True


def test_fin_de_q1_absente_affirmee():
    [cand] = _across(infer_candidates(_match(356, q1_last_clock=70), []))
    assert "fin de Q1 absente de la vidéo (et début de Q2 si les périodes durent plus de 5:59)" in cand.summary


def test_deux_equipes_ont_marque_au_saut():
    cands = _across(infer_candidates(_match(356, both=True), []))
    assert len(cands) == 2 and all("saut de la vidéo" in c.summary and c.evidence["unfilmed_jump"] for c in cands)


def test_vraie_reprise_de_q2_inchangee():
    [cand] = _across(infer_candidates(_match(478), []))
    assert "but probable à la sirène" in cand.summary and "unfilmed_jump" not in cand.evidence
