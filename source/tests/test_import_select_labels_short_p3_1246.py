"""P3-1246 : à 390 px, les choix par défaut des listes de l'import de stats (« Fichiers sans colonne équipe : équipe non
pr… ») étaient coupés sur la page de codage et la page résultat. Libellés par défaut raccourcis (≤ 40 caractères)."""
import re
from pathlib import Path

T = Path(__file__).resolve().parents[1] / "templates"


def test_default_import_options_short_everywhere():
    for name in ("match_coding.html", "match_new.html", "analysis_result_clean_v2.html"):
        html = (T / name).read_text(encoding="utf-8")
        for field in ("notre_equipe", "equipe_fichiers", "colonne_temps"):
            m = re.search(r'<select name="%s"[^>]*><option value="">([^<]*)</option>' % field, html)
            assert m, (name, field)
            assert len(m.group(1)) <= 40, (name, field, m.group(1))
    assert "#codingImportForm select{flex:1 1 230px}" in (T / "match_coding.html").read_text(encoding="utf-8")
