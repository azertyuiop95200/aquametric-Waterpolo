"""P3-1574 : fin de période non filmée de moins de 20 s (sonde du passage 593 : dernière lecture « Q1 0:30 », pause entre
périodes filmée, puis « Q2 7:58 » 22 s de vidéo plus tard : au moins 8 s de jeu de Q1 absentes). La marge de 20 s d'un
trou à l'intérieur d'une période la cachait : temps en tête compté « sur 3:00 de jeu filmé ». Une fin de période seule
n'absorbe plus que l'erreur de lecture du chrono (5 s)."""
from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import period_end_gaps

from tests.test_period_end_gap_p2_1260 import _row


def _rows(last_q1_clock=30, gap_s=22.0):
    rows = [_row(0, 1, last_q1_clock + 30), _row(10, 1, last_q1_clock + 20), _row(20, 1, last_q1_clock + 10),
            _row(30, 1, last_q1_clock)]
    rows += [_row(30 + gap_s, 2, 478), _row(40 + gap_s, 2, 468), _row(50 + gap_s, 2, 458)]
    return rows


def test_short_missing_end_of_period_is_reported():
    gaps = period_end_gaps(_rows())
    assert len(gaps) == 1
    assert (gaps[0]["kind"], gaps[0]["period"], gaps[0]["missing_play_s"]) == ("period_end", 1, 8.0)
    d = analysis_diagnostics({"observations": _rows()}, [])
    assert [x["label"] for x in d["unfilmed_gaps"]] == [
        "fin de Q1 : dernier chrono lu 0:30 à 30,0 s, puis Q2 dès 52,0 s de la vidéo, au moins 8 s de jeu absentes"]


def test_clock_read_error_margin_kept():
    # 0:30 restantes, 26 s de vidéo jusqu'à Q2 : 4 s d'écart, dans l'erreur de lecture du chrono : rien.
    assert period_end_gaps(_rows(gap_s=26.0)) == []
    # assez de vidéo pour finir la période (pause coupée par la diffusion) : rien.
    assert period_end_gaps(_rows(gap_s=31.0)) == []


def test_gap_inside_period_keeps_its_20_s_margin():
    from services.autonomous_engine import unfilmed_gaps
    rows = [_row(0, 2, 300), _row(10, 2, 290), _row(20, 2, 280), _row(30, 2, 262), _row(40, 2, 252)]
    assert unfilmed_gaps(rows) == []  # 8 s « manquantes » à l'intérieur d'une période : marge d'OCR de 20 s inchangée


def _goal_rows(gap_s=22.0, corroborated=True):
    from tests.test_period_end_gap_p2_1260 import _row as r
    q1 = [r(0, 1, 60, 0, 0), r(10, 1, 50, 0, 0), r(20, 1, 40, 0, 0), r(30, 1, 30, 0, 0)]
    if not corroborated:  # chrono de Q1 qui ne décompte pas : rien ne prouve le temps restant
        q1 = [r(0, 1, 30, 0, 0), r(10, 1, 30, 0, 0), r(20, 1, 30, 0, 0), r(30, 1, 30, 0, 0)]
    q2 = [r(30 + gap_s + k * 10, 2, 478 - k * 10, 1, 0) for k in range(4)]
    return q1 + q2


def _across(rows):
    from services.autonomous_engine import infer_candidates
    return [c for c in infer_candidates(rows, []) if c.evidence.get("time_precision") == "score_bracket_across_period_end"]


def test_goal_across_short_unfilmed_period_end_is_not_said_at_the_siren():
    cands = _across(_goal_rows())
    assert len(cands) == 1
    assert "fin de Q1 absente de la vidéo" in cands[0].summary
    assert "but probable à la sirène" not in cands[0].summary
    assert cands[0].evidence.get("unfilmed_jump") is True


def test_goal_across_period_end_without_proof_keeps_the_old_wording():
    for rows in (_goal_rows(gap_s=31.0), _goal_rows(corroborated=False)):
        cands = _across(rows)
        assert len(cands) == 1
        assert "but probable à la sirène" in cands[0].summary and "absente" not in cands[0].summary


def test_short_missing_start_of_period_with_set_length_is_reported_p3_1575():
    # P3-1575 : Q1 lue jusqu'à 0:00, puis Q2 lue 7:45 deux secondes plus tard, périodes réglées à 8:00 : au moins 13 s
    # du début de Q2 absentes (sous l'ancienne marge de 20 s : rien n'était dit).
    rows = [_row(0, 1, 30), _row(10, 1, 20), _row(20, 1, 10), _row(30, 1, 0)]
    rows += [_row(32, 2, 465), _row(42, 2, 455), _row(52, 2, 445)]
    gaps = period_end_gaps(rows, period_s=480)
    assert [(g["kind"], g["missing_play_s"]) for g in gaps] == [("period_junction", 13.0)]
    d = analysis_diagnostics({"observations": rows}, [], period_s=480)
    assert d["unfilmed_gaps"][0]["label"].startswith("début de Q2 : dernier chrono lu 0:00")
    # durée non réglée : rien (le défaut 480 s n'est jamais pris pour la durée réelle) ; Q2 lue 7:57 : dans la marge.
    assert period_end_gaps(rows) == []
    rows[4:] = [_row(32, 2, 477), _row(42, 2, 467), _row(52, 2, 457)]
    assert period_end_gaps(rows, period_s=480) == []
