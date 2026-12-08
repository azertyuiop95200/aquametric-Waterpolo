"""P1-272 : plusieurs buts en supériorité pendant les 4 min qui suivent UNE brutalité adverse.

Le compte d'occasions reste un plancher (attaques en surnombre ratées de ces 4 min non codées, % non mesuré), mais la
raison affichée n'est plus « exclusions non codées » : aucune exclusion ne manque, la brutalité donne 4 min de
supériorité qu'un but n'interrompt pas (World Aquatics)."""
from analytics import advanced
from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.cli import generate_report
from analytics.events import compute, load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
# Brutalité de Nice (A) à P2 06:00 ; Lille (B) marque 2 buts en supériorité dans les 4 min (penalty de la brutalité à part).
BRUT = ("2,6:00,A,5,brutality,,\n2,6:00,B,7,tir,but,penalty\n2,5:10,B,9,tir,but,superiorite\n"
        "2,3:20,B,10,tir,but,superiorite\n2,3:00,A,3,tir,arret,jeu_place\n")


def _csv(body):
    _, rows, errors, _ = merge_csv_files([("m.csv", (HEAD + body).encode())])
    assert not errors
    return rows_to_csv(rows)


def test_floor_reason_is_brutality():
    csv = _csv(BRUT)
    S = compute(load_events(csv)[0])
    lille, nice = S['equipes']['B'], S['equipes']['A']
    assert lille['sup_occasions'] == 2 and lille['sup_occasions_plancher'] is True and lille['sup_pct'] is None
    assert lille['sup_occasions_plancher_brutalite'] is True
    assert nice['inf_occasions_plancher_brutalite'] is True
    html, err = generate_report(csv, team_names=('Nice', 'Lille'))
    assert not err
    assert '2/≥2 · % non mesuré (brutalité : 4 min de surnombre)' in html
    assert '(exclusions non codées)' not in html
    assert 'sur au moins 2 (brutalité : 4 min de supériorité, attaques ratées non comptées, % non mesuré)' in html
    fam = {r['famille']: r for r in advanced.coverage(load_events(csv)[0])}['Supériorité, infériorité, transitions']
    assert fam['statut'] == 'Partiel' and 'brutalité' in fam['prerequis'] and 'exclusions adverses' not in fam['prerequis']


def test_goal_after_four_minutes_keeps_generic_reason():
    # 2e but à P2 01:30 (4 min 30 après la brutalité) : hors fenêtre -> une exclusion manque bien.
    body = BRUT.replace("2,3:20,B,10,tir,but,superiorite", "2,1:30,B,10,tir,but,superiorite")
    csv = _csv(body)
    S = compute(load_events(csv)[0])
    assert S['equipes']['B']['sup_occasions_plancher'] is True
    assert S['equipes']['B']['sup_occasions_plancher_brutalite'] is False
    html, _ = generate_report(csv, team_names=('Nice', 'Lille'))
    assert '2/≥2 · % non mesuré (exclusions non codées)' in html


def test_plain_exclusion_keeps_generic_reason():
    body = BRUT.replace("2,6:00,A,5,brutality,,\n2,6:00,B,7,tir,but,penalty\n", "2,6:00,A,5,exclusion,,\n")
    S = compute(load_events(_csv(body))[0])
    assert S['equipes']['B']['sup_occasions_plancher'] is True
    assert S['equipes']['B']['sup_occasions_plancher_brutalite'] is False


def test_window_spanning_next_period():
    # Brutalité à P1 01:00 : buts en supériorité à P1 00:30 et P2 06:30 (3 min 30 de jeu après) -> expliqués.
    body = "1,1:00,A,5,brutality,,\n1,0:30,B,9,tir,but,superiorite\n2,6:30,B,10,tir,but,superiorite\n"
    S = compute(load_events(_csv(body))[0])
    assert S['equipes']['B']['sup_occasions_plancher'] is True
    assert S['equipes']['B']['sup_occasions_plancher_brutalite'] is True


def _checks(body):
    from analytics.consistency import checks
    return checks(load_events(_csv(body))[0], names={'A': 'Nice', 'B': 'Lille'})


def test_consistency_no_missing_exclusion_after_brutality_p1_273():
    """P1-273 : le contrôle 4b ne signale plus « exclusions probablement non codées » pour 2 buts dans les 4 min."""
    assert not [m for m in _checks(BRUT) if 'probablement non codées' in m]
    assert not [m for m in _checks("1,1:00,A,5,brutality,,\n1,0:30,B,9,tir,but,superiorite\n"
                                   "2,6:30,B,10,tir,but,superiorite\n") if 'probablement non codées' in m]


def test_consistency_still_flags_outside_window_p1_273():
    body = BRUT.replace("2,3:20,B,10,tir,but,superiorite", "2,1:30,B,10,tir,but,superiorite")
    assert [m for m in _checks(body) if 'Lille' in m and 'probablement non codées' in m]
    plain = BRUT.replace("2,6:00,A,5,brutality,,\n2,6:00,B,7,tir,but,penalty\n", "2,6:00,A,5,exclusion,,\n")
    assert [m for m in _checks(plain) if 'Lille' in m and 'probablement non codées' in m]
