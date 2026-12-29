"""P2-1565 : feuilles par joueuse de période additionnées (« Q1.csv » … « Q4.csv ») contredites par le score lu au tableau en fin
de période : non dit (sonde du passage 590 : feuille de P1 « Granville 2 buts » alors que le tableau lisait 1–0 à P1 0:00 ; le
codage, lui, concordait avec le tableau). Maintenant : score cumulé des feuilles comparé au tableau lu en fin de période,
« feuille ou lecture à vérifier », rien n'est corrigé."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.scoreboard_clock import period_sheets_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right, **extra):
    return dict({"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
                 "ocr_confidence": 0.85}, **extra)


# P1 : 1:30 → 0:00 (but de Granville à 30 s) ; P2 : 6:00 → 4:30
OBS = [_obs(5, 1, 85, 0, 0), _obs(40, 1, 50, 1, 0), _obs(77, 1, 13, 1, 0), _obs(89.9, 1, 0, 1, 0),
       _obs(100, 2, 350, 1, 0), _obs(180, 2, 270, 2, 1)]
SHEETS = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}


def test_sheet_of_p1_contradicted_by_board_at_end_of_p1():
    msgs = period_sheets_vs_board(SHEETS, OBS, a_side="left", names=NAMES)
    assert msgs == ["Fin de P1 : feuille de P1 Granville 2 – 0 Lille, tableau lu à la fin de P1 (P1 0:00, 89,9 s de vidéo) "
                    "Granville 1–0 Lille — feuille ou lecture du tableau à vérifier (rien n'est corrigé)."]
    # côtés du bandeau inconnus : les deux nombres comparés sans ordre
    msgs = period_sheets_vs_board(SHEETS, OBS, names=NAMES)
    assert len(msgs) == 1 and "1–0 (gauche–droite du bandeau, équipes non lues)" in msgs[0]
    # Lille à gauche du bandeau : 1–0 lu = Lille 1, Granville 0
    assert "Granville 0–1 Lille" in period_sheets_vs_board(SHEETS, OBS, a_side="right", names=NAMES)[0]


def test_nothing_when_sheets_agree_or_end_not_read():
    good = {**SHEETS, 1: {"A": 1, "B": 0}}
    assert period_sheets_vs_board(good, OBS, a_side="left", names=NAMES) == []
    # fin de période non filmée (dernière lecture de P2 à 4:30) : rien pour P2 même si les feuilles disent 2–1 ≠ …
    assert period_sheets_vs_board({1: {"A": 1, "B": 0}, 2: {"A": 5, "B": 5}}, OBS, a_side="left") == []
    # une seule lecture en fin de période, la précédente différente (but à la dernière seconde ?) : rien
    odd = OBS[:3] + [_obs(89.9, 1, 0, 2, 0)]
    assert period_sheets_vs_board({1: {"A": 3, "B": 0}}, odd, a_side="left") == []
    # lectures faibles, replay, passage filmé deux fois : ignorées
    weak = [dict(o, ocr_confidence=0.3) for o in OBS]
    assert period_sheets_vs_board(SHEETS, weak, a_side="left") == []
    replay = [dict(o, is_replay=True, replay_reason="refilmed_overlap") if o["period"] == 1 else o for o in OBS]
    assert period_sheets_vs_board(SHEETS, replay, a_side="left") == []
    # buts d'une feuille illisibles (None) : pas de cumul au-delà
    assert period_sheets_vs_board({1: {"A": None, "B": 0}}, OBS, a_side="left") == []
    assert period_sheets_vs_board({}, OBS) == [] and period_sheets_vs_board(SHEETS, []) == []


def test_cumulative_and_same_gap_not_repeated_and_halves():
    obs = OBS[:4] + [_obs(170, 2, 12, 2, 1), _obs(180, 2, 2, 2, 1)]
    # P1 faux de +1 pour Granville, P2 juste : même écart à la fin de P2, dit sans répéter
    msgs = period_sheets_vs_board(SHEETS, obs, a_side="left", names=NAMES)
    assert len(msgs) == 2 and msgs[0].startswith("Fin de P1 : feuille de P1 Granville 2 – 0 Lille")
    assert msgs[1].startswith("Fin de P2 : même écart entre les feuilles et le tableau")
    # P1 juste, écart en P2 seulement
    msgs = period_sheets_vs_board({1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 2}}, obs, a_side="left", names=NAMES)
    assert msgs == ["Fin de P2 : feuilles de P1 à P2 Granville 2 – 2 Lille, tableau lu à la fin de P2 (P2 0:02, 180 s de "
                    "vidéo) Granville 2–1 Lille — feuille ou lecture du tableau à vérifier (rien n'est corrigé)."]
    # feuilles de mi-temps : MT1 comparée à la fin de P2
    msgs = period_sheets_vs_board({1: {"A": 3, "B": 1}}, obs, a_side="left", names=NAMES, halves=True)
    assert msgs and msgs[0].startswith("Fin de P2 : feuille de MT1 Granville 3 – 1 Lille")  # P3-1820 : un seul fichier
    assert period_sheets_vs_board({1: {"A": 2, "B": 1}}, obs, a_side="left", halves=True) == []


def test_stats_page_says_period_sheet_contradicts_board(monkeypatch):
    import match_stats_routes
    import test_period_player_sheets_added_one_by_one_p1_1090 as base
    from test_period_player_sheets_goals_by_period_p2_1562 import ACT, Q
    client = base._client()
    mid = base._new(client)
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", ACT, "text/csv"))] + [("files", (f"Q{q}.csv", Q[q].encode(), "text/csv")) for q in Q])
    assert r.status_code == 200, r.text[:400]
    # feuille de P1 : Granville 1 – 0 Lille ; tableau lu 2–0 à la fin de P1 (côtés non lus)
    obs = [_obs(60, 1, 20, 2, 0), _obs(78, 1, 1, 2, 0)]
    monkeypatch.setattr(match_stats_routes, "_score_observations", lambda db, match: obs)
    page = client.get(f"/matches/{mid}/statistiques").text
    assert ("Fin de P1 : feuille de P1 Granville 1 – 0 Lille, tableau lu à la fin de P1 (P1 0:01, 78 s de vidéo) 2–0 "
            "(gauche–droite du bandeau, équipes non lues)") in page.replace("&#x27;", "'"), page.split('id="feuilleTotaux"')[-1][:1500]
    monkeypatch.setattr(match_stats_routes, "_score_observations", lambda db, match: [])
    assert "Fin de P1 :" not in client.get(f"/matches/{mid}/statistiques").text


def test_team_sheet_score_by_period_vs_board_p2_1566(monkeypatch):
    """P2-1566 : même contrôle pour le score par période (ou par mi-temps) d'un tableau de totaux par équipe importé."""
    msgs = period_sheets_vs_board(SHEETS, OBS, a_side="left", names=NAMES, source="tableau")
    assert msgs == ["Fin de P1 : tableau d'équipes, score de P1 Granville 2 – 0 Lille, tableau de score lu à la fin de P1 "
                    "(P1 0:00, 89,9 s de vidéo) Granville 1–0 Lille — tableau d'équipes ou lecture du tableau de score à "
                    "vérifier (rien n'est corrigé)."]
    import match_stats_routes
    import test_team_sheets_by_period_with_actions_p2_798 as base
    sheets = {q: base._sheet() for q in range(1, 5)}
    client, url = base._import(sheets, declare=True)  # Rouen 1 – 0 Nice à chaque période
    mid = int(url.split("/")[2])
    obs = [_obs(60, 1, 20, 1, 0), _obs(78, 1, 1, 1, 0), _obs(150, 2, 9, 1, 0), _obs(160, 2, 0, 1, 0)]
    monkeypatch.setattr(match_stats_routes, "_score_observations", lambda db, match: obs)
    sec = client.get(f"/matches/{mid}/statistiques").text.replace("&#x27;", "'")
    sec = sec[sec.index('id="tableauEquipes"'):]
    sec = sec[:sec.index("</section>")]
    assert "Fin de P1 :" not in sec  # P1 : 1 – 0 = tableau de score
    assert ("Fin de P2 : tableau d'équipes, score cumulé de P1 à P2 Rouen 2 – 0 Nice, tableau de score lu à la fin de P2 "
            "(P2 0:00, 160 s de vidéo) 1–0 (gauche–droite du bandeau, équipes non lues)") in sec, sec
    monkeypatch.setattr(match_stats_routes, "_score_observations", lambda db, match: [])
    assert "tableau de score lu à la fin" not in client.get(f"/matches/{mid}/statistiques").text


