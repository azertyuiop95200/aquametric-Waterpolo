"""P1-839 : garde-fou permanent de la lecture du texte du bandeau. 14 écritures de la période × 5 dispositions × 8 paires de
clubs, espaces supprimés au hasard comme le fait le moteur du site. Vérité connue : aucune période, aucun chrono, aucun score
FAUX, et presque rien de perdu. Sur 60 000 tirages : 5 290 valeurs fausses avant ce passage, 5 après (toutes « 10:00 »)."""
import random

import pytest

import services.scoreboard_ocr as so

TEAMS = [("Rouen", "Nice"), ("CN Marseille", "Olympic Nice"), ("Monaco", "Toulon"), ("Granville", "Mulhouse"),
         ("Orleans", "Quimper"), ("Strasbourg", "Montpellier"), ("Pro Recco", "Olympiacos"), ("Douai", "Sete")]
LABELS = [
    lambda q: f"PERIODE {q}", lambda q: f"PÉRIODE {q}", lambda q: f"{q}{'ERE' if q == 1 else 'EME'} PERIODE",
    lambda q: f"{q}E PERIODE" if q > 1 else "1ERE PERIODE", lambda q: f"QUART-TEMPS {q}",
    lambda q: f"{q}{['ST', 'ND', 'RD', 'TH'][q - 1]} QUARTER", lambda q: f"Q{q}", lambda q: f"QT {q}", lambda q: f"P{q}",
    lambda q: f"PER {q}", lambda q: f"PERIOD {q}", lambda q: f"{q}. VIERTEL", lambda q: f"{q}º CUARTO",
    lambda q: f"{q}{'ER' if q == 1 else 'E'} QT",
]


def _board(rnd, label):
    home, away = rnd.choice(TEAMS)
    q, a, b = rnd.randint(1, 4), rnd.randint(0, 15), rnd.randint(0, 15)
    clock = rnd.randint(1, 479)  # 0:00 collé à « PÉRIODE 1 » s'écrit comme 10:00 : ambigu, exclu
    text_clock, period = f"{clock // 60}:{clock % 60:02d}", label(q)
    left, right = home.split()[-1].upper(), away.split()[-1].upper()
    parts = rnd.choice([
        [left, f"{a}-{b}", right, period, text_clock], [period, text_clock, left, str(a), str(b), right],
        [left, str(a), period, text_clock, str(b), right], [left, f"{a} - {b}", right, text_clock, period],
        [left, str(a), right, str(b), period, text_clock]])
    text = parts[0]
    for i, part in enumerate(parts[1:], 1):
        digits = text[-1].isdigit() and part[0].isdigit()
        # Deux nombres collés ne se séparent plus (« 5 11 » → « 511 ») sauf la période devant le chrono.
        glued = rnd.random() < 0.25 and not (digits and not (part == text_clock and parts[i - 1] == period))
        text += ("" if glued else " ") + part
    return (home, away), text, (q, clock, (a, b))


@pytest.mark.parametrize("index", range(len(LABELS)))
def test_glued_scoreboards_never_give_a_false_value(index):
    rnd, false, lost = random.Random(839 + index), [], []
    for _ in range(500):
        teams, text, truth = _board(rnd, LABELS[index])
        with so.known_team_names(*teams):
            r = so.parse_scoreboard_text(text)
        score = None if r["home_score"] is None else (r["home_score"], r["away_score"])
        for got, expected in zip((r["period"], r["clock_seconds"], score), truth):
            if got is None:
                lost.append(text)
            elif got != expected:
                false.append((text, got, expected))
    assert not false, false[:5]
    assert len(lost) <= 3, lost[:5]


@pytest.mark.parametrize("text, expected", [
    ("ROUEN 1 QT 2 4:46 5 NICE", (2, 286, 1, 5)),
    ("ROUEN7QT 3 1:47 15 NICE", (3, 107, 7, 15)),
    ("ROUEN 4 NICE 3P15:48", (1, 348, 4, 3)),
    ("ROUEN 5 - 3 NICE 4:19Q1", (1, 259, 5, 3)),
    ("ROUEN 2 NICE 3 PER 13:09", (1, 189, 2, 3)),
    ("ROUEN 8-11 NICE1. VIERTEL2:32", (1, 152, 8, 11)),
])
def test_examples(text, expected):
    with so.known_team_names("Rouen", "Nice"):
        r = so.parse_scoreboard_text(text)
    assert (r["period"], r["clock_seconds"], r["home_score"], r["away_score"]) == expected


def test_team_starting_with_o_keeps_its_first_letter():
    with so.known_team_names("Pro Recco", "Olympiacos"):
        r = so.parse_scoreboard_text("RECCO13-2OLYMPIACOS Q1 3:47")
    assert (r["home_score"], r["away_score"]) == (13, 2)
