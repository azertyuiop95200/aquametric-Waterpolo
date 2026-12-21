"""P1-888 : exclusion 18 s, possession 28 s et terrain de 25 m pour tous depuis la saison 2025-2026 ; anciennes règles avant."""
import re

import pytest

from analytics import events as ev
from analytics.cli import generate_report
from analytics.rules import RULES_2025, RULES_BEFORE_2025, parse_match_date, rules_for, rules_note

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
# Exclusion de B à 7:00, but de A à 6:41 (19 s après) : pendant une exclusion de 20 s, après une exclusion de 18 s.
GOAL_19S = HEAD + '1,7:00,B,5,exclusion,,,,,,,\n1,6:41,A,7,tir,but,,4,10,,,\n1,3:00,B,3,tir,arret,,4,10,,,\n'
CLOCK = HEAD + '1,7:00,A,,possession,fin_30s,jeu_place,,,,,\n1,6:30,B,,possession,tir_rate,jeu_place,,,,,\n1,6:10,B,3,tir,arret,,4,10,,,\n'


@pytest.mark.parametrize('text,expected', [
    ('2025-10-04', RULES_2025), ('2025-07-01', RULES_2025), ('2025-06-30', RULES_BEFORE_2025), ('2024-11-16', RULES_BEFORE_2025),
    ('16/11/2024', RULES_BEFORE_2025), ('4.10.25', RULES_2025), ('', RULES_2025), (None, RULES_2025), ('2024', RULES_2025),
    ('2024-13-45', RULES_2025)])
def test_rules_follow_match_date(text, expected):
    assert rules_for(text) is expected


def test_unknown_date_is_said():
    assert parse_match_date('samedi') is None
    assert 'règles actuelles supposées' in rules_note('') and 'supposées' not in rules_note('2025-10-04')
    assert 'exclusion 20 s, possession 30 s' in rules_note('2024-10-04')


def _S(rules):
    rows, errors = ev.load_events(GOAL_19S)
    assert errors == []
    return ev.compute(rows, rules=rules)


def test_goal_19_s_after_exclusion_depends_on_season():
    old, new = _S(RULES_BEFORE_2025), _S(RULES_2025)
    assert old['apres_exclusion']['A']['suivies_but'] == 1 and new['apres_exclusion']['A']['suivies_but'] == 0
    assert old['fautes_graves'][0]['but_adverse_20s'] is True and new['fautes_graves'][0]['but_adverse_20s'] is False
    # Aucune situation codée : à 19 s d'une exclusion de 18 s, le but ne peut pas avoir été marqué à 6 contre 5.
    assert old['equipes']['A']['sup_buts_inconnus'] and not new['equipes']['A']['sup_buts_inconnus']


def test_report_writes_the_durations_applied():
    html, _ = generate_report(GOAL_19S, rules=RULES_2025, meta={'regles_note': rules_note('2025-10-04')})
    text = re.sub(r'<[^>]+>', '', html)
    assert 'dans les 18 s' in text and 'But adverse ≤ 18 s' in text and 'id="reglesMatch"' in html
    assert not re.search(r'(dans les|moins de|≤|jusqu\'à) 20 s', text)
    html, _ = generate_report(CLOCK, rules=RULES_2025)
    assert 'Fins des 28 s (hors pertes)' in html and 'des 30 s' not in html
    html, _ = generate_report(CLOCK, rules=RULES_BEFORE_2025)
    assert 'Fins des 30 s (hors pertes)' in html


def test_consistency_messages_use_the_season():
    rows, _ = ev.load_events(HEAD + '1,7:00,B,5,exclusion,,,,,,,\n1,6:39,A,7,tir,arret,superiorite,4,10,,,\n')
    said = lambda rules: [m for m in ev.compute(rows, rules=rules)['coherence'] if 'en supériorité » sans exclusion' in m]
    assert said(RULES_BEFORE_2025) == []                       # 21 s : dans 20 s + 2 s de tolérance de saisie
    assert len(said(RULES_2025)) == 1 and '18 s précédentes' in said(RULES_2025)[0]


def test_stats_page_and_pool_use_match_date():
    from fastapi.testclient import TestClient
    import main
    from db import SessionLocal
    from match_stats_routes import build_stats_report, computed_stats, match_pool
    from models import Club, Match, Team, User
    from match_stats_models import MatchStatCoding
    with TestClient(main.app):
        with SessionLocal() as db:
            user = User(email='p1888@example.test', password_hash='x', name='P1-888')
            club = Club(name='Club P1-888')
            db.add_all([user, club])
            db.flush()
            team = Team(owner_id=user.id, club_id=club.id, name='P1-888 hommes', category='Men')
            db.add(team)
            db.flush()
            made = []
            for day in ('2025-10-04', '2024-10-05', ''):
                m = Match(owner_id=user.id, team_id=team.id, opponent='Adversaire 888', match_date=day)
                db.add(m)
                db.flush()
                db.add(MatchStatCoding(match_id=m.id, owner_id=user.id, csv_text=GOAL_19S, event_count=3, category='hommes'))
                made.append(m)
            db.commit()
            new, old, undated = made
            assert [match_pool(db, m).length for m in made] == [25.0, 30.0, 25.0]
            assert computed_stats(db, new)['apres_exclusion']['A']['suivies_but'] == 0
            assert computed_stats(db, old)['apres_exclusion']['A']['suivies_but'] == 1
            assert 'exclusion 18 s, possession 28 s' in build_stats_report(db, new)
            assert 'exclusion 20 s, possession 30 s' in build_stats_report(db, old)
            assert 'règles actuelles supposées' in build_stats_report(db, undated)


def test_local_video_report_uses_the_season_too():
    html, _ = generate_report(GOAL_19S, rules=RULES_2025, rendu='video')
    text = re.sub(r'<[^>]+>', '', html)
    assert 'But adverse ≤ 18 s' in text and not re.search(r'(dans les|≤|offre) 20 s', text)
