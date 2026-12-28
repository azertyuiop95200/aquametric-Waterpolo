"""P2-1576 : action codée (temps vidéo seul) pendant un temps mort où le bandeau est masqué : même chrono lu juste
avant et juste après le trou (chrono arrêté) → datée à ce chrono, au lieu d'être refusée « aucune lecture à moins de 8 s ».
Sonde du passage 595 : `sonde_un_fichier_pause.py --tm-vide 60 --tm-exclusion --sans-chrono --dater --tm-decalage 30`."""
from analytics.scoreboard_clock import clock_at, usable_readings


def _obs(rows):
    return [{"second": s, "period": p, "clock_seconds": c, "ocr_confidence": 0.9} for s, p, c in rows]


# Lectures réelles de la sonde (analyse d'un fichier : une lecture toutes les ~3 à 13 s) ; bandeau vidé de 130 à 190 s.
SONDE = [(110.4, 2, 479), (116.89, 2, 473), (129.88, 2, 460), (190.06, 2, 459), (193.06, 2, 456), (194.81, 2, 455)]


def test_action_pendant_le_temps_mort_datee_au_chrono_arrete():
    rr = usable_readings(_obs(SONDE))
    for s in (131, 160, 189):
        assert clock_at(s, rr) == (2, 460.0, None)
    # hors du trou : inchangé
    assert clock_at(193.06, rr)[:2] == (2, 456.0)


def test_chrono_qui_a_couru_pendant_le_trou_reste_refuse():
    rr = usable_readings(_obs([(110.4, 2, 479), (116.89, 2, 473), (129.88, 2, 460), (190.06, 2, 440),
                               (193.06, 2, 437)]))
    period, clock, reason = clock_at(160, rr)
    assert period is None and "aucune lecture du tableau à moins de 8 s" in reason


def test_lecture_isolee_non_confirmee_ou_trou_trop_long_refuses():
    # pas de lecture confirmant celle d'après le trou
    rr = usable_readings(_obs([(110.4, 2, 479), (116.89, 2, 473), (129.88, 2, 460), (190.06, 2, 460)]))
    assert clock_at(160, rr)[0] is None
    # voisine extérieure incompatible (chrono qui remonte) : rien d'affirmé
    rr = usable_readings(_obs([(116.89, 2, 450), (129.88, 2, 460), (190.06, 2, 460), (193.06, 2, 457)]))
    assert clock_at(160, rr)[0] is None
    # trou de plus de 180 s
    rr = usable_readings(_obs([(110.4, 2, 479), (116.89, 2, 473), (129.88, 2, 460), (330.0, 2, 460), (333.0, 2, 457)]))
    assert clock_at(230, rr)[0] is None
    # changement de période pendant le trou
    rr = usable_readings(_obs([(110.4, 1, 13), (116.89, 1, 7), (129.88, 1, 0), (190.06, 2, 0), (193.06, 2, 0)]))
    assert clock_at(160, rr)[0] is None
