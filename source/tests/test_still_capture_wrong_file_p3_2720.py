"""P3-2720 (lacune 711) : plan figé d'une capture YouTube — la limite disait « vérifier que le bon fichier a été
importé » alors qu'aucun fichier n'a été importé (vidéo de l'onglet partagé)."""
from types import SimpleNamespace

from analysis_result_clean_v2 import _automatic_limits, _is_link_capture, _vision_limits

STILL = ("Aucun mouvement mesurable dans la vidéo (image figée ou quasi figée) : aucune fenêtre de jeu ni aucun "
         "moment d'action n'est proposé ; vérifier que le bon fichier a été importé.")


def test_capture_youtube_parle_de_l_onglet():
    out = _vision_limits({"limitations": ["Partie 1 : " + STILL, "Partie 2 : " + STILL]}, capture=True)
    assert len(out) == 1
    assert "bon fichier" not in out[0]
    assert "onglet partagé" in out[0] and "capture d'un lien YouTube" in out[0]
    auto = _automatic_limits({"limitations": ["Partie 2 : " + STILL]}, {}, keep_overlap=True, capture=True)
    assert auto and "bon fichier" not in auto[0] and auto[0].startswith("Partie 2 : ")


def test_fichier_importe_inchange():
    assert _vision_limits({"limitations": [STILL]}) == [STILL]
    assert _vision_limits({"limitations": [STILL]}, capture=False) == [STILL]
    assert _is_link_capture(SimpleNamespace(video_source="youtube"))
    assert _is_link_capture(SimpleNamespace(video_source="url"))
    assert not _is_link_capture(SimpleNamespace(video_source="upload"))
    assert not _is_link_capture(SimpleNamespace())
