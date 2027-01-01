"""P3-2140 (sonde 654, `sonde_deux_fichiers.py --q2-fige 20 --sans-chrono --dater --feuilles q12 --duree 7:00`) : feuilles par joueuse
« Q1.csv » + « Q2.csv » seulement (P3 / P4 manquent : totaux de « Q1.csv » affichés, rien n'est additionné, P1-1090), sans tableau
d'équipes. La page résultat écrivait « Feuille de totaux importée : 3 joueuses, buts 1 – 0 » sans réserve, puis comparait ces buts au
dernier score lu en P2 (2–1) : « des buts manquent ou sont attribués à la mauvaise équipe dans la feuille de totaux » — faux, les buts
manquants sont ceux des feuilles non additionnées. Sans codage, l'en-tête donnait même « 1 – 0 » comme score final."""
import html
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base

# P2-2683 : P2 reçue mais pas encore additionnée, dite comme telle
SCOPE = ("la feuille par joueuse ne couvre qu'une partie du match (totaux de « Q1.csv » (P1) seulement ; P2 reçue, "
         "pas encore additionnée ; manque(nt) : P3, P4)")


def _partial_match(client):
    mid = base._new(client)
    out = base._import(client, mid, [("Q1.csv", base.Q[1]), ("Q2.csv", base.Q[2])], "remplacer")
    assert not out["erreurs"], out
    return mid


def test_partial_sheet_said_and_not_checked_against_board():
    from db import SessionLocal
    from models import Match
    import analysis_result_clean_v2 as page
    client = base._client()
    mid = _partial_match(client)
    snap = {"diagnostics": {"latest_repeated_score": {"left": 3, "right": 1, "second": 180.0}}}
    db = SessionLocal()
    try:
        box = page._box_score_summary(db, db.get(Match, mid), snap)
    finally:
        db.close()
    assert box["partial_scope"] == SCOPE
    assert not box["goals_complete"]
    assert box["score_check"]["status"] == "partiel"
    msg = box["score_check"]["message"]
    assert "non contrôlée" in msg and SCOPE in msg
    assert "manquent ou sont attribués" not in msg
    result = html.unescape(client.get(f"/matches/{mid}/analysis/result").text)
    assert f"buts 1 – 0 ({SCOPE})" in result
    assert 'id="heroScoreBox"' not in result  # aucun « 1 – 0 » donné comme score final
    report = html.unescape(client.get(f"/matches/{mid}/analysis/report.html").text)
    assert f"buts 1 – 0 ({SCOPE})" in report
    assert "Score final 1 – 0" not in report


def test_complete_sheet_unchanged():
    client = base._client()
    mid = _partial_match(client)
    base._import(client, mid, [("Q3.csv", base.Q[3]), ("Q4.csv", base.Q[4])], "ajouter")
    result = html.unescape(client.get(f"/matches/{mid}/analysis/result").text)
    assert SCOPE not in result
    assert 'id="heroScoreBox"' in result and "buts 4 – 2" in result


def test_stats_page_partial_sheet_no_final_score_p3_2142():
    """P3-2142 : même cas, page Statistiques : en-tête « Granville 1 – 0 feuille de totaux Lille » et « Score final 1 – 0 »."""
    import re
    client = base._client()
    mid = _partial_match(client)
    raw = client.get(f"/matches/{mid}/statistiques").text
    page = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(raw)))
    assert 'id="scoreFeuille"' not in raw
    assert "Score final 1 – 0" not in page
    assert f"Score final non mesuré : {SCOPE} — buts" in page, page[:5000]
    assert f"somme des lignes de joueuses de la feuille, telle qu'importée ; {SCOPE}" in page
