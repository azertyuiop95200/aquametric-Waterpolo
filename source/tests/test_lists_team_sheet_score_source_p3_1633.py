"""P3-1633 (sonde du passage 603) : match avec seulement un tableau de totaux par équipe importé : l'historique des
analyses écrivait son score « buts de la feuille Granville 0 – 1 Lille » et la liste des matchs « Buts codés » en
infobulle. La source du score est maintenant dite (tableau d'équipes, feuille par joueuse, codage)."""
import re
import uuid


def test_historique_et_liste_des_matchs():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    opp = f"Lille {uuid.uuid4().hex[:6]}"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": opp,
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("bilan.csv", f"Statistique;Granville;{opp}\nButs;0;1\nTirs;14;9\n".encode(),
                                      "text/csv"))])
    assert r.status_code == 303, r.text
    html = client.get("/analysis-history").text
    card = html[html.find(f'data-match-id="{mid}"'):]
    card = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", card[:card.find("</article>")]))
    assert "score du tableau d’équipes" in card and "0 – 1" in card, card
    assert "buts de la feuille" not in card
    html = client.get("/matches").text
    i = html.find('data-score-source="tableau"')
    assert i >= 0 and "Score du tableau de totaux par équipe importé" in html[i - 300:i], html[i - 400:i + 50]


def test_source_du_score():
    from main import _coded_scores
    import services.coded_stats_notice as csn

    class T:
        name = "Granville"

    class M:
        id, opponent, team = 1, "Lille", T()

    orig = csn.coded_stats_notice
    try:
        for notice, src in (({"team_sheet_only": True, "box_only": False}, "tableau"), ({"box_only": True}, "feuille"),
                            ({}, "codage")):
            csn.coded_stats_notice = lambda db, m, n=notice: dict(n, score_a=1, score_b=0, name_a="Granville",
                                                                  name_b="Lille")
            assert _coded_scores(None, [M()], {1: 3}, {})[1]["source"] == src
    finally:
        csn.coded_stats_notice = orig
