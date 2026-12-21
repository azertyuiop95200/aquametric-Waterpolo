"""P2-565 : séance de tirs au but lue au bandeau (P1-564) : la page de preuves du tableau affichait « Dernier score relu :
13–13 » sans dire que la séance y était incluse. Elle donne désormais le score du match avant la séance (10–10) et les
tirs au but réussis lus, jamais comptés comme buts du match."""
from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import infer_candidates
from services.scoreboard_ocr import parse_scoreboard_text


def _automatic():
    lines = [(s, f"Q4 0:{max(0, 30 - s):02d} CNM 10-10 GWP") for s in range(0, 60, 3)]
    for s in range(60, 200, 3):
        k = (s - 60) // 20
        lines.append((s, f"Q4 0:00 CNM {10 + (k + 1) // 2}-{10 + k // 2} GWP"))
    obs = [{"second": float(s), "ocr_confidence": 0.9, "raw_text": t, **parse_scoreboard_text(t)} for s, t in lines]
    return {"observations": obs, "candidates": [c.to_dict() for c in infer_candidates(obs, [])]}


def test_diagnostics_report_the_shootout():
    d = analysis_diagnostics(_automatic(), [])
    assert d["goal_candidates"] == 0
    assert d["latest_repeated_score"]["left"] == 13
    so = d["shootout_read"]
    assert (so["match_left"], so["match_right"], so["shootout_left"], so["shootout_right"], so["count"]) == (10, 10, 3, 3, 6)


def test_no_shootout_no_notice():
    auto = _automatic()
    auto["candidates"] = [c for c in auto["candidates"] if not c["event_type"].startswith("shootout_")]
    assert analysis_diagnostics(auto, [])["shootout_read"] is None


def test_evidence_block_explains_the_shootout():
    env = Environment(loader=FileSystemLoader("templates"))
    auto = _automatic()
    html = env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": analysis_diagnostics(auto, []), "automatic": auto, "verified_events": []})
    assert 'id="shootoutRead"' in html
    assert "avant la séance 10–10" in html and "3–3 tirs au but réussis" in html
    assert "jamais comptés comme buts du match" in html
