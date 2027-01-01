"""P3-2613 (sonde 701 `sonde_deux_fichiers.py --trois --duree 8:00 --feuilles q12 --tableaux mt-ecart --xlsx fichiers`) :
contrôle avec le tableau de la page Statistiques « morceau absent de la vidéo (Q2 4:30 → fin de Q2 (et début de Q3 …) …
« Q3.mp4 ») » au milieu d'une page qui dit partout « P2 » : mêmes mots que la page ; texte entre « » intact."""
from match_stats_routes import _p_periods


def test_q_labels_become_p_outside_quotes():
    msg = ("dont le but marqué pendant un morceau absent de la vidéo (Q2 4:30 → fin de Q2 (et début de Q3 si les périodes "
           "durent plus de 7:00), au passage du fichier 2 au fichier 3 « Q3.mp4 », score lu 2–1 avant, 3–1 après) ; "
           "vidéo arrêtée à Q4 6:18 ; lu « GRANVILLE 1 - 0 LILLE Q1 0:57 »")
    got = _p_periods(msg)
    assert "(P2 4:30 → fin de P2 (et début de P3 si les périodes durent plus de 7:00)" in got
    assert "« Q3.mp4 »" in got and "vidéo arrêtée à P4 6:18" in got and "« GRANVILLE 1 - 0 LILLE Q1 0:57 »" in got
    assert _p_periods("Aucun Q ni QR10 : inchangé") == "Aucun Q ni QR10 : inchangé"
