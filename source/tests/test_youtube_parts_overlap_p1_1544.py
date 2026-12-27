"""P1-1544 : match en deux liens YouTube dont le second reprend avant la fin du premier (passage commun rediffusé).

Avant : le recouvrement était mesuré (P1-1043) seulement avec au moins 3 chronos communs, et les lectures du tableau du
passage revu (score redescendu puis remonté) restaient prises pour un nouveau but au tableau : « but oublié au codage »
alors que le but était codé ; la page Statistiques ne disait rien (P1-1534 / P2-1542 ne valaient que pour les fichiers
importés)."""
from analytics.scoreboard_clock import board_goals_messages
from services.youtube_parts import aggregate_captures
from tests.test_goals_across_video_parts_p1_865 import _capture

NAMES = {"A": "Granville", "B": "Lille"}


def _row(second, clock, left, right):
    return {"second": float(second), "home_score": left, "away_score": right, "ocr_confidence": .9, "period": 1,
            "clock_seconds": clock, "raw_text": f"GRANVILLE {left} - {right} LILLE"}


def _readings(g0, g1, step):
    """Lectures de la vidéo qui filme le jeu de g0 à g1 s (Q1 3:00 au départ) ; but de Granville à 60 s de jeu."""
    return [_row(g - g0 + .4, 180 - g, int(g >= 60), 0) for g in range(g0, g1, step)]


def _aggregate(second_start, step):
    # vidéo 1 : jeu 0–90 s ; vidéo 2 : reprend à ``second_start`` (placée à 90 s dans la chronologie du match)
    return aggregate_captures([_capture(1, 0.0, _readings(0, 90, step)),
                               _capture(2, 90.0, _readings(second_start, 160, step))], 2)["automatic"]


GOAL = [{"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": "A", "periode": 1, "chrono": 120,
         "video_s": 60.0},
        {"type": "tir", "issue": "arret", "situation": "jeu_place", "equipe": "B", "periode": 1, "chrono": 50,
         "video_s": 170.0}]  # action codée plus tard (vidéo 2) : le codage couvre le passage revu


def test_passage_revu_ne_fait_plus_un_but_oublie():
    auto = _aggregate(50, 4)  # 40 s de recouvrement, but de Granville dedans
    assert auto["overlaps"] == [{"parts": [1, 2], "seconds": 40.0}]
    windows = auto["overlap_windows"]
    assert windows and windows[0]["junction_second"] == 90.0 and windows[0]["kind"] == "youtube"
    refilmed = [r for r in auto["observations"] if r.get("replay_reason") == "refilmed_overlap"]
    assert refilmed and all(90 <= r["second"] < 130 for r in refilmed)
    assert board_goals_messages(GOAL, auto["observations"], NAMES, placed_goals=True) == []
    # sans le marquage, le but revu au début de la vidéo 2 passait pour un but absent du codage
    raw = [{k: v for k, v in r.items() if k not in ("is_replay", "replay_reason")} for r in auto["observations"]]
    assert any("oublié au codage" in m for m in board_goals_messages(GOAL, raw, NAMES, placed_goals=True))
    assert any("ne servent pas aux contrôles du codage" in str(x) for x in auto["limitations"])


def test_lectures_espacees_recouvrement_mesure_par_le_chrono_qui_recule():
    auto = _aggregate(70, 13)  # 20 s de recouvrement, lectures toutes les 13 s : jamais 3 chronos communs
    assert auto["overlaps"] == [{"parts": [1, 2], "seconds": 20.0}]
    assert auto["overlap_windows"][0]["method"] == "reversal"
    assert any("reprend environ 20 s avant la fin de la vidéo 1 (chrono du tableau qui recule à la jonction"
               in str(x) for x in auto["limitations"])


def test_videos_qui_se_suivent_rien():
    for step in (4, 13):
        auto = _aggregate(90, step)
        assert "overlaps" not in auto and "overlap_windows" not in auto
        assert not any(r.get("is_replay") for r in auto["observations"])


def test_page_statistiques_dit_le_recouvrement_des_liens():
    from analytics.cli import generate_report
    csv = "periode,chrono,equipe,joueur,type,issue,video_s\n1,2:00,A,4,tir,but,60\n"
    lap = {"parts": [1, 2], "seconds": 40.0, "junction_second": 90.0, "method": "same_clock", "kind": "youtube"}
    html, errors = generate_report(csv, team_names=("Granville", "Lille"), meta={"fichiers_recouvrement": [lap]})
    assert not errors
    assert ('id="fichiersRecouvrement"' in html and "Vidéos YouTube qui se recouvrent" in html
            and "la vidéo 2 reprend environ 0:40 avant la fin de la vidéo 1" in html
            and "ses lectures du tableau ne servent pas aux contrôles du codage" in html)
    assert "fichier 2" not in html


def test_page_statistiques_de_bout_en_bout(tmp_path):
    """Deux liens YouTube capturés partie par partie (vidéo 2 qui reprend 40 s avant la fin de la vidéo 1), codage
    importé : avis de recouvrement, et plus de « but oublié au codage » pour le but revu."""
    import json
    import uuid
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\n"
    assert client.post(f"/matches/{mid}/youtube/parts", data={"links": links}, follow_redirects=False).status_code == 303
    for number in (1, 2):
        assert client.post(f"/api/matches/{mid}/youtube/parts/{number}/duration",
                           json={"duration_s": 90 if number == 1 else 110}).status_code == 200
    tag = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        for part, rows, offset in ((1, _readings(0, 90, 4), 0.0), (2, _readings(50, 160, 4), 90.0)):
            auto = AutonomousAnalysis(match_id=mid, observations_json=json.dumps(rows))
            db.add(auto)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_{part}{tag}", part=part, offset_s=offset,
                                    autonomous_id=auto.id))
        db.commit()
    csv = ("periode,chrono,equipe,joueur,type,issue,video_s\n1,2:00,Granville,4,tir,but,60\n"
           "1,0:50,Lille,9,tir,arret,170\n")
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("journal.csv", csv.encode(), "text/csv"))])
    assert r.status_code == 303, r.text
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="fichiersRecouvrement"' in page and "la vidéo 2 reprend environ 0:40 avant la fin de la vidéo 1" in page
    assert "oublié au codage" not in page
