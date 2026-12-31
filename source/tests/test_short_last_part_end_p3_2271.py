"""P3-2271 (sonde 667 `sonde_youtube_capture.py --duree 8 --debut 30 --parties 2 --recapture courte-apres --recapture-partie 2`) :
DERNIÈRE vidéo du match recapturée courte (0:28 sur 1:30). Le diagnostic disait « fin de Q2 et Q3, Q4 pas encore mesurées
jusqu’à 3:30 au moins », comme si Q3 et Q4 pouvaient encore être capturées : seul le passage jusqu'à la fin de cette
partie est « pas encore mesuré », la suite n'est dans aucun lien du match. Partie courte suivie d'autres parties : inchangé."""
from services.analysis_diagnostics import analysis_diagnostics
from tests.test_youtube_capture_then_file_p2_1545 import P, _half

PART1 = _half(1, 240, (0, 0), (1, 0))                    # partie 1 : Q1–Q2 (0 → 960 s)
SHORT2 = [r for r in _half(3, 300, (1, 0), (1, 1)) if r["second"] < 300]
OBS = PART1 + [dict(r, second=r["second"] + 2 * P) for r in SHORT2]
ITEM = {"part": 2, "offset_s": 2.0 * P, "captured_s": 300.0, "duration_s": 2.0 * P, "start_s": 0.0}


def _message(last_part):
    diag = analysis_diagnostics({"observations": OBS, "candidates": []}, [], period_s=P,
                                short_parts=[dict(ITEM, last_part=last_part)])
    return diag["message"], diag["video_end_unfilmed"]


def test_derniere_partie_du_match():
    msg, end = _message(True)
    assert ("de 21:00 à 32:00 (fin de la partie 2 du lien, la dernière du match, capturée seulement sur 5:00), pas encore "
            "mesuré — recapturer la partie 2 en entier pour mesurer ce passage ; fin de Q3 et Q4 : ce qui s’en joue après "
            "32:00 n’est dans aucun lien du match (non filmé)") in msg, msg
    assert "pas encore mesurées jusqu’à" not in msg
    assert end["capture_short"]["last_part"] is True


def test_partie_suivie_d_autres_parties_inchangee():
    msg, _ = _message(False)
    assert "fin de Q3 et Q4 pas encore mesurées jusqu’à 32:00 au moins (fin de la partie 2 du lien" in msg, msg
