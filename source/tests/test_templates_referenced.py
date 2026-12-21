"""P3-31 : aucun gabarit orphelin — chaque fichier de templates/ est nommé par du code, un autre gabarit,
un script ou un workflow (un gabarit jamais rendu finit par diverger du site réel sans que personne le voie)."""
import re
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
ROOT = SOURCE.parent


def _corpus():
    parts = []
    for base, patterns in ((SOURCE, ("*.py", "*.html", "*.js", "*.sh")), (ROOT / ".github", ("*.yml", "*.yaml"))):
        if not base.exists():
            continue
        for pattern in patterns:
            for path in base.rglob(pattern):
                parts.append((path, path.read_text(encoding="utf-8", errors="ignore")))
    return parts


def test_every_template_is_referenced():
    corpus = _corpus()
    orphans = []
    for template in sorted((SOURCE / "templates").glob("*.html")):
        name = template.name
        pattern = re.compile(r"[\"'/ ]" + re.escape(name))
        if not any(path != template and pattern.search(text) for path, text in corpus):
            orphans.append(name)
    assert orphans == [], orphans
