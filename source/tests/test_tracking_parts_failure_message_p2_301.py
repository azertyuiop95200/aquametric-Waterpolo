"""P2-301 : suivi d'une vidéo en plusieurs fichiers sans aucune partie calibrable — raison commune écrite une fois,
message d'état jamais coupé au milieu d'un mot."""
from services.tracking_setup import clip_message, parts_failure_message

REASON = ("Calibration automatique impossible : aucune fenêtre n'a pu être calibrée (Les deux extrémités du bassin "
          "n'ont pas été vues : analyser un segment plus long.). Choisissez une plage où les lignes et les buts du "
          "bassin sont visibles (plan large).")


def test_same_reason_for_all_parts_is_written_once():
    msg = parts_failure_message([{"partie": 1, "raison": REASON}, {"partie": 2, "raison": REASON},
                                 {"partie": 3, "raison": REASON}])
    assert msg.count("Calibration automatique impossible") == 1
    assert "parties 1, 2 et 3 : Calibration" in msg
    assert len("Suivi impossible : " + msg) <= 500   # tient entièrement dans l'état du suivi


def test_different_reasons_stay_separate():
    msg = parts_failure_message([{"partie": 1, "raison": "A"}, {"partie": 2, "raison": "B"}, {"partie": 3, "raison": "A"}])
    assert msg.endswith("parties 1 et 3 : A ; partie 2 : B")


def test_clip_message_cuts_on_a_word_with_ellipsis():
    long = "Suivi impossible : " + " ".join(["Choisissez"] * 80)
    out = clip_message(long)
    assert len(out) <= 500 and out.endswith("Choisissez…")
    assert clip_message("court") == "court"
