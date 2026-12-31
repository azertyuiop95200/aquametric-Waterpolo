"""P2-2291 (sonde 669 : `sonde_youtube_capture.py --duree 8 --parties 2 --duree-lien --lille-saut --recapture courte-apres
--recapture-partie 1 --xml --feuilles ecart --tableaux mt-ecart --vitesse 1`) : lien YouTube en 2 parties, partie 1 recapturée
courte (dernière lecture Q1 1:02 à 27,8 s), vidéo 2 ouverte à Q2 1:30 (90 s). Tout le jeu entre ces deux lectures passait pour
« pas encore mesuré — recapturer la partie 1 » et le changement de score 0–0 → 1–1 pour des buts « pas encore vus », alors que
de Q1 1:02 à Q2 1:30 il y a au moins 2:32 de jeu (périodes d'au moins 3:00) pour 1:02 de vidéo : le début de Q2 n'est dans
aucun lien, aucune recapture ne le montrera. La page Statistiques disait de même tout le morceau « fin de la partie 1 du lien,
pas encore capturée »."""
from analytics.cli import short_part_gaps
from services.analysis_diagnostics import short_captured_parts


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


OBS = ([_obs(s, 1, 90 - s, 0, 0) for s in range(0, 29, 2)]
       + [_obs(s, 2, 90 - (s - 90), 1, 1) for s in range(90, 180, 4)])
ITEM = {"part": 1, "offset_s": 0, "captured_s": 28, "duration_s": 90}


def test_result_page_says_part_of_the_play_is_in_no_link():
    short = short_captured_parts(OBS, [ITEM])
    label = short[0]["label"]
    assert "recapturer la partie 1 en entier" in label  # la fin de la partie 1 reste à capturer
    assert ("Entre ces deux lectures, au moins 2:32 de jeu au chrono (périodes d'au moins 3:00) pour 1:02 de vidéo : au "
            "moins 1:30 de ce jeu ne sont dans aucun lien du match (non filmées, aucune recapture ne les montrera).") in label
    assert ("Score lu 0–0 avant, 1–1 après : but(s) marqué(s) pendant ce passage (pas encore vu(s), visible(s) en "
            "recapturant la partie) ou pendant le jeu hors des liens (non filmé(s)).") in label
    assert short[0]["outside_links_s"] == 90.0
    # durée de période réglée : borne plus haute (1:02 + 6:30 de Q2 pour 1:02 de vidéo)
    assert "au moins 7:32 de jeu au chrono (période réglée à 8:00)" in short_captured_parts(OBS, [ITEM], 480)[0]["label"]


def test_stats_page_piece_only_partly_uncaptured():
    piece = short_part_gaps(short_captured_parts(OBS, [ITEM]), 480)[0]
    assert piece["uncaptured_end"] == 1 and "uncaptured" not in piece


def test_passage_that_fits_in_the_uncaptured_video_unchanged():
    # vidéo 2 reprise au chrono où la partie 1 aurait dû finir (Q1 0:00 → Q2 8:00 au début de la vidéo 2) : tout le jeu
    # entre les deux lectures tient dans le passage non capturé, il est seulement pas encore vu
    obs = ([_obs(s, 1, 90 - s, 0, 0) for s in range(0, 29, 2)]
           + [_obs(s, 2, 480 - (s - 90), 1, 0) for s in range(90, 180, 4)])
    short = short_captured_parts(obs, [ITEM], 480)
    assert "aucun lien" not in short[0]["label"] and short[0]["outside_links_s"] is None
    assert "but(s) marqué(s) pendant ce passage, pas encore vu(s)." in short[0]["label"]
    assert short_part_gaps(short, 480, length_set=True)[0]["uncaptured"] == 1


def test_not_repeated_when_the_junction_gap_is_already_listed():
    # durée réglée : le diagnostic liste déjà « fin de Q1 et début de Q2 … » depuis la même lecture (sonde 669, --duree 7)
    short = short_captured_parts(OBS, [ITEM], 480, known_from=[28.0])
    assert "aucun lien" not in short[0]["label"] and short[0]["outside_links_s"]
    assert "ou pendant le jeu hors des liens (non filmé(s))" in short[0]["label"]
