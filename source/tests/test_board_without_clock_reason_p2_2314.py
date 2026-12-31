"""P2-2314 : journal à temps vidéo daté au tableau, alors que le tableau n'est lu QUE par son score (bandeau sans chrono,
chrono coupé ou illisible) : le refus disait « aucune lecture du tableau (période/chrono) dans l'analyse vidéo » comme
si rien n'était lu ; il dit maintenant que le tableau est lu sans chrono."""
from analytics.app_bridge import merge_csv_files


def _obs(second, period=2, clock=None):
    return dict(second=second, period=period, clock_seconds=clock, home_score=1, away_score=0, ocr_confidence=0.9,
                raw_text="GRANVILLE 1 - 0 LILLE Q2 5:4")


def test_scores_read_without_clock_say_so():
    text = "video_s,equipe,type,issue\n120,A,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([('timeline.csv', text)], scoreboard=[_obs(100 + k * 3) for k in range(10)])
    assert not parsed and len(errors) == 1
    assert "le tableau est lu 10 fois (score et période) mais aucun chrono n'y est lu" in errors[0]
    assert "aucune lecture du tableau (période/chrono) dans l'analyse vidéo" not in errors[0]


def test_nothing_read_keeps_the_old_reason():
    text = "video_s,equipe,type,issue\n120,A,tir,but\n"
    blank = [dict(second=100.0, ocr_confidence=0.9, raw_text="")]
    _, parsed, errors, _ = merge_csv_files([('timeline.csv', text)], scoreboard=blank)
    assert not parsed and "colonnes obligatoires absentes" in errors[0]  # comportement d'avant, inchangé
    # Avec chronos lus : datation normale.
    ok = [_obs(100 + k * 3, clock=340 - k * 3) for k in range(10)]
    _, parsed, errors, _ = merge_csv_files([('timeline.csv', text)], scoreboard=ok)
    assert not errors and parsed[0]['periode'] == 2
