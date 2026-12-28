"""P3-1660 (lacune du passage 605) : feuille de totaux du match entier + captures des liens YouTube arrêtées avant les
dernières parties (``uncaptured_parts``, P2-1612) : l'avis des périodes non codées disait seulement « une partie de ces
écarts peut venir du codage incomplet ». Désormais : « pas encore mesurées (captures arrêtées en P2, partie 3 du lien pas
encore capturée) » — jamais « non filmées » (la suite du match est dans le lien)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score
from analytics import events as ev
from analytics.app_bridge import team_aliases

SHEET = "Equipe;Bonnet;Buts;Tirs\nNice;5;3;4\nLille;4;1;2\n"
NAMES = {"A": "Nice", "B": "Lille"}
PENDING = {"period": 2, "clock": 390.0, "second": 199.8, "later_periods": [3, 4], "uncaptured_parts": [3]}
CODED_P1_P2 = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n"


def _render(coded_csv, video_end):
    rows, _ = box_score.parse_files([("feuille.csv", SHEET)], team_aliases("Nice", "Lille"))
    coded, _ = ev.load_events(coded_csv)
    msgs = box_score.compare_with_coding(rows, coded, NAMES)
    assert msgs
    return box_score.render_html(rows, NAMES, msgs, ev.missing_regular_periods(coded), video_end=video_end)


def test_periodes_non_codees_pas_encore_capturees():
    html = _render(CODED_P1_P2, PENDING)
    assert ("Périodes 3, 4 sans événement codé, pas encore mesurées (captures arrêtées en P2, partie 3 du lien pas encore "
            "capturée) : la feuille couvre le match entier, les captures et le codage pas encore — une partie de ces écarts "
            "peut venir de ces périodes, à coder une fois capturées (ou sur le lecteur du lien).") in html, html
    assert "non filmée" not in html
    two = dict(PENDING, period=3, later_periods=[4], uncaptured_parts=[3, 4])
    html = _render(CODED_P1_P2 + "3,5:00,A,5,tir,but\n", two)
    assert ("Période 4 sans événement codé, pas encore mesurée (captures arrêtées en P3, parties 3, 4 du lien pas encore "
            "capturées) : la feuille couvre le match entier, les captures et le codage pas encore — une partie de ces "
            "écarts peut venir de cette période, à coder une fois capturée (ou sur le lecteur du lien).") in html, html


def test_periode_non_codee_mais_capturee_dite_a_part():
    html = _render("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n", PENDING)
    assert ("Périodes 2, 3, 4 sans événement codé (P3, P4 pas encore mesurées, captures arrêtées en P2, partie 3 du lien pas "
            "encore capturée) : la feuille couvre le match entier, le codage non — une partie de ces écarts peut venir du "
            "codage incomplet ou des parties pas encore capturées.") in html, html
    assert "non filmée" not in html


def test_page_statistiques_captures_en_attente(monkeypatch):
    """De bout en bout : diagnostic de l'analyse avec parties du lien pas encore capturées (filtré par ``_video_diag``)."""
    from services import analysis_product
    import test_period_player_sheets_added_one_by_one_p1_1090 as base
    client = base._client()
    mid = base._new(client)
    act = CODED_P1_P2.encode()
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", act, "text/csv")), ("files", ("feuille.csv", base.FULL.encode(), "text/csv"))])
    assert r.status_code == 200, r.text[:400]
    monkeypatch.setattr(analysis_product, "cached_snapshot",
                        lambda db, match: {"diagnostics": {"video_end_unfilmed": PENDING}})
    page = client.get(f"/matches/{mid}/statistiques").text
    note = page.split('id="boxPartialCoding"')[1].split("</p>")[0]
    assert "Périodes 3, 4 sans événement codé, pas encore mesurées (captures arrêtées en P2, partie 3 du lien pas encore capturée)" in note, note
    assert "non filmée" not in note
