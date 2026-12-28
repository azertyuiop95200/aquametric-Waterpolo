"""P3-1650 (lacune du passage 604) : feuille de totaux du match entier + vidéo arrêtée en P2 (P3, P4 non filmées) : l'avis
« Périodes 3, 4 sans événement codé : la feuille couvre le match entier, le codage non — une partie de ces écarts peut venir
du codage incomplet » ne disait pas que ces périodes ne sont pas filmées (donc impossibles à coder depuis la vidéo).
Désormais dit ; sans arrêt connu de la vidéo, ou période non codée mais filmée, la phrase reste juste."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score
from analytics import events as ev
from analytics.app_bridge import team_aliases

SHEET = "Equipe;Bonnet;Buts;Tirs\nNice;5;3;4\nLille;4;1;2\n"
NAMES = {"A": "Nice", "B": "Lille"}
STOP_P2 = {"period": 2, "clock": 390.0, "second": 199.8, "later_periods": [3, 4]}


def _render(coded_csv, video_end):
    rows, _ = box_score.parse_files([("feuille.csv", SHEET)], team_aliases("Nice", "Lille"))
    coded, _ = ev.load_events(coded_csv)
    msgs = box_score.compare_with_coding(rows, coded, NAMES)
    assert msgs
    return box_score.render_html(rows, NAMES, msgs, ev.missing_regular_periods(coded), video_end=video_end)


def test_periodes_non_codees_toutes_non_filmees():
    html = _render("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n", STOP_P2)
    assert ("Périodes 3, 4 sans événement codé, non filmées (vidéo arrêtée en P2) : la feuille couvre le match entier, la "
            "vidéo et le codage non — une partie de ces écarts peut venir de ces périodes, impossibles à coder depuis la "
            "vidéo.") in html, html
    one = dict(STOP_P2, period=3, later_periods=[4])
    html = _render("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n3,5:00,A,5,tir,but\n", one)
    assert ("Période 4 sans événement codé, non filmée (vidéo arrêtée en P3) : la feuille couvre le match entier, la vidéo "
            "et le codage non — une partie de ces écarts peut venir de cette période, impossible à coder depuis la vidéo.") in html


def test_periode_non_codee_mais_filmee_dite_a_part():
    html = _render("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n", STOP_P2)
    assert ("Périodes 2, 3, 4 sans événement codé (P3, P4 non filmées, vidéo arrêtée en P2) : la feuille couvre le match "
            "entier, le codage non — une partie de ces écarts peut venir du codage incomplet ou des moments non filmés.") in html


def test_inchange_sans_arret_connu():
    plain = ("Périodes 3, 4 sans événement codé : la feuille couvre le match entier, le codage non — une partie de ces écarts "
             "peut venir du codage incomplet.")
    coded = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n"
    for end in (None, {}, {"later_periods": [3, 4]}, {"period": "x", "later_periods": [3]}, {"period": 4, "later_periods": []}):
        html = _render(coded, end)
        assert plain in html and "non filmée" not in html, end


def test_page_statistiques_dit_periodes_non_filmees(monkeypatch):
    """De bout en bout : feuille du match entier + actions de P1 / P2, vidéo arrêtée en P2 (diagnostic de l'analyse)."""
    import match_stats_routes
    import test_period_player_sheets_added_one_by_one_p1_1090 as base
    client = base._client()
    mid = base._new(client)
    act = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n"
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", act, "text/csv")), ("files", ("feuille.csv", base.FULL.encode(), "text/csv"))])
    assert r.status_code == 200, r.text[:400]
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "non filmée" not in page.split('id="boxPartialCoding"')[1].split("</p>")[0]
    monkeypatch.setattr(match_stats_routes, "_video_diag",
                        lambda db, match, key: STOP_P2 if key == "video_end_unfilmed" else None)
    page = client.get(f"/matches/{mid}/statistiques").text
    note = page.split('id="boxPartialCoding"')[1].split("</p>")[0]
    assert "Périodes 3, 4 sans événement codé, non filmées (vidéo arrêtée en P2)" in note, note
