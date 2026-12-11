"""P2-286 (passage 181, parcours réel fichier vidéo dans Chromium 390 px) : après l'analyse d'une vidéo importée, la
page résultat faisait 814 px de large sur mobile — `.report-shell` (grille sans colonne déclarée) prenait la largeur
min-content de ses sections, dont les tableaux `.aq-table` (min-width 720 px), malgré leurs conteneurs défilants."""
from pathlib import Path

TPL = Path(__file__).resolve().parents[1] / "templates" / "analysis_result_clean_v2.html"


def test_report_shell_column_can_shrink():
    s = TPL.read_text(encoding="utf-8")
    assert '.report-shell{max-width:1280px;margin:0 auto;display:grid;grid-template-columns:minmax(0,1fr);gap:18px}' in s
    assert '.report-shell>*,.report-grid>*{min-width:0}' in s
    assert '.report-grid{grid-template-columns:1fr}' not in s
