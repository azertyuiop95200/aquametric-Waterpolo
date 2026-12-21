"""P2-397 : colonne équipe écrite avec le nom COURT du club (« Nice » pour « OGC Nice Natation ») : chaque ligne était
refusée. Lue seulement si les mots forment une suite du nom d'UNE SEULE équipe avec un mot distinctif ; un mot commun
aux deux noms, générique (« Natation ») ou trop court / un sigle reste refusé, jamais deviné."""
from analytics.app_bridge import merge_csv_files, short_team_name, team_aliases

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'


def test_short_names_read():
    al = team_aliases('OGC Nice Natation', 'Lyon Natation Métropole')
    assert short_team_name('Nice', al) == 'A' and short_team_name('NICE', al) == 'A'
    assert short_team_name('OGC Nice', al) == 'A' and short_team_name('Lyon', al) == 'B'
    assert short_team_name('lyon natation', al) == 'B'


def test_ambiguous_or_generic_refused():
    al = team_aliases('OGC Nice Natation', 'Lyon Natation Métropole')
    for value in ('Natation', 'LNM', 'Marseille', 'OGC', 'Nice Lyon', ''):
        assert short_team_name(value, al) is None, value
    same_city = team_aliases('Lyon Natation', 'Lyon Water Polo')
    assert short_team_name('Lyon', same_city) is None
    assert short_team_name('Aix', team_aliases('CN Marseille', "Pays d'Aix Natation")) is None  # trop court
    venue = team_aliases('OGC Nice Natation', 'Lyon Natation Métropole', 'domicile')
    assert short_team_name('Home', venue) is None  # mots de domicile : traduits par leur propre règle


def test_score_from_short_names():
    al = team_aliases('OGC Nice Natation', 'Lyon Natation Métropole')
    csv = H + '1,7:00,Nice,5,tir,but\n1,6:00,Lyon,4,tir,but\n1,5:00,Nice,5,tir,but\n1,4:00,Natation,3,tir,but\n'
    text, _, errors, _ = merge_csv_files([('f.csv', csv)], aliases=al)
    assert [line.split(',')[2] for line in text.strip().splitlines()[1:]] == ['A', 'B', 'A']
    assert len(errors) == 1 and 'Natation' in errors[0]
