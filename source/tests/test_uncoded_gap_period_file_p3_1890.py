"""P3-1890 (sonde 629, `sonde_deux_fichiers.py --duree 8:00 --q2-start 360 --feuilles ecart --tableaux ecart`) : en-tête « à vérifier :
écart avec le score codé (2 – 1) non expliqué par les périodes non codées (feuilles de P3, P4 : 0 – 0) ; fin de P2 non filmée (vidéo
arrêtée en P2 4:30) : des buts marqués ensuite peuvent manquer au codage » alors que la feuille de P2 compte autant de buts que le codage
de P2 : l'écart est en P1 (dont la fin est filmée), la fin de P2 non filmée ne peut pas l'expliquer. Rien n'est corrigé."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import analytics.events as ev
import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
CODED = [{"type": "tir", "issue": "but", "equipe": T, "periode": p} for T, p in (("A", 1), ("B", 2), ("A", 2))]
BASE = (" ; à vérifier : écart avec le score codé (2 – 1) non expliqué par les périodes non codées "
        "(tableau d'équipes de P3, P4 : 0 – 0)")
END = " ; fin de P2 non filmée (vidéo arrêtée en P2 4:30) : des buts marqués ensuite peuvent manquer au codage"


def _patch(monkeypatch, end):
    monkeypatch.setattr(msr, "_coding", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (480, None))
    monkeypatch.setattr(ev, "load_events", lambda text, period_s=None, overtime_s=None: (list(CODED), []))
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: end if key == "video_end_unfilmed" else None)
    monkeypatch.setattr(msr, "_video_end_pending", lambda db, match: None)


def _sheet(p1, p2):
    return {"periodes": {1: p1, 2: p2, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}


def test_stop_period_file_equal_to_coding_not_cited(monkeypatch):
    _patch(monkeypatch, {"period": 2, "clock": 270, "later_periods": [3, 4]})
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1},
                                              _sheet({"A": 2, "B": 0}, {"A": 1, "B": 1})) == BASE


def test_stop_period_file_with_more_goals_cited(monkeypatch):
    _patch(monkeypatch, {"period": 2, "clock": 270, "later_periods": [3, 4]})
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1},
                                              _sheet({"A": 1, "B": 0}, {"A": 2, "B": 1})) == BASE + END


def test_unfilmed_piece_only_where_file_has_more(monkeypatch):
    _patch(monkeypatch, {"period": 2, "clock": 270, "later_periods": [3, 4]})
    piece = {"label": "début de Q2 → Q2 5:56", "periods": [2], "before": [1, 0], "after": [1, 1]}
    monkeypatch.setattr(msr, "_unfilmed_pieces", lambda db, match: [piece])
    # P2 conforme au codage : ni le morceau absent de P2 ni la fin de P2
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1},
                                              _sheet({"A": 2, "B": 0}, {"A": 1, "B": 1})) == BASE
    # valeur de P2 absente : inconnu, les causes restent dites
    out = msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, _sheet({"A": 2, "B": 0}, {"A": None, "B": 1}))
    assert "morceau absent de la vidéo (début de P2 → P2 5:56)" in out and out.endswith(END)
