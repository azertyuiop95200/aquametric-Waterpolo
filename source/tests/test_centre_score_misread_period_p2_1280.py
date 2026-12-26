"""P2-1280 : sonde de bout en bout, bandeau réaliste (police à chasse fixe, fond semi-transparent sur l'eau, H.264 fort).
(a) Score AU CENTRE entre les deux noms connus du match, suivi d'un nombre parasite (« GRA 3 - 1 LIL 02 2:09 », chrono de
possession « 28 ») : la paire attendue était prise après le second nom (3–2, 3–28) et le vrai 3–1 refusé, alors qu'il
était lu sans les noms. (b) « Q2 » lu « 02 » / « O2 » juste devant le chrono : période inconnue (comme « 01 » pour Q1)."""
from services.scoreboard_ocr import known_team_names, parse_scoreboard_text


def _read(text, names=(["Gra"], ["Lil"])):
    if names is None:
        p = parse_scoreboard_text(text)
    else:
        with known_team_names(*names):
            p = parse_scoreboard_text(text)
    return p.get("home_score"), p.get("away_score"), p.get("period"), p.get("clock_seconds")


def test_centre_score_between_known_names_with_trailing_number():
    assert _read("GRA 3 - 1 LIL 28 2:09")[:2] == (3, 1)
    assert _read("GRA 3 1 LIL 28 2:09")[:2] == (3, 1)
    assert _read("GRA 3 - 1 LIL 02 (2:09") == (3, 1, 2, 129)
    # ordre du bandeau conservé (équipe « extérieur » à gauche)
    assert _read("LIL 1 - 3 GRA 28 2:09")[:2] == (1, 3)


def test_stacked_layouts_and_interleaved_stats_unchanged():
    assert _read("GRA 3 LIL 1 2:09")[:2] == (3, 1)
    # statistique intercalée : jamais 4–2
    assert _read("CNM 4 TOL 2 GWP 3 2:00", names=(["Cnm"], ["Gwp"]))[:2] == (4, 3)


def test_misread_q2_to_q4_before_the_clock():
    assert _read("GRA 3 - 1 LIL O2 2:09") == (3, 1, 2, 129)
    assert _read("CNM 1-0 GWP 03 5:40", names=None) == (1, 0, 3, 340)
    assert _read("CNM 1 - 0 GWP 04 0:59", names=None) == (1, 0, 4, 59)
    assert _read("CNM 10 - 2 GWP 02 5:40 28", names=None) == (10, 2, 2, 340)
    # jamais au-delà de Q4, jamais après « SERIE », jamais un vrai libellé écrasé
    assert _read("CNM 1 - 0 GWP 05 0:59", names=None)[2] is None
    assert _read("SERIE O2 5:40 CNM 1 0 GWP", names=None)[2] is None
    assert _read("CNM 1 - 0 GWP Q3 02 5:40", names=None)[2] == 3
