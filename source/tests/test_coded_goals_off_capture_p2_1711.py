"""P2-1711 / P2-1712 : buts codés au bon chrono mais à des instants vidéo HORS de la partie lue au tableau.

Sonde du passage 611 (`tools/sonde_youtube_capture.py --debut 465 --xml --xml-decalage 465`) : capture d'un lien
commencée à 465 s, timeline Sportscode faite sur un autre fichier (buts à 30 s et 60 s, chronos P1 1:00 et 0:30 justes).
Avant : « mesuré jusqu'à P1 1:01 : but de Granville lu au tableau (…) absent du codage à ce moment, score codé faux
ensuite », « Granville 0:00 en tête », et rien sur l'instant vidéo décalé des buts.
"""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.scoreboard_clock import board_goal_cut, coded_goals_off_capture

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(start=465):
    out = []
    for k in range(0, 91, 3):
        a, b = (0, 0) if k < 30 else (1, 0) if k < 60 else (1, 1)
        out.append({"second": float(start + k), "period": 1, "clock_seconds": 90 - k, "home_score": a, "away_score": b,
                    "ocr_confidence": .9})
    return out


HEAD = "periode,chrono,equipe,joueur,type,issue,video_s\n"
SHIFTED = HEAD + "1,1:00,A,4,tir,but,30\n1,0:30,B,9,tir,but,60\n"
ALIGNED = HEAD + "1,1:00,A,4,tir,but,495\n1,0:30,B,9,tir,but,525\n"
ONE = HEAD + "1,1:00,A,4,tir,but,30\n"
MISSING = HEAD + "1,1:00,A,4,tir,but,495\n1,0:10,A,5,tir,arret,545\n"


def test_pas_de_coupure_quand_le_but_est_code_au_meme_chrono():
    rows, _ = ev.load_events(SHIFTED)
    assert board_goal_cut(rows, _obs()) is None
    html, errors = generate_report(SHIFTED, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert not errors
    assert "absent du codage" not in html and "score codé faux" not in html
    assert "temps de jeu en tête : Granville 0:30, Lille 0:00, égalité 7:30" in html


def test_decalage_constant_dit_une_fois():
    rows, _ = ev.load_events(SHIFTED)
    msgs = coded_goals_off_capture(rows, _obs(), NAMES)
    assert len(msgs) == 1
    assert msgs[0].startswith("2 buts codés à des instants vidéo (30 s à 60 s) hors de la partie lue au tableau "
                              "(de 465 s à 555 s)")
    assert "environ 464 s plus loin" in msgs[0] and "synchronisation à vérifier" in msgs[0]
    from analytics.app_bridge import _board_checks  # contrôles de cohérence de la page Statistiques / du rapport
    assert msgs[0] in _board_checks(rows, _obs(), NAMES)


def test_un_seul_but_decale():
    rows, _ = ev.load_events(ONE)
    msgs = coded_goals_off_capture(rows, _obs(), NAMES)
    assert msgs == ["Granville but codé P1 1:00 à 30 s de vidéo, hors de la partie lue au tableau (de 465 s à 555 s) ; ce "
                    "chrono correspond au passage 0–0 → 1–0 lu entre 492 s et 495 s — instant vidéo du codage à vérifier "
                    "(autre fichier vidéo ?)."]


def test_codage_aligne_ou_but_absent_inchanges():
    rows, _ = ev.load_events(ALIGNED)
    assert coded_goals_off_capture(rows, _obs(), NAMES) == []
    assert board_goal_cut(rows, _obs()) is None
    rows, _ = ev.load_events(MISSING)  # but de Lille vraiment absent : la coupure P2-1509 reste
    assert coded_goals_off_capture(rows, _obs(), NAMES) == []
    cut = board_goal_cut(rows, _obs())
    assert cut is not None and cut["tableau"]["avant"] == [1, 0] and cut["tableau"]["apres"] == [1, 1]


def test_but_place_ailleurs_par_la_video_garde_la_coupure():
    # But de Granville codé à 495 s (passage 0–0 → 1–0) mais au chrono du passage de Lille (0:30) ; but de Lille absent :
    # ce but codé est déjà celui du premier passage, il n'excuse pas le second.
    text = HEAD + "1,0:30,A,4,tir,but,495\n1,0:10,A,5,tir,arret,545\n"
    rows, _ = ev.load_events(text)
    cut = board_goal_cut(rows, _obs())
    assert cut is not None and cut["tableau"]["apres"] == [1, 1]


def test_but_code_juste_apres_l_arret_de_la_video_p2_1713():
    """P2-1713 (sonde 611 `--sans-but-lille --xml`) : capture arrêtée à P1 0:40, but de Lille codé à P1 0:30 (10 s plus
    tard, toléré par la borne de fin de vidéo) : « temps passé en tête non mesuré (bornes des périodes inconnues) »."""
    obs = [o for o in _obs(0) if o["second"] <= 50]
    text = HEAD + "1,1:00,A,4,tir,but,30\n1,0:30,B,9,tir,but,60\n"
    html, errors = generate_report(text, team_names=("Granville", "Lille"),
                                   meta={"observations_tableau": obs, "fin_video": {"period": 1, "clock": 40}})
    assert not errors
    assert "bornes des périodes inconnues" not in html
    assert ("temps passé en tête et plus longue période sans marquer non mesurés (1 but codé après le dernier chrono lu "
            "au tableau, vidéo arrêtée à P1 0:40 : non filmé ou chrono codé à vérifier)") in html
    d = ev.score_flow([{"t": 420.0, "equipe": "A", "A": 1, "B": 0, "periode": 1},
                       {"t": 430.0, "equipe": "B", "A": 1, "B": 1, "periode": 1}], {1: (0, 480)}, filmed_end=440.0)
    assert d["temps"] is not None and d["buts_hors_bornes_video"] is None  # tout avant l'arrêt : inchangé
