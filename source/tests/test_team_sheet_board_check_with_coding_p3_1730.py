"""P3-1730 : match codé + tableau de totaux par équipe importé (sans feuille par joueuse) dont le score diffère du codage,
vidéo analysée (tableau de score lu) : la page résultat disait seulement « différent du score codé : but manquant, en trop
ou mal attribué ? » et le rapport exporté ne contrôlait le tableau d'équipes avec le tableau de score que SANS codage
(sonde 613 : tableau d'équipes 2–1, codage et tableau lu 1–1). Le contrôle du tableau d'équipes est maintenant dit aussi
avec un codage, « à vérifier », rien n'est corrigé ; score égal au codage : pas de doublon du contrôle du codage."""
from tests.test_team_sheet_only_board_check_result_p3_1630 import _text

ACTIONS = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n2,05:00,B,9,tir,but\n"


def _match_with_board(client):
    import json
    import uuid
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    from tests.test_period_read_never_absent_p1_1611 import PART1, PART2
    from tests.test_youtube_capture_then_file_p2_1545 import P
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
    return mid


def _pages(client, mid, table):
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("actions.csv", ACTIONS.encode(), "text/csv")),
                           ("files", ("bilan.csv", table.encode(), "text/csv"))])
    assert r.status_code == 303, r.text
    result = client.get(f"/matches/{mid}/analysis/result")
    report = client.get(f"/matches/{mid}/analysis/report.html")
    assert result.status_code == 200 and report.status_code == 200
    return _text(result.text), _text(report.text)


def test_tableau_equipes_different_du_codage_controle_avec_le_tableau_lu():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match_with_board(client)
    result, report = _pages(client, mid, "Statistique;Granville;Lille\nButs;0;1\nTirs;14;9\n")
    assert "différent du score codé" in result
    head = "Contrôle du tableau d’équipes importé avec le tableau de score relu par la vidéo : "
    assert head in result, result[:6000]
    assert "Écart à vérifier : le tableau affiche 1–1 à 1430,3 s de la chronologie du match (470,3 s de la vidéo 2)" in result.split(head)[1][:400]
    assert "Score codé 1 – 1, différent de ce tableau" in report, report[:6000]
    tail = report.split("Contrôle du tableau d’équipes avec le tableau de score relu par la vidéo : ")[1][:400]
    assert "Écart à vérifier : le tableau affiche 1–1 à 1430,3 s de la chronologie du match (470,3 s de la vidéo 2)" in tail and "dans le tableau d'équipes." in tail


def test_tableau_equipes_egal_au_codage_pas_de_doublon():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match_with_board(client)
    result, report = _pages(client, mid, "Statistique;Granville;Lille\nButs;1;1\nTirs;14;9\n")
    assert "Contrôle du tableau d’équipes" not in result
    assert "teamSheetScoreCheck" not in report and "Contrôle du tableau d’équipes" not in report
