"""P2-329 : feuilles de TOTAUX (box score) allemandes, hongroises, croates/serbes, néerlandaises, espagnoles,
italiennes, russes et grecques lues (avant : refusées en bloc, aucune colonne « buts » reconnue)."""
import pytest

from analytics import box_score
from analytics.app_bridge import team_aliases

ALIASES = team_aliases('Nice', 'Lille')

SHEETS = {
    'de': 'Mannschaft;Nr;Spieler;Tore;Würfe;Hinausstellungen;Paraden\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nGesamt;;;5;11;3;9\n',
    'hu': 'Csapat;Sapkaszám;Név;Gólok;Lövések;Kiállítások;Védések\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nÖsszesen;;;5;11;3;9\n',
    'hr': 'Ekipa;Broj;Ime;Golovi;Šutevi;Isključenja;Obrane\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nUkupno;;;5;11;3;9\n',
    'sr': 'Екипа;Број;Име;Голови;Шутеви;Искључења;Одбране\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nУкупно;;;5;11;3;9\n',
    'nl': 'Ploeg;Nummer;Naam;Doelpunten;Schoten;Uitsluitingen;Reddingen\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nTotaal;;;5;11;3;9\n',
    'es': 'Equipo;Gorro;Nombre;Goles;Tiros;Expulsiones;Paradas\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nTotal;;;5;11;3;9\n',
    'it': 'Squadra;Calottina;Nome;Reti;Tiri;Espulsioni;Parate\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nTotale;;;5;11;3;9\n',
    'ru': 'Команда;Номер;Имя;Голы;Броски;Удаления;Сейвы\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nИтого;;;5;11;3;9\n',
    'el': 'Ομάδα;Αριθμός;Όνομα;Γκολ;Σουτ;Αποβολές;Αποκρούσεις\nNice;1;Durand;0;0;0;9\nNice;5;Martin;3;6;2;\n'
          'Lille;4;Petit;2;5;1;\nΣύνολο;;;5;11;3;9\n',
}


@pytest.mark.parametrize('lang', sorted(SHEETS))
def test_multilingual_box_score_read_with_exact_totals(lang):
    text = SHEETS[lang]
    assert box_score.is_box_score(text)
    checks, ignored = [], []
    rows, errors = box_score.parse_files([('feuille.csv', text)], ALIASES, ignored=ignored, total_checks=checks)
    assert errors == [] and ignored == [] and checks == []
    assert len(rows) == 3  # ligne de totaux jamais lue comme une joueuse
    martin = next(r for r in rows if r['joueur'] == '5')
    assert martin == {'equipe': 'A', 'joueur': '5', 'nom': 'Martin', 'buts': 3, 'tirs': 6, 'exclusions': 2}
    tot = box_score.team_totals(rows)
    assert tot['A'] == {'buts': 3, 'tirs': 6, 'exclusions': 2, 'arrets': 9}
    assert tot['B'] == {'buts': 2, 'tirs': 5, 'exclusions': 1}


def test_ambiguous_multilingual_headers_stay_unread():
    # « Tor » seul (but ou cage ?) et « Passes » (toutes passes ou décisives ?) : jamais devinés.
    text = 'Mannschaft;Nr;Tore;Tor;Pässe\nNice;5;3;1;7\n'
    ignored = []
    rows, errors = box_score.parse_files([('f.csv', text)], ALIASES, ignored=ignored)
    assert errors == [] and rows[0]['buts'] == 3 and 'passes_dec' not in rows[0]
    assert ignored and 'Tor' in ignored[0] and 'Pässe' in ignored[0]


def test_existing_synonyms_unchanged():
    for key, value in {'n': 'joueur', 'g': 'buts', 'to': 'pertes', 'min': 'minutes', 'team': 'equipe'}.items():
        assert box_score.SYNONYMS[key] == value


@pytest.mark.parametrize('header', ['Tore/Würfe', 'Gól/Lövés', 'Golovi/Šutevi', 'Голови/Шутеви', 'Doelpunten/Schoten',
                                    'Goles/Tiros', 'Reti/Tiri', 'Голы/Броски', 'Γκολ/Σουτ'])
def test_combined_goals_shots_column_multilingual_p2_331(header):
    text = f'Team;Cap;{header}\nNice;5;3/6\nLille;4;2-5\n'
    assert box_score.is_box_score(text)
    rows, errors = box_score.parse_files([('f.csv', text)], ALIASES)
    assert errors == []
    assert [(r['joueur'], r['buts'], r['tirs']) for r in rows] == [('5', 3, 6), ('4', 2, 5)]
