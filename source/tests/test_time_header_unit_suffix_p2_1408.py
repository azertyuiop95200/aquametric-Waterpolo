"""P2-1408 : unité / format écrit derrière un en-tête de temps (« Temps restant (s) », « Chrono (mm:ss) ») : colonne lue."""
from analytics.app_bridge import _canon_header, merge_csv_files


def test_time_headers_with_unit_or_format_are_read():
    assert _canon_header('Chrono (mm:ss)') == 'chrono'
    assert _canon_header('Temps restant (s)') == 'temps_restant'
    assert _canon_header('Temps restant (sec)') == 'temps_restant'
    assert _canon_header('Temps écoulé (mm:ss)') == 'temps_ecoule'
    assert _canon_header('Clock (mm:ss)') == 'clock'
    assert _canon_header('Temps vidéo (hh:mm:ss)') == 'temps_video'
    # Temps au sens non précisé : reste ambigu (le sens est demandé, jamais deviné).
    assert _canon_header('Time (s)') == 'time'
    assert _canon_header('Temps (en secondes)') == 'temps'


def test_minutes_unit_and_non_time_headers_unchanged():
    assert _canon_header('Chrono (min)') == 'chrono_(min)'  # minutes entières : jamais lues comme des secondes
    assert _canon_header('Joueur(s)') == 'joueur(s)'  # pluriel d'un en-tête qui n'est pas un temps : inchangé


def test_journal_with_unit_headers_imported():
    text = ("Période,Temps restant (s),Equipe,Bonnet,Action,Résultat,Temps vidéo (s)\n"
            "1,450,A,5,tir,but,72\n1,370,B,9,tir,arrêté,160\n")
    csv_text, rows, errors, _dup = merge_csv_files([('journal.csv', text)])[:4]
    assert errors == []
    lines = csv_text.strip().splitlines()[1:]
    assert lines[0].startswith('1,450,A,5,tir,but,') and ',72,' in lines[0]
    assert lines[1].startswith('1,370,B,9,tir,arret,') and ',160,' in lines[1]


def test_ambiguous_time_with_unit_asks_then_uses_declared_meaning():
    text = "Période,Temps (s),Equipe,Bonnet,Action,Résultat\n1,30,A,5,tir,but\n"
    _csv, _rows, errors, _dup = merge_csv_files([('j.csv', text)])[:4]
    assert errors and 'chrono' in errors[0] and 'temps' in errors[0]
    csv_text, _rows, errors, _dup = merge_csv_files([('j.csv', text)], time_column='_ecoule')[:4]
    assert errors == []
    assert csv_text.strip().splitlines()[1].startswith('1,7:30,A,5,tir,but')
