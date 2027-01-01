"""P3-2660 (sonde 706 `sonde_deux_fichiers.py --sup-trou --entetes-autres --feuilles q12 --tableaux ecart --xlsx
classeur-equipes --dater-fin --duree 7:00`) : bloc « Statistiques complètes du match » de la page résultat : la ligne
de cohérence dit « (P1 0:00 puis P2 5:56 …) » et, juste après, le contrôle du score « (début de Q2 → Q2 5:56 …) » —
mêmes mots que le reste du bloc (« périodes P1, P2 ») et que la page Statistiques (P3-2613) ; texte entre « » intact."""
import uuid

from tests.test_agent_import_pipeline import _client


def test_controle_du_score_en_p_sur_la_page_resultat(monkeypatch):
    import analysis_result_clean_v2 as page
    import analytics.app_bridge as bridge
    real = page.analysis_snapshot

    def with_ocr(db, match):
        snap = real(db, match)
        snap.setdefault("diagnostics", {})["latest_repeated_score"] = {"left": 3, "right": 1, "second": 180.0}
        return snap
    monkeypatch.setattr(page, "analysis_snapshot", with_ocr)
    monkeypatch.setattr(bridge, "score_check", lambda *a, **kw: {
        "status": "ecart", "message": "dont le but marqué pendant un morceau absent de la vidéo (début de Q2 → Q2 5:56, "
                                      "au passage du fichier 1 au fichier 2 « Q2.mp4 », lu « LILLE Q1 0:00 »)"})
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s\n1,07:00,A,4,tir,but,95\n1,06:00,B,7,tir,but,\n"
    client.post(f"/matches/{match_id}/codage/import", files={"files": ("q1.csv", csv_text.encode(), "text/csv")},
                data={"mode": "remplacer"}, follow_redirects=False)
    html = client.get(f"/matches/{match_id}/analysis/result").text
    check = html.split('id="scoreCheck"', 1)[1].split("</p>", 1)[0]
    assert "(début de P2 → P2 5:56" in check and "début de Q2" not in check
    assert "« Q2.mp4 »" in check and "« LILLE Q1 0:00 »" in check
