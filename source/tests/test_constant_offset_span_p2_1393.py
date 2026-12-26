"""P2-1393 : écart constant entre chrono codé et tableau limité à un morceau de la vidéo (une partie codée à part, cas de la
sonde du passage 518 : Q2 codée avec un instant vidéo décalé de 25 s, Q1 juste). Le message disait seulement « sur 3 des
5 événements contrôlés » : il dit désormais où (de … s à … s de vidéo) et que les autres concordent."""
from analytics.events import load_events
from analytics.scoreboard_clock import coding_vs_board, usable_readings


def _obs(second, period, clock):
    return dict(second=second, period=period, clock_seconds=clock, ocr_confidence=0.9)


READINGS = usable_readings([_obs(100 + i, 1, 400 - i) for i in range(0, 120, 2)])


def _clock(s):
    return f"{s // 60}:{s % 60:02d}"


def _msgs(lines):
    rows, errors = load_events("periode,chrono,equipe,type,issue,video_s\n" + "".join(lines))
    assert not errors
    return coding_vs_board(rows, READINGS)


def test_shift_limited_to_later_part_is_located():
    ok = [f"1,{_clock(400 - s)},A,tir,arret,{100 + s}\n" for s in (5, 15)]
    shifted = [f"1,{_clock(400 - s - 25)},A,tir,arret,{100 + s}\n" for s in (55, 65, 75)]
    msgs = _msgs(ok + shifted)
    assert len(msgs) == 1 and "Écart constant d'environ 25 s" in msgs[0] and "3 des 5" in msgs[0]
    assert "de 155 s à 175 s de vidéo" in msgs[0] and "2 événement(s) contrôlé(s) avant concordent" in msgs[0]
    assert "décalage limité à ce morceau" in msgs[0]


def test_shift_mixed_with_matching_events_not_called_limited():
    lines = [f"1,{_clock(400 - s - 25)},A,tir,arret,{100 + s}\n" for s in (5, 25, 45)]
    lines.insert(1, f"1,{_clock(400 - 15)},A,tir,arret,115\n")
    msgs = _msgs(lines)
    assert len(msgs) == 1 and "mêlés à des événements qui concordent" in msgs[0]
    assert "limité" not in msgs[0]


def test_all_shifted_message_unchanged():
    msgs = _msgs([f"1,{_clock(400 - s - 25)},A,tir,arret,{100 + s}\n" for s in (5, 15, 25)])
    assert len(msgs) == 1 and "3 des 3 événements contrôlés — vidéo du codage" in msgs[0]
