"""Période/chrono lus au tableau pour les événements datés seulement par le temps vidéo (P2-66)."""
from analytics.app_bridge import merge_csv_files
from analytics.scoreboard_clock import clock_at, usable_readings


def _obs(second, period, clock, conf=0.9, **extra):
    return dict(second=second, period=period, clock_seconds=clock, ocr_confidence=conf, **extra)


# Q1 : chrono qui tourne de 7:00 (100 s) à 6:50 (110 s), arrêté à 6:50 jusqu'à 120 s, puis Q2 dès 400 s.
OBS = [_obs(100, 1, 420), _obs(105, 1, 415), _obs(110, 1, 410), _obs(115, 1, 410), _obs(120, 1, 410),
       _obs(130, 1, 300), _obs(400, 2, 480), _obs(404, 2, 476), _obs(200, 1, 200, conf=0.2),
       _obs(250, 1, 100, is_replay=True)]


def test_running_and_stopped_clock_are_read_not_extrapolated():
    r = usable_readings(OBS)
    assert len(r) == 8  # faible confiance et ralenti écartés
    assert clock_at(102, r)[:2] == (1, 418.0)        # chrono qui tourne entre deux lectures
    assert clock_at(117, r)[:2] == (1, 410.0)        # chrono arrêté
    assert clock_at(402, r)[:2] == (2, 478.0)
    assert clock_at(115.2, r)[:2] == (1, 410.0)      # lecture à l'instant


def test_far_inconsistent_or_period_change_is_refused():
    r = usable_readings(OBS)
    assert clock_at(125, r)[0] is None and 'incohérentes' in clock_at(125, r)[2]   # 410 -> 300 en 10 s
    assert clock_at(200, r)[0] is None and 'moins de 8 s' in clock_at(200, r)[2]   # aucune lecture proche
    assert clock_at(50, r)[0] is None                                             # avant la 1re lecture
    assert clock_at(5, [])[2].startswith('aucune lecture')


def test_video_only_file_gets_period_and_clock_from_scoreboard():
    text = "video_s,equipe,joueur,type,issue\n102,A,4,tir,but\n117,B,7,exclusion,\n200,A,9,tir,arret\n402,B,3,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([('timeline.csv', text)], scoreboard=OBS)
    got = [(e['periode'], e['chrono'], e['equipe'], e['type']) for e in parsed]
    assert (1, 418.0, 'A', 'tir') in got and (1, 410.0, 'B', 'exclusion') in got and (2, 478.0, 'B', 'tir') in got
    assert len(parsed) == 3 and len(errors) == 1 and 'ligne 4' in errors[0] and 'non lus au tableau' in errors[0]
    assert all('lus au tableau' in e['note'] for e in parsed)


def test_without_scoreboard_video_only_file_is_refused_with_hint():
    text = "video_s,equipe,type,issue\n102,A,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([('timeline.csv', text)])
    assert not parsed and 'lecture du tableau' in errors[0]


def test_period_given_in_file_must_match_scoreboard():
    text = "periode,video_s,equipe,type,issue\n2,102,A,tir,but\n1,117,B,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([('t.csv', text)], scoreboard=OBS)
    assert len(parsed) == 1 and parsed[0]['periode'] == 1
    assert any('période 2 du fichier ≠ période 1' in e for e in errors)


def test_file_with_clock_ignores_scoreboard():
    text = "periode,chrono,video_s,equipe,type,issue\n3,5:00,102,A,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([('t.csv', text)], scoreboard=OBS)
    assert not errors and parsed[0]['periode'] == 3 and parsed[0]['chrono'] == 300.0


def test_sportscode_timeline_without_clock_uses_scoreboard():
    xml = (b'<file><ALL_INSTANCES><instance><ID>1</ID><start>102</start><end>106</end><code>Shot</code>'
           b'<label><group>Team</group><text>A</text></label><label><group>Result</group><text>Goal</text></label>'
           b'</instance></ALL_INSTANCES></file>')
    _, parsed, errors, _ = merge_csv_files([('match.xml', xml)], scoreboard=OBS)
    assert not errors, errors
    assert (parsed[0]['periode'], parsed[0]['chrono'], parsed[0]['issue']) == (1, 418.0, 'but')


