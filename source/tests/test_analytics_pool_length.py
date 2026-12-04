"""P1-28 : longueur du terrain réglable par match (World Aquatics : 25 m pour les deux sexes depuis 2025)."""
import pytest

from analytics.cli import generate_report
from analytics.pool import Pool, parse_pool_length

CSV = ('periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
       '1,7:00,A,4,tir,but,egalite,27,10,,,\n')


def test_parse_pool_length():
    assert parse_pool_length('25') == 25.0
    assert parse_pool_length('25,5') == 25.5
    assert parse_pool_length(' 30 m') == 30.0
    assert parse_pool_length('') is None and parse_pool_length(None) is None
    for bad in ('19', '31', 'abc'):
        with pytest.raises(ValueError):
            parse_pool_length(bad)


def test_for_category_uses_match_length():
    assert Pool.for_category('hommes') == Pool(30.0, 20.0)          # défaut inchangé
    assert Pool.for_category('femmes') == Pool(25.0, 20.0)
    assert Pool.for_category('hommes', 25) == Pool(25.0, 20.0)      # match masculin sur 25 m
    assert Pool.for_category('femmes', '28') == Pool(28.0, 20.0)
    assert Pool.for_category('hommes', None).length == 30.0


def test_report_uses_match_length():
    # Tir à x = 27 m : dans un bassin de 30 m, hors d'un bassin de 25 m.
    html30, _ = generate_report(CSV, categorie='hommes')
    html25, _ = generate_report(CSV, categorie='hommes', pool_length=25)
    assert 'hors du bassin 30×20' not in html30
    assert 'hors du bassin 25×20' in html25
