"""P2-1295 : feuille de totaux par joueuse (box score) / journal nommés « LILLE_UC.csv », « Granville WP.csv » pour un match
« Lille – Granville » : l'équipe vient du nom du fichier (nom saisi + mots génériques de club seulement), comme pour une
colonne équipe (P2-1267). Jamais un nom plus court (P2-53), jamais un numéro, jamais un nom ambigu."""
from analytics import box_score
from analytics.app_bridge import padded_team_name, team_aliases, team_and_period_in_name, team_from_name

HEAD = "bonnet;nom;buts;tirs;exclusions\n"
ALIASES = team_aliases('Lille', 'Granville')


def test_box_score_file_named_with_club_acronym():
    rows, errors = box_score.parse_files([("LILLE_UC.csv", HEAD + "7;Dupont;2;4;1\n9;Martin;1;3;0\n"),
                                          ("Granville WP.csv", HEAD + "4;Roux;1;5;2\n"),
                                          ("Lille Universite Club - stats.csv", HEAD + "11;Petit;0;1;0\n")], ALIASES)
    assert errors == []
    assert sorted((r['equipe'], r['joueur']) for r in rows) == [('A', '11'), ('A', '7'), ('A', '9'), ('B', '4')]


def test_padded_name_never_shorter_numbered_or_ambiguous():
    nice = team_aliases('Granville', 'CN Nice')
    assert padded_team_name('nice', nice) is None  # P2-53 : plus court que le nom saisi
    assert team_from_name('Nice.csv', nice) is None
    assert padded_team_name('cn nice natation', nice) == 'B'
    assert team_from_name('Granville_2.csv', ALIASES) is None  # réserve ?
    assert team_from_name('Lille UC Granville WP.csv', ALIASES) is None  # deux équipes
    same_city = team_aliases('Lille', 'Lille Métropole')
    assert team_from_name('LILLE_UC.csv', same_city) is None  # « lille » aussi dans l'autre nom
    assert team_from_name('Lille Metropole.csv', same_city) == 'B'  # nom exact


def test_event_and_period_file_names():
    assert team_from_name('LILLE_UC.csv', ALIASES) == 'A'
    assert team_and_period_in_name('Granville WP Q1.csv', ALIASES) == ('B', '1')
    assert team_and_period_in_name('Stats LILLE UC 20-12-2026.csv', ALIASES)[0] == 'A'
    rows, errors = box_score.parse_files([("Granville WP Q1.csv", HEAD + "4;Roux;1;5;2\n")], ALIASES)
    assert rows == [] and errors  # un quart seul n'est jamais pris pour les totaux du match (P1-919)


def test_import_route_reads_box_score_files_named_with_club_acronyms():
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    r = client.post("/register", data={"name": "Box", "email": f"box-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": "Lille", "opponent": "Granville",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/codage/import",
                    files=[("files", ("LILLE_UC.csv", (HEAD + "7;Dupont;2;4;1\n9;Martin;1;3;0\n").encode(), "text/csv")),
                           ("files", ("Granville WP.csv", (HEAD + "4;Roux;1;5;2\n").encode(), "text/csv"))],
                    data={"mode": "remplacer"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="boxScoreSummary"' in html and "3 joueuses, buts 3 – 1" in html


def test_quarter_sheet_named_with_club_acronym():
    """« Buts Granville WP.csv » (Q1…Q4 sans statistique dans le tableau) : avant, statistique non reconnue (« buts wp »)."""
    from analytics import quarter_columns
    sheet = "bonnet;nom;Q1;Q2;Q3;Q4\n7;Dupont;1;0;1;0\n"
    for name, side in (("Buts Granville WP.csv", "B"), ("buts_LILLE_UC.csv", "A"), ("CN Granville exclusions.csv", "B")):
        text, said = quarter_columns.convert(name, sheet, ALIASES)
        rows, errors = box_score.parse_files([(name, text)], ALIASES)
        assert errors == [] and said == []
        stat = 'exclusions' if 'exclusions' in name else 'buts'
        assert [(r['equipe'], r['joueur'], r[stat]) for r in rows] == [(side, '7', 2)]
    assert quarter_columns.convert("Buts Granville 2.csv", sheet, ALIASES) is None  # numéro : jamais deviné
    same_city = team_aliases('Lille', 'Lille Métropole')
    assert quarter_columns.convert("Buts LILLE UC.csv", sheet, same_city) is None  # ambigu (P2-1267)
    text, _ = quarter_columns.convert("Buts Lille Metropole.csv", sheet, same_city)
    assert text.splitlines()[0] == 'B'  # nom le plus long lu d'abord (avant : A et B, aucune équipe)
