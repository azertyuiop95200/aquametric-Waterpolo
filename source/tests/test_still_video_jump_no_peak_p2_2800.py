"""P2-2800 (sonde 720 `sonde_un_fichier_pause.py --pause 30 --tm-exclusion --tm-vide 20 --feuilles juste --tableaux juste
--xlsx fichiers --duree 8`) : plan figé dont le bandeau disparaît pendant un temps mort — la page résultat disait « Aucun
mouvement mesurable dans la vidéo (image figée ou quasi figée) : aucune fenêtre de jeu ni aucun moment d'action n'est
proposé », et sa galerie listait pourtant deux « Pic d'activité visuelle » (mouvement 0,04 : sauts d'image du bandeau).
Même règle que ``vision_baseline`` (P2-2631) : vidéo figée au mouvement moyen sous le seuil → aucun pic."""
from tests.test_vision_peak_motion_p1_531 import _match_with_samples, _peaks


def test_still_video_with_board_jumps_gives_no_peak():
    samples = [(float(s), 0.0) for s in range(0, 230, 2)]
    samples[70] = (140.0, 0.04)  # bandeau retiré (temps mort)
    samples[80] = (160.0, 0.04)  # bandeau revenu
    match_id = _match_with_samples(samples)
    assert _peaks(match_id) == []


def test_moving_samples_keep_peaks():
    match_id = _match_with_samples([(10.0, 0.0), (30.0, 0.25), (60.0, 0.4)])
    assert sorted(round(p["second"]) for p in _peaks(match_id)) == [30, 60]
