"""P1-1104 : tableau d'équipes d'une partie du match (quarts ajoutés un par un à un codage, incomplets) : avant, comparé à TOUT le codage
dans le rapport et l'export (« score du tableau 2 – 1, buts codés 9 – 7 ») ; comparé maintenant aux seules actions codées de son quart."""
import os
import re

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_team_period_sheets_added_one_by_one_p1_1091 as base
import test_team_period_sheets_with_actions_p1_1101 as withact


def _section(client, mid):
    html = client.get(f"/matches/{mid}/statistiques").text
    i = html.find('<section id="tableauEquipes">')
    assert i >= 0
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html[i:html.find("</section>", i)])).replace("&#x27;", "'")


def test_partial_team_table_compared_to_its_quarter_then_to_the_match():
    client = base._client()
    mid = base._new(client, [("actions.csv", withact._actions()), ("Q1.csv", base.P[1])])
    base._add(client, mid, [("Q2.csv", base.P[2])])
    text = _section(client, mid)
    assert "partie du match seulement" in text
    assert "seules actions codées en P1" in text
    assert "buts codés 9 – 7" not in text  # Q1 : 2 – 1 au tableau comme codé en P1
    for q in (3, 4):
        base._add(client, mid, [(f"Q{q}.csv", base.P[q])])
    text = _section(client, mid)
    assert "seules actions codées" not in text and "buts codés" not in text  # 9 – 7 au tableau additionné, comme codé
