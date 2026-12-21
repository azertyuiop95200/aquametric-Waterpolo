"""P1-1001 : feuilles PAR JOUEUSE en fichiers séparés nommés « Q1.csv » … « Q4.csv », sans période déclarée. Avant : réunies comme UNE feuille du
match (chaque joueuse gardait les chiffres d'un seul quart, « valeurs différentes » ignorées) alors que les mêmes feuilles en onglets (P2-804) ou des
tableaux d'équipes de mêmes noms (P0-944) étaient additionnés. Additionnées seulement si Q1 à Q4 sont toutes là, sans doublon ; « p1.csv » … : période
toujours à déclarer (P2-516) ; quart manquant : rien n'est additionné, c'est dit."""
from tests.test_match_in_several_sheets_p0_944 import _import, _players, client  # noqa: F401  (fixture)

Q = {1: 'Équipe;Bonnet;Nom;Buts;Tirs\nGranville;5;Ana;1;2\nCherbourg;4;Eva;0;1\n',
     2: 'Équipe;Bonnet;Nom;Buts;Tirs\nGranville;5;Ana;0;1\nCherbourg;4;Eva;2;3\n',
     3: 'Équipe;Bonnet;Nom;Buts;Tirs\nGranville;5;Ana;2;2\nCherbourg;4;Eva;0;0\n',
     4: 'Équipe;Bonnet;Nom;Buts;Tirs\nGranville;5;Ana;1;3\nCherbourg;4;Eva;1;1\n'}


def test_four_quarter_files_summed(client):  # noqa: F811
    found, _ = _import(client, [(f'Q{q}.csv', t) for q, t in Q.items()])
    assert _players(found) == {('A', '5'): ('4', '8'), ('B', '4'): ('3', '5')}
    found, _ = _import(client, [(f'q{q}.CSV', t) for q, t in reversed(Q.items())])
    assert _players(found) == {('A', '5'): ('4', '8'), ('B', '4'): ('3', '5')}


def test_missing_quarter_or_other_names_not_summed(client):  # noqa: F811
    found, page = _import(client, [(f'Q{q}.csv', Q[q]) for q in (1, 2, 3)])
    assert _players(found) != {('A', '5'): ('3', '5'), ('B', '4'): ('2', '4')}
    assert 'P4' in page
    found, page = _import(client, [(f'p{q}.csv', t) for q, t in Q.items()])  # P2-516 : période à déclarer
    assert _players(found) != {('A', '5'): ('4', '8'), ('B', '4'): ('3', '5')}
