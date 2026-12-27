"""P1-1534 : la même partie vidéo importée deux fois (« Q1.mp4 » + « Q1 copie.mp4 » réencodée : contenu différent, donc
non refusée comme doublon exact). Le recouvrement était mesuré et dit sur la page résultat (P2-1470), mais les lectures du
tableau du passage revu (score redescendu à 0–0 puis remonté à 1–0) restaient prises pour un nouveau but au tableau : page
Statistiques « But lu au tableau (0–0 → 1–0) … sans but codé — but oublié au codage », déroulé du score coupé « score codé
faux à partir de P1 1:04 », liste des buts « score codé, à vérifier » (sonde du passage 574, vraie analyse)."""
import json
from types import SimpleNamespace

from analytics.scoreboard_clock import board_goals_messages
from services.analysis_diagnostics import mark_refilmed_observations, uploaded_parts_overlaps

NAMES = {"A": "Granville", "B": "Lille"}
PARTS = [{"index": 1, "name": "Q1.mp4", "offset": 0.0, "duration": 90.0},
         {"index": 2, "name": "Q1 copie.mp4", "offset": 90.0, "duration": 90.0},
         {"index": 3, "name": "Q2.mp4", "offset": 180.0, "duration": 90.0}]


def _row(second, period, clock, left, right):
    return {"second": float(second), "home_score": left, "away_score": right, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "raw_text": f"GRANVILLE {left} - {right} LILLE"}


def _observations():
    rows = []
    for base in (0, 90):  # Q1.mp4 puis sa copie : Q1 1:30 → 0:00, but de Granville à 30 s
        rows += [_row(base + t + .4, 1, 90 - t, 1 if t >= 30 else 0, 0) for t in range(0, 90, 4)]
    for t in range(0, 90, 4):  # Q2.mp4 : Q2 8:00 → 6:30, but de Lille à 40 s, de Granville à 70 s
        rows.append(_row(180 + t + .4, 2, 480 - t, 1 + (t >= 70), int(t >= 40)))
    return rows


def _goal(video, team, period, clock):
    return {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": team, "periode": period, "chrono": clock,
            "video_s": float(video)}


GOALS = [_goal(30, "A", 1, 60), _goal(220, "B", 2, 440), _goal(250, "A", 2, 410)]


def test_passage_revu_marque_comme_relecture():
    obs = _observations()
    laps = uploaded_parts_overlaps(obs, PARTS)
    assert len(laps) == 1 and laps[0]["parts"] == [1, 2] and abs(laps[0]["seconds"] - 90) <= 2
    marked = mark_refilmed_observations(obs, laps)
    refilmed = [r for r in marked if r.get("replay_reason") == "refilmed_overlap"]
    assert refilmed and all(90 <= r["second"] < 182 for r in refilmed)
    assert all(r["is_replay"] for r in refilmed)
    assert not any(r.get("is_replay") for r in obs)  # liste d'origine intacte
    assert all(not r.get("is_replay") for r in marked if r["second"] < 90 or r["second"] >= 182)
    # Avant : le but revu dans la copie était pris pour un but au tableau absent du codage.
    before = board_goals_messages(GOALS, obs, NAMES, placed_goals=True)
    assert any("oublié au codage" in m for m in before), before
    assert board_goals_messages(GOALS, marked, NAMES, placed_goals=True) == []


def test_sans_recouvrement_rien_ne_change():
    obs = _observations()
    assert mark_refilmed_observations(obs, []) == obs
    assert mark_refilmed_observations(obs, [{"parts": [1, 2]}]) == obs  # recouvrement incomplet : ignoré


def test_snapshot_lectures_marquees(tmp_path, monkeypatch):
    import analysis_product_routes
    from services import analysis_product
    from services.video_parts import manifest_path
    monkeypatch.setattr(analysis_product_routes, "UPLOAD_DIR", tmp_path)
    video = tmp_path / "match_1.mp4"
    video.write_bytes(b"x")
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": PARTS}), encoding="utf-8")
    match = SimpleNamespace(id=1, video_source="upload", video_path=f"uploads/{video.name}")
    automatic = {"observations": _observations()}
    snapshot = {"automatic": automatic, "diagnostics": {"message": "Résultats partiels."}}
    analysis_product._note_uploaded_overlaps(match, snapshot)
    assert "Fichiers vidéo qui se recouvrent" in snapshot["diagnostics"]["message"]
    assert any(r.get("replay_reason") == "refilmed_overlap" for r in snapshot["automatic"]["observations"])
    assert not any(r.get("is_replay") for r in automatic["observations"])  # objet d'origine (cache) intact


def test_page_statistiques_dit_le_recouvrement():
    from analytics.cli import generate_report
    csv = "periode,chrono,equipe,joueur,type,issue,video_s\n1,1:00,A,4,tir,but,30\n2,7:20,B,9,tir,but,220\n"
    lap = {"parts": [1, 2], "names": ["Q1.mp4", "Q1 copie.mp4"], "seconds": 90.2, "junction_second": 90.0}
    html, errors = generate_report(csv, team_names=("Granville", "Lille"), meta={"fichiers_recouvrement": [lap]})
    assert not errors
    assert ('id="fichiersRecouvrement"' in html and "le fichier 2 (Q1 copie.mp4) reprend environ 1:30 avant la fin du "
            "fichier 1 (Q1.mp4)" in html and "ses lectures du tableau ne servent pas aux contrôles du codage" in html)
    plain, _ = generate_report(csv, team_names=("Granville", "Lille"))
    assert "fichiersRecouvrement" not in plain
