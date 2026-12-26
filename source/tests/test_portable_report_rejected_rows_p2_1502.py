"""P2-1502 : le rapport HTML portable (report.html, partagé hors du site) affichait « tirs 1 – 2 » sans dire qu'un tir
rejeté au dernier import manquait (réussite au tir surestimée), alors que la page résultat (P2-796) et le rapport
statistique le disaient."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from tests.test_result_page_rejected_rows_p2_796 import ACTIONS, _match


def _note(html):
    assert 'id="lastImportRejected"' in html
    note = html[html.index('id="lastImportRejected"'):]
    return note[:note.index("</p>")]


def test_portable_report_recalls_rejected_shots():
    client, match_id = _match(ACTIONS)
    html = client.get(f"/matches/{match_id}/analysis/report.html").text
    note = _note(html)
    assert ("1 ligne ou fichier rejeté, non compté, dont 1 tir : tirs, réussite au tir et cadrage calculés sans lui "
            "(réussite au tir surestimée tant qu’il n’est pas recodé)") in note
    assert "href=" not in note  # rapport partagé hors du site : aucun lien interne
    assert html.index('id="codedShots"') < html.index('id="lastImportRejected"')


def test_portable_report_without_rejected_rows():
    client, match_id = _match(ACTIONS.replace(",rate", ",arret"))
    assert 'id="lastImportRejected"' not in client.get(f"/matches/{match_id}/analysis/report.html").text