def test_team_sheet_goals_by_period_vs_coding_p2_1567():
    """P2-1567 : score par période d'un tableau d'équipes comparé aux buts codés de chaque période dans la section du rapport
    (avant : seulement dans la note de l'import, puis « score du tableau 5 – 0, buts codés 4 – 0 » au total)."""
    from analytics import box_score
    events = [{"periode": p, "type": "tir", "issue": "but", "equipe": "A"} for p in (1, 2)]
    msgs = box_score.period_goal_checks({1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 0}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}},
                                        events, NAMES, doc="tableau")
    assert msgs == ["P1 : Granville 2 buts au tableau d'équipes de P1, 1 codé (tableau de la période comparé aux buts codés de "
                    "cette période).",
                    "P3, P4 sans action codée : aucun but à leurs tableaux de période (les écarts de buts ne viennent pas de ces "
                    "périodes)."]
    import test_team_sheets_by_period_with_actions_p2_798 as base
    sheets = {q: base._sheet() for q in range(1, 5)}
    sheets[2] = base._sheet("2;0")
    client, url = base._import(sheets, declare=True)
    sec = client.get(f"/matches/{int(url.split('/')[2])}/statistiques").text.replace("&#x27;", "'")
    sec = sec[sec.index('id="tableauEquipes"'):]
    sec = sec[:sec.index("</section>")]
    assert "P2 : Rouen 2 buts au tableau d'équipes de P2, 1 codé (tableau de la période comparé" in sec, sec
    assert "P1 : Rouen" not in sec
