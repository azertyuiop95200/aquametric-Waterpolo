from tracking3d import feuille_import as fi


def test_csv_francais():
    txt = "Période;Chrono;Équipe;N°;Nom;Action\n1;07:38;Granville;11;DOROBANTU;Exclusion\n1;07:35;CNM;5;HARDY;But\n2;05:44;CNM;7;DI FRAJA;But penalty\n1;06:00;CNM;3;X;Tir arrêté\n"
    s, w = fi.parse(txt, "csv")
    ev = s["evenements"]
    assert [e["type"] for e in ev] == ["exclusion", "but", "but penalty"]
    assert ev[0]["temps_jeu_s"] == 22 and ev[0]["equipe"] == "A" and ev[1]["equipe"] == "B" and ev[1]["numero"] == 5
    assert s["score_final"] == {"A": 0, "B": 2} and s["effectifs"]["B"]["joueuses"]["5"] == "HARDY" and w


def test_minute_du_match():
    txt = "minute,team,player,event\n10,A,4 Smith,goal\n"
    s, _ = fi.parse(txt, "csv")
    e = s["evenements"][0]
    assert e["periode"] == 2 and e["temps_jeu_s"] == 120 and e["numero"] == 4 and e["nom"] == "Smith"


def test_texte_ffn():
    txt = "GRANVILLE WATERPOLO - CERCLE DES NAGEURS DE MARSEILLE\n1ère période\n07:38 GRANVILLE WATERPOLO n°11 Clara DOROBANTU Exclusion\n" \
          "2e période\n05:44 CERCLE DES NAGEURS DE MARSEILLE n°7 Lana DI FRAJA But penalty\n"
    s, _ = fi.parse(txt, "")
    a, b = s["evenements"]
    assert (a["periode"], a["equipe"], a["numero"], a["type"]) == (1, "A", 11, "exclusion")
    assert (b["periode"], b["equipe"], b["type"], b["chrono_restant"]) == (2, "B", "but penalty", "05:44")
    assert "DI FRAJA" in b["nom"]


def test_codage_aquametric():
    txt = "periode,chrono,equipe,joueur,type,issue\n3,04:00,B,9,tir,but\n3,03:00,A,2,exclusion,\n3,02:00,A,2,passe,reussie\n"
    s, _ = fi.parse(txt, "csv", {"A": "Granville", "B": "CNM"})
    assert [e["type"] for e in s["evenements"]] == ["but", "exclusion"] and s["evenements"][0]["equipe"] == "B"


def test_resume_wps_et_orientation():
    txt = "                  Elite         CERCLE DES NAGEURS DE MARSEILLE\n\n                   6      -                            20\n" \
          "Quarter Breakdown\n Q1: 0-4       Q2: 3-4\nwater-polo-stats.com\n#    Player    Pts    Goal\n3     Capucine Pillais     3     3      3\n"
    s, w = fi.parse(txt, "text")
    assert s["score_final"] == {"A": 6, "B": 20} and s["score_quarts"][1] == {"periode": 2, "A": 3, "B": 4}
    assert s["effectifs"]["A"]["joueuses"]["3"] == "Capucine Pillais" and w
    s = fi.orient(s, "CNM", "Elite")
    assert s["score_final"] == {"A": 20, "B": 6} and s["score_quarts"][0] == {"periode": 1, "A": 4, "B": 0}


def test_json_existant():
    import json
    from pathlib import Path
    raw = (Path(fi.__file__).parent / "data" / "ffn_gwp_cnm_145313867.json").read_text(encoding="utf-8")
    s, _ = fi.parse(raw, "json")
    assert len(s["evenements"]) == 56 and json.dumps(s)


def test_texte_noms_courts_donnes():
    txt = "GRANVILLE WATERPOLO - CERCLE DES NAGEURS DE MARSEILLE\n1ère période\n07:38 GRANVILLE WATERPOLO n°11 Clara DOROBANTU Exclusion\n" \
          "07:35 CERCLE DES NAGEURS DE MARSEILLE n°5 Erica HARDY But\n"
    s, _ = fi.parse(txt, "", {"A": "Granville", "B": "CNM"})
    s = fi.orient(s, "Granville", "CNM")
    assert [e["equipe"] for e in s["evenements"]] == ["A", "B"] and s["score_final"] == {"A": 0, "B": 1}
    s2, _ = fi.parse(txt, "", {"A": "CNM", "B": "Granville"})
    s2 = fi.orient(s2, "CNM", "Granville")
    assert [e["equipe"] for e in s2["evenements"]] == ["B", "A"]


def test_feuille_ffn_extranat():
    it = [(0, 30.8, 577.4, "Équipe : LILLE UC"), (0, 65.2, 428.4, "DE RYCKER Emelise"), (0, 225.1, 428.4, "9"),
          (0, 65.2, 441.4, "KISS Liza"), (0, 225.1, 441.4, "8"),
          (0, 31.2, 298.4, "Équipe : GRANVILLE WATERPOLO"), (0, 65.2, 179.4, "LAPINA Veronika"), (0, 225.1, 179.4, "7"),
          (0, 65.2, 192.4, "AIKEMA Emily"), (0, 225.1, 192.4, "6"),
          (0, 424.7, 490.9, "TEMPS"), (0, 464.3, 490.9, "B"), (0, 478.1, 490.9, "N"), (0, 491.9, 490.9, "CODE"),
          (0, 431.1, 478.9, "6'13"), (0, 464.8, 478.9, "9"), (0, 500.8, 478.9, "B"), (0, 529.2, 478.9, "1-0"),
          (0, 431.1, 466.9, "3'37"), (0, 464.8, 466.9, "8"), (0, 500.8, 466.9, "E"), (0, 529.2, 466.9, "1-0"),
          (0, 431.1, 454.9, "3'26"), (0, 478.8, 454.9, "7"), (0, 500.8, 454.9, "B"), (0, 529.2, 454.9, "1-1"),
          (0, 431.1, 442.9, "6'34"), (0, 478.8, 442.9, "6"), (0, 500.8, 442.9, "P"), (0, 529.2, 442.9, "1-1"),
          (0, 431.1, 430.9, "6'32"), (0, 464.8, 430.9, "9"), (0, 500.8, 430.9, "B"), (0, 529.2, 430.9, "2-1")]
    s, _ = fi.from_extranat(it)
    ev = s["evenements"]
    assert [(e["periode"], e["equipe"], e["numero"], e["type"]) for e in ev] == [
        (1, "A", 9, "but"), (1, "A", 8, "exclusion"), (1, "B", 7, "but"), (2, "B", 6, "faute penalty"), (2, "A", 9, "but penalty")]
    assert ev[0]["nom"] == "DE RYCKER Emelise" and ev[2]["nom"] == "LAPINA Veronika"
    assert s["effectifs"]["A"]["nom"] == "LILLE UC" and s["score_final"] == {"A": 2, "B": 1}


def test_periode_fichier():
    pf = fi.periode_fichier
    assert [pf("Quart 1 .mp4"), pf("Quart 2 .mp4"), pf("3 quart .mp4"), pf("4 quart .mp4")] == [1, 2, 3, 4]
    assert [pf("Q3.mp4"), pf("GWP CNM · Q4.mp4"), pf("2e période.mov"), pf("4ème quart-temps.mp4"), pf("match.mp4")] == [3, 4, 2, 4, None]
    assert pf("lille GWP 2026 · 3 quart .mp4") == 3 and pf("IMG_4107.mov") is None
