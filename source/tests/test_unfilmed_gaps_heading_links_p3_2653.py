"""P3-2653 (sonde 705 `sonde_youtube_capture.py --parties 2 --lille-saut --duree 7`) : liste des morceaux absents (preuves
du tableau, page résultat, rapport exporté) titrée « Morceaux du match absents de la vidéo » pour un match en plusieurs liens,
alors que le diagnostic au-dessus dit « absent des vidéos du match » (P2-2543)."""
from jinja2 import Environment, FileSystemLoader, Undefined


def _render(snapshot):
    env = Environment(loader=FileSystemLoader("templates"), undefined=Undefined)
    env.globals.update(t=lambda s, *a, **k: s)
    return env.get_template("analysis_scoreboard_evidence.html").render(snapshot=snapshot, match=None)


def _snap(parts=None):
    snap = {"diagnostics": {"unfilmed_gaps": [{"label": "début de Q2 : …"}], "observations": 3, "score_readings": 3,
                             "message": "m"}, "automatic": {}, "vision": {}}
    if parts is not None:
        snap["youtube_capture_parts"] = {"parts": parts}
    return snap


def test_links_heading():
    html = _render(_snap([1, 2]))
    assert "Morceaux du match absents des vidéos du match" in html


def test_single_video_unchanged():
    assert "Morceaux du match absents de la vidéo" in _render(_snap())
    assert "Morceaux du match absents de la vidéo" in _render(_snap([1]))
