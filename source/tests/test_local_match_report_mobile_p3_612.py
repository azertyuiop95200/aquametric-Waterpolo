"""P3-612 : rapport du match local lisible sur téléphone (tableaux défilants, boutons stylés)."""
from tests.test_local_add_to_match_p2_606 import _import
from tests.test_local_match_report import local_web  # noqa: F401 - fixture


def test_local_match_report_tables_scroll_and_buttons_are_styled(local_web, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    client, factory, started = local_web
    m, _ = _import(client, tmp_path, "Q1.mp4", 3)
    page = client.get(f"/analyser/match/{m}").text
    # le tableau « Par quart-temps » (10 colonnes) défile dans sa carte au lieu d'élargir toute la page
    assert ".card table{display:block; overflow-x:auto;" in page
    # boutons Retirer / Monter / Descendre / Supprimer ce match : plus des boutons bruts du navigateur
    assert "button.sec {" in page and 'class="sec" type="submit">Supprimer ce match' in page


def test_local_match_report_uses_french_decimal_comma(local_web, tmp_path, monkeypatch):  # noqa: F811
    import local_start_routes as ls
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    client, factory, started = local_web
    m, _ = _import(client, tmp_path, "Q1.mp4", 3)
    real = ls.match_data

    def with_decimals(db, match):
        d = real(db, match)
        d["analysed_min"] = 12.5
        d["teams"][0]["possession_pct"], d["teams"][1]["possession_pct"] = 57.3, 42.7
        d["players"] = [dict(equipe=d["teams"][0]["nom"], numero=7, presence_min=6.4, distance_m=310,
                             distance_par_min=48.4, vitesse_max_ms=2.15, sprints=3, possession_s=9.8, quarts=["Q1"])]
        return d
    monkeypatch.setattr(ls, "match_data", with_decimals)
    page = client.get(f"/analyser/match/{m}").text
    for txt in ("12,5 min de jeu", "<b>57,3 %", "6,4 min", ">48,4<", "9,8 s", "Possession Bonnets"):
        assert txt in page, txt
    for wrong in ("12.5", "57.3 %", "6.4 min", ">48.4<", "9.8 s"):  # largeur CSS de la barre : point attendu
        assert wrong not in page, wrong


def test_local_excel_csv_uses_decimal_comma(local_web, tmp_path, monkeypatch):  # noqa: F811
    """P3-613 : CSV « Excel » séparés par « ; » (Excel français) : nombres décimaux avec une virgule."""
    import local_start_routes as ls
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    client, factory, started = local_web
    m, _ = _import(client, tmp_path, "Q1.mp4", 3)
    real = ls.match_data

    def with_decimals(db, match):
        d = real(db, match)
        d["players"] = [dict(equipe="=Bleus", numero=7, presence_min=6.4, distance_m=310, distance_par_min=48.4,
                             vitesse_max_ms=2.15, sprints=3, possession_s=9.8, quarts=["Q1"])]
        d["timeline"] = [dict(t_match_s=75.5, partie="Q1", type="tir", equipe="Bleus", de=7, vers=None,
                              vitesse_kmh=41.2)]
        return d
    monkeypatch.setattr(ls, "match_data", with_decimals)
    j = client.get(f"/analyser/match/{m}/joueuses.csv").text
    assert "'=Bleus;7;6,4;310;48,4;2,15;3;9,8;Q1" in j  # formule toujours neutralisée (P1-163)
    c = client.get(f"/analyser/match/{m}/chronologie.csv").text
    assert "75,5;Q1;tir;Bleus;7;;41,2" in c
