"""P2-1900 : candidat de jonction après une partie du lien capturée trop court (P2-1731) — le passage pas encore
capturé est dit, les secondes de la chronologie ne sont plus présentées comme « de vidéo »."""
from services.analysis_product import _mark_junctions_after_short_parts

SUMMARY = ("Variation de bandeau 0-0 → 1-0 entre 27,8 s et 90,0 s. Mais Q1 est lue pour la dernière fois à 1:02 et Q2 dès "
           "1:30, 62,2 s de vidéo plus tard (saut de la vidéo) : si les périodes durent plus de 2:32, le début de Q2 n'est "
           "pas filmé et le but a pu y être marqué, hors de la vidéo (pas forcément à la sirène) : instant non affiné, à "
           "vérifier. Vu entre la fin de la vidéo 1 et le début de la vidéo 2.")


def _agg():
    return {"automatic": {"candidates": [
        {"event_type": "score_change_candidate_home", "summary": SUMMARY, "evidence": {"across_parts": [1, 2]}},
        {"event_type": "goal_candidate_away", "summary": "But candidat.", "evidence": {}},
    ]}}


def test_junction_after_short_part_names_uncaptured_span():
    agg = _agg()
    _mark_junctions_after_short_parts(agg, [{"part": 1, "offset_s": 0.0, "captured_s": 28.4, "duration_s": 90.0}])
    cand = agg["automatic"]["candidates"][0]
    assert "62,2 s de vidéo plus tard (saut de la vidéo)" not in cand["summary"]
    assert ("62,2 s plus tard dans la chronologie du match, dont la fin de la partie 1 du lien pas encore capturée :"
            in cand["summary"])
    assert cand["summary"].endswith(
        "La partie 1 du lien n’est capturée que sur 0:28 (durée de la partie : 1:30) : de 0:28 à 1:30 de la chronologie "
        "du match, rien n’est encore mesuré, et le but a pu être marqué dans ce passage (fin de période comprise) — "
        "recapturer la partie 1 en entier.")
    assert cand["evidence"] == {"across_parts": [1, 2], "short_part_before": 1}
    assert agg["automatic"]["candidates"][1] == {"event_type": "goal_candidate_away", "summary": "But candidat.",
                                                 "evidence": {}}


def test_junction_after_complete_part_unchanged():
    agg = _agg()
    _mark_junctions_after_short_parts(agg, [{"part": 2, "offset_s": 90.0, "captured_s": 28.0, "duration_s": 90.0}])
    assert agg["automatic"]["candidates"][0]["summary"] == SUMMARY
    agg = _agg()
    _mark_junctions_after_short_parts(agg, [])
    assert agg["automatic"]["candidates"][0]["summary"] == SUMMARY


def test_period_change_junction_not_called_a_goal_p3_2742():
    """P3-2742 : candidat « changement de période » vu entre deux parties : plus « le but a pu être marqué »."""
    agg = {"automatic": {"candidates": [{"event_type": "period_change_candidate", "evidence": {"across_parts": [1, 2]},
                                         "summary": "Changement de période au tableau d'affichage : Q1 → Q2."}]}}
    _mark_junctions_after_short_parts(agg, [{"part": 1, "offset_s": 0.0, "captured_s": 50.0, "duration_s": 90.0}])
    out = agg["automatic"]["candidates"][0]["summary"]
    assert "le but a pu" not in out
    assert out.endswith("de 0:50 à 1:30 de la chronologie du match, rien n’est encore mesuré, et la fin de la période a pu "
                        "s’y jouer (un but de ce passage serait un candidat de score à part) — recapturer la partie 1 en entier.")
