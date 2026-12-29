"""P3-1850 (lacune 624) : en-tête « à vérifier : écart avec le score codé (2 – 1) non expliqué par les périodes non codées (feuille
de MT2 : 0 – 0) » alors que la vidéo s'arrête en P2 6:30 (fin de MT1 non filmée) : cette cause possible n'était dite que plus bas,
dans la section feuille. Maintenant : « … (feuille de MT2 : 0 – 0) ; fin de MT1 non filmée (vidéo arrêtée en P2 6:30) : des buts
marqués ensuite peuvent manquer au codage ». Rien n'est corrigé."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import analytics.events as ev
import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
CODED = [{"type": "tir", "issue": "but", "equipe": T, "periode": p} for T, p in (("A", 1), ("B", 2), ("A", 2))]
HALVES = {"mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}}
BASE = (" ; à vérifier : écart avec le score codé (2 – 1) non expliqué par les périodes non codées "
        "(tableau d'équipes de MT2 : 0 – 0)")


def _patch(monkeypatch, end=None, pending=None):
    monkeypatch.setattr(msr, "_coding", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (480, None))
    monkeypatch.setattr(ev, "load_events", lambda text, period_s=None, overtime_s=None: (list(CODED), []))
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: end if key == "video_end_unfilmed" else None)
    monkeypatch.setattr(msr, "_video_end_pending", lambda db, match: pending)


def test_coded_half_end_unfilmed_cited(monkeypatch):
    _patch(monkeypatch, end={"period": 2, "clock": 390, "later_periods": [3, 4]})
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, HALVES) == (
        BASE + " ; fin de MT1 non filmée (vidéo arrêtée en P2 6:30) : des buts marqués ensuite peuvent manquer au codage")
    # fichiers de quarts : la période codée elle-même, quand son fichier compte plus de buts que son codage (P3-1890 : avant,
    # cité aussi avec un tableau de P2 égal au codage de P2, l'écart venant de P1 — voir test_uncoded_gap_period_file_p3_1890)
    quarters = {"periodes": {1: {"A": 1, "B": 0}, 2: {"A": 2, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, quarters).endswith(
        "(tableau d'équipes de P3, P4 : 0 – 0) ; fin de P2 non filmée (vidéo arrêtée en P2 6:30) : des buts marqués ensuite "
        "peuvent manquer au codage")


def test_pending_link_captures(monkeypatch):
    _patch(monkeypatch, pending={"period": 2, "clock": 270, "uncaptured_parts": [3]})
    out = msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, HALVES)
    assert out.startswith(BASE + " ; fin de MT1 pas encore mesurée (captures arrêtées en P2 4:30")


def test_not_cited_when_not_a_possible_cause(monkeypatch):
    # vidéo arrêtée à la fin de P2 (chrono 0:00) : fin filmée
    _patch(monkeypatch, end={"period": 2, "clock": 0})
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, HALVES) == BASE
    # arrêt dans une période non codée : déjà couverte par la comparaison
    _patch(monkeypatch, end={"period": 3, "clock": 200})
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, HALVES) == BASE
    # fichier comptant MOINS de buts que le codage : une fin non filmée ne l'explique pas
    _patch(monkeypatch, end={"period": 2, "clock": 390})
    fewer = {"mi_temps": {1: {"A": 1, "B": 1}, 2: {"A": 0, "B": 0}}}
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 1, "B": 1}, fewer) == (
        " ; à vérifier : écart avec le score codé (2 – 1) non expliqué par les périodes non codées (tableau d'équipes de MT2 : 0 – 0)")


def test_unfilmed_piece_of_coded_period_cited(monkeypatch):
    _patch(monkeypatch, end={"period": 2, "clock": 270})
    piece = {"label": "début de Q2 → Q2 5:56", "periods": [2], "before": [1, 0], "after": [1, 1]}
    other = {"label": "début de Q3 → Q3 6:00", "periods": [3], "before": [2, 1], "after": [3, 1]}  # période non codée : ignoré
    monkeypatch.setattr(msr, "_unfilmed_pieces", lambda db, match: [piece, other])
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, HALVES) == (
        BASE + " ; morceau absent de la vidéo (début de P2 → P2 5:56) où le tableau de score lu passe de 1–0 à 1–1 : un but a pu "
        "y être marqué, sans pouvoir être codé ; fin de MT1 non filmée (vidéo arrêtée en P2 4:30) : des buts marqués ensuite peuvent "
        "manquer au codage")
