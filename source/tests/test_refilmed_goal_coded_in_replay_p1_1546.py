"""P1-1546 : but codé à l'instant de la 2ᵉ fois filmée d'un passage revu (parties vidéo / liens YouTube qui se recouvrent).

Sonde du passage 582 : trois liens YouTube capturés partie par partie, la vidéo 2 reprend avant la fin de la vidéo 1 et la
vidéo 3 avant la fin de la vidéo 2. Les lectures du tableau du passage revu sont ignorées (P1-1534 / P1-1544) ; mais un but
CODÉ à l'instant où il se revoit (début de la vidéo suivante) passait pour absent du codage : « but oublié au codage » au
moment de la 1re fois filmée, alors que le but était codé."""
from analytics.scoreboard_clock import board_goals_messages, coded_goals_vs_board
from services.youtube_parts import aggregate_captures
from tests.test_goals_across_video_parts_p1_865 import _capture

NAMES = {"A": "Granville", "B": "Lille"}


def _row(second, clock, left, right):
    return {"second": float(second), "home_score": left, "away_score": right, "ocr_confidence": .9, "period": 1,
            "clock_seconds": clock, "raw_text": f"GRANVILLE {left} - {right} LILLE"}


def _score(g):  # buts de Granville à 60 s et 150 s de jeu, de Lille à 230 s (Q1 6:40 au départ)
    return int(g >= 60) + int(g >= 150), int(g >= 230)


def _readings(g0, g1, step):
    return [_row(g - g0 + .4, 400 - g, *_score(g)) for g in range(g0, g1, step)]


def _three(step, s2, s3):
    """Vidéo 1 : jeu 0–160 s ; vidéo 2 : ``s2``–250 s (placée à 160 s) ; vidéo 3 : ``s3``–330 s."""
    o3 = 160.0 + 250 - s2
    caps = [_capture(1, 0.0, _readings(0, 160, step)), _capture(2, 160.0, _readings(s2, 250, step)),
            _capture(3, o3, _readings(s3, 330, step))]
    return aggregate_captures(caps, 3)["automatic"], o3


def _goals(lille_video_s, o3, s3):
    return [{"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": "A", "periode": 1, "chrono": 340,
             "video_s": 60.0},
            {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": "A", "periode": 1, "chrono": 250,
             "video_s": 150.0},
            {"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": "B", "periode": 1, "chrono": 170,
             "video_s": lille_video_s},
            {"type": "tir", "issue": "arret", "situation": "jeu_place", "equipe": "B", "periode": 1, "chrono": 80,
             "video_s": o3 + 320 - s3}]


def _strip(observations):
    return [{k: v for k, v in r.items() if k not in ("is_replay", "replay_reason", "refilmed_window")}
            for r in observations]


def test_trois_liens_but_code_dans_le_passage_revu():
    for step, s2, s3 in ((4, 130, 215), (13, 140, 225)):
        auto, o3 = _three(step, s2, s3)
        assert [w["parts"] for w in auto["overlap_windows"]] == [[1, 2], [2, 3]]
        goals = _goals(o3 + 230 - s3, o3, s3)  # but de Lille codé quand il se revoit, au début de la vidéo 3
        assert board_goals_messages(goals, auto["observations"], NAMES, placed_goals=True) == []
        assert coded_goals_vs_board(goals, auto["observations"], NAMES) == []
        # codé à la 1re fois filmée (fin de la vidéo 2) : rien non plus
        assert board_goals_messages(_goals(160 + 230 - s2, o3, s3), auto["observations"], NAMES,
                                    placed_goals=True) == []


def test_fenetre_gardee_sur_les_lectures_revues():
    auto, _o3 = _three(4, 130, 215)
    marked = [r for r in auto["observations"] if r.get("replay_reason") == "refilmed_overlap"]
    assert {tuple(r["refilmed_window"]) for r in marked} == {(160.0, 190.0), (280.0, 315.0)}


def test_sans_recouvrement_un_but_vraiment_oublie_reste_signale():
    auto, o3 = _three(4, 130, 215)
    goals = [g for g in _goals(o3 + 15, o3, 215) if g["equipe"] == "A" or g["issue"] != "but"]
    assert any("oublié au codage" in m for m in board_goals_messages(goals, auto["observations"], NAMES,
                                                                     placed_goals=True))
    # lectures non marquées (ancienne analyse) : comportement d'avant, signalé
    assert any("oublié au codage" in m for m in board_goals_messages(_goals(o3 + 15, o3, 215),
                                                                     _strip(auto["observations"]), NAMES,
                                                                     placed_goals=True))


def test_page_statistiques_trois_liens_de_bout_en_bout():
    """Trois liens YouTube capturés partie par partie qui se recouvrent deux fois, codage importé avec le but de Lille
    à l'instant où il se revoit (début de la vidéo 3) : plus de « but oublié au codage », les deux recouvrements dits."""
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
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC\n"
    assert client.post(f"/matches/{mid}/youtube/parts", data={"links": links}, follow_redirects=False).status_code == 303
    for number, duration in ((1, 160), (2, 120), (3, 115)):
        assert client.post(f"/api/matches/{mid}/youtube/parts/{number}/duration",
                           json={"duration_s": duration}).status_code == 200
    tag = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        for part, rows, offset in ((1, _readings(0, 160, 4), 0.0), (2, _readings(130, 250, 4), 160.0),
                                   (3, _readings(215, 330, 4), 280.0)):
            auto = AutonomousAnalysis(match_id=mid, observations_json=json.dumps(rows))
            db.add(auto)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_{part}{tag}", part=part, offset_s=offset,
                                    autonomous_id=auto.id))
        db.commit()
    csv = ("periode,chrono,equipe,joueur,type,issue,video_s\n1,5:40,Granville,4,tir,but,60\n"
           "1,4:10,Granville,7,tir,but,150\n1,2:50,Lille,9,tir,but,295\n1,1:20,Lille,9,tir,arret,385\n")
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("journal.csv", csv.encode(), "text/csv"))])
    assert r.status_code == 303, r.text
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="fichiersRecouvrement"' in page
    assert "oublié au codage" not in page
