"""P3-1268 : lien « Coder à la main » d'une ligne rejetée à l'import : « Lille #MARTIN Léa tir_rate » — un « # » devant un
NOM de joueuse et le code interne du type. Désormais « Lille MARTIN Léa tir rate » ; « #5 » pour un numéro de bonnet."""
from types import SimpleNamespace

from match_stats_routes import _recode_links_html


def test_name_without_hash_and_readable_type():
    html = _recode_links_html(SimpleNamespace(id=3), [
        {"periode": "2", "chrono": "05:00", "equipe": "A", "joueur": "MARTIN Léa", "type": "tir_rate", "error": "x"},
        {"periode": "1", "chrono": "07:00", "equipe": "B", "joueur": "5", "type": "tir", "issue": "hors_cadre", "error": "y"},
    ], names=("Lille", "Granville"))
    assert "Coder à la main : P2 05:00 Lille MARTIN Léa tir rate<" in html
    assert "Coder à la main : P1 07:00 Granville #5 tir hors cadre<" in html
    assert "#MARTIN" not in html and "tir_rate" not in html.split("href")[0]
