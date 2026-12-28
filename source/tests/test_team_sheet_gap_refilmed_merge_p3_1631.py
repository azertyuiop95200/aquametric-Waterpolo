"""P3-1631 (lacune du passage 589) : vidéo en deux parties qui se recouvrent, la même exclusion du passage commun codée
dans les deux timelines est comptée une seule fois à l'import (P1-1541). Quand le tableau de totaux par équipe compte une
exclusion de plus que le codage, l'écart « Exclusions commises : Lille 2 dans le tableau, 1 codé » ne renvoyait pas à
cette fusion, qui peut l'expliquer (deux actions distinctes prises pour une seule). Renvoi dit ; rien n'est corrigé."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import team_sheet
from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n"
P1 = H + "1,1:45,Lille,9,exclusion,,75,1\n1,2:30,Granville,4,tir,but,30,1\n"
P2 = H + "1,1:45,Lille,9,exclusion,,5,2\n1,1:00,Lille,7,tir,but,50,2\n"


def test_fusions_comptees_par_type_et_equipe():
    from match_stats_routes import _refilmed_counts
    conflicts = []
    _, parsed, errors, dups = merge_csv_files([("Partie1.csv", P1.encode()), ("Partie2.csv", P2.encode())],
                                              conflicts=conflicts, aliases={"granville": "A", "lille": "B"},
                                              part_offsets=[0, 90])
    assert not errors and dups == 1
    assert _refilmed_counts(conflicts) == [{"type": "exclusion", "equipe": "B", "n": 1}]
    assert _refilmed_counts(["Partie2.csv : même action que Partie1.csv (P1 01:45, but A #4), codée dans deux parties "
                             "vidéo différentes (…)"]) == [{"type": "tir", "equipe": "A", "n": 1}]
    assert _refilmed_counts(["autre chose"]) == []


def test_ecart_renvoie_a_la_fusion_seulement_si_le_tableau_compte_plus():
    events = [{"type": "exclusion", "equipe": "B"}, {"type": "tir", "equipe": "A", "issue": "but"}]
    names = {"A": "Granville", "B": "Lille"}
    sheet = {"A": {"buts": 1}, "B": {"buts": 0, "exclusions": 2}}
    out = team_sheet.coding_gaps(sheet, events, names, refilmed={("exclusion", "B"): 1})
    assert out == ["Exclusions commises : Lille 2 dans le tableau, 1 codé (1 exclusion de cette équipe codée dans deux "
                   "parties vidéo qui se recouvrent a été comptée une seule fois à l'import, comme le même passage filmé "
                   "deux fois : si c'étaient deux actions distinctes, l'écart peut venir de là)"], out
    # sans fusion, ou tableau qui compte MOINS que le codage : écart inchangé
    assert "à l'import" not in team_sheet.coding_gaps(sheet, events, names)[0]
    sheet_less = {"A": {"buts": 1}, "B": {"buts": 0, "exclusions": 0}}
    assert "à l'import" not in team_sheet.coding_gaps(sheet_less, events, names, refilmed={("exclusion", "B"): 1})[0]


def test_de_bout_en_bout_page_statistiques():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": links}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 90}).status_code == 200
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        lille = db.get(Match, mid).opponent
    p1, p2 = P1.replace("Lille", lille), P2.replace("Lille", lille)
    table = f"Statistique;Granville;{lille}\nButs;1;1\nExclusions;0;2\n"
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("Partie1.csv", p1.encode(), "text/csv")),
                           ("files", ("Partie2.csv", p2.encode(), "text/csv")),
                           ("files", ("bilan.csv", table.encode(), "text/csv"))])
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{mid}/statistiques").text
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'")
    assert f"Exclusions commises : {lille} 2 dans le tableau, 1 codé (1 exclusion de cette équipe codée dans deux " \
           "parties vidéo qui se recouvrent a été comptée une seule fois à l'import" in text, \
        text[text.find("Tableau de totaux par équipe importé"):][:3000]
