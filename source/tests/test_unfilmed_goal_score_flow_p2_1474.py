"""P2-1474 : morceau absent de la vidéo À L'INTÉRIEUR d'une période pendant lequel le score a changé.

Sonde (passage 549) : vidéo assemblée dont le 2e fichier reprend à Q2 3:20 alors que le 1er s'arrête à Q2 5:00 (morceau
de 100 s non filmé), le tableau passe de 1–0 à 1–1 pendant le morceau. Avant : « temps de jeu en tête » comptait tout le
morceau comme du temps où Granville menait (but codé à un instant inventé, ou pas codé du tout : score codé faux
ensuite, temps en tête compté jusqu'à la fin) ; rien n'était dit sur la page Statistiques.
"""
from analytics import events as ev
from analytics.cli import filmed_gaps, generate_report

GAP = {"period": 2, "clock_before": 300.0, "clock_after": 200.0, "second_before": 400.0, "second_after": 402.0,
       "missing_play_s": 98.0, "video_elapsed_s": 2.0, "score_before": [1, 0], "score_after": [1, 1]}
# Granville but Q1 6:00 (120 s) ; Lille but Q2 4:00 (720 s, dans le morceau 660–760, codé d'après le tableau) ;
# Granville but Q3 5:00 (1 140 s).
CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,6:00,A,4,tir,but\n2,4:00,B,7,tir,but\n3,5:00,A,4,tir,but\n4,1:00,B,9,tir,arret\n")
# Même match, but de Lille non codé (non filmé).
CSV_MISSING = ("periode,chrono,equipe,joueur,type,issue\n"
               "1,6:00,A,4,tir,but\n2,6:00,A,4,tir,arret\n3,5:00,A,4,tir,but\n4,1:00,B,9,tir,arret\n")


def test_morceaux_retenus():
    rows, _ = ev.load_events(CSV)
    got = filmed_gaps([GAP], rows, ev.PERIOD_S)
    assert got == [{"debut": 660, "fin": 760, "buts": 1, "periode": 2, "chrono_avant": 300.0, "chrono_apres": 200.0,
                   "non_filme_min": 98.0}]  # P3-1980 : borne basse gardée
    assert filmed_gaps([dict(GAP, score_after=[1, 0])], rows, ev.PERIOD_S) == []   # score inchangé : rien à borner
    # morceau de fin de période (P2-1260) : jusqu'à la fin de P2 (P2-1475, avant : ignoré)
    assert filmed_gaps([dict(GAP, kind="period_end")], rows, ev.PERIOD_S) == [
        {"debut": 660, "fin": 960, "buts": 1, "periode": 2, "chrono_avant": 300.0, "chrono_apres": None, "non_filme_min": 98.0,
         "periode_apres": 3}]
    assert filmed_gaps([dict(GAP, kind="autre")], rows, ev.PERIOD_S) == []
    assert filmed_gaps([{k: v for k, v in GAP.items() if k != "score_before"}], rows, ev.PERIOD_S) == []
    assert filmed_gaps([dict(GAP, period=5)], rows, ev.PERIOD_S) == []             # période non codée


def test_but_code_dans_le_morceau_retire_du_temps_mesure():
    rows, _ = ev.load_events(CSV)
    S = ev.compute(rows)
    before = S["deroule_score"]["temps"]
    assert before == {"A": 1380, "B": 0, "egalite": 540, "total": 1920}            # comportement inchangé sans morceau
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=filmed_gaps([GAP], rows, ev.PERIOD_S))
    # Granville mène 120 → 660 (morceau) puis 1140 → 1920 ; égalité 0 → 120 et 760 → 1140.
    assert d["temps"] == {"A": 1320, "B": 0, "egalite": 500, "total": 1820, "non_filme": 100}
    assert d["disette_max"]["B"] == 1160                                            # 760 → 1920 (pas à travers le morceau)
    assert d["derniere_minute"] is not None and d["coupure_non_filmee"] is None
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [GAP]})
    assert not errors
    assert "sur 30:20 de jeu filmé : hors 1:40 de jeu au chrono, dont au moins 1:38 non filmées, où le score a changé (P2 5:00 → 3:20)" in html


def test_but_non_filme_absent_du_codage_borne_la_mesure():
    rows, _ = ev.load_events(CSV_MISSING)
    S = ev.compute(rows)
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=filmed_gaps([GAP], rows, ev.PERIOD_S))
    assert d["temps"] == {"A": 540, "B": 0, "egalite": 120, "total": 660}           # mesuré jusqu'à Q2 5:00
    assert d["coupure_non_filmee"]["debut"] == 660 and d["derniere_minute"] is None
    html, errors = generate_report(CSV_MISSING, team_names=("Granville", "Lille"), meta={"trous_video": [GAP]})
    assert not errors
    assert ("mesuré jusqu'à P2 5:00 : 1 but marqué pendant un morceau absent de la vidéo (P2 5:00 → 3:20) et absent du "
            "codage, score codé faux ensuite") in html
    assert "dernière minute d'une période non mesurés (but marqué pendant un morceau non filmé)" in html
    plain, _ = generate_report(CSV_MISSING, team_names=("Granville", "Lille"))
    assert "morceau absent" not in plain


def test_diagnostic_donne_le_score_autour_du_morceau():
    from services.autonomous_engine import unfilmed_gaps
    obs = []
    for s in range(0, 100, 10):       # Q2 7:00 → 5:30, 1–0
        obs.append({"second": float(s), "period": 2, "clock_seconds": 420 - s, "home_score": 1, "away_score": 0,
                    "ocr_confidence": .9})
    for s in range(100, 200, 10):     # reprise à Q2 3:20 (100 s de jeu absentes), 1–1
        obs.append({"second": float(s), "period": 2, "clock_seconds": 200 - (s - 100), "home_score": 1, "away_score": 1,
                    "ocr_confidence": .9})
    gaps = unfilmed_gaps(obs)
    assert len(gaps) == 1 and gaps[0]["score_before"] == [1, 0] and gaps[0]["score_after"] == [1, 1]


from tests.test_match_stats import client  # noqa: E402,F401  (fixture)


def test_page_statistiques_dit_le_morceau(client, monkeypatch):  # noqa: F811
    import services.analysis_product as product
    r = client.post("/matches/1/codage/import", files=[("files", ("c.csv", CSV.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200
    monkeypatch.setattr(product, "cached_snapshot", lambda db, match: {"diagnostics": {"unfilmed_gaps": [GAP]}})
    page = client.get("/matches/1/statistiques").text
    assert "hors 1:40 de jeu au chrono, dont au moins 1:38 non filmées, où le score a changé (P2 5:00 → 3:20)" in page
    monkeypatch.setattr(product, "cached_snapshot", lambda db, match: {"diagnostics": {}})
    assert "non filmées où le score a changé" not in client.get("/matches/1/statistiques").text
