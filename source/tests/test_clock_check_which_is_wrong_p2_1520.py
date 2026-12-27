"""P2-1520 : contrôle du chrono codé (P1-64) d'un BUT en écart avec le tableau — « période, chrono ou instant vidéo à
vérifier » sans jamais dire lequel, alors que le score lu tranche (sonde du passage 567 : Q1.mp4 + Q2.mp4 + timelines
Sportscode). Instant vidéo sur le changement de score lu, chrono codé situé loin de tout but → chrono à vérifier ; chrono
codé situé sur le changement de score, instant vidéo loin → instant vidéo à vérifier. Jamais corrigé."""
from analytics.events import load_events
from analytics.scoreboard_clock import coding_vs_board, usable_readings

NAMES = {'A': 'Granville', 'B': 'Lille'}


def _obs():
    out = []
    for s in range(90, 181, 3):
        out.append({"second": float(s), "period": 2, "clock_seconds": 480 - (s - 90), "home_score": 1,
                    "away_score": 1 if s > 130 else 0, "ocr_confidence": .9})
    return out


def _msgs(line, observations=True):
    rows, errors = load_events("periode,chrono,equipe,joueur,type,issue,video_s\n" + line)
    assert not errors
    obs = _obs()
    return coding_vs_board(rows, usable_readings(obs), NAMES, observations=obs if observations else None)


def test_chrono_code_faux_instant_video_au_but():
    msgs = _msgs("2,7:45,B,7,tir,but,130\n")
    assert len(msgs) == 1 and msgs[0].startswith("Lille but codé P2 07:45 ; le tableau lu à 130 s de vidéo indique P2 07:")
    assert msgs[0].endswith("— chrono codé à vérifier (à cet instant vidéo, le score lu au tableau passe de 1–0 à 1–1).")


def test_instant_video_faux_chrono_code_au_but():
    msgs = _msgs("2,7:20,B,7,tir,but,105\n")
    assert len(msgs) == 1 and "indique P2 07:45 — instant vidéo du but à vérifier (le chrono codé P2 07:20 est lu au " \
                               "tableau vers 129,5 s de vidéo" in msgs[0] and "où le score lu passe de 1–0 à 1–1)." in msgs[0]


def test_message_inchange_sans_score_ou_pour_une_autre_action():
    generic = "période, chrono ou instant vidéo à vérifier."
    assert _msgs("2,7:45,B,7,tir,but,130\n", observations=False)[0].endswith(generic)
    assert _msgs("2,7:45,B,7,tir,arret,130\n")[0].endswith(generic)       # pas un but : le score ne tranche pas
    assert _msgs("2,7:00,B,7,tir,but,110\n")[0].endswith(generic)         # ni l'un ni l'autre au but : rien n'est dit
