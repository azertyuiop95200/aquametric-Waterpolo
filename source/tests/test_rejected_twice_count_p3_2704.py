"""P3-2704 (lacune 707) : « 3 lignes rejetées … Dont 2 buts » après P2-2673 (même action rejetée dans deux sources, comptée une
fois) sans dire pourquoi le nombre de lignes et le nombre d'actions diffèrent."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr


def test_import_banner_says_repeated_line():
    text = msr._import_counts({"files": 1, "kept": 5, "error_count": 3, "rejected_twice": 1})
    assert ("3 lignes ou fichiers rejetés — dont 1 ligne qui répète une action déjà rejetée dans une autre source (codage "
            "existant ou autre fichier) : même action, comptée une fois dans les actions à recoder.") in text


def test_recall_says_repeated_line_and_nothing_without():
    data = {"summary": {"error_count": 3, "rejected_twice": 1}}
    assert msr._rejected_count_text(data, 3).startswith("3 lignes ou fichiers rejetés, non comptés — dont 1 ligne qui répète")
    assert msr._rejected_count_text({"summary": {"error_count": 3}}, 3) == "3 lignes ou fichiers rejetés, non comptés"
    assert "répète" not in msr._import_counts({"files": 1, "kept": 5, "error_count": 1, "rejected_twice": 1})
