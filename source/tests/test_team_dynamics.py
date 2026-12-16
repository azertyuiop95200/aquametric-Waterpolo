import numpy as np

from team_dynamics import analyze


def _scenario():
    """A attaque 30 s (x ~ 19), contre-attaque de B en 4 s, B attaque 30 s (x ~ 6). Pendant 10 s de l'attaque
    de A, B n'a que 5 joueuses dans sa moitié (exclusion)."""
    rows = []
    rng = np.random.default_rng(1)
    for k in range(0, 64 * 5):
        t = k / 5
        if t < 30:
            cx = 19.0
        elif t < 34:
            cx = 19.0 - (t - 30) / 4 * 13.0
        else:
            cx = 6.0
        for team in ("A", "B"):
            for j in range(7):
                if team == "B" and j == 6 and 10 <= t < 20:
                    x = 8.0             # exclue : dans la zone de réintégration, hors de la moitié du jeu
                else:
                    x = cx + 3 * np.sin(j + 0.3 * t) + rng.normal(0, 0.1)
                y = 2 + 2.5 * j + rng.normal(0, 0.1)
                rows.append({"t_s": t, "id": f"{team}{j}", "equipe": team, "x_m": x, "y_m": y})
    return rows


def test_phases_counterattack_and_man_up():
    res = analyze(_scenario(), "A", "B", 25.0, 20.0, parts=[("Q1", 0, 32), ("Q2", 32, 70)])
    a, b = res["equipes"]["A"], res["equipes"]["B"]
    assert 25 <= a["attaque_s"] <= 33 and 25 <= b["attaque_s"] <= 33
    assert b["contre_attaques"] == 1 and a["contre_attaques"] == 0
    assert a["superiorites_candidates"] == 1 and b["superiorites_candidates"] == 0
    assert a["zone_5m_pct_attaque"] > 50
    assert a["physique"]["distance_m"] > 0 and a["physique"]["distance_par_min_m"] is not None
    assert len(res["par_partie"]) == 2


def test_goal_restart_swim_off_and_exclusion():
    """0–12 s : sprint de mise en jeu (B arrive au centre la première) puis A attaque jusqu'à 40 s ; de 15 à 25 s
    une joueuse de B est dans son coin de réintégration (exclusion) ; 40–50 s : remise en jeu au centre (but de
    A) ; puis B attaque jusqu'à 80 s."""
    rows = []
    rng = np.random.default_rng(2)
    for k in range(0, 80 * 5):
        t = k / 5
        for team in ("A", "B"):
            for j in range(7):
                if t < 6:                      # alignées sur les lignes de but puis sprint vers le centre
                    x = (1 + 2.0 * t) if team == "A" else (24 - 2.3 * t)
                    if j:
                        x = (1 + 1.0 * t) if team == "A" else (24 - 1.0 * t)
                    y = 10 if j == 0 else 2 + 2.5 * j
                elif t < 40:
                    x = 18 + 3 * np.sin(j + 0.3 * t)
                    y = 2 + 2.5 * j
                    if team == "B" and j == 6 and 15 <= t < 25:
                        x, y = 24.7, 0.6
                elif t < 50:
                    x = (6 if team == "A" else 19) + 2 * np.sin(j)
                    y = 2 + 2.5 * j
                else:
                    x = 6 + 3 * np.sin(j + 0.3 * t)
                    y = 2 + 2.5 * j
                rows.append({"t_s": t, "id": f"{team}{j}", "equipe": team, "x_m": x + rng.normal(0, 0.05),
                             "y_m": y + rng.normal(0, 0.05)})
    res = analyze(rows, "A", "B", 25.0, 20.0, parts=[("Q1", 0, 80)])
    a, b = res["equipes"]["A"], res["equipes"]["B"]
    assert a["buts_probables"] == 1 and b["buts_probables"] == 0, res["buts_probables"]
    assert res["sprints_mise_en_jeu"] and res["sprints_mise_en_jeu"][0]["equipe"] == "B"
    assert b["exclusions_probables_subies"] == 1 and a["exclusions_probables_subies"] == 0
    assert res["buts_par_partie"][0]["A"] == 1
