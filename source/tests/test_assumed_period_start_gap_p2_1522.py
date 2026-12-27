"""P2-1522 : deux fichiers vidéo, le 2ᵉ commencé en cours de Q2 (Q2 6:00), durée de période non réglée (sonde du
passage 567). Le diagnostic ne dit pas le début de Q2 non filmé (P2-1261 : durée réglée seulement) ; la page Statistiques
comptait « sur 5:00 de jeu filmé » avec ses 8:00 par défaut, dont 2:00 jamais filmées. Elle dit maintenant ce morceau
SOUS L'HYPOTHÈSE de sa durée de période (score lu au tableau identique avant et après : temps en tête exact)."""
from analytics.cli import assumed_period_starts, generate_report
from analytics import events as ev

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,1:00,A,5,tir,but\n1,0:40,B,7,tir,arret\n2,5:20,B,9,tir,but\n")
START = {"period": 1, "clock": 90, "second": 0.0}
END = {"period": 2, "clock": 270, "second": 179.0, "later_periods": [3, 4]}


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


def _two_files(q2_start=360, goal_before_cut=False):
    q1 = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89, 1, 0, 1, 0)]
    after = (1, 1) if goal_before_cut else (1, 0)
    q2 = [_obs(s, 2, q2_start - (s - 91), *(after if s < 131 else (after[0], after[1] + 1))) for s in range(91, 180, 4)]
    return q1 + q2


def test_debut_de_q2_non_filme_suppose():
    rows, _ = ev.load_events(CSV)
    got = assumed_period_starts(_two_files(), rows, 480)
    assert got == [{"kind": "period_start", "period": 1, "clock_after": 360, "score_before": [1, 0],
                    "score_after": [1, 0], "assumed_length": 480}]
    assert assumed_period_starts(_two_files(q2_start=470), rows, 480) == []           # 10 s manquantes : tolérance
    assert assumed_period_starts(_two_files(), rows, 360) == []                      # périodes de 6:00 : rien ne manque
    known = [{"kind": "period_start", "period": 1, "clock_after": 360}]
    assert assumed_period_starts(_two_files(), rows, 480, known=known) == []         # déjà dit par le diagnostic
    q1_only, _ = ev.load_events("periode,chrono,equipe,joueur,type,issue\n1,1:00,A,5,tir,but\n")
    assert assumed_period_starts(_two_files(), q1_only, 480) == []                   # Q2 non codée : rien à borner


def test_page_statistiques_ne_dit_plus_jeu_filme():
    meta = {"debut_video": START, "fin_video": END, "observations_tableau": _two_files()}
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta)
    assert not errors
    assert "sur 5:00 de jeu filmé" not in html
    assert ("sur 5:00 de jeu, dont 2:00 non filmées où le score lu au tableau n'a pas changé "
            "(début de P2 (si les périodes durent 8:00) → P2 6:00)") in html
    assert ('id="morceauxNonFilmes"' in html
            and "début de P2 (si les périodes durent 8:00) → P2 6:00 (2:00 de jeu)" in html)
    meta_set = dict(meta, duree_periode_reglee=True)
    html2, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta_set)
    assert "(début de P2 → P2 6:00)" in html2 and "si les périodes durent" not in html2
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"debut_video": START, "fin_video": END})
    assert "sur 5:00 de jeu filmé" in plain                                         # sans lectures : inchangé


def test_but_pendant_le_debut_non_filme_borne_le_deroule():
    rows, _ = ev.load_events(CSV)
    got = assumed_period_starts(_two_files(goal_before_cut=True), rows, 480)
    assert got and got[0]["score_before"] == [1, 0] and got[0]["score_after"] == [1, 1]


def test_fin_de_q1_et_debut_de_q2_non_filmes():
    rows, _ = ev.load_events(CSV)
    cut = [o for o in _two_files() if not (o["period"] == 1 and o["second"] > 30)]  # Q1.mp4 arrêté à Q1 1:00 (0–0)
    cut = [dict(o, second=o["second"] - 59) if o["period"] == 2 else o for o in cut]
    cut = [dict(o, home_score=1 if o["period"] == 2 else o["home_score"]) for o in cut]
    assert assumed_period_starts(cut, rows, 480) == []                               # fin de Q1 non dite : rien
    end = [{"kind": "period_end", "period": 1, "clock_before": 62, "score_before": [0, 0], "score_after": [1, 0]}]
    assert assumed_period_starts(cut, rows, 480, known=end) == []                    # but entre les deux : déjà compté
    same = [dict(o, home_score=0) for o in cut]                                      # 0–0 avant et après
    end0 = [dict(end[0], score_after=[0, 0])]
    got = assumed_period_starts(same, rows, 480, known=end0)
    assert len(got) == 1 and got[0]["clock_after"] == 360 and got[0]["score_before"] == got[0]["score_after"] == [0, 0]


from tests.test_match_stats import client  # noqa: E402,F401  (fixture)


def test_page_statistiques_dit_le_debut_non_filme(client, monkeypatch):  # noqa: F811
    import services.analysis_product as product
    r = client.post("/matches/3/codage/import", files=[("files", ("c.csv", CSV.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200
    snap = {"automatic": {"observations": _two_files()},
            "diagnostics": {"video_start_in_period": START, "video_end_unfilmed": END}}
    monkeypatch.setattr(product, "cached_snapshot", lambda db, match: snap)
    page = client.get("/matches/3/statistiques").text
    assert "dont 2:00 non filmées où le score lu au tableau n'a pas changé (début de P2 (si les périodes durent 8:00)" in page
    stale = {**snap, "automatic": {**snap["automatic"], "stale_source": True}}
    monkeypatch.setattr(product, "cached_snapshot", lambda db, match: stale)
    assert "si les périodes durent" not in client.get("/matches/3/statistiques").text  # ancienne vidéo : jamais
