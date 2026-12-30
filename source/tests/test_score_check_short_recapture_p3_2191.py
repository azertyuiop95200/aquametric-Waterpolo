"""P3-2191 (sonde 659 `sonde_youtube_capture.py --duree 8 --recapture courte-apres --xml --feuilles juste --tableaux
mt-ecart`) : lien recapturé, la dernière capture (arrêtée à 28 s) plus courte que la précédente (1:30) ; le contrôle avec
le tableau de la page Statistiques et de la page résultat disait « les 2 buts codés après ce moment ne sont pas relus au
tableau (vidéo ou lecture du tableau arrêtée avant) », sans la cause connue (P3-1733 : la suite est dans le lien, pas
encore mesurée) ni quoi faire."""
from analytics.app_bridge import score_check


# score codé (instants vidéo des buts codés, 30 s et 60 s) à la dernière lecture : 0–0 à 8 s, relu jusqu'à 28 s
READING = {"A": 0, "B": 0, "after": 2, "second": 8.0, "last": 28.0}
OCR = {"left": 0, "right": 0, "second": 28.0}
SHORT = {"earlier_s": 89.9, "latest_s": 27.9, "txt": "dernière capture du lien plus courte qu’une capture précédente"}


def test_cause_dite_pour_une_recapture_plus_courte():
    check = score_check({"A": 1, "B": 1}, OCR, a_side="left", reading_coded=READING, capture_short=SHORT)
    assert check["status"] == "partiel" and check["reading_coded_match"] is True
    assert ("les 2 buts codés après ce moment ne sont pas relus au tableau (dernière capture du lien arrêtée avant "
            "(dernière capture du lien plus courte qu’une capture précédente) : la suite n'est pas encore mesurée plutôt "
            "que non filmée, recapturer le lien en entier), le score final codé n'est donc pas vérifié") in check["message"]
    assert "vidéo ou lecture du tableau arrêtée avant" not in check["message"]


def test_inchange_sans_recapture_plus_courte():
    check = score_check({"A": 1, "B": 1}, OCR, a_side="left", reading_coded=READING)
    assert "(vidéo ou lecture du tableau arrêtée avant)" in check["message"]
