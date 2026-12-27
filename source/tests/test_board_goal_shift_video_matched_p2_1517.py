"""P2-1517 : but codé avec un instant vidéo JUSTE mais un chrono codé faux (timeline Sportscode, bouton « Clock » mal
saisi) : le déroulé du score, calculé au chrono codé, était affiché sans réserve.

Sonde du passage 566 (de bout en bout : vidéo 150 s à bandeau Q1 2:30 → 0:00 + timeline XML envoyées ensemble) : but de
Lille à 100 s de vidéo (tableau P1 0:50) codé « Clock 1:20 » → « temps de jeu en tête : Granville 0:40 » (vrai : 1:10) ;
seul le contrôle du chrono codé (sans lien avec le déroulé) le disait. P2-1514 ne voyait que les buts sans passage au
tableau à moins de 20 s de leur instant vidéo.
"""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.scoreboard_clock import board_goal_shifts


def _obs():
    out = []
    for s in range(0, 150, 4):
        a, b = (0, 0) if s < 30 else (1, 0) if s < 100 else (1, 1)
        out.append({"second": float(s), "period": 1, "clock_seconds": 150 - s, "home_score": a, "away_score": b,
                    "ocr_confidence": .9})
    return out


HEAD = "periode,chrono,equipe,joueur,type,issue,video_s\n"
ROWS = HEAD + "1,2:20,A,4,tir,arret,10\n1,2:00,A,4,tir,but,30\n1,{clock},B,7,tir,but,{vs}\n1,0:20,A,5,tir,arret,130\n"


def test_instant_video_juste_chrono_code_faux_signale():
    text = ROWS.format(clock="1:20", vs=100)
    rows, _ = ev.load_events(text)
    shifts = board_goal_shifts(rows, _obs())
    assert [(g["equipe"], g["chrono_code"], g["avant"], g["apres"]) for g in shifts] == [("B", 80, [1, 0], [1, 1])]
    assert board_goal_shifts(rows, _obs(), a_side="left") == shifts
    html, errors = generate_report(text, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert not errors
    assert "chrono codé différent du tableau : but de Lille codé à P1 1:20, lu au tableau entre P1 0:54 et 0:50" in html
    assert "butDecale\"" in html


def test_rien_si_chrono_juste_ou_seul_l_instant_video_est_decale():
    for clock, vs in (("0:50", 100), ("0:52", 100), ("0:50", 70)):
        rows, _ = ev.load_events(ROWS.format(clock=clock, vs=vs))
        assert board_goal_shifts(rows, _obs()) == [], (clock, vs)
    # sans instant vidéo, un but situé d'après son chrono est apparié parce que son chrono est juste : rien
    rows, _ = ev.load_events(ROWS.format(clock="0:50", vs="").replace(",30\n", ",\n"))
    assert board_goal_shifts(rows, _obs()) == []
    # période codée différente de celle lue : pas comparable, rien (aucune affirmation)
    rows, _ = ev.load_events(ROWS.format(clock="1:20", vs=100).replace("1,1:20,B", "2,1:20,B"))
    assert board_goal_shifts(rows, _obs()) == []


def test_liste_des_buts_instant_video_decale_p2_1518():
    # P2-1518 : chrono codé juste (0:50), instant vidéo codé 70 s (but lu au tableau à 96–100 s) : le lien « ▶ 1:10 » de
    # la liste des buts menait ailleurs sans réserve ; le déroulé (au chrono) reste sans réserve
    text = ROWS.format(clock="0:50", vs=70)
    rows, _ = ev.load_events(text)
    moved = board_goal_shifts(rows, _obs(), video_only=True)
    assert [(g["equipe"], g["video_code"], g["debut_s"], g["fin_s"]) for g in moved] == [("B", 70.0, 96.0, 100.0)]
    html, _ = generate_report(text, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs(),
                                                                                  "video_link": "/matches/1/video"})
    assert ('<span class="sub videoDecalee">instant vidéo codé ; but lu au tableau entre 96,0 s et 100,0 s de vidéo, '
            'à vérifier</span>') in html
    assert "▶ 1:10" in html and html.count('videoDecalee"') == 1 and "butsDecales" not in html
    for clock, vs in (("0:50", 100), ("1:20", 100)):
        h, _ = generate_report(ROWS.format(clock=clock, vs=vs), team_names=("Granville", "Lille"),
                               meta={"observations_tableau": _obs()})
        assert "videoDecalee" not in h
