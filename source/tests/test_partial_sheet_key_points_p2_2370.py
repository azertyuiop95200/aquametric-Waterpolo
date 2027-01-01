"""P2-2370 (sonde 677, `sonde_un_fichier_pause.py --duree 8 --sans-bandeau --sans-chrono --dater --xlsx classeur --feuilles q12
--tableaux mt-ecart`) : feuilles par joueuse de P1 et P2 seulement (totaux de « Q1 » affichés, rien n'est additionné, P1-1090), aucun
codage daté. Les points clés de la page Statistiques donnaient « Meilleure buteuse Granville : #4 (1 but sur 1). Réussite au tir :
Granville 50 % (1/2) … (Feuille de totaux importée, sans chronologie.) » et le comparatif « D'après la feuille de totaux importée … »
sans dire que ces totaux ne sont que ceux d'une partie du match."""
import html
import os
import re

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base

# P2-2683 : P2 reçue mais pas encore additionnée, dite comme telle
SCOPE = ("la feuille par joueuse ne couvre qu'une partie du match (totaux de « Q1.csv » (P1) seulement ; P2 reçue, "
         "pas encore additionnée ; manque(nt) : P3, P4)")


def _text(raw):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(raw)))


def test_partial_sheet_key_points_and_comparison_say_scope():
    client = base._client()
    mid = base._new(client)
    out = base._import(client, mid, [("Q1.csv", base.Q[1]), ("Q2.csv", base.Q[2])], "remplacer")
    assert not out["erreurs"], out
    raw = client.get(f"/matches/{mid}/statistiques").text
    page = _text(raw)
    assert "(Feuille de totaux importée, sans chronologie.)" not in page
    assert (f"(Feuille de totaux importée, sans chronologie ; {SCOPE} : ces points ne valent que pour cette partie, "
            "pas pour le match entier.)") in page, page[:6000]
    assert 'id="cmpFeuillePartielle"' in raw
    assert f"Attention : {SCOPE} — chiffres ci-dessous de cette partie seulement, pas ceux du match entier." in page


def test_complete_sheet_key_points_unchanged():
    client = base._client()
    mid = base._new(client)
    base._import(client, mid, [("Q1.csv", base.Q[1]), ("Q2.csv", base.Q[2])], "remplacer")
    base._import(client, mid, [("Q3.csv", base.Q[3]), ("Q4.csv", base.Q[4])], "ajouter")
    raw = client.get(f"/matches/{mid}/statistiques").text
    page = _text(raw)
    assert "(Feuille de totaux importée, sans chronologie.)" in page
    assert 'id="cmpFeuillePartielle"' not in raw
    assert "ne valent que pour cette partie" not in page
