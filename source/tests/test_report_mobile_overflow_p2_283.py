"""P2-283 (passage 181, relecture Chromium 390 px) : le rapport statistique débordait horizontalement sur mobile (page
large de 671 px : tableaux « Par période » dans une grille dont les colonnes ne rétrécissaient pas, tableau de couverture
non défilant) et le menu « Exporter » sortait de l'écran. Les tableaux défilent maintenant dans leur section."""
from analytics import report


def test_report_css_keeps_tables_inside_mobile_viewport():
    css = report.CSS
    assert '@media(max-width:820px)' in css
    assert 'section table{display:block;max-width:100%;overflow-x:auto}' in css
    assert '.grid2>*,.tiles>*{min-width:0}' in css
    assert 'nav{flex-wrap:nowrap;overflow-x:auto' in css


def test_export_menu_is_bounded_to_viewport():
    import inspect
    import match_stats_routes
    src = inspect.getsource(match_stats_routes)
    assert 'max-width:calc(100vw - 32px);right:0' in src
