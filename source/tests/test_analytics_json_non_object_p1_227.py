"""P1-227 : une entrée de la liste JSON qui n'est pas un objet est listée parmi les rejets (plus perdue sans le dire)."""
from analytics.json_events import json_to_csv

DOC = ('{"events":[{"team":"A","type":"shot","period":1,"clock":"7:00"},'
       ' "Goal by 7", 12, null, "", [], ["x"]]}')


def test_non_object_entries_listed_with_their_number():
    rejects = []
    text = json_to_csv(DOC, rejects)
    assert text.splitlines() == ['team,type,period,clock', 'A,shot,1,7:00']
    assert len(rejects) == 3
    assert rejects[0].startswith('action n° 2 : n\'est pas un objet ("Goal by 7")')
    assert rejects[1].startswith('action n° 3 :')
    assert rejects[2].startswith('action n° 7 :')


def test_only_objects_no_reject():
    rejects = []
    json_to_csv('[{"team":"A","type":"shot","period":1,"clock":"7:00"}]', rejects)
    assert rejects == []
