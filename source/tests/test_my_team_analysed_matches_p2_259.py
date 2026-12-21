"""P2-259 : « Mon équipe » ignorait les matchs analysés par l'utilisateur : onglet « Matchs analysés » (score codé,
lien vers les statistiques) et, sur chaque prochain adversaire, les analyses déjà faites contre lui."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,but\n1,3:00,A,4,tir,but\n"


def test_same_club_matching():
    from main import _same_club
    assert _same_club("Lille", "LUC Lille Métropole") and _same_club("Nîmes", "NIMES")
    assert not _same_club("", "Lille") and not _same_club(None, "")
    assert not _same_club("CN", "CN Marseille")  # trop court pour une inclusion
    assert not _same_club("Lyon", "Lyonnaise") and not _same_club("Nice", "Lille")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2259-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_analysed_tab_lists_coded_match_with_score():
    client = _client()
    page = client.get("/my-team").text
    assert 'data-tab="analysed"' in page and 'id="noAnalysedMatches"' in page
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales P2259"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    page = client.get("/my-team").text
    panel = page[page.index('id="analysedMatches"'):]
    panel = panel[:panel.index("</section>")]
    assert "Rivales P2259" in panel and "2 – 1" in panel and f'/matches/{match_id}/statistiques' in panel
    assert "3 actions codées" in panel and 'id="noAnalysedMatches"' not in panel


def test_upcoming_opponent_shows_previous_analysis():
    client = _client()
    page = client.get("/my-team").text
    cards = re.findall(r'<a class="opponent-card".*?</a>', page, flags=re.S)
    if not cards:  # aucun match à venir dans le calendrier de démonstration à cette date
        return
    opponent = re.search(r"<h3>(.*?)</h3>", cards[0]).group(1)
    import html
    opponent = html.unescape(opponent)
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": opponent}, follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get("/my-team").text
    card = re.findall(r'<a class="opponent-card".*?</a>', page, flags=re.S)[0]
    assert "1 match analysé contre cette équipe" in card
    assert 'id="opponentAnalyses"' in page


def test_scouting_team_page_lists_analysed_matches_p2_260():
    """P2-260 : la fiche de repérage d'une équipe liste les matchs analysés par l'utilisateur contre elle."""
    client = _client()
    page = client.get("/my-team").text
    links = re.findall(r'<a class="opponent-card" href="/scouting/(\d+)">.*?<h3>(.*?)</h3>', page, flags=re.S)
    if not links:
        return
    import html
    team_id, opponent = links[0][0], html.unescape(links[0][1])
    detail = client.get(f"/scouting/{team_id}").text
    assert 'id="noAnalysedAgainst"' in detail
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": opponent}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    detail = client.get(f"/scouting/{team_id}").text
    part = detail[detail.index('id="analysedAgainst"'):]
    part = part[:part.index("</section>")]
    assert f"/matches/{match_id}/statistiques" in part and 'id="noAnalysedAgainst"' not in part
    # un autre utilisateur ne voit pas ce match
    other = _client()
    assert f"/matches/{match_id}/" not in other.get(f"/scouting/{team_id}").text
