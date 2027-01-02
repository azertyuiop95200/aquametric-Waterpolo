"""P3-2712 (sonde 711 `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --tableaux mt-juste --xlsx fichiers
--duree 8`) : limites de la Vision d'un match YouTube en 2 liens écrites « Partie 1 : … » puis « Partie 2 : … » pour chaque
limite commune aux deux captures."""
from analysis_result_clean_v2 import _vision_limits

HEAD = "Rapport automatique agrégé de 2 parties YouTube capturées séparément (1, 2) ; instants recalés sur la chronologie du match."


def test_common_limits_grouped():
    vision = {"limitations": [HEAD, "Partie 1 : Analyse non entraînée.", "Partie 1 : Plan figé.",
                              "Partie 2 : Analyse non entraînée.", "Partie 2 : Bandeau illisible."]}
    assert _vision_limits(vision) == [HEAD, "Analyse non entraînée.", "Partie 1 : Plan figé.", "Partie 2 : Bandeau illisible."]
    assert vision["limitations"][1] == "Partie 1 : Analyse non entraînée."  # liste brute intacte


def test_three_parts_and_single_capture():
    vision = {"limitations": ["Partie 1 : A.", "Partie 2 : A.", "Partie 3 : B.", "Partie 1 : B."]}
    assert _vision_limits(vision) == ["Parties 1, 2 : A.", "Parties 1, 3 : B."]
    assert _vision_limits({"limitations": ["A.", "B."]}) == ["A.", "B."]
    assert _vision_limits({}) == []
