"""P3-2000 (sonde 640 `sonde_deux_fichiers.py --duree 7:00 --q2-start 360 --q2-fige 20 --lille-goal-unfilmed --tableaux ecart
--feuilles juste`) : tableau d'équipes 3–1 (P1 2–0, P2 1–1), codage 2–0, dernier score lu 2–1 en P2 4:50. « P2 : Lille 1 but au
tableau d'équipes de P2, 0 codé (… ; fin de P2 non filmée (vidéo arrêtée en P2 4:50) : des buts marqués ensuite peuvent manquer au
codage) » et la même cause dans l'en-tête, alors que Lille est déjà à 1 au tableau lu avant l'arrêt : son but ne peut pas être
après. Côtés du bandeau prouvés par les noms lus (``a_side``) : comparaison équipe par équipe. Rien n'est corrigé."""
from analytics.box_score import _coded_period_end_unfilmed, _end_already_reached, period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1},
          {"type": "tir", "issue": "but", "equipe": "A", "periode": 2}]
PER = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
END = {"period": 2, "clock": 290, "second": 180.0, "later_periods": [3, 4], "score": [2, 1]}


def test_end_not_cited_when_lacking_team_already_reached_on_board():
    out = period_goal_checks(PER, EVENTS, NAMES, doc="tableau", video_end=dict(END, a_side="left"))
    p2 = next(m for m in out if m.startswith("P2 :"))
    assert p2 == ("P2 : Lille 1 but au tableau d'équipes de P2, 0 codé (tableau de la période comparé aux buts codés de cette "
                  "période).")
    # bandeau inversé (Lille à gauche) : Lille lu à 2, toujours au moins 1
    assert _coded_period_end_unfilmed(dict(END, score=[1, 2], a_side="right"), 2, False, "P2", {"A": 3, "B": 1}, {"B"}) == ""


def test_end_kept_when_sides_unknown_or_team_below():
    kept = ("P2 : Lille 1 but au tableau d'équipes de P2, 0 codé (tableau de la période comparé aux buts codés de cette période ; "
            "fin de P2 non filmée (vidéo arrêtée en P2 4:50) : des buts marqués ensuite peuvent manquer au codage).")
    # côtés non prouvés : total lu 3 < cumul 4, cause gardée (comme avant)
    assert next(m for m in period_goal_checks(PER, EVENTS, NAMES, doc="tableau", video_end=END) if m.startswith("P2")) == kept
    # Lille lu à 0 avant l'arrêt : son but peut être après la dernière lecture
    assert next(m for m in period_goal_checks(PER, EVENTS, NAMES, doc="tableau",
                                              video_end=dict(END, score=[2, 0], a_side="left")) if m.startswith("P2")) == kept
    # équipe lue à l'envers : Granville (à droite) lue à 1 < 3, Lille (à gauche) à 2 ; manque pour Granville → gardé
    assert not _end_already_reached(dict(END, a_side="right"), {"A": 3, "B": 1}, {"A"})
    assert _end_already_reached(dict(END, a_side="right"), {"A": 3, "B": 1}, {"B"})
    assert not _end_already_reached(dict(END, a_side="up"), {"A": 3, "B": 1}, {"B"})  # côté inconnu : règle du total seule


def test_header_uses_board_sides(monkeypatch):
    import os
    from types import SimpleNamespace
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    import analytics.events as ev
    import match_stats_routes as msr
    from services import analysis_product
    coded = [{"type": "tir", "issue": "but", "equipe": "A", "periode": p} for p in (1, 2)]
    monkeypatch.setattr(msr, "_coding", lambda db, mid: SimpleNamespace(csv_text="x", team_a="Granville", team_b="Lille"))
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (420, None))
    monkeypatch.setattr(ev, "load_events", lambda text, period_s=None, overtime_s=None: (list(coded), []))
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: dict(END) if key == "video_end_unfilmed" else None)
    monkeypatch.setattr(msr, "_video_end_pending", lambda db, match: None)
    monkeypatch.setattr(msr, "_unfilmed_pieces", lambda db, match: None)
    match = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
    base = (" ; à vérifier : écart avec le score codé (2 – 0) non expliqué par les périodes non codées "
            "(tableau d'équipes de P3, P4 : 0 – 0)")
    end = " ; fin de P2 non filmée (vidéo arrêtée en P2 4:50) : des buts marqués ensuite peuvent manquer au codage"
    # côtés lus sur le bandeau (Granville à gauche) : Lille déjà à 1 au dernier score lu → fin de P2 non citée
    monkeypatch.setattr(analysis_product, "cached_snapshot", lambda db, m: {"diagnostics": {"latest_repeated_score": {
        "left_team": "GRANVILLE", "right_team": "LILLE"}}})
    assert msr._final_score_uncoded_gap_doubt(None, match, {"A": 3, "B": 1}, {"periodes": PER}) == base
    # côtés inconnus : cause gardée (total lu 3 < cumul 4)
    monkeypatch.setattr(analysis_product, "cached_snapshot", lambda db, m: {"diagnostics": {}})
    assert msr._final_score_uncoded_gap_doubt(None, match, {"A": 3, "B": 1}, {"periodes": PER}) == base + end