def test_verified_app_events_read_clock_on_scoreboard_when_possible():
    # P1-63 : rapport sans codage — chrono des événements vérifiés lu au tableau, approximé (et marqué) sinon.
    from types import SimpleNamespace as N
    from analytics.app_bridge import app_events_to_rows
    ctx = N(perspective='for', phase_tag='auto')
    goal = lambda s: N(event_type='goal', second=s, player=None, context_meta=ctx, note='')
    rows = app_events_to_rows([goal(102), goal(200)], readings=usable_readings(OBS))
    assert (rows[0]['periode'], rows[0]['chrono'], rows[0]['_horloge']) == (1, '6:58', 'tableau')
    assert rows[1]['_horloge'] == 'approx' and rows[1]['chrono'] == app_events_to_rows([goal(200)])[0]['chrono']
    assert all(r['_horloge'] == 'approx' for r in app_events_to_rows([goal(102)]))
    # Chrono lu au-delà de la durée de période réglée (jeunes 4 × 6) : non retenu, approximation.
    assert app_events_to_rows([goal(102)], period_s=360, readings=usable_readings(OBS))[0]['_horloge'] == 'approx'


def test_coded_clock_is_checked_against_scoreboard():
    # P1-64 : chrono/période codés contrôlés contre le tableau lu à l'instant vidéo ; signalé, jamais corrigé.
    from analytics.events import load_events
    from analytics.scoreboard_clock import coding_vs_board
    r = usable_readings(OBS)
    text = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
            "1,6:55,A,4,tir,but,102\n"        # tableau 6:58 : écart 3 s toléré
            "2,6:50,B,7,exclusion,,117\n"      # mauvaise période
            "1,5:00,A,9,tir,arret,402\n"       # P2 au tableau
            "1,4:00,B,3,tir,but,200\n"         # aucune lecture proche : rien n'est affirmé
            "1,7:30,A,2,perte,,\n")            # pas d'instant vidéo
    rows, errors = load_events(text)
    assert not errors
    msgs = coding_vs_board(rows, r, {'A': 'Granville', 'B': 'Nice'})
    assert len(msgs) == 2
    excl = next(m for m in msgs if 'exclusion' in m)
    shot = next(m for m in msgs if 'Granville tir' in m)
    assert 'Nice exclusion codé P2 06:50' in excl and 'P1 06:50' in excl
    assert 'codé P1 05:00' in shot and 'P2 07:58' in shot
    assert coding_vs_board(rows, [], None) == []


def test_constant_offset_is_reported_once():
    from analytics.events import load_events
    from analytics.scoreboard_clock import coding_vs_board
    readings = usable_readings([_obs(100 + i, 1, 400 - i) for i in range(0, 60, 2)])
    text = "periode,chrono,equipe,type,issue,video_s\n" + "".join(
        f"1,{(430 - s) // 60}:{(430 - s) % 60:02d},A,tir,but,{100 + s}\n" for s in (5, 15, 25, 35))
    rows, _ = load_events(text)
    msgs = coding_vs_board(rows, readings)
    assert len(msgs) == 1 and 'Écart constant' in msgs[0] and '30 s' in msgs[0] and '4 des 4' in msgs[0]


def test_coding_summary_includes_board_checks():
    from analytics.app_bridge import coding_summary
    text = "periode,chrono,equipe,joueur,type,issue,video_s\n2,6:50,B,7,tir,but,117\n"
    s = coding_summary(text, readings=OBS)
    assert any('le tableau lu à 117 s' in m for m in s['coherence'])
    assert not any('tableau lu' in m for m in coding_summary(text)['coherence'])
