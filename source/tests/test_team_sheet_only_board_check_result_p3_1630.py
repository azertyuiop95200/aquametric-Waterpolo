"""P3-1630 : tableau de totaux par équipe importé SEUL, vidéo analysée (tableau de score lu) : la page résultat et le
rapport HTML exporté disaient le score du tableau d'équipes et le score lu séparément, sans contrôle entre eux (lacune du
passage 601 ; la page Statistiques le fait depuis P2-1618). Même contrôle désormais, « à vérifier », rien n'est corrigé."""
import re


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", html,
                                                              flags=re.S))).replace("&#x27;", "'").replace("&#39;", "'")


def test_page_resultat_et_rapport_exporte():
    import json
    import uuid
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    from tests.test_period_read_never_absent_p1_1611 import PART1, PART2
    from tests.test_youtube_capture_then_file_p2_1545 import P
    client = _client()
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": links}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 2 * P}).status_code == 200
    with SessionLocal() as db:
        for part, obs, offset in ((1, PART1, 0.0), (2, PART2, 2.0 * P)):
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(obs))
            db.add(a)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                    offset_s=offset, autonomous_id=a.id))
        db.commit()

    def pages(table):
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                        files=[("files", ("bilan.csv", table.encode(), "text/csv"))])
        assert r.status_code == 303, r.text
        result = client.get(f"/matches/{mid}/analysis/result")
        assert result.status_code == 200
        report = client.get(f"/matches/{mid}/analysis/report.html")
        assert report.status_code == 200
        return _text(result.text), _text(report.text)

    result, report = pages("Statistique;Granville;Lille\nButs;2;1\nTirs;14;9\n")
    for text in (result, report):
        # P2-2532 : match en plusieurs liens : « à 1430,3 s de la chronologie du match (470,3 s de la vidéo 2) » (plus « à 1430 s »)
        assert ("Contrôle avec le tableau de score relu par la vidéo : Dernier score relu au tableau à 1430,3 s de la chronologie "
                "du match (470,3 s de la vidéo 2) : 1–1 ; d'après "
                "les noms lus sur le bandeau, cela fait 1–1 dans l'ordre du total du tableau d'équipes importé (2–1)") in text, \
            text[:5000]
        assert "feuille importée" not in text.split("Contrôle avec le tableau de score relu par la vidéo")[1][:600]
    # buts du tableau d'équipes au-dessous du score lu : écart dit (page résultat, rapport exporté et base du score final)
    result, report = pages("Statistique;Granville;Lille\nButs;0;1\nTirs;14;9\n")
    for text in (result, report):
        assert ("Écart à vérifier : le tableau affiche 1–1 à 1430,3 s de la chronologie du match (470,3 s de la vidéo 2)"
                in text) and "dans le tableau d'équipes." in text, text[:5000]
    assert "celui du tableau de totaux par équipe importé (tel qu’importé, sans chronologie)" in report
    assert "Écart avec le tableau de score à vérifier (voir plus haut)" in report


def test_feuille_par_joueuse_pas_de_double_controle():
    """Feuille par joueuse présente : contrôle fait par la feuille (buts complétés), pas un second par le tableau."""
    from analysis_result_clean_v2 import _team_sheet_score_check
    import analysis_result_clean_v2 as m
    import match_stats_routes as msr
    orig = msr._box_rows
    msr._box_rows = lambda db, match: [{"equipe": "A", "joueur": "4", "buts": 1}]
    try:
        snap = {"diagnostics": {"latest_repeated_score": {"left": 1, "right": 1, "second": 10.0}}}
        assert _team_sheet_score_check(None, object(), {"A": {"buts": 2}, "B": {"buts": 1}}, snap) is None
    finally:
        msr._box_rows = orig
    assert m  # module importé


def test_buts_absents_pas_de_controle():
    from analysis_result_clean_v2 import _team_sheet_score_check
    import match_stats_routes as msr
    orig = msr._box_rows
    msr._box_rows = lambda db, match: []
    try:
        snap = {"diagnostics": {"latest_repeated_score": {"left": 1, "right": 1, "second": 10.0}}}
        assert _team_sheet_score_check(None, object(), {"A": {"buts": None}, "B": {"buts": 1}}, snap) is None
        assert _team_sheet_score_check(None, object(), {"A": {"buts": 2}, "B": {"buts": 1}}, {"diagnostics": {}}) is None
    finally:
        msr._box_rows = orig
