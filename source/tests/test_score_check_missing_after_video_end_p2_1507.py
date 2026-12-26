"""P2-1507 : vidéo arrêtée à Q2 7:01, codage des seuls moments filmés (P1–P2) avec un but oublié → « Écart … au-dessus pour
chaque équipe ; périodes 3, 4 sans événement codé : le codage incomplet peut l'expliquer. » (sonde du passage 563) :
deux erreurs — une équipe était égale, et P3 / P4, non filmées, ne sont pas au tableau lu à Q2 7:01."""
from analytics.app_bridge import coding_bounded_by_video_end, score_check
from analytics.events import load_events

CSV = "periode,chrono,equipe,joueur,type,issue\n1,0:30,A,5,tir,but\n2,7:50,B,9,tir,arret\n2,7:10,A,,temps mort,\n"
END = {"period": 2, "clock": 421.0, "second": 149.8}
OCR = {"left": 1, "right": 1, "second": 150.0, "left_team": "GRANVILLE", "right_team": "LILLE"}


def test_codage_borne_par_la_video():
    rows, _ = load_events(CSV)
    assert coding_bounded_by_video_end(rows, END) == {"period": 2, "clock": 421.0, "second": 149.8}
    later, _ = load_events(CSV + "2,6:00,B,3,tir,but\n")
    assert coding_bounded_by_video_end(later, END) is None  # codage prolongé après la vidéo


def test_periodes_non_filmees_n_expliquent_pas_l_ecart():
    rows, _ = load_events(CSV)
    bounded = coding_bounded_by_video_end(rows, END)
    check = score_check({"A": 1, "B": 0}, OCR, missing_periods=[3, 4], a_side="left", video_end_bounded=bounded)
    assert check["status"] == "ecart" and check.get("missing_after_video_end")
    msg = check["message"]
    assert "égal pour une équipe, au-dessus pour l'autre ; périodes 3, 4 sans événement codé, non filmées (vidéo arrêtée " \
           "à Q2 7:01, à 149,8 s, dernier chrono lu au tableau) : elles n’expliquent pas cet écart." in msg, msg
    assert "le codage incomplet peut l'expliquer" not in msg and "au-dessus pour chaque équipe" not in msg
    # sans borne (fin de vidéo inconnue) : phrase habituelle, mot « égal » juste
    plain = score_check({"A": 1, "B": 0}, OCR, missing_periods=[3, 4], a_side="left")["message"]
    assert plain.endswith("le codage incomplet peut l'expliquer.") and "égal pour une équipe, au-dessus pour l'autre" in plain
    # période non codée AVANT la fin de la vidéo : elle peut expliquer l'écart
    p2 = score_check({"A": 1, "B": 0}, OCR, missing_periods=[2, 3, 4], a_side="left", video_end_bounded=bounded)
    assert p2["message"].endswith("le codage incomplet peut l'expliquer.")
