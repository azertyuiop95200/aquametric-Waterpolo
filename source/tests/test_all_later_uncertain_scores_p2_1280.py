"""P2-1280 (b) : sonde bandeau clair « GRA 3 : 1 LIL » sous H.264 fort. 3–1 relu 4 fois sous 65 % (le but candidat
2–1 → 3–1, juste) puis 33–2 relu 4 fois (erreur de lecture) : la page ne citait que « 33–2 », jamais le 3–1. Tous les
scores moins sûrs relus au moins deux fois sont désormais cités dans l'ordre de la vidéo ; aucun n'est retenu."""
from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics


def _row(second, home, away, conf, clock):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": conf, "period": 2,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}: {away}LIL 2Q", "is_replay": False,
            "is_break": False, "is_final": False}


ROWS = [_row(0.0, 2, 1, .66, 180), _row(12.8, 2, 1, .79, 168), _row(19.2, 2, 1, .77, 161),
        _row(32.0, 3, 1, .57, 148), _row(51.3, 3, 1, .52, 128), _row(54.5, 3, 1, .40, 126), _row(57.7, 3, 1, .42, 128),
        _row(64.1, 33, 2, .33, 116), _row(76.9, 33, 2, .46, 104), _row(83.3, 33, 2, .51, 97), _row(86.5, 33, 2, .43, 94),
        _row(89.8, 22, 2, .28, 92)]


def _html(diag, rows):
    env = Environment(loader=FileSystemLoader("templates"))
    return env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": diag, "automatic": {"observations": rows, "candidates": []}, "verified_events": []})


def test_every_repeated_weak_score_is_listed_in_video_order():
    d = analysis_diagnostics({"observations": ROWS}, [])
    assert d["latest_repeated_score"]["left"] == 2 and d["latest_repeated_score"]["right"] == 1
    # clé historique inchangée : le plus récent
    assert d["later_uncertain_score"] == {"left": 33, "right": 2, "count": 4, "second": 86.5}
    assert [(w["left"], w["right"], w["count"], w["first"], w["second"]) for w in d["later_uncertain_scores"]] == [
        (3, 1, 4, 32.0, 57.7), (33, 2, 4, 64.1, 86.5)]
    html = _html(d, ROWS)
    assert "Dernier score relu : 2–1" in html
    assert "3–1 relu 4 fois, de 32,0 s à 57,7 s ; 33–2 relu 4 fois, de 64,1 s à 86,5 s." in html
    assert "Non retenus comme score" in html
    # lecture unique (22–2) jamais citée
    assert "22–2" not in html.split('id="laterUncertainScore"')[1].split("</p>")[0]


def test_single_weak_score_keeps_the_original_sentence():
    rows = ROWS[:7]
    d = analysis_diagnostics({"observations": rows}, [])
    assert len(d["later_uncertain_scores"]) == 1
    html = _html(d, rows)
    assert "3–1 relu 4 fois, jusqu’à 57,7 s. Non retenu comme score" in html
