"""P2-1480 : page Statistiques, « Liste des buts » d'une capture d'un lien (ou d'une vidéo) + fichier de stats sans instant
vidéo : chaque but restait « – » dans la colonne Vidéo alors que le tableau lu donnait sa période et son chrono (la
chronologie unifiée les situait déjà, P2-1479). Lien « ≈ ▶ m:ss » au premier instant où le tableau affiche la période et
le chrono codés, fenêtre écrite, « à vérifier » ; rien sans lectures encadrantes ; un but codé avec instant garde le sien.
"""
from analytics.cli import generate_report

# (seconde vidéo, période, chrono restant) : chrono qui tourne de 8:00 (480 s) en continu
READINGS = [(float(s), 1, 480 - s) for s in range(0, 61, 4)]
CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,7:45,A,7,tir,but,\n"        # tableau à 7:45 vers 15 s
       "1,7:20,B,4,tir,but,\n"        # vers 40 s
       "1,7:10,A,9,tir,but,52\n"      # instant codé : gardé
       "2,6:00,B,5,tir,but,\n")       # Q2 jamais lue au tableau : rien
LINK = "/matches/1#t="


def _video_cells(html):
    body = html.split('id="listeButs"', 1)[1].split("</table>", 1)[0]
    return [row.rsplit("<td>", 1)[1] for row in body.split("<tr>")[2:]]


def test_but_sans_instant_situe_d_apres_le_tableau():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"),
                                   meta={"video_link": LINK, "lectures_tableau": READINGS})
    assert not errors
    first, second, coded, q2 = _video_cells(html)
    assert 'href="/matches/1#t=14"' in first and "≈ ▶ 0:14" in first
    assert "d'après le chrono lu au tableau" in first and "à vérifier" in first
    assert 'href="/matches/1#t=39"' in second and "≈ ▶ 0:39" in second
    assert "entre 39,0 et 40,0 s" in second
    assert "▶ 0:52" in coded and "≈" not in coded and "tableau" not in coded
    assert q2.startswith("–")


def test_rien_sans_lectures_ni_lien():
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"video_link": LINK})
    assert "≈ ▶" not in plain and "chrono lu au tableau" not in plain
    nolink, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"lectures_tableau": READINGS})
    assert "≈ ▶" not in nolink


from tests.test_match_stats import client  # noqa: E402,F401  (fixture)


def test_page_statistiques_situe_les_buts(client, monkeypatch):  # noqa: F811
    import services.analysis_product as product
    # match 3 de la fixture : lien YouTube enregistré (capture d'un lien)
    r = client.post("/matches/3/codage/import", files=[("files", ("c.csv", CSV.encode(), "text/csv"))],
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    assert r.status_code == 200
    obs = [{"second": s, "period": p, "clock_seconds": c, "ocr_confidence": .9} for s, p, c in READINGS]
    monkeypatch.setattr(product, "cached_snapshot", lambda db, match: {"automatic": {"observations": obs}})
    page = client.get("/matches/3/statistiques").text
    assert 'href="/matches/3#t=14"' in page and "≈ ▶ 0:14" in page and "d'après le chrono lu au tableau" in page
    # analyse d'une ANCIENNE vidéo : jamais utilisée
    monkeypatch.setattr(product, "cached_snapshot",
                        lambda db, match: {"automatic": {"observations": obs, "stale_source": True}})
    assert "≈ ▶" not in client.get("/matches/3/statistiques").text
