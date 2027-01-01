"""P2-2540 (lacune 693) : match YouTube capturé lien par lien, lectures du tableau recalées sur la chronologie du match
(chaque lecture porte ``partie``). Le rapport statistique (« chrono codé différent du tableau … entre 76 s et 80 s de
vidéo », « instant vidéo au saut de la vidéo ») et le contrôle du chrono codé (« passage absent de la vidéo (saut de la
vidéo à cet endroit) ») parlaient d'une seule vidéo : il y en a deux, et la fin de l'une suivie du début de l'autre est
le passage d'un lien au suivant. Vidéo importée / lien unique (sans ``partie``) : inchangé (tests P2-1514, P3-1680)."""
from types import SimpleNamespace

from analytics.cli import generate_report
from analytics.scoreboard_clock import coding_vs_board, usable_readings

NAMES = ("Granville", "Lille")


def _shift_obs(switch_at):
    out = []
    for s in range(0, 120, 4):
        a, b = (0, 0) if s < 30 else (1, 0) if s < 80 else (1, 1)
        out.append({"second": float(s), "period": 1, "clock_seconds": 120 - s, "home_score": a, "away_score": b,
                    "ocr_confidence": .9, "partie": 1 if s < switch_at else 2})
    return out


SHIFTED = ("periode,chrono,equipe,joueur,type,issue\n"
           "1,1:50,A,4,tir,arret\n1,1:30,A,4,tir,but\n1,1:10,B,7,tir,but\n1,0:20,A,5,tir,arret\n")


def test_but_decale_dans_la_chronologie_du_match():
    html, errors = generate_report(SHIFTED, team_names=NAMES, meta={"observations_tableau": _shift_obs(60)})
    assert not errors
    assert "(1–0 → 1–1, entre 76 s et 80 s de la chronologie du match) — temps en tête" in html
    assert "s de vidéo)" not in html.split('id="butsDecales"')[1].split("</span>")[0]


def test_but_decale_au_passage_d_un_lien_au_suivant():
    html, _ = generate_report(SHIFTED, team_names=NAMES, meta={"observations_tableau": _shift_obs(78)})
    assert ("entre 76 s et 80 s de la chronologie du match, au passage de la vidéo 1 à la vidéo 2 (lien suivant du "
            "match))") in html


JUMP_CSV = ("video_s,periode,chrono,equipe,joueur,type,issue\n"
            "30,1,1:00,A,4,tir,but\n91,2,7:55,A,4,tir,but\n130,2,5:20,B,9,tir,but\n")


def _jump_obs(parts=True):
    out = [{"second": 80.9 + k, "period": 1, "clock_seconds": 9 - k, "home_score": 1, "away_score": 0,
            "ocr_confidence": .9} for k in range(10)]
    out += [{"second": 93.2 + k, "period": 2, "clock_seconds": 356 - k, "home_score": 2, "away_score": 0,
             "ocr_confidence": .9} for k in range(12)]
    if parts:
        out = [dict(o, partie=1 if o["second"] < 91 else 2) for o in out]
    return out


def test_liste_des_buts_dit_le_passage_de_lien():
    html, errors = generate_report(JUMP_CSV, team_names=NAMES, meta={"observations_tableau": _jump_obs()})
    assert not errors
    assert ("instant codé au passage de la vidéo 1 à la vidéo 2 (lien suivant du match ; tableau lu P1 0:00 à 89,9 s "
            "puis P2 5:56 à 93,2 s de la chronologie du match) : chrono codé dans le moment du match filmé par aucun "
            "des deux liens") in html
    assert "instant vidéo au saut de la vidéo" not in html


def test_controle_du_chrono_dit_le_passage_de_lien():
    obs = _jump_obs()
    goal = {"video_s": 91.0, "periode": 2, "chrono": 475, "equipe": "A", "type": "tir", "issue": "but"}
    msgs = coding_vs_board([goal], usable_readings(obs), {"A": "Granville", "B": "Lille"}, observations=obs)
    assert len(msgs) == 1, msgs
    assert ("Granville but codé P2 7:55 à 91 s de la chronologie du match : le tableau lit P1 0:00 à 89,9 s (fin de la "
            "vidéo 1) puis P2 5:56 à 93,2 s (début de la vidéo 2)") in msgs[0], msgs[0]
    assert "saut de la vidéo" not in msgs[0]
    plain = coding_vs_board([goal], usable_readings(_jump_obs(False)), {"A": "Granville", "B": "Lille"},
                            observations=_jump_obs(False))
    assert "(saut de la vidéo à cet endroit)" in plain[0] and "chronologie du match" not in plain[0]


def test_chronologie_de_la_page_resultat(monkeypatch):
    import match_stats_routes
    from analysis_result_clean_v2 import _mark_off_video
    monkeypatch.setattr(match_stats_routes, "_score_observations", lambda db, match: _jump_obs())
    monkeypatch.setattr(match_stats_routes, "_period_length_set", lambda db, match_id, observations=None: False)
    summary = {"timeline": [{"periode": 2, "chrono": "07:55", "equipe": "A", "video_s": 91.0}]}
    _mark_off_video(None, SimpleNamespace(id=1), SimpleNamespace(csv_text=JUMP_CSV), summary, {}, None, None)
    assert summary["timeline"][0]["hors_video_passage"] == "de la vidéo 1 à la vidéo 2"
