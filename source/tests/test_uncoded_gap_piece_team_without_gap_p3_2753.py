"""P3-2753 (sonde 715, après P3-2751) : « écart avec le score codé (2 – 1) non expliqué par les périodes non codées (tableau
d'équipes de P4 : 0 – 0) ; morceau absent de la vidéo (début de P2 → P2 5:58 …) où le tableau de score lu passe de 1–0 à 1–1 :
un but a pu y être marqué » — ce morceau est un but de LILLE, qui n'a aucun écart au score final (ses écarts de P2 et P3 se
compensent) : il n'explique pas l'écart de Granville. Seules les équipes en écart au score final comptent."""
import match_stats_routes as msr
from services import analysis_diagnostics, analysis_product

PER = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": "1", "chrono": "1:00"},
          {"type": "tir", "issue": "but", "equipe": "A", "periode": "2", "chrono": "4:50"},
          {"type": "tir", "issue": "but", "equipe": "B", "periode": "3", "chrono": "6:30"}]
PIECE = {"periods": [2], "before": [1, 0], "after": [1, 1], "label": "début de Q2 → Q2 5:58"}


def _run(monkeypatch, gap_teams):
    monkeypatch.setattr(msr, "_unfilmed_pieces", lambda db, m: [PIECE])
    monkeypatch.setattr(msr, "_names", lambda m, c: ("Granville", "Lille"))
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)
    monkeypatch.setattr(msr, "_video_diag", lambda db, m, k: None)
    monkeypatch.setattr(msr, "_video_end_pending", lambda db, m: None)
    monkeypatch.setattr(analysis_product, "cached_snapshot", lambda db, m: {"diagnostics": {"latest_repeated_score": {}}})
    monkeypatch.setattr(analysis_diagnostics, "coded_team_side", lambda names, ocr: "left")

    class M:
        id = 1
    return msr._uncoded_gap_unfilmed_end(None, M(), {4}, False, True, per=PER, events=EVENTS, gap_teams=gap_teams)


def test_piece_of_team_without_final_gap_not_cited(monkeypatch):
    assert _run(monkeypatch, {"A"}) == ""


def test_piece_cited_when_team_has_final_gap(monkeypatch):
    assert "morceau absent de la vidéo (début de P2 → P2 5:58)" in _run(monkeypatch, {"A", "B"})
    assert "morceau absent de la vidéo" in _run(monkeypatch, None)  # appelants sans l'information : comme avant
