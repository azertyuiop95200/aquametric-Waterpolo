"""P3-2692 (sonde 709 `sonde_youtube_capture.py --parties 2 --debut 30 --recapture courte-avant --feuilles mt-ecart
--tableaux juste --xml --xlsx fichiers --duree 7`) : page résultat et rapport exporté — « Buts de la feuille de MT1 : 2–1,
alors que le tableau affichait 1–1 … à vérifier (feuille ou lecture du tableau) » sans la phrase de la page Statistiques
(P2-2674) « Le tableau d'équipes de P1 à P2 compte 1–1, comme le tableau de score lu : la feuille est plutôt à vérifier » :
le tableau d'équipes importé n'était pas joint au contrôle de la feuille par joueuse."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base


def test_team_sheet_joined_to_sheet_check(monkeypatch):
    from db import SessionLocal
    from models import Match
    import analysis_result_clean_v2 as page
    import analytics.app_bridge as bridge
    import match_stats_routes as stats
    client = base._client()
    mid = base._new(client)
    out = base._import(client, mid, [(f"Q{q}.csv", base.Q[q]) for q in (1, 2, 3, 4)], "remplacer")
    assert not out["erreurs"], out
    db = SessionLocal()
    try:
        match = db.get(Match, mid)
        goals = stats._box_goals(db, match)
        per = {1: {"A": goals["A"], "B": 0}, 2: {"A": 0, "B": goals["B"]}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
        team = {"A": {"buts": goals["A"]}, "B": {"buts": goals["B"]}, "periodes": per}
        monkeypatch.setattr(stats, "_team_sheet", lambda _db, _m: team)
        seen = {}
        real = bridge.score_check

        def spy(*args, **kwargs):
            seen["goals"] = kwargs.get("sheet_period_goals")
            return real(*args, **kwargs)

        monkeypatch.setattr(bridge, "score_check", spy)
        snap = {"diagnostics": {"latest_repeated_score": {"left": 3, "right": 1, "second": 180.0}}}
        page._box_score_summary(db, match, snap)
    finally:
        db.close()
    assert seen.get("goals") and seen["goals"].get("other") == per
