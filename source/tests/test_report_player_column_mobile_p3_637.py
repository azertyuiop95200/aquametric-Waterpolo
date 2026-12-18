"""P3-637 : à 360 px, la colonne joueuse du tableau individuel passait sur 3 lignes (« ■ Granville / #4 ») et
disparaissait dès qu'on faisait défiler le tableau vers les statistiques de droite (sonde Chromium, passage 360) :
largeur minimale et colonne collée à gauche sur mobile seulement."""
import re

from analytics.report import CSS


def test_player_column_sticky_and_wide_enough_on_mobile_only():
    mobile = CSS[CSS.index("@media(max-width:820px)"):]
    mobile = mobile[:mobile.index("@media print")]
    rule = re.search(r"#joueuses td:first-child,#joueuses th:first-child\{([^}]*)\}", mobile)
    assert rule, "règle mobile absente"
    body = rule.group(1)
    assert "position:sticky" in body and "left:0" in body and "min-width:8.5em" in body
    assert "background:var(--surface)" in body          # opaque : les chiffres défilent dessous sans se superposer
    desktop = CSS[:CSS.index("@media(max-width:820px)")]
    assert "#joueuses td:first-child" not in desktop
