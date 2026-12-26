"""P2-1487 : vidéo commencée en cours de match (tableau 4–3 dès la première image, Q3 5:00) + codage du MATCH ENTIER
en écart avec le dernier score relu : la phrase dit si le codage donnait déjà 4–3 à ce moment (écart dans les buts
filmés) ou non (écart en partie avant la vidéo). Symétrique de P2-1484 (fin de vidéo)."""
from analytics.app_bridge import coded_score_at_video_start, score_check
from analytics.events import load_events
from services.analysis_diagnostics import analysis_diagnostics
from tests.test_goals_before_video_start_p2_1460 import _capture, _obs

HEAD = "periode,chrono,equipe,bonnet,type,issue\n"


def _rows(lines):
    rows, errors = load_events(HEAD + "\n".join(lines) + "\n", period_s=480)
    assert not errors
    return rows


# 4–3 avant Q3 5:00 (Q1–Q2), puis +1 / +2 pendant la vidéo (Q3 3:00 et 2:00, Q4 6:00)
FULL = ["1,6:00,A,4,tir,but", "1,3:00,B,7,tir,but", "2,7:00,A,5,tir,but", "2,5:00,A,3,tir,but", "2,2:00,B,9,tir,but",
        "2,1:00,A,4,tir,but", "2,0:30,B,6,tir,but", "3,3:00,A,8,tir,but", "3,2:00,B,7,tir,but", "4,6:00,B,2,tir,but"]
START = {"period": 3, "clock": 300.0, "second": 0.0, "left": 4, "right": 3}


def test_diagnostic_donne_periode_et_chrono_de_la_premiere_lecture():
    diag = analysis_diagnostics(_capture(1, 0.0, _obs(0))["automatic"], [])
    assert diag["video_start_clock"] == START
    assert analysis_diagnostics(_capture(1, 0.0, _obs(9))["automatic"], [])["video_start_clock"] is None


def test_codage_egal_au_tableau_au_debut_ecart_dans_les_buts_filmes():
    start = coded_score_at_video_start(_rows(FULL), START, 480)
    assert (start["A"], start["B"]) == (4, 3)
    check = score_check({"A": 5, "B": 5}, {"left": 6, "right": 5, "second": 60.0}, a_side="left",
                        start_score={"left": 4, "right": 3, "second": 0.0}, start_coded=start)
    assert check["status"] == "ecart" and check["start_score_match"] is True
    assert ("À la première lecture du tableau (Q3 5:00, à 0,0 s : vidéo commencée en cours de match, tableau à 4–3), "
            "le codage donnait 4–3, comme le tableau : l'écart porte sur les buts marqués pendant la vidéo.") in check["message"]


def test_codage_different_au_debut_et_cas_sans_phrase():
    rows = _rows(FULL[:1] + ["1,3:00,A,7,tir,but"] + FULL[2:])  # un but d'avant la vidéo codé pour l'autre équipe
    start = coded_score_at_video_start(rows, START, 480)
    assert (start["A"], start["B"]) == (5, 2)
    check = score_check({"A": 6, "B": 4}, {"left": 6, "right": 5, "second": 60.0}, a_side="left",
                        start_score={"left": 4, "right": 3, "second": 0.0}, start_coded=start)
    assert check["start_score_match"] is False and "une partie de l'écart porte sur les buts d'avant la vidéo" in check["message"]
    # période non codée après la vidéo (Q4) : la phrase remplace celle de P2-1486 (codage sans but avant la vidéo)
    gap = score_check({"A": 6, "B": 4}, {"left": 6, "right": 5}, missing_periods=[4], start_coded=start,
                      start_score={"left": 4, "right": 3, "second": 0.0})
    assert gap["start_score_match"] is False and "start_seen_mismatch" not in gap
    # concordant : pas de phrase
    ok = score_check({"A": 6, "B": 5}, {"left": 6, "right": 5}, a_side="left", start_coded=start)
    assert ok["status"] == "concordant" and "start_score_match" not in ok
    # aucun but codé avant, but codé à ± 2 s du moment, but sans chrono : None
    assert coded_score_at_video_start(_rows(FULL[7:]), START, 480) is None
    assert coded_score_at_video_start(_rows(FULL + ["3,5:01,A,4,tir,but"]), START, 480) is None


def test_p2_1489_statut_partiel_aussi():
    start = coded_score_at_video_start(_rows(FULL), START, 480)
    last = {"left": 6, "right": 5, "second": 60.0}
    check = score_check({"A": 6, "B": 6}, last, a_side="left", start_score={"left": 4, "right": 3, "second": 0.0},
                        start_coded=start)
    assert check["status"] == "partiel" and check["start_score_match"] is True
    assert "l'écart porte sur les buts marqués pendant la vidéo" in check["message"]
    # vidéo arrêtée avant la fin : phrase de fin de vidéo (P2-1484) seule
    end = {"A": 5, "B": 5, "after": 2, "period": 4, "clock": 200.0, "second": 60.0}
    late = score_check({"A": 6, "B": 6}, last, a_side="left", start_coded=start, end_score=end)
    assert late["status"] == "partiel" and "start_score_match" not in late
