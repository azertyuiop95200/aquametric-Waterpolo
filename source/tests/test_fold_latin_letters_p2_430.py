"""P2-430 : lettres latines sans décomposition (ł đ ı ø æ œ ß þ) plus effacées ; noms cyrilliques plus réduits à « »."""
import pytest

from analytics.translit import fold_ascii
from analytics.app_bridge import _norm_name
from services.club_names import same_club
from services.player_coded_stats import _norm


@pytest.mark.parametrize('raw, folded', [
    ('Słupek', 'slupek'), ('ŁUKASZ', 'lukasz'), ('Đorđević', 'djordjevic'), ('Ђорђевић', 'djordjevic'),
    ('Takım', 'takim'), ('Weiß', 'weiss'), ('Sørensen', 'sorensen'), ('Kjær', 'kjaer'), ('Cœur', 'coeur'),
])
def test_latin_letters_kept(raw, folded):
    assert fold_ascii(raw) == folded


def test_distinct_names_no_longer_equal():
    assert _norm_name('Đurić') != _norm_name('Urić')
    assert _norm('Јелена Петровић') == 'jelena petrovic'
    assert _norm('Јелена Петровић') != _norm('Ана Јокић')
    assert _norm('Łucja Nowak') == _norm('Lucja Nowak')


def test_same_club_non_latin():
    assert not same_club('VK Партизан', 'VK Црвена звезда')  # avant : « vk » == « vk »
    assert same_club('Ολυμπιακός', 'Olympiakos')
    assert same_club('ВК Партизан', 'VK Partizan')
    assert same_club('ŁSTW Łódź', 'LSTW Lodz')
    assert not same_club('Партизан', 'Звезда')
