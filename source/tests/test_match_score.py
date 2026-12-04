"""Score du match : buts déduits de la vidéo (tir cadré, arrêt de jeu, remise en jeu au centre) et score
officiel retrouvé d'après les noms des fichiers (sigles GWP / CNM)."""
from types import SimpleNamespace

from match_chain import estimate_goals
from official_score import team_score, tokens


def _ball(t0, t1, x, y):
    return [{"t_s": t / 10, "x_m": x, "y_m": y} for t in range(int(t0 * 10), int(t1 * 10))]


def test_goal_needs_centre_restart_by_opponent():
    ev = [
        {"type": "tir", "cadre": "True", "t_debut_s": 10.0, "duree_s": 0.6, "equipe": "Blancs", "partie": "Q1"},
        {"type": "passe", "t_debut_s": 30.0, "equipe": "Bleus", "partie": "Q1"},       # reprise au centre
        {"type": "tir", "cadre": "True", "t_debut_s": 50.0, "duree_s": 0.5, "equipe": "Bleus", "partie": "Q1"},
        {"type": "passe", "t_debut_s": 62.0, "equipe": "Blancs", "partie": "Q1"},      # relance de la gardienne
        {"type": "tir", "cadre": "False", "t_debut_s": 80.0, "duree_s": 0.5, "equipe": "Blancs", "partie": "Q1"},
        {"type": "passe", "t_debut_s": 95.0, "equipe": "Bleus", "partie": "Q1"},
    ]
    ball = _ball(28, 31, 12.4, 10.3) + _ball(60, 63, 2.0, 10.0) + _ball(93, 96, 12.5, 10.0)
    goals = estimate_goals(ev, ball)
    assert [(g["equipe"], g["partie"]) for g in goals] == [("Blancs", "Q1")]


def test_file_names_match_official_teams():
    assert tokens("GWP CNM Q1.mp4") == ["gwp", "cnm"]
    assert team_score("cnm", "Cercle des Nageurs de Marseille") == 1.0
    assert team_score("gwp", "Granville Water Polo") == 1.0
    assert team_score("granville", "Granville Waterpolo") == 1.0
    assert team_score("cnm", "Granville Water Polo") == 0.0


def test_official_score_lookup(monkeypatch):
    import official_score as osc
    fx = SimpleNamespace(home_team="Granville Water Polo", away_team="Cercle des Nageurs de Marseille",
                         home_score=9, away_score=12, start_text="2026-11-28", competition="Elite F",
                         season="2026-2027", source_url="")
    other = SimpleNamespace(home_team="Granville Water Polo", away_team="Arras", home_score=10, away_score=12,
                            start_text="2025-11-15", competition="N1F", season="2025-2026", source_url="")

    class Q:
        def __init__(self, rows): self.rows = rows
        def filter(self, *a): return self
        def all(self): return self.rows

    class DB:
        def query(self, model): return Q([other, fx])

    res = osc.official_score(DB(), ["Granville 2025 - 2026 · GWP CNM Q2.mp4"])
    assert res and res["score_domicile"] == 9 and res["exterieur"].startswith("Cercle")
    assert osc.official_score(DB(), ["video.mp4"]) is None
