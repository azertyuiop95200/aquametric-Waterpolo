"""P2-1555 : analyse du fichier importé terminée avec des lectures du tableau mais sans changement de score candidat :
le résumé « Analyse vidéo automatique » disait « vidéo importée : aucune donnée automatique enregistrée (lancer ou
relancer l’analyse) », juste au-dessus de « 96 lectures du score », et le bloc restait replié."""
import re

from tests.test_failure_message_saved_results_p3_1554 import _boom, _match, _save_readings


def _summary(html):
    i = html.index("<b>Analyse vidéo automatique</b>")
    return html[html.rindex("<details", 0, i):html.index("</summary>", i)]


def test_reads_without_candidates_are_not_called_missing(monkeypatch):
    client, mid = _match(monkeypatch, _save_readings, lambda *a, **kw: None)
    html = client.get(f"/matches/{mid}/analysis/result").text
    s = _summary(html)
    assert "videoAnalysisReadsOnlyHint" in s and "lecture du tableau de score enregistrée" in s
    assert "aucune donnée automatique enregistrée" not in s
    assert re.search(r'id="videoAnalysisDetails" open>', s)
    assert "96 lectures du score" in re.sub(r"<[^>]+>", "", html)


def test_failed_after_reads_keeps_failure_hint(monkeypatch):
    client, mid = _match(monkeypatch, _save_readings, _boom)
    s = _summary(client.get(f"/matches/{mid}/analysis/result").text)
    assert "videoAnalysisFailedHint" in s and "videoAnalysisReadsOnlyHint" not in s


def test_nothing_saved_still_asks_to_launch(monkeypatch):
    client, mid = _match(monkeypatch, lambda *a, **kw: None, lambda *a, **kw: None)
    s = _summary(client.get(f"/matches/{mid}/analysis/result").text)
    assert "videoAnalysisReadsOnlyHint" not in s
