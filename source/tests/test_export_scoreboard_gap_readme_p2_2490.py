"""P2-2490 (sonde 689) : match codé dont le score codé s'écarte du tableau de score relu par la vidéo : la page Statistiques
et rapport_statistique.html le disent en tête (« Contrôle avec le tableau de score relu par la vidéo : … à vérifier »),
mais le README de 07_statistiques du dossier .zip n'en disait rien (seulement sans codage, P3-1632) — « Buts 3,0 » de
statistiques_equipes.csv se lisait sans réserve."""
import io
import json
import uuid
import zipfile

from match_stats_routes import _report_scoreboard_gap_note

ACTIONS = b"periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,05:00,A,7,tir,but\n2,06:00,A,9,tir,but\n"


def _readme(client, mid):
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{mid}/analysis/export.zip").content))
    return next(zf.read(n).decode("utf-8") for n in zf.namelist() if n.endswith("07_statistiques/README.txt"))


def test_ecart_tableau_de_score_dit_dans_le_readme():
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
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("actions.csv", ACTIONS, "text/csv"))])
    assert r.status_code == 303, r.text
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="scoreBoardCheck"' in page and 'data-status="concordant"' not in page, page[:3000]
    readme = _readme(client, mid)
    assert "Score codé comparé au tableau de score lu par l’analyse vidéo (dit en tête de rapport_statistique.html) : " \
        in readme, readme
    assert "rien n’est corrigé" in readme


def test_note_absente_si_concordant_ou_sans_controle():
    assert _report_scoreboard_gap_note("") == ""
    ok = ('<p class="sub" id="scoreBoardCheck" data-status="concordant" style="x">Contrôle avec le tableau de score relu '
          'par la vidéo : concordant.</p>')
    assert _report_scoreboard_gap_note(ok) == ""
    gap = ok.replace("concordant", "ecart", 1).replace("concordant.", "écart &amp; but en trop — à vérifier."
                                                       ' <span id="scoreBoardCheckDuplicates">Doublon probable.</span>')
    note = _report_scoreboard_gap_note(gap)
    assert "écart & but en trop — à vérifier. Doublon probable — statistiques_*.csv" in note, note
    assert "<span" not in note


def test_controles_chrono_et_buts_codes_dits_p2_2492():
    """P2-2492 : contrôles du chrono codé / des buts codés avec le tableau lu (en tête du rapport) repris dans le README."""
    from match_stats_routes import _report_board_checks_notes
    assert _report_board_checks_notes("") == []
    report = ('<div class="sub warn" id="clockBoardCheck" style="x">Contrôle du chrono codé avec le tableau lu par la vidéo :'
              '<ul style="m"><li>P1 05:00 codé, tableau P1 04:20 à 120 s.</li><li>P2 &amp; co.</li></ul></div>'
              '<div class="sub warn" id="goalBoardCheck" style="x">Contrôle des buts codés :<ul style="m">'
              '<li>But de Rouen à P1 05:00 : le score lu ne change pas.</li></ul></div>')
    notes = _report_board_checks_notes(report)
    assert notes[0] == ("Chrono codé comparé au tableau lu par l’analyse vidéo : 2 points à vérifier (dits en tête de "
                        "rapport_statistique.html, rien n’est corrigé) : P1 05:00 codé, tableau P1 04:20 à 120 s ; P2 & co.")
    assert notes[1].startswith("Buts codés comparés au score lu au tableau par l’analyse vidéo : 1 point à vérifier")
    assert notes[1].endswith(": But de Rouen à P1 05:00 : le score lu ne change pas.")
