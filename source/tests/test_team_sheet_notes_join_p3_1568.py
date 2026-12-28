"""P3-1568 : liste « À vérifier » de la section « Tableau de totaux par équipe importé » : phrases jointes par « ; »
sans « ). ; » (lacune vue au passage 591)."""


def test_join_notes_strips_inner_full_stops():
    from match_stats_routes import _join_notes
    assert _join_notes(["P1 : a (b).", "P3, P4 : c (d)."]) == "P1 : a (b) ; P3, P4 : c (d)."
    assert _join_notes(["score du tableau 3 – 1", "équipe A : x"]) == "score du tableau 3 – 1 ; équipe A : x"
    assert _join_notes(["a", "b..."]) == "a ; b..."
    assert _join_notes(["a.", "b"]) == "a ; b."


def test_team_sheet_section_has_no_dot_before_semicolon():
    import test_team_sheets_by_period_with_actions_p2_798 as base
    sheets = {q: base._sheet() for q in range(1, 5)}
    sheets[2] = base._sheet("2;0")
    sheets[3] = base._sheet("2;0")  # deux écarts de période : deux phrases à joindre
    client, url = base._import(sheets, declare=True)
    sec = client.get(f"/matches/{int(url.split('/')[2])}/statistiques").text.replace("&#x27;", "'")
    sec = sec[sec.index('id="tableauEquipes"'):]
    sec = sec[:sec.index("</section>")]
    start = sec.index("À vérifier : ")
    line = sec[start:sec.index("</p>", start)]
    assert "P2 : Rouen 2 buts au tableau d'équipes de P2, 1 codé (tableau de la période comparé" in line, line
    assert "P3 : Rouen 2 buts" in line, line
    assert " ; " in line, line
    assert ". ;" not in line and ".." not in line, line
    assert line.endswith("."), line


def test_half_time_team_sheet_says_mi_temps_p3_1571():
    """P3-1571 (sonde 592, tableau d'équipes par mi-temps) : « MT1 : … (tableau de la période comparé aux buts codés de cette
    période) ; MT2 sans action codée : aucun but à son tableau de période » → « mi-temps »."""
    from analytics import box_score
    events = [{"periode": p, "type": "tir", "issue": "but", "equipe": "A"} for p in (1, 2)]
    msgs = box_score.period_goal_checks({1: {"A": 3, "B": 0}, 2: {"A": 0, "B": 0}}, events,
                                        {"A": "Granville", "B": "Lille"}, halves=True, doc="tableau")
    assert msgs == ["MT1 : Granville 3 buts au tableau d'équipes de MT1, 2 codés (tableau de la mi-temps comparé aux buts codés "
                    "de cette mi-temps).",
                    "MT2 sans action codée : aucun but à son tableau de mi-temps (les écarts de buts ne viennent pas de cette "
                    "mi-temps)."]


def test_import_note_no_longer_says_non_importee_p3_1570():
    """P3-1570 (sonde 592) : la note d'import disait « tableau de totaux par équipe enregistré tel quel » puis
    « feuille de totaux par équipe (non importée, …) » pour le même fichier : contradictoire."""
    import test_team_sheets_by_period_with_actions_p2_798 as base
    sheets = {q: base._sheet() for q in range(1, 5)}
    sheets[2] = base._sheet("2;0")
    client, url = base._import(sheets, declare=False)
    html = client.get(url).text
    assert "(non importée" not in html
