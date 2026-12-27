"""P2-1519 : deux fichiers vidéo (Q1.mp4 commencé à Q1 1:30, Q2.mp4 à Q2 8:00) + timelines, durée de période jamais réglée
(sonde du passage 567). Le début de Q1 non filmé n'était dit nulle part (P2-1469 exige une durée RÉGLÉE) et le déroulé du
score affichait « égalité 7:30 (sur 9:30 de jeu filmé …) » alors que 6:30 ne l'étaient pas. Le tableau lu à Q2 7:53 prouve
que la période dure AU MOINS 7:53 : borne basse suffisante pour dire « au moins 383 s de jeu » absentes."""
from services.analysis_diagnostics import analysis_diagnostics, observed_period_floor, video_start_in_period


def _obs(second, period, clock, home=0, away=0):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "score_state_confirmed": True}


def _two_files():
    q1 = [_obs(s, 1, 90 - s) for s in range(0, 90, 8)]
    q2 = [_obs(s, 2, 480 - (s - 90), 1, 0) for s in range(96, 180, 8)]
    return q1 + q2


def test_debut_non_filme_dit_avec_la_borne_lue_au_tableau():
    got = video_start_in_period(_two_files(), None)
    assert got and got["period"] == 1 and got["clock"] == 90
    assert got["period_floor"] == {"period": 2, "clock": 466, "second": 104.0}
    assert got["period_length_s"] == 466 and got["missing_play_s"] == 376  # borne basse (8 min : 390)
    assert video_start_in_period(_two_files(), 480)["missing_play_s"] == 390  # durée réglée : inchangé, sans borne
    assert "period_floor" not in video_start_in_period(_two_files(), 480)


def test_message_du_diagnostic_dit_la_borne_et_pas_une_duree_reglee():
    diag = analysis_diagnostics({"observations": _two_files(), "candidates": []}, [])
    msg = diag["message"]
    assert "Vidéo commencée en cours de Q1" in msg and "période d'au moins 7:46 : chrono lu à Q2 7:46" in msg
    assert "au moins 376 s de jeu" in msg and "période réglée" not in msg


def test_rien_sans_lecture_plus_haute_ou_une_seule_lecture():
    q1 = [_obs(s, 1, 330 - s) for s in range(0, 120, 10)]
    assert video_start_in_period(q1, None) is None                 # rien lu au-dessus de 5:30 : rien n'est supposé
    lone = _two_files()[:12] + [_obs(100, 2, 470, 1, 0)]          # Q2 7:50 lu une seule fois : non confirmé
    assert observed_period_floor(lone) is None or observed_period_floor(lone)["clock"] < 90
    assert video_start_in_period(lone, None) is None
    ot = [_obs(s, 1, 90 - s) for s in range(0, 90, 8)] + [_obs(s, 5, 480 - (s - 90), 1, 0) for s in range(96, 180, 8)]
    assert video_start_in_period(ot, None) is None                 # prolongation (période 5) : jamais une borne
