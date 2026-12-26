"""P1-1457 : score lu impossible à ce moment du match (« 0 - 6 » en Q1 7:57 : 0 pointé lu 6) écarté et signalé."""
from services.analysis_diagnostics import analysis_diagnostics, goals_reconciliation
from services.autonomous_engine import _stable_score, impossible_early_readings


def _obs(second, home, away, clock, period=1, conf=0.86, text=None):
    m, s = divmod(clock, 60)
    return {"second": float(second), "home_score": home, "away_score": away, "period": period,
            "clock_seconds": clock, "ocr_confidence": conf,
            "raw_text": text or f"GRANVILLE {home} - {away} LILLE Q{period} {m}:{s:02d}"}


def _dotted_zero_clip():
    # Vidéo de 60 s, Q1 de 8:00 à 7:00 ; buts de Granville à 15 s et de Lille à 40 s ; le 0 de droite lu « 6 ».
    rows = [_obs(t, 0, 6, 480 - int(t)) for t in (2.5, 4.9, 8.5, 12.8, 14.9)]
    rows += [_obs(t, 1, 6, 480 - int(t)) for t in (17.1, 25.6, 34.1, 38.4)]
    rows += [_obs(t, 1, 1, 480 - int(t), conf=0.93) for t in (40.5, 42.7, 51.2, 59.8)]
    return rows


def test_impossible_q1_scores_are_rejected_and_never_become_the_baseline():
    rows = _dotted_zero_clip()
    assert len(impossible_early_readings(rows)) == 9
    stable = _stable_score([dict(r) for r in rows])
    assert {(r["home_score"], r["away_score"]) for r in stable} == {(1, 1)}


def test_diagnostics_say_why_and_reconciliation_does_not_claim_a_first_reading_goal():
    rows = _dotted_zero_clip()
    diag = analysis_diagnostics({"observations": rows, "candidates": [], "summary": {}}, [])
    assert diag["impossible_early_readings"] == 9
    assert "9 lectures du tableau écartées" in diag["message"]
    assert "« 0 - 6 » en Q1 7:58 à 2,5 s, jusqu'à 38,4 s" in diag["message"]
    assert diag["latest_repeated_score"]["left"] == 1 and diag["latest_repeated_score"]["right"] == 1
    rec = goals_reconciliation(rows, [], {"left": 1, "right": 1, "second": 59.8})
    text = str(rec)
    assert "première lecture retenue" in text
    assert "lectures précédentes écartées" in text


def test_plausible_scores_and_guards_are_kept():
    # Un vrai 2-1 après 40 s de jeu : plausible (limite 1 + 4 = 5).
    real = [_obs(t, 2, 1, 480 - int(t)) for t in (40, 42, 44)]
    assert impossible_early_readings(real) == []
    # Chrono mal lu sur UNE lecture (« 7:57 » au lieu de « 1:57 ») : la 1re lecture Q1, 6 min de vidéo avant, protège.
    run = [_obs(0, 0, 0, 480), _obs(360, 3, 2, 477), _obs(362, 3, 2, 118)]
    assert impossible_early_readings(run) == []
    # Période plus avancée déjà lue : une lecture « Q1 » ensuite (période mal lue) n'est jamais jugée.
    later = [_obs(0, 8, 7, 300, period=4), _obs(3, 8, 7, 477, period=1)]
    assert impossible_early_readings(later) == []
    # Ralenti et autres périodes ignorés ; chrono absent : rien.
    replay = [dict(_obs(1, 0, 6, 479), raw_text="REPLAY GRANVILLE 0 - 6 LILLE")]
    assert impossible_early_readings(replay) == []
    no_clock = [dict(_obs(1, 0, 6, 479), clock_seconds=None)]
    assert impossible_early_readings(no_clock) == []
    q2 = [_obs(1, 0, 6, 479, period=2)]
    assert impossible_early_readings(q2) == []


def test_normal_clip_message_unchanged():
    rows = [_obs(t, 0, 0, 480 - int(t)) for t in (2.5, 4.9, 8.5, 12.8, 14.9)]
    rows += [_obs(t, 1, 0, 480 - int(t)) for t in (17.1, 25.6, 34.1, 38.4)]
    rows += [_obs(t, 1, 1, 480 - int(t)) for t in (40.5, 42.7, 51.2, 59.8)]
    diag = analysis_diagnostics({"observations": rows, "candidates": [], "summary": {}}, [])
    assert diag["impossible_early_readings"] == 0
    assert "écartée" not in diag["message"]


def test_period_and_clock_must_be_read_on_the_same_reading():
    # Période déduite ailleurs (nom de fichier, partie, défaut) ou chrono absent du texte : jamais jugée.
    no_text = [dict(_obs(1, 3, 2, 479), raw_text="")]
    assert impossible_early_readings(no_text) == []
    no_clock_text = [dict(_obs(1, 3, 2, 479), raw_text="GRA 3-2 LIL Q1")]
    assert impossible_early_readings(no_clock_text) == []
    other_period_text = [dict(_obs(1, 3, 2, 479), raw_text="GRA 3-2 LIL Q3 7:59")]
    assert impossible_early_readings(other_period_text) == []
    assert len(impossible_early_readings([_obs(1, 3, 2, 479)])) == 1
