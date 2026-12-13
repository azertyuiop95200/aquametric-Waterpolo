"""P2-368 : mots de liaison dans la case de type (« Gol en superioridad », « Rete in superiorità », « Tiro al palo ») et but
+ situation (« Goal - Counter », « Gol contraataque ») ; avant : « type inconnu ». « Gol en contra » (but encaissé en
espagnol), « Goal - Saved » ou issue contradictoire : jamais lus."""
from analytics.app_bridge import merge_csv_files


def _rows(cells):
    text = "Period,Clock,Team,Cap,Event,Result\n" + "".join(
        f"1,{7 - i}:00,A,5,{t},{r}\n" for i, (t, r) in enumerate(cells))
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    return [(e['type'], e['issue'], e['situation']) for e in parsed], errors


def test_link_words_and_goal_with_situation_are_read():
    parsed, errors = _rows([("Gol en superioridad", ""), ("Rete in superiorità", ""), ("Tiro al palo", ""),
                            ("Tiro en superioridad", "Gol"), ("Goal - Counter", ""), ("Gol contraataque", "")])
    assert not errors, errors
    assert parsed == [('tir', 'but', 'superiorite'), ('tir', 'but', 'superiorite'), ('tir', 'poteau', 'jeu_place'),
                      ('tir', 'but', 'superiorite'), ('tir', 'but', 'contre_attaque'), ('tir', 'but', 'contre_attaque')]


def test_goal_against_or_contradictions_are_never_read():
    parsed, errors = _rows([("Gol en contra", ""), ("Goal - Saved", ""), ("Goal - Counter", "Saved")])
    assert parsed == [] and len(errors) == 3, (parsed, errors)


def test_german_hungarian_croatian_situations_are_read():
    """P2-368 bis : « Überzahl » / « Unterzahl » / « Konter », « Emberelőny », « Igrač više / manje »."""
    text = ("Period,Clock,Team,Cap,Event,Result,Situation\n1,7:00,A,5,Tor in Überzahl,,\n1,6:00,A,5,Schuss,Tor,Unterzahl\n"
            "1,5:00,A,5,Wurf,Tor,Konter\n1,4:00,A,5,Lövés,Gól,Emberelőny\n1,3:00,A,5,Šut,Gol,Igrač manje\n")
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert not errors, errors
    assert [e['situation'] for e in parsed] == ['superiorite', 'inferiorite', 'contre_attaque', 'superiorite',
                                                'inferiorite']
