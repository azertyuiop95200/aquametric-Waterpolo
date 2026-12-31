"""P1-2210 (sonde 661 `sonde_deux_fichiers.py --doublon video-reenc-apres`) : Q1.mp4 (P1 1:30 → 0:00), Q2.mp4 (P2), puis
« Reprise Q1.mp4 », copie réencodée de Q1 triée après Q2 par l'ordre des noms. La période RECULE à la jonction (P2 → P1) :
P1-2201 exigeait la même période et rien n'était dit — le score revu (1–0) devenait le « dernier score relu à 270 s »
(« codage au-dessus du tableau : but en trop ») et le déroulé était coupé par un but « absent du codage »."""
from services.analysis_diagnostics import mark_refilmed_observations, overlaps_note, uploaded_parts_overlaps

PARTS = [{"index": 1, "name": "Q1.mp4", "offset": 0.0, "duration": 90.0},
         {"index": 2, "name": "Q2.mp4", "offset": 90.0, "duration": 90.0},
         {"index": 3, "name": "Reprise Q1.mp4", "offset": 180.0, "duration": 90.0}]


def _obs(second, period, clock, score):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": score[0], "away_score": score[1]}


def _q1(offset=0.0):
    return [_obs(offset + t, 1, 90 - round(t), (1, 0) if t >= 30 else (0, 0))
            for t in (0.5, 12.8, 25.7, 38.5, 51.4, 64.2, 77.1, 89.5)]


def _observations():
    q2 = [_obs(90 + t, 2, 356 - round(t), (1, 1) if 40 <= t < 70 else ((2, 1) if t >= 70 else (1, 0)))
          for t in (3.2, 16, 28.9, 41.7, 54.6, 67.4, 80.3, 89.8)]
    return _q1() + q2 + _q1(180.0)


def test_copy_after_other_period_measured_and_said():
    earlier = [o for o in uploaded_parts_overlaps(_observations(), PARTS) if o.get("method") == "earlier"]
    assert len(earlier) == 1
    o = earlier[0]
    assert o["parts"] == [1, 3] and o["junction_second"] == 180.0 and abs(o["shift"] - 180.0) <= 1.5
    assert o["seconds"] == 90.0
    assert "le fichier 3 (Reprise Q1.mp4) remontre un passage déjà filmé dans le fichier 1 (Q1.mp4)" in overlaps_note(earlier)
    marked = mark_refilmed_observations(_observations(), uploaded_parts_overlaps(_observations(), PARTS))
    assert all(r.get("is_replay") for r in marked if r["second"] >= 180)
    assert not any(r.get("is_replay") for r in marked if r["second"] < 180)


def test_genuine_later_period_not_taken_for_replay():
    # 3ᵉ fichier = P3 réelle (période qui avance) : rien n'est affirmé
    obs = _q1() + [_obs(90 + t, 2, 356 - round(t), (1, 0)) for t in (3.2, 16, 28.9, 41.7, 54.6, 67.4, 80.3, 89.8)]
    obs += [_obs(180 + t, 3, 90 - round(t), (1, 0)) for t in (0.5, 12.8, 25.7, 38.5, 51.4)]
    assert not [o for o in uploaded_parts_overlaps(obs, PARTS) if o.get("method") == "earlier"]


def test_period_recedes_but_clock_never_seen_not_replay():
    # période qui recule (lecture P1) mais chronos / scores jamais lus avant : pas de recouvrement affirmé
    obs = _observations()
    shifted = [dict(r, clock_seconds=r["clock_seconds"] + 300) if r["second"] >= 180 else r for r in obs]
    assert not [o for o in uploaded_parts_overlaps(shifted, PARTS) if o.get("method") == "earlier"]
