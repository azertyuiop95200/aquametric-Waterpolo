"""P2-133 : cartons, rebonds et inconduite : rejetés avec la raison (avant : « type inconnu 'yellow_card' »)."""
from analytics.app_bridge import merge_csv_files


def test_known_words_without_statistic_are_refused_with_the_reason():
    text = ("Period,Clock,Team,Cap,Event\n1,7:00,A,,Yellow card\n1,6:00,A,4,Rebound\n1,5:00,A,4,Misconduct\n"
            "1,4:00,A,4,Carton rouge\n1,3:00,A,4,Turnover\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert [e['type'] for e in parsed] == ['perte']
    assert len(errors) == 4 and not any('type inconnu' in e for e in errors), errors
    assert 'carton' in errors[0] and 'rebond' in errors[1] and 'exclusion with substitution' in errors[2]
    assert 'carton' in errors[3]
