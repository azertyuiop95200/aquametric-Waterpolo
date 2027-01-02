"""Clean evidence-first match report.

The UI must never turn absence of evidence into a sporting zero. Only verified
Event rows are shown as measured counts; Vision/OCR candidates are clearly
separate and all other values render as non measured.
"""
from __future__ import annotations

from types import SimpleNamespace
from services.candidate_text import fr_summary
from services.measurement_report import observed_report

from fastapi import Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from db import get_db
from analysis_product_routes import TEMPLATES, _owned_match
from services.rating_labels import category_label  # P3-73
from services.analysis_product import analysis_snapshot
from services.deep_analysis_sequences import sequence_gallery, sequence_summary
from services.video import youtube_embed
from services.capture_report_progress import report_progress


def _verified_side(events: list[dict], perspective: str) -> dict:
    rows = [SimpleNamespace(**row) for row in events if row.get("perspective") == perspective]
    basic = observed_report(rows)["basic"]
    basic["verified_events"] = basic["events"]
    total_recoveries = (basic["recoveries"] or 0) + (basic["interceptions"] or 0)
    basic["recoveries"] = total_recoveries if basic["events"] else None
    return basic


def _period_rows(snapshot: dict) -> list[dict]:
    rows = []
    for index, raw in enumerate(snapshot.get("automatic", {}).get("periods", []) or [], start=1):
        if isinstance(raw, dict):
            number = raw.get("period")
            # P1-336 : numéro lu au tableau gardé à part (périodes du rapport statistique) ; affiché « Période 2 »
            # au lieu d'un « 2 » seul, lu comme un nombre de périodes.
            number = number if isinstance(number, int) and not isinstance(number, bool) and 1 <= number <= 4 else None
            rows.append({
                "number": number,
                "label": raw.get("label") or raw.get("name") or (f"Période {number}" if number else raw.get("period")) or f"P{index}",
                "start": raw.get("start_second", raw.get("start")),
                "end": raw.get("end_second", raw.get("end")),
                "confidence": raw.get("confidence_label") or raw.get("confidence") or "candidat",
            })
        else:
            rows.append({"label": f"P{index}", "start": None, "end": None, "confidence": "candidat"})
    return rows


def _video_parts(match) -> list[dict]:
    """Parties d'origine d'une vidéo assemblée (plusieurs fichiers importés pour un même match)."""
    if match.video_source != "upload" or not match.video_path:
        return []
    from pathlib import Path
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import read_manifest
    manifest = read_manifest(UPLOAD_DIR / Path(match.video_path).name)
    return list((manifest or {}).get("parts") or [])


def _video_near_duplicates(match) -> list[dict]:
    """P1-2632 : parties d'une vidéo assemblée probablement identiques (même passage importé deux fois, réencodé)."""
    if match.video_source != "upload" or not match.video_path:
        return []
    from pathlib import Path
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import read_manifest
    manifest = read_manifest(UPLOAD_DIR / Path(match.video_path).name)
    return list((manifest or {}).get("near_duplicates") or [])


def _video_overlapping_parts(match, snapshot: dict | None = None) -> list[str]:
    """P1-2640 : passages communs à deux parties de durées différentes (copie recoupée, fichiers qui se chevauchent) ;
    paire déjà dite par le recouvrement mesuré au tableau (diagnostic, P2-1470) non répétée."""
    if match.video_source != "upload" or not match.video_path:
        return []
    from pathlib import Path
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import overlap_sentences, read_manifest
    board = ((snapshot or {}).get("diagnostics") or {}).get("uploaded_overlaps") if isinstance(snapshot, dict) else None
    return overlap_sentences(read_manifest(UPLOAD_DIR / Path(match.video_path).name), board)


def _single_video_name(match, parts: list[dict]) -> str:
    """P2-2570 : nom d'origine d'une vidéo importée seule (« Q3.mp4 »), gardé par P1-2562 — la page disait seulement
    « Fichier vidéo importé. ». Vide pour une vidéo assemblée (ses fichiers sont dans le tableau des parties), un lien,
    ou une vidéo importée avant P1-2562 (nom technique d'enregistrement : jamais affiché)."""
    if parts or match.video_source != "upload" or not match.video_path:
        return ""
    from pathlib import Path
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import display_name
    name = display_name(UPLOAD_DIR / Path(match.video_path).name)
    return "" if name == "vidéo importée au départ" else name


def _with_video_part(rows, parts: list[dict]) -> list:
    """P2-224 : vidéo assemblée depuis plusieurs fichiers — chaque extrait / candidat indique le fichier d'origine et
    l'instant dans ce fichier (sinon « 00:21 » ne se retrouve que dans la vidéo assemblée, pas dans les fichiers du
    club). Une fenêtre qui chevauche deux fichiers est signalée."""
    if len(parts) < 2:
        return list(rows or [])
    from services.video_parts import part_at
    manifest = {"parts": parts}
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            out.append(row)
            continue
        try:
            second = float(row.get("second") or 0)
        except (TypeError, ValueError):
            out.append(row)
            continue
        part = part_at(manifest, second)
        if not part:
            out.append(row)
            continue
        info = {"index": part.get("index"), "name": part.get("name") or "", "local_second": part["local_second"]}
        end = row.get("end_second")
        try:
            end_part = part_at(manifest, max(second, float(end) - 0.05)) if end is not None else None
        except (TypeError, ValueError):
            end_part = None
        extra = {}
        if end_part and end_part.get("index") != part.get("index"):
            info["spans_to"] = end_part.get("index")
            from services.youtube_parts import JUMP_TXT
            for key in ("summary", "clip_note", "note"):  # P2-2553 : « (saut de la vidéo) » = passage d'un fichier au suivant
                text = row.get(key)
                if isinstance(text, str) and JUMP_TXT in text:
                    name = f" « {end_part.get('name')} »" if end_part.get("name") else ""
                    extra[key] = text.replace(JUMP_TXT, f" de vidéo plus tard (passage du fichier {part.get('index')} au "
                                                        f"fichier {end_part.get('index')}{name}) :")
        out.append({**row, **extra, "video_part": info})
    return out


def _timeline_parts(db, match) -> list[dict]:
    """P2-246 / P2-248 : parties d'un match en plusieurs vidéos, pour situer un instant de la chronologie du match.

    Fichiers importés (manifeste) → ``kind`` « fichier » ; sinon liens YouTube calés → ``kind`` « partie »
    (seulement les parties dont le début est connu). [] pour une seule vidéo. Jamais bloquant."""
    try:
        parts = _video_parts(match) if match is not None else []
        if len(parts) >= 2:
            return [{"index": p.get("index") or i + 1, "name": p.get("name") or "", "offset": float(p.get("offset") or 0),
                     "duration": p.get("duration"), "kind": "fichier"} for i, p in enumerate(parts)]
        if db is None or match is None or getattr(match, "video_path", None):
            return []
        from match_stats_routes import _youtube_parts as stored
        from services.youtube_parts import offsets
        links = stored(db, match.id)
        if len(links) < 2:
            return []
        known = offsets(links)
        return [{"index": i + 1, "name": links[i].get("video_id") or "", "offset": float(known[i]),
                 "duration": links[i].get("duration_s"), "kind": "partie"} for i in range(min(len(known), len(links)))]
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception("parties vidéo non lues (match %s)", getattr(match, "id", "?"))
        return []


def _part_info(second, parts: list[dict]) -> dict | None:
    """Partie contenant un instant du match et instant local ; None si hors des parties connues (jamais deviné)."""
    if second is None or len(parts) < 2:
        return None
    try:
        second = float(second)
    except (TypeError, ValueError):
        return None
    for i in range(len(parts) - 1, -1, -1):
        p = parts[i]
        if second >= p["offset"]:
            local = second - p["offset"]
            try:
                duration = float(p.get("duration")) if p.get("duration") is not None else None
            except (TypeError, ValueError):
                duration = None
            if i == len(parts) - 1 and duration is not None and local > duration + 0.5:
                return None  # au-delà de la dernière partie connue
            return {"index": p["index"], "name": p.get("name") or "", "local_second": round(local, 3), "kind": p["kind"]}
    return None


def _video_journal_notice(db, match) -> str:
    """P1-1467 : journal à temps vidéo gardé en attente de la lecture du tableau (avis / bouton de la page Statistiques)."""
    try:
        from match_stats_routes import _video_journal_notice as notice
        return notice(db, match).replace("margin:10px 28px;", "margin:10px 0;", 1)
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return ""


def _stats_summary(db, match, snapshot: dict | None = None) -> dict | None:
    """Résumé du codage statistique (score codé, couverture des 12 familles) ; None sans codage."""
    from analytics.app_bridge import coding_summary, score_check, unfilmed_goal_pieces
    from analytics.rules import rules_for
    from match_stats_routes import _coding, _names, _period_settings, match_pool
    from services.analysis_product import _explicit_period_s
    coding = _coding(db, match.id)
    if not coding or not coding.event_count:
        return None
    names = dict(zip(("A", "B"), _names(match, coding)))
    period_s, overtime_s = _period_settings(db, match.id)
    readings = ((snapshot or {}).get("automatic") or {}).get("observations") or []
    try:  # P2-2552 : vidéo assemblée de fichiers importés : lectures étiquetées par fichier (copies)
        from match_stats_routes import _tag_file_parts
        from services.analysis_product import _uploaded_file_parts
        readings = _tag_file_parts(list(readings), _uploaded_file_parts(match))
    except Exception:  # noqa: BLE001 — jamais bloquant
        pass
    summary = coding_summary(coding.csv_text, names=names, period_s=period_s, overtime_s=overtime_s, readings=readings,
                             pool=match_pool(db, match), rules=rules_for(match.match_date),  # P1-333, P1-888
                             set_period_s=_explicit_period_s(db, match, readings))  # P2-1528
    if summary:
        summary["names"] = names
        ocr = ((snapshot or {}).get("diagnostics") or {}).get("latest_repeated_score")
        from services.analysis_diagnostics import coded_team_side
        a_side = coded_team_side(names, ocr)
        diag = (snapshot or {}).get("diagnostics") or {}
        end_score = None
        if diag.get("video_end_unfilmed"):  # P2-1484 : score codé à la fin de la vidéo arrêtée avant la fin du match
            from analytics.app_bridge import coded_score_at_video_end
            from analytics.events import load_events
            end_rows, _errors = load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
            end_score = coded_score_at_video_end(end_rows, diag["video_end_unfilmed"], period_s, overtime_s)
            from analytics.app_bridge import coding_bounded_by_video_end  # P2-1507
            bounded = coding_bounded_by_video_end(end_rows, diag["video_end_unfilmed"], period_s, overtime_s)
        else:
            bounded = None
        start_coded = None
        if diag.get("video_start_clock"):  # P2-1487
            from analytics.app_bridge import coded_score_at_video_start
            from analytics.events import load_events
            start_rows, _errors = load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
            start_coded = coded_score_at_video_start(start_rows, diag["video_start_clock"], period_s, overtime_s)
        reading_coded = None
        if ocr and ocr.get("second") is not None:  # P2-1490 : score codé (instants vidéo) à la dernière lecture du tableau
            from analytics.app_bridge import coded_score_at_reading
            from analytics.events import load_events
            reading_rows, _errors = load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
            reading_coded = coded_score_at_reading(reading_rows, ocr.get("second"),
                                                   same_seconds=diag.get("latest_same_seconds"))  # P2-1493
        summary["score_check"] = score_check(summary["score"], ocr, summary.get("shootout"), summary.get("missing_periods"),
                                             a_side=a_side,  # P2-577
                                             start_score=diag.get("video_start_score"),  # P2-1461
                                             later_uncertain=diag.get("later_uncertain_scores"),  # P2-1478
                                             end_score=end_score, start_coded=start_coded,
                                             reading_coded=reading_coded, video_end_bounded=bounded,
                                             unfilmed_pieces=unfilmed_goal_pieces(diag),  # P1-1526
                                             capture_short=(diag.get("video_end_unfilmed") or {}).get("capture_short"))  # P3-2191
        try:  # P2-2290 : buts rejetés au dernier import qui peuvent expliquer l'écart avec le tableau
            from analytics.app_bridge import rejected_goals_note
            from match_stats_routes import _rejected_goals, _rejected_goals_board_longer
            summary["score_check"] = rejected_goals_note(summary["score_check"], summary["score"], ocr, a_side,
                                                         _rejected_goals(match, coding), names,
                                                         board_longer=_rejected_goals_board_longer(db, match, coding))
        except Exception:  # noqa: BLE001 — une précision facultative ne casse jamais la page
            pass
        if (summary.get("score_check") or {}).get("message"):  # P3-2660 : bloc « Statistiques complètes » en « P2 »
            from match_stats_routes import _p_periods
            summary["score_check"] = {**summary["score_check"],
                                      "message": _p_periods(str(summary["score_check"]["message"]))}
        if a_side and readings:  # P2-1387 : but codé pour l'autre équipe que celle du but lu au tableau au même moment
            from analytics.events import load_events
            from analytics.scoreboard_clock import coded_goal_team_mismatch
            rows, _errors = load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
            summary["coherence"] = list(summary.get("coherence") or []) + coded_goal_team_mismatch(rows, readings, a_side, names)
        _mark_off_video(db, match, coding, summary, diag, period_s, overtime_s)  # P2-1527
        summary["last_import_rejected"] = _last_import_rejected(match, coding)  # P2-796
        try:  # P2-2604 : but lu au tableau dont le but codé a été rejeté à l'import : nommé (comme la page Statistiques)
            from match_stats_routes import _rejected_goal_rows
            rejected_rows = _rejected_goal_rows(match, coding)
            if rejected_rows and readings and summary.get("coherence"):
                from analytics.events import load_events
                from analytics.scoreboard_clock import board_goals_messages
                from services.analysis_product import _explicit_period_s
                _rows2, _errs2 = load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
                _ps = _explicit_period_s(db, match, readings)
                before = board_goals_messages(_rows2, readings, names, placed_goals=True, period_s=_ps)
                after = board_goals_messages(_rows2, readings, names, placed_goals=True, period_s=_ps,
                                             rejected=rejected_rows)
                swap = {old: new for old, new in zip(before, after) if old != new}
                if swap and len(before) == len(after):
                    summary["coherence"] = [swap.get(m, m) for m in summary["coherence"]]
        except Exception:  # noqa: BLE001 — précision facultative
            pass
        try:  # P1-2163 : lignes du codage enregistré que le calcul ne compte pas (durée de période réglée après l'import…)
            from analytics.events import load_events
            from match_stats_routes import coding_rows_not_counted
            _rows, _errs = load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
            summary["rows_not_counted"] = coding_rows_not_counted(coding.csv_text or "", _errs, _names(match, coding))
            summary["rows_not_counted_clock"] = any("chrono invalide" in x for x in summary["rows_not_counted"])
        except Exception:  # noqa: BLE001 — résumé sans ce rappel
            summary["rows_not_counted"] = []
        _place_untimed_on_board(summary, snapshot)  # P2-1482
        parts = _timeline_parts(db, match)
        if len(parts) >= 2 and summary.get("timeline"):  # P2-246 / P2-248 : vidéo d'origine de chaque instant codé
            summary["timeline"] = [{**e, "video_part": _part_info(e.get("video_s") if e.get("video_s") is not None
                                                                   else (e.get("board_s") or {}).get("second"), parts)}
                                   for e in summary["timeline"]]
    return summary


def _place_untimed_on_board(summary: dict, snapshot: dict | None) -> None:
    """P2-1482 : événements codés de la page résultat sans instant vidéo (capture d'un lien, fichier de stats sans
    video_s) : ``board_s`` = {second, low, high}, premier instant où le tableau lu affiche leur période et leur chrono
    (même règle que la chronologie unifiée, P2-1479) ; lien « ≈ » à vérifier, rien n'est écrit dans le codage. Jamais
    d'après une analyse d'une ancienne vidéo."""
    board = _board_readings_for_coded((snapshot or {}).get("automatic") or {})
    if not board or not summary.get("timeline"):
        return
    from services.unified_timeline import _board_placed
    for e in summary["timeline"]:
        if e.get("video_s") is None and e.get("situation") != "tirs_au_but":
            placed = _board_placed(e, board)
            if placed:
                e["board_s"] = placed


def _mark_off_video(db, match, coding, summary, diag, period_s, overtime_s) -> None:
    """P2-1527 : action codée avec un instant vidéo mais au chrono situé dans un morceau absent de la vidéo (morceaux
    prouvés du diagnostic et débuts de période supposés, comme la page Statistiques) : ``hors_video`` = morceau, dit
    sous son lien « ▶ » de la chronologie codée (le lien n'y montre pas l'action). Jamais bloquant."""
    try:
        from analytics.cli import assumed_period_starts, events_in_unfilmed
        from analytics.events import PERIOD_S, load_events
        from analytics.report import _gap_span
        from match_stats_routes import _period_length_set, _score_observations
        rows, _errors = load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
        trous = list(diag.get("unfilmed_gaps") or [])
        observations = _score_observations(db, match)
        if observations:
            extra = assumed_period_starts(observations, rows, period_s or PERIOD_S, overtime_s, known=trous)
            if _period_length_set(db, match.id, observations):  # P2-2190
                extra = [dict(g, length_set=True) for g in extra]
            trous += extra
        key_of = lambda e: (e["periode"], f"{int(e['chrono']) // 60:02d}:{int(e['chrono']) % 60:02d}",  # noqa: E731
                            e["equipe"], e["video_s"])
        spans, jumps = {}, {}
        from analytics.scoreboard_clock import board_change_at_video
        for e, hole in (events_in_unfilmed(rows, trous, rows, period_s, overtime_s) if trous else []):
            spans[key_of(e)] = _gap_span(hole)
            seen = board_change_at_video(e.get("video_s"), observations) if e.get("issue") == "but" else None
            if seen:  # P2-2272 : le but se voit à son instant vidéo codé, c'est le chrono codé qui est à vérifier
                spans[key_of(e)] = {"span": _gap_span(hole), "seen": seen}
        if observations:  # P3-1680 : instant vidéo au saut de la vidéo, chrono codé dans le passage absent (P3-1670)
            from analytics.events import period_label
            from analytics.scoreboard_clock import _fr, _mmss, link_switch_parts, unfilmed_jump_span, usable_readings
            readings = usable_readings(observations)
            passages = {}
            for e in rows:
                k = key_of(e) if e.get("video_s") is not None else None
                span = None if k is None or k in spans else unfilmed_jump_span(e, readings)
                if span:
                    a, b = span
                    jumps[k] = (f"tableau lu {period_label(a[1])} {_mmss(a[2])} à {_fr(round(a[0], 1))} s puis "
                                f"{period_label(b[1])} {_mmss(b[2])} à {_fr(round(b[0], 1))} s")
                    sw = link_switch_parts(observations, a[0], b[0])
                    if sw:  # P2-2540 : fin d'un lien YouTube du match, début du suivant (pas un saut dans une vidéo)
                        passages[k] = f"de la vidéo {sw[0]} à la vidéo {sw[1]}"
        else:
            passages = {}
        from analytics.scoreboard_clock import _link_parts_of
        multi_link = bool(observations) and bool(_link_parts_of(observations))  # P2-2545
        for t in summary.get("timeline") or []:
            key = (t.get("periode"), t.get("chrono"), t.get("equipe"), t.get("video_s"))
            if multi_link and (spans.get(key) or jumps.get(key)):
                t["hors_video_liens"] = True
            if isinstance(spans.get(key), dict):
                from analytics.scoreboard_clock import _fr
                seen = spans[key]["seen"]
                t["hors_video_vu"] = {"span": spans[key]["span"], "before": f"{seen[2][0]}-{seen[2][1]}",
                                      "after": f"{seen[3][0]}-{seen[3][1]}", "from": _fr(round(seen[0], 1)),
                                      "to": _fr(round(seen[1], 1))}
            elif spans.get(key):
                t["hors_video"] = spans[key]
            elif jumps.get(key):
                t["hors_video_saut"] = jumps[key]
                if passages.get(key):
                    t["hors_video_passage"] = passages[key]
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return


def _last_import_rejected(match, coding) -> dict | None:
    """P2-796 : lignes rejetées au dernier import, rappelées sur la page résultat. Elle affichait « tirs 10 – 14 » sans
    dire que 6 tirs rejetés manquaient (réussite au tir surestimée), ce que seul le rapport statistique disait."""
    try:
        from match_stats_routes import _last_import_rejections
        found = _last_import_rejections(match)
    except Exception:
        return None
    if not found:
        return None
    data, count, _ = found
    shots = (data.get("summary") or {}).get("rejected_shots")
    n_shots = n_goals = 0
    if isinstance(shots, dict):
        for d in shots.values():
            try:
                n_shots += max(0, int((d or {}).get("tirs") or 0)) if isinstance(d, dict) else 0
                n_goals += max(0, int((d or {}).get("buts") or 0)) if isinstance(d, dict) else 0  # P3-2171
            except (TypeError, ValueError):
                pass
    try:  # P3-2130 : lignes reprises de l'import précédent
        from match_stats_routes import _rejected_count_text
        text = _rejected_count_text(data, int(count))
    except Exception:
        text = ""
    return {"count": int(count), "shots": n_shots, "goals": min(n_goals, n_shots), "at": str(data.get("at") or ""), "text": text,
            "changed": data.get("revision") != int(getattr(coding, "revision", 0) or 0)}


def _timebase_notice(db, match) -> str:
    """P1-318 : instants du codage relevés sur le lien YouTube avant l'import du fichier vidéo."""
    from match_stats_routes import _timebase_notice as notice
    return notice(db, match)


def _youtube_parts(db, match) -> list[dict]:
    """Liens YouTube d'un match en plusieurs vidéos, avec leur début dans la chronologie (None = non calé)."""
    if match.video_path:
        return []
    from match_stats_routes import _youtube_parts as stored
    from services.youtube_parts import offsets
    parts = stored(db, match.id)
    if len(parts) < 2:
        return []
    known = offsets(parts)
    captures = _part_captures(db, match)
    return [dict(p, number=i + 1, start_s=known[i] if i < len(known) else None, capture=captures.get(i + 1))
            for i, p in enumerate(parts)]


def _capture_session_finished(session_id) -> bool:
    """P2-1226 : session de capture TERMINÉE (marqueur de rapport, enrichissement fini ou échoué). Sans marqueur lisible :
    False (en cours, ou inconnu — jamais présenté comme « terminée sans mesure »)."""
    try:
        from pathlib import Path
        from analysis_product_routes import CAPTURE_SESSION_ROOT
        from capture_turbo_routes_v16 import _read_report_marker
        name = Path(str(session_id or "")).name
        if not name or name in {".", ".."}:
            return False
        return _read_report_marker(CAPTURE_SESSION_ROOT / name).get("enrichment_status") in {"complete", "failed"}
    except Exception:
        return False


def _part_captures(db, match) -> dict:
    """Dernière capture d'onglet de chaque partie YouTube (P2-18) : durée lue, candidats recalés (à vérifier)."""
    try:
        from sqlalchemy import select
        from match_stats_models import MatchCapturePart
        from models import AutonomousEventCandidate, VisionAnalysis
        from services.youtube_parts import shift_candidates
        rows = db.scalars(select(MatchCapturePart).where(MatchCapturePart.match_id == match.id)
                          .order_by(MatchCapturePart.id)).all()
    except Exception:
        return {}
    try:
        from match_stats_routes import _youtube_parts
        from services.youtube_parts import capture_offset
        parts = _youtube_parts(db, match.id)
    except Exception:
        return {}
    out = {}
    for row in rows:  # la plus récente de chaque partie gagne…
        offset = capture_offset(parts, int(row.part or 0), row.offset_s)
        if offset is None:  # P1-125 : vidéo retirée de la liste, ou début de la partie pas encore calé
            continue
        if not (row.vision_id or row.autonomous_id):
            finished = _capture_session_finished(row.session_id)
            previous = out.get(int(row.part))
            if previous and previous.get("analysed"):
                # P2-1226 : … sauf une capture plus récente SANS analyse : la capture analysée précédente reste celle
                # affichée (c'est aussi celle que le rapport agrégé utilise, ``_youtube_parts_aggregate``).
                previous["latest_empty"] = "finished" if finished else "pending"
                continue
            out[int(row.part)] = {"offset_s": offset, "duration_s": None, "active_s": None, "candidate_count": 0,
                                  "candidates": [], "analysed": False, "finished_empty": finished}
            continue
        vision = db.get(VisionAnalysis, row.vision_id) if row.vision_id else None
        candidates = []
        if row.autonomous_id:
            candidates = [{"second": float(c.second or 0), "event_type": c.event_type,
                           "confidence_label": c.confidence_label, "summary": fr_summary(c.summary),
                           "score_change": _candidate_score_change(c.evidence_json)}
                          for c in db.scalars(select(AutonomousEventCandidate)
                                              .where(AutonomousEventCandidate.analysis_id == row.autonomous_id)
                                              .order_by(AutonomousEventCandidate.second)).all()]
        # P3-1930 : capture ouverte au curseur du lien (&t=465s) : « 1:30 lues » disait seulement la durée, pas quelle
        # portion de la partie (de 7:45 à 9:15) ; début = curseur de l'analyse automatique (0 si inconnu).
        try:
            from services.analysis_product import _capture_row_span
            span_start = float(_capture_row_span(db, row)[0] or 0.0)
        except Exception:
            span_start = 0.0
        out[int(row.part)] = {
            "offset_s": offset,
            "start_s": span_start if span_start > 0.5 else None,
            "duration_s": float(vision.duration_seconds or 0) if vision else None,
            "active_s": float(vision.active_seconds_estimate or 0) if vision else None,
            "candidate_count": len(candidates),
            "candidates": shift_candidates(candidates, offset),
            "analysed": bool(vision or row.autonomous_id),
        }
    _mark_parts_repeated_changes(out)
    return out


def _candidate_score_change(evidence_json) -> tuple | None:
    """P3-2250 : changement de score lu (avant → après) d'un candidat de but ou de fenêtre de score, sinon None."""
    try:
        import json
        ev = json.loads(evidence_json or "{}")
        before, after = ev.get("before") or (), ev.get("after") or ()
        if len(before) != 2 or len(after) != 2 or ev.get("side") not in ("home", "away"):
            return None
        key = (int(before[0]), int(before[1]), int(after[0]), int(after[1]))
    except Exception:
        return None
    return key if key[:2] != key[2:] else None


def _mark_parts_repeated_changes(parts: dict) -> None:
    """P3-2250 (lacune 664) : lien YouTube dont une partie remontre une partie précédente (vidéos qui se recouvrent, même vidéo
    capturée deux fois) : la liste des parties donnait le candidat de la partie 2 comme un nouveau but, alors que la chronologie
    unifiée dit « revu dans la vidéo 2 … compté une seule fois ». Un score ne redescend jamais : le même changement lu
    (1-0 → 1-1) dans une partie plus tardive est le même but revu. Marqué ``repeat_of_part`` (rien n'est retiré)."""
    seen: dict[tuple, int] = {}
    for number in sorted(parts):
        for cand in parts[number].get("candidates") or []:
            key = cand.get("score_change")
            if not key or not str(cand.get("event_type") or "").startswith(("goal_candidate_", "score_change_window_")):
                continue
            if key in seen and seen[key] != number:
                cand["repeat_of_part"] = seen[key]
                cand["repeat_change"] = f"{key[0]}-{key[1]} → {key[2]}-{key[3]}"
            else:
                seen.setdefault(key, number)


def _video_prefix(db, match) -> str:
    """Préfixe des liens « revoir » (plusieurs liens YouTube : redirection vers la bonne partie)."""
    from match_stats_routes import video_link_prefix
    return video_link_prefix(db, match)


def _box_score_summary(db, match, snapshot: dict | None = None) -> dict | None:
    """Feuille de totaux importée : nombre de joueuses et buts par équipe tels qu'importés (None sinon).

    P1-61 : les buts de la feuille sont comparés au dernier score relu au tableau par la vidéo (à vérifier, jamais corrigé)."""
    from analytics import box_score
    from match_stats_routes import _box_score
    box = _box_score(db, match.id)
    rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
    if not rows:
        return None
    totals = box_score.team_totals(rows)
    goals = {T: totals[T].get("buts") for T in ("A", "B")}
    from analytics.team_sheet import complete_goals
    from match_stats_routes import _sheet_period_goals_arg, _team_sheet
    sums = dict(goals)
    goals = complete_goals(goals, _team_sheet(db, match))
    # P2-1209 : buts complétés par le tableau d'équipes (buts sans joueuse) : dit, au lieu de « somme des buts des joueuses ».
    from_team_sheet = any(goals[T] != sums[T] for T in ("A", "B"))
    check = None
    try:  # P3-2140 : feuille par joueuse d'une partie du match seulement (feuilles de période en attente, P1-1090)
        from match_stats_routes import _box_partial_scope
        box_partial = _box_partial_scope(db, match)
    except Exception:
        box_partial = ""
    if box_partial and not from_team_sheet:
        # P3-2140 (sonde 654, `sonde_deux_fichiers.py --feuilles q12`) : « buts 1 – 0 » (totaux de « Q1.csv ») comparés au dernier
        # score lu (2–1, en P2) : « des buts manquent ou sont attribués à la mauvaise équipe dans la feuille de totaux » — faux, les
        # buts manquants sont ceux des feuilles de période non additionnées. Pas de contrôle tant que la feuille est partielle : dit.
        check = {"status": "partiel",
                 "message": (f"Feuille de totaux non contrôlée avec le tableau de score lu par la vidéo : {box_partial} ; ses buts "
                             "ne sont pas ceux du match entier (rien n'est additionné tant qu'une période manque).")}
    elif goals["A"] is not None and goals["B"] is not None:
        from analytics.app_bridge import score_check
        ocr = ((snapshot or {}).get("diagnostics") or {}).get("latest_repeated_score")
        from match_stats_routes import (_names, _pending_period_goals, _team_period_goals_arg, _team_sheet_wording,
                                        _with_coded_goals, _with_other_goals)
        from services.analysis_diagnostics import coded_team_side
        # P3-1773 : score entièrement celui du tableau d'équipes (qui complète la feuille) : contrôlé avec SES buts par période et
        # nommé « tableau d'équipes » — avant, « total de la feuille importée (2–1) » puis « Buts de la feuille de P1 : 1–1, comme
        # le tableau à ce moment » (feuilles par joueuse de période), deux fichiers mélangés dans une même phrase.
        team = _team_sheet(db, match) if from_team_sheet else None
        team_total = bool(team) and all(goals[T] == (team.get(T) or {}).get("buts") for T in ("A", "B"))
        check = score_check(goals, ocr, source="feuille",
                            a_side=coded_team_side(dict(zip(("A", "B"), _names(match, None))), ocr),  # P2-577
                            video_end=((snapshot or {}).get("diagnostics") or {}).get("video_end_unfilmed"),  # P2-1615
                            sheet_period_goals=_with_coded_goals(  # P3-2782
                                (_with_other_goals(_team_period_goals_arg(team),  # P2-2852 : feuilles de période en attente
                                                   _pending_period_goals(db, match) if box_partial else None) if team_total
                                 # P3-2692 (sonde 709) : tableau d'équipes joint, comme sur la page Statistiques (P2-2674)
                                 else _with_other_goals(_sheet_period_goals_arg(db, match, box.csv_text),
                                                        _team_period_goals_arg(_team_sheet(db, match)))), db, match),  # P3-1617
                            later_uncertain=((snapshot or {}).get("diagnostics") or {}).get("later_uncertain_scores"),  # P2-1478
                            team_names=dict(zip(("A", "B"), _names(match, None))))  # P2-2860
        if check and team_total:
            check = dict(check, message=_team_sheet_wording(str(check.get("message", ""))))
    # P2-276 : score de l'en-tête seulement si la feuille donne les buts de CHAQUE joueuse des deux équipes
    complete = all(any(r["equipe"] == T for r in rows) and all("buts" in r for r in rows if r["equipe"] == T)
                   for T in ("A", "B"))
    if box_partial and not from_team_sheet:
        complete = False  # P3-2140 : totaux d'une période (« Q1.csv ») : jamais le score final de l'en-tête
    # P2-1208 : le rapport exporté ne donnait que « 5 joueuses, buts 6 – 3 » : totaux par équipe et lignes des joueuses,
    # tels qu'importés (« – » : colonne absente, jamais zéro ; temps de jeu et colonnes signées laissés au rapport statistique).
    from match_stats_routes import _names as _nm
    names = dict(zip(("A", "B"), _nm(match, None)))
    label = lambda s_: box_score.FULL_LABELS.get(s_, box_score.LABELS.get(s_, s_))
    stats = [s_ for s_ in box_score.STATS if s_ != "minutes" and any(s_ in totals[T] for T in ("A", "B"))]
    team_rows = [(label(s_), totals["A"].get(s_), totals["B"].get(s_)) for s_ in stats]
    sa, sb = box_score.save_rate(rows, "A"), box_score.save_rate(rows, "B")
    if sa is not None or sb is not None:
        team_rows.append(("Arrêts %", None if sa is None else f"{sa:g} %", None if sb is None else f"{sb:g} %"))
    # P1-2411 (sonde 681) : arrêts + buts encaissés > tirs adverses, buts encaissés ≠ buts adverses : le rapport statistique le dit
    # (« % d'arrêts non fiable »), mais la page résultat et le rapport exporté affichaient « Arrêts % 63 % » sans réserve.
    try:
        from match_stats_routes import _box_team_checks
        sheet_checks = _box_team_checks(db, match, names)
    except Exception:
        sheet_checks = []
    player_rows = [{"team": names[r["equipe"]], "cap": box_score.cap_ref(r["joueur"]),
                    "name": r.get("nom") if r.get("nom") and r.get("nom") != r["joueur"] else "",
                    "values": [r.get(s_) for s_ in stats]}
                   for r in sorted(rows, key=lambda r: (r["equipe"], -(r.get("buts") or 0)))]
    # P3-1772 : score de l'en-tête (tableau d'équipes qui complète la feuille, ou feuille) contredit par le tableau de score lu par
    # la vidéo en fin de période (fichiers de période additionnés) : « à vérifier » dans l'en-tête, comme sur la page Statistiques.
    try:
        from match_stats_routes import _final_score_board_doubt
        doubt = (_final_score_board_doubt(db, match, _team_sheet(db, match), None) if from_team_sheet
                 else _final_score_board_doubt(db, match, None, rows))
    except Exception:
        doubt = ""
    # P1-2421 (sonde 682) : gardiennes qui encaissent plus de buts que l'adversaire n'en marque sur la feuille : score pas sûr
    try:
        from match_stats_routes import _box_score_conceded_doubt
        conceded_doubt = "" if from_team_sheet else _box_score_conceded_doubt(db, match, (names["A"], names["B"]))
    except Exception:
        conceded_doubt = ""
    team_now = _team_sheet(db, match) if from_team_sheet else None
    # P3-1822 (sonde 622) : tableau d'équipes plus grand pour une équipe, plus petit pour l'autre : le score mêle les deux fichiers
    # (« 2 – 2 tableau d'équipes importé » alors que ce tableau dit 2 – 1) — dit, avec le score du tableau seul à vérifier.
    mixed = bool(team_now) and any(goals[T] != (team_now.get(T) or {}).get("buts") for T in ("A", "B"))
    if mixed:
        try:
            from match_stats_routes import _final_score_team_sheet_doubt, _one_check_word
            extra = _final_score_team_sheet_doubt(team_now, goals, totals, True)
            doubt = _one_check_word(doubt + extra[extra.find(" ; "):] if extra else doubt)
        except Exception:
            pass
    if not from_team_sheet:
        # P3-1821 (sonde 622) : tableau d'équipes importé pour le même match qui compte MOINS de buts que la feuille par joueuse
        # (feuille gardée, P0-926) : l'en-tête de la page résultat et le « Score final » du rapport exporté l'affirmaient sans
        # réserve (« 2 – 1 feuille de totaux importée ») ; même réserve que l'en-tête du rapport statistique (P3-1771).
        try:
            from match_stats_routes import _final_score_team_sheet_doubt, _one_check_word
            doubt = _one_check_word(doubt + _final_score_team_sheet_doubt(_team_sheet(db, match), goals, totals))
        except Exception:
            pass
    # P3-1891 : feuille par joueuse d'une partie du match seulement : le tableau ne compte pas « des buts sans joueuse » ;
    # P3-2140 : dit aussi sans tableau d'équipes (« buts 1 – 0 (la feuille par joueuse ne couvre qu'une partie du match …) »).
    partial = box_partial
    # P2-2410 (sonde 681) : buts de chaque feuille de période reçue (« Q2.csv » en attente des périodes manquantes) : dits dans le
    # rapport statistique (P2-2380) mais absents de la page résultat et du rapport exporté, où la feuille Q2 n'apparaissait nulle part.
    partial_goals = ""
    if partial:
        try:
            from match_stats_routes import _box_period_sheets, _pending_sheets_goals_text
            pending = _box_period_sheets(db, match)
            partial_goals = _pending_sheets_goals_text(db, match, pending).strip() if pending else ""
        except Exception:
            partial_goals = ""
    return {"players": len(rows), "partial_goals": partial_goals, "sheet_checks": sheet_checks, "goals": goals, "score_check": check, "goals_complete": complete,
            "goals_from_team_sheet": from_team_sheet, "partial_scope": partial, "goals_mixed": mixed, "player_goals": sums, "board_doubt": doubt, "conceded_doubt": conceded_doubt,
            "names": names, "team_rows": team_rows, "columns": [label(s_) for s_ in stats], "player_rows": player_rows}


def _team_sheet_summary(db, match, snapshot: dict | None = None) -> dict | None:
    """P2-508 : tableau de totaux par équipe importé (score tel qu'importé), None sinon."""
    try:
        from match_stats_routes import _team_sheet
        sheet = _team_sheet(db, match)
    except Exception:
        return None
    if not sheet:
        return None
    gaps = []
    try:  # P1-1214 : écarts avec la feuille par joueuse du même match (à vérifier, rien n'est corrigé)
        from analytics.team_sheet import box_gaps
        from match_stats_routes import _box_partial_scope, _box_rows, _names
        a, b = _names(match, None)
        partial = _box_partial_scope(db, match)  # P3-1891 : feuille d'une partie du match seulement, pas comparable au tableau
        gaps = [] if partial else box_gaps(sheet, _box_rows(db, match), {"A": a, "B": b})  # dite par « Feuille de totaux importée »
    except Exception:
        gaps = []
    return {"goals": {"A": sheet["A"]["buts"], "B": sheet["B"]["buts"]}, "checks": len(sheet.get("verifier") or []),
            "box_gaps": gaps, "score_check": _team_sheet_score_check(db, match, sheet, snapshot),  # P3-1630
            "board_doubt": _sheet_board_doubt(db, match, sheet),  # P3-1772
            "rejected_goals": _team_sheet_rejected_goals(db, match)}  # P2-2681


def _box_gaps_with_coding(gaps: list, stats_summary: dict | None) -> list:
    """P3-2725 (sonde 712 `sonde_deux_fichiers.py --duree 8:00 --code-lille 6:30 --feuilles ecart --tableaux juste --xlsx fichiers`) :
    page résultat / rapport exporté : « Tableau de totaux par équipe importé aussi, différent de la feuille par joueuse : Buts :
    Granville 2 dans le tableau, 3 sur la feuille par joueuse » sans dire lequel des deux compte comme le codage (la page
    Statistiques le dit, P3-2713). → « … (le codage, P1, P2 seulement, en compte 2, comme le tableau) ». Constat seulement."""
    import re
    if not gaps or not stats_summary:
        return list(gaps or [])
    names = stats_summary.get("names") or {}
    score = stats_summary.get("score") or {}
    by_name = {str(names.get(T)): T for T in ("A", "B") if names.get(T)}
    scope = ""
    if stats_summary.get("missing_periods"):
        coded = stats_summary.get("period_labels") or [f"P{p}" for p in stats_summary.get("periods") or []]
        scope = f", {', '.join(str(x) for x in coded)} seulement," if coded else ""
    out = []
    for g in gaps:
        text = str(g)
        if not text.startswith("Buts : "):
            out.append(text)
            continue
        parts = []
        for part in text[len("Buts : "):].split(" ; "):
            m = re.match(r"^(.+?) (\d+) dans le tableau, (\d+) sur la feuille par joueuse$", part)
            T = by_name.get(m.group(1)) if m else None
            coded = score.get(T) if T else None
            if m and isinstance(coded, int):
                if coded == int(m.group(2)):
                    part += f" (le codage{scope} en compte {coded}, comme le tableau)"
                elif coded == int(m.group(3)):
                    part += f" (le codage{scope} en compte {coded}, comme la feuille)"
            parts.append(part)
        out.append("Buts : " + " ; ".join(parts))
    return out


def _with_coded_box_gaps(summary: dict | None, stats_summary: dict | None, key: str) -> dict | None:
    """P3-2725 : ``summary[key]`` (écarts tableau d'équipes / feuille par joueuse) complété par ``_box_gaps_with_coding``."""
    if not summary or not summary.get(key):
        return summary
    try:
        return {**summary, key: _box_gaps_with_coding(summary[key], stats_summary)}
    except Exception:  # noqa: BLE001
        return summary


def _team_sheet_rejected_goals(db, match) -> dict | None:
    """P2-2681 : buts rejetés au dernier import, par équipe ({'A': n, 'B': n}), pour dire « 1 but de Granville rejeté à
    l'import, non compté — il explique tout l'écart » à côté de « différent du score codé » ; None si aucun ou équipe
    inconnue (rien n'est deviné)."""
    try:
        from match_stats_routes import _coding, _rejected_goals
        rej = _rejected_goals(match, _coding(db, match.id)) or {}
    except Exception:
        return None
    if not rej or rej.get("?") or not any(rej.get(T) for T in ("A", "B")):
        return None
    return {T: int(rej.get(T) or 0) for T in ("A", "B")}


def _sheet_board_doubt(db, match, sheet) -> str:
    """P3-1772 : « ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1 » ('' sinon)."""
    try:
        from match_stats_routes import _final_score_board_doubt
        return _final_score_board_doubt(db, match, sheet, None)
    except Exception:
        return ""


def _team_sheet_score_check(db, match, sheet: dict, snapshot: dict | None) -> dict | None:
    """P3-1630 : tableau de totaux par équipe importé SEUL (sans feuille par joueuse) : ses buts comparés au dernier score
    relu au tableau par la vidéo, comme la page Statistiques (P2-1618) — la page résultat et le rapport exporté disaient
    les deux scores séparément, sans contrôle entre eux. Signal « à vérifier », jamais une correction ; None sinon."""
    try:
        from match_stats_routes import _box_rows, _names, _team_period_goals_arg, _team_sheet_wording
        if _box_rows(db, match):
            return None  # feuille par joueuse : contrôle déjà fait par `_box_score_summary` (buts complétés)
        goals = {"A": sheet["A"].get("buts"), "B": sheet["B"].get("buts")}
        if goals["A"] is None or goals["B"] is None:
            return None  # buts absents ≠ zéro : pas de contrôle
        diag = (snapshot or {}).get("diagnostics") or {}
        ocr = diag.get("latest_repeated_score")
        if not ocr:
            return None
        from analytics.app_bridge import score_check
        from services.analysis_diagnostics import coded_team_side
        check = score_check(goals, ocr, source="feuille",
                            a_side=coded_team_side(dict(zip(("A", "B"), _names(match, None))), ocr),
                            video_end=diag.get("video_end_unfilmed"),
                            sheet_period_goals=_team_period_goals_arg(sheet),  # P3-1720
                            later_uncertain=diag.get("later_uncertain_scores"))
        if not check:
            return None
        return dict(check, message=_team_sheet_wording(str(check.get("message", ""))))
    except Exception:
        return None


def _tracking_state(db: Session | None, match) -> dict | None:
    """P2-303 : état du suivi vidéo (étape 3) sur la page résultat — terminé, en cours ou en échec avec sa raison,
    au lieu d'une étape « à faire » muette après un suivi lancé."""
    if db is None or match is None or not getattr(match, "video_path", None):
        return None
    try:
        from match_stats_models import MatchTracking
        from tracking_routes import _stale
        row = db.query(MatchTracking).filter(MatchTracking.match_id == match.id).first()
        if row is not None and row.status in ("queued", "running") and row.updated_at and _stale(row):
            # tâche de fond perdue (redémarrage du serveur, STALE_RUN) : dit, pas « en cours » éternel
            return {"status": "failed", "progress": int(row.progress or 0),
                    "message": "suivi interrompu (aucune progression depuis plus de 3 h) — relancez-le depuis la page Suivi vidéo."}
    except Exception:  # noqa: BLE001 - jamais bloquant pour la page résultat
        return None
    if row is None or not row.status:
        return None
    return {"status": row.status, "progress": int(row.progress or 0), "message": row.message or ""}


def _linked_auto_actions(db: Session | None, match) -> list[dict]:
    """Actions de l'analyse Tracking 3D / Gemini rattachée, alignées sur la vidéo du match (P2-27) ; [] sinon."""
    if db is None or match is None:
        return []
    try:
        from tracking_routes import linked_tactics
        from services.tactics_link import timeline_rows
        linked = linked_tactics(db, match)
        if not linked or not linked.get("actions"):
            return []
        return timeline_rows(linked["actions"], linked.get("alignment") or {"mode": "none"}, linked.get("teams"))
    except Exception:  # noqa: BLE001 - jamais bloquant pour la page résultat
        import logging
        logging.getLogger(__name__).exception("actions Tracking 3D non placées (match %s)", getattr(match, "id", "?"))
        return []


def _add_board_clock(timeline: dict, automatic: dict) -> None:
    """P2-838 : temps de jeu des lignes repérées sur la vidéo (candidats, événements vérifiés), lu au tableau à cet instant.

    La colonne restait vide alors que le tableau était lu juste avant et juste après. Mêmes règles strictes que l'import
    (`analytics.scoreboard_clock.clock_at`) : lectures cohérentes de part et d'autre, sinon la case reste vide. La provenance
    est écrite ; une ligne codée garde le temps de la personne qui a codé. Lectures d'une ancienne vidéo jamais utilisées."""
    if automatic.get("stale_source"):
        return
    from analytics.scoreboard_clock import clock_at, clock_label, usable_readings
    from analytics.events import period_label
    readings = usable_readings(automatic.get("observations"))
    if not readings:
        return
    for row in timeline["rows"]:
        if row.get("match_time") or row.get("second") is None:
            continue
        period, clock, _reason = clock_at(row["second"], readings)
        if period is None and row.get("board_period_end"):
            # P3-2030 : la dernière lecture de la période et la première de la suivante sont à moins d'une seconde
            # (captures successives d'un lien) : `clock_at` les voit toutes deux « à l'instant » et renonce. La ligne est
            # rattachée à la période qui se termine : seules les lectures jusqu'à elle comptent (jamais la suivante).
            period, clock, _reason = clock_at(row["second"], [r for r in readings if isinstance(r, tuple) and r[0] <= row["second"] + 1e-6])
        if period is not None:
            # P2-1183 : période 5+ lue au tableau = prolongation (« Prol. 1 »), comme le rapport statistique.
            label = f"{period_label(period)} {clock_label(clock)}"
            if row.get("board_jump_end") is not None:
                # P3-2020 : variation vue de part et d'autre d'une fin de période, vidéo sautée entre les deux lectures :
                # le but a pu être marqué dans la partie non filmée → fenêtre de jeu, jamais le seul instant de fin de période.
                p2, c2, _r2 = clock_at(row["board_jump_end"], readings)
                if p2 is None:  # P3-2030 : même cas, côté début de la période suivante
                    p2, c2, _r2 = clock_at(row["board_jump_end"],
                                           [r for r in readings if isinstance(r, tuple) and r[0] >= row["board_jump_end"] - 1e-6])
                if p2 is not None and (p2, c2) != (period, clock):
                    label = f"entre {label} et {period_label(p2)} {clock_label(c2)}"
            row["match_time"] = f"{label} (tableau)"


def _board_readings_for_coded(automatic: dict) -> list:
    """P2-1479 : lectures fiables du tableau pour situer les lignes codées sans instant vidéo ; jamais celles d'une
    ancienne vidéo (``stale_source``)."""
    if automatic.get("stale_source"):
        return []
    from analytics.scoreboard_clock import usable_readings
    return usable_readings(automatic.get("observations"))


def _unified_timeline(snapshot: dict, stats_summary: dict | None, db: Session | None = None, match=None) -> dict:
    """Chronologie unique (codé / vérifié / candidat à vérifier), triée par instant vidéo."""
    from services.unified_timeline import unified_timeline
    stats_summary = stats_summary or {}
    timeline = unified_timeline(
        auto_actions=_linked_auto_actions(db, match),
        coded=stats_summary.get("timeline"),
        verified=snapshot.get("verified_events"),
        candidates=(snapshot.get("automatic") or {}).get("candidates"),
        video_actions=(snapshot.get("video_actions") or {}).get("events"),
        names=stats_summary.get("names"),
        board_readings=_board_readings_for_coded(snapshot.get("automatic") or {}),  # P2-1479
    )
    _add_board_clock(timeline, snapshot.get("automatic") or {})
    # P2-246 : vidéo assemblée depuis plusieurs fichiers — chaque ligne placée indique aussi le fichier d'origine et
    # l'instant dans ce fichier (comme les candidats et extraits, P2-224). Une ligne sans instant reste sans partie.
    parts = _timeline_parts(db, match)
    if len(parts) >= 2:
        for r in timeline["rows"]:
            info = _part_info(r.get("second"), parts)
            if info:
                r["video_part"] = info
    return timeline


def _media_preparing(match_id: int) -> bool:
    try:
        from analysis_product_routes import media_in_preparation
        return media_in_preparation(match_id)
    except Exception:
        return False


def _disk_note(match, sequences) -> str:
    """P1-844 : séquences sans extrait ni image d'une vidéo importée ALORS QUE le disque des extraits est plein."""
    if not (match.video_source == "upload" and match.video_path) or not any(
            not s.get("clip_id") and not s.get("screenshot_ids") for s in sequences or []):
        return ""
    from analysis_product_routes import EVIDENCE_DIR
    from services.upload_guard import low_disk_note
    return low_disk_note(EVIDENCE_DIR)


def _video_unreadable(match, snapshot: dict) -> bool:
    """P1-359 : dernière analyse de la vidéo importée en échec « fichier illisible » → proposer de remplacer le fichier."""
    from services.analysis_failure import UNREADABLE_VIDEO_FR
    job = snapshot.get("job") or {}
    return bool(match.video_source == "upload" and match.video_path and match.status == "analysis_failed"
                and job.get("status") == "failed" and UNREADABLE_VIDEO_FR in str(job.get("message") or ""))


APPEND_RUNNING_PREFIXES = ("Analyse en attente : ajout", "Ajout de ", "Insertion de ")


def _parts_append_state(match, snapshot: dict) -> dict | None:
    """P2-1250 : parties ajoutées à une vidéo déjà importée (``/video/append``) — l'étape 1 disait seulement « Fichier vidéo
    importé. » avec le tableau des parties d'AVANT pendant l'assemblage (ajout pris pour perdu), et un ajout refusé
    (« Ajout impossible : … ») n'était écrit nulle part sur la page. Messages de ``append_match_video`` /
    ``append_parts_background`` ; l'état est lu, jamais deviné."""
    if not (match.video_source == "upload" and match.video_path):
        return None
    job = snapshot.get("job") or {}
    message, status = str(job.get("message") or ""), job.get("status")
    if job.get("stage") == "video_workflow" and status in {"queued", "running"} and message.startswith(APPEND_RUNNING_PREFIXES):
        return {"state": "running", "message": message}
    if status == "failed" and message.startswith("Ajout impossible"):
        return {"state": "failed", "message": message}
    return None


def _imported_final_score_safe(db, match, stats_summary) -> str:
    """P2-1217 : score final des fichiers de totaux importés, seulement quand le score codé est partiel (périodes non codées)."""
    if not stats_summary or not stats_summary.get("missing_periods"):
        return ""
    try:
        from match_stats_routes import _imported_final_score
        return _imported_final_score(db, match)
    except Exception:
        return ""


def _imported_final_detail_safe(db, match, stats_summary) -> str:
    """P2-2710 : ``match_stats_routes._imported_final_uncoded_detail`` (codage partiel seulement)."""
    if not stats_summary or not stats_summary.get("missing_periods"):
        return ""
    try:
        from match_stats_routes import _imported_final_uncoded_detail
        return _imported_final_uncoded_detail(db, match)
    except Exception:
        return ""


_WRONG_FILE_TXT = "vérifier que le bon fichier a été importé"
_WRONG_TAB_TXT = ("vérifier que l'onglet partagé montrait bien la vidéo du match en lecture pendant la capture "
                  "(capture d'un lien YouTube, pas un fichier importé)")


def _vision_limits(vision: dict, capture: bool = False) -> list:
    """P3-2712 (sonde 711 `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --tableaux mt-juste --xlsx fichiers
    --duree 8`) : limites de la Vision d'un match YouTube en plusieurs liens : chaque limite commune aux captures était écrite
    « Partie 1 : … » puis « Partie 2 : … » (6 fois deux). Même regroupement que ``_automatic_limits`` (P3-2230 / P3-2651) :
    sans préfixe si toutes les parties capturées l'ont, sinon « Parties 1, 3 : … ». Texte sans préfixe gardé tel quel, à sa
    place ; rien n'est retiré. La liste brute de ``vision`` n'est pas modifiée."""
    import re
    order, parts_of = [], {}
    for item in (vision or {}).get("limitations") or []:
        if not isinstance(item, str) or not item.strip():
            continue
        text, part = item.strip(), None
        m = re.match(r"Partie (\d+) : (.+)$", text, re.S)
        if m:
            part, text = int(m.group(1)), m.group(2).strip()
        if text not in parts_of:
            order.append(text)
            parts_of[text] = []
        if part is not None and part not in parts_of[text]:
            parts_of[text].append(part)
    out, every = [], {n for parts in parts_of.values() for n in parts}
    for text in order:
        parts = sorted(parts_of[text])
        if not parts or (len(parts) > 1 and set(parts) == every):
            out.append(text)
        elif len(parts) == 1:
            out.append(f"Partie {parts[0]} : {text}")
        else:
            out.append(f"Parties {', '.join(str(n) for n in parts)} : {text}")
    if capture:
        # P3-2720 (lacune 711) : plan figé d'une capture YouTube : « vérifier que le bon fichier a été importé » alors
        # qu'aucun fichier n'a été importé — la vidéo vient de l'onglet partagé.
        out = [t.replace(_WRONG_FILE_TXT, _WRONG_TAB_TXT) for t in out]
    return out


def _is_link_capture(match) -> bool:
    """Match analysé depuis un lien (capture d'onglet), pas depuis un fichier importé."""
    return str(getattr(match, "video_source", "") or "") in {"youtube", "url"}


def _automatic_limits(automatic: dict, vision: dict, keep_overlap: bool = False, capture: bool = False) -> list:
    """P3-2230 : limites de la lecture automatique (``automatic.limitations``), jamais rendues sur cette page (seules
    celles de la Vision l'étaient) — dont, pour un lien YouTube en plusieurs parties, les limites de chaque capture
    (lecture accélérée recalée, images non conservées…). Les limites identiques de plusieurs parties sont regroupées
    (sans préfixe quand toutes les parties l'ont, sinon « Parties 1, 3 : … ») ; celles déjà affichées (Vision, recouvrement mesuré dit par le diagnostic, P2-2221) sont omises.
    P3-2240 : ``keep_overlap`` (rapport exporté, qui ne reprend pas le message du diagnostic) garde le recouvrement mesuré."""
    import re
    from services.limitation_labels import limitation_fr
    shown = {str(x).strip() for x in ((vision or {}).get("limitations") or []) if isinstance(x, str)}
    order, parts_of = [], {}
    for item in (automatic or {}).get("limitations") or []:
        if not isinstance(item, str) or not item.strip() or item.strip() in shown:
            continue
        text, part = item.strip(), None
        m = re.match(r"Partie (\d+) : (.+)$", text, re.S)
        if m:
            part, text = int(m.group(1)), m.group(2).strip()
        text = limitation_fr(text)
        if (text.startswith("Recouvrement mesuré") and not keep_overlap) or text in shown:
            continue
        if text not in parts_of:
            order.append(text)
            parts_of[text] = []
        if part is not None and part not in parts_of[text]:
            parts_of[text].append(part)
    out, every = [], {n for parts in parts_of.values() for n in parts}
    for text in order:
        parts = sorted(parts_of[text])
        if not parts or (len(parts) > 1 and set(parts) == every):  # commune à toutes les parties capturées
            out.append(text)
        elif len(parts) == 1:
            out.append(f"Partie {parts[0]} : {text}")
        else:
            out.append(f"Parties {', '.join(str(n) for n in parts)} : {text}")
    if capture:  # P3-2720
        out = [t.replace(_WRONG_FILE_TXT, _WRONG_TAB_TXT) for t in out]
    return out


def clean_analysis_result(match_id: int, request: Request, db: Session = Depends(get_db)):
    user, match = _owned_match(match_id, request, db)
    snapshot = analysis_snapshot(db, match)
    events = list(snapshot.get("verified_events") or [])
    video_parts = _video_parts(match)
    sequences = _with_video_part(sequence_gallery(db, match, max_total=72), video_parts)
    automatic = dict(snapshot.get("automatic") or {})
    if automatic.get("candidates"):
        automatic["candidates"] = _with_video_part(automatic["candidates"], video_parts)
    source_embed = youtube_embed(match.video_url) if match.video_url else ""
    stats_summary = _stats_summary(db, match, snapshot)
    youtube_parts = _youtube_parts(db, match)
    from services.youtube_parts import capture_button, next_capture_step
    return TEMPLATES.TemplateResponse(
        request,
        "analysis_result_clean_v2.html",
        {
            "request": request,
            "user": user,
            "app_name": "AquaMetric",
            "match": match,
            "snapshot": snapshot,
            "interactive_report": True,
            "imported_final_score": _imported_final_score_safe(db, match, stats_summary),
            "vision": snapshot.get("vision") or {},
            "automatic": automatic,
            "automatic_limits": _automatic_limits(automatic, snapshot.get("vision") or {},
                                                  capture=_is_link_capture(match)),  # P3-2230, P3-2720
            "vision_limits": _vision_limits(snapshot.get("vision") or {}, capture=_is_link_capture(match)),  # P3-2712, P3-2720
            "for_verified": _verified_side(events, "for"),
            "against_verified": _verified_side(events, "against"),
            "period_rows": _period_rows(snapshot),
            "sequences": sequences,
            "sequence_summary": sequence_summary(sequences),
            "source_embed": source_embed,
            "capture_progress": report_progress(match, db=db),
            "media_preparing": _media_preparing(match.id),  # P2-298
            "category": category_label(getattr(match.team, "category", "")) if getattr(match.team, "category", "") else "Non précisée",  # P3-73
            "video_parts": video_parts,
            "video_near_duplicates": _video_near_duplicates(match) if video_parts else [],  # P1-2632
            "video_overlapping_parts": _video_overlapping_parts(match, snapshot) if video_parts else [],  # P1-2640
            "video_file_name": _single_video_name(match, video_parts),  # P2-2570
            "video_unreadable": _video_unreadable(match, snapshot),  # P1-359
            "parts_append": _parts_append_state(match, snapshot),  # P2-1250
            "stats_summary": stats_summary,
            "timebase_notice": _timebase_notice(db, match) if stats_summary else "",
            "unified_timeline": _unified_timeline(snapshot, stats_summary, db, match),
            "box_score": _box_score_summary(db, match, snapshot),
            "team_sheet": _with_coded_box_gaps(_team_sheet_summary(db, match, snapshot), stats_summary, "box_gaps"),  # P3-2725
            "video_journal_notice": _video_journal_notice(db, match),  # P1-1467
            "tracking_state": _tracking_state(db, match),
            "video_prefix": _video_prefix(db, match),
            "youtube_parts": youtube_parts,
            "youtube_next_capture": next_capture_step(youtube_parts),
            "youtube_capture_button": capture_button(match.id, youtube_parts),  # P2-1225
            "unsaved_coding_notice": __import__("match_stats_routes").unsaved_coding_notice(db, match),  # P2-525
            "local_mode": __import__("os").getenv("AQUAMETRIC_LOCAL", "0") == "1",
            "disk_note": _disk_note(match, sequences),  # P1-844
            "max_upload_mb": __import__("premium_ingest_routes").MAX_UPLOAD_MB,  # P2-843
        },
    )


def portable_report_context(db, match, snapshot: dict, export_media: list) -> dict:
    """Contexte du rapport portable (téléchargement HTML et 01_report/report.html du .zip, P1-328)."""
    from datetime import datetime, timezone
    stats_summary = _stats_summary(db, match, snapshot)
    return {
        'match': match, 'snapshot': snapshot,
        'generated_at': datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC'),
        'for_verified': _verified_side(snapshot['verified_events'], 'for'),
        'against_verified': _verified_side(snapshot['verified_events'], 'against'),
        'export_media': _with_video_part(export_media, _video_parts(match)),  # P2-2553
        'stats_summary': stats_summary,
        'unified_timeline': _unified_timeline(snapshot, stats_summary, db, match),
        'video_parts': _video_parts(match),
        'video_file_name': _single_video_name(match, _video_parts(match)),  # P2-2572
        # P3-2641 : mêmes avis que la page résultat sur les parties en double (P1-2632, P1-2640)
        'video_near_duplicates': _video_near_duplicates(match) if _video_parts(match) else [],
        'video_overlapping_parts': _video_overlapping_parts(match, snapshot) if _video_parts(match) else [],
        # P2-1192 : match YouTube en plusieurs liens : le rapport n'en citait que le premier (parties suivantes perdues).
        'youtube_parts': _youtube_parts(db, match),
        'box_score': _box_score_summary(db, match, snapshot),
        # P2-1201 : tableau de totaux par équipe importé — le rapport exporté n'en disait rien (« Buts : non mesuré »).
        'team_sheet_report': _with_coded_box_gaps(_team_sheet_report(db, match, snapshot), stats_summary, 'checks'),  # P3-2725
        # P2-1219 : codage partiel + feuille / tableau du match entier : score final importé rappelé dans l'avertissement.
        'imported_final_score': _imported_final_score_safe(db, match, stats_summary),
        # P2-2710 : buts des périodes non codées donnés par ce fichier, qui expliquent exactement l'écart avec le score codé.
        'imported_final_detail': _imported_final_detail_safe(db, match, stats_summary),
        # P3-2240 : limites de la lecture automatique (dont celles de chaque capture YouTube) : avant, seules celles
        # de la Vision étaient reprises dans le rapport exporté.
        'vision_limits': _vision_limits(snapshot.get('vision') or {}, capture=_is_link_capture(match)),  # P3-2712, P3-2720
        'automatic_limits': _automatic_limits(snapshot.get('automatic') or {}, snapshot.get('vision') or {},
                                              keep_overlap=True, capture=_is_link_capture(match)),
    }


def _team_sheet_report(db, match, snapshot: dict | None = None) -> dict | None:
    """Tableau d'équipes importé pour le rapport exporté : score, score par période et indicateurs, tels qu'importés."""
    try:
        from analytics import box_score
        from analytics.team_sheet import TEAM_STATS, box_gaps, named_notes, periods_text
        from match_stats_routes import _box_partial_scope, _box_partial_with_pending, _box_rows, _names, _team_sheet
        sheet = _team_sheet(db, match)
        if not sheet:
            return None
        a, b = _names(match, None)
        names = {"A": a, "B": b}
        rows = [(box_score.FULL_LABELS.get(s_, box_score.LABELS.get(s_, s_)), sheet["A"].get(s_), sheet["B"].get(s_))
                for s_ in TEAM_STATS if s_ in sheet["A"] or s_ in sheet["B"]]
        return {"names": names, "goals": {"A": sheet["A"]["buts"], "B": sheet["B"]["buts"]},
                "periods": periods_text(sheet, names), "rows": rows,
                # P3-2414 (sonde 681) : « équipe A : 9 arrêts … de l'équipe B » — noms des équipes, comme la page Statistiques (P3-1561).
                "checks": named_notes(sheet.get("verifier"), names) + (  # P1-1214 ; P3-1891 : feuille d'une partie du match
                    [f"feuille par joueuse non comparée à ce tableau : {_box_partial_with_pending(db, match, sheet, (a, b))}"]  # P2-2853
                    if _box_partial_scope(db, match) and _box_rows(db, match) else box_gaps(sheet, _box_rows(db, match), names)),
                "unread": list(sheet.get("non_lus") or []),
                "score_check": _team_sheet_score_check(db, match, sheet, snapshot),  # P3-1630
                "board_doubt": _sheet_board_doubt(db, match, sheet),  # P3-1772
                "rejected_goals": _team_sheet_rejected_goals(db, match)}  # P2-2681
    except Exception:
        return None


def portable_report_html(db, match, snapshot: dict, export_media: list) -> str:
    """P1-328 : même rapport que « Télécharger le rapport (HTML) », pour le .zip complet."""
    return TEMPLATES.get_template('analysis_report_portable.html').render(
        portable_report_context(db, match, snapshot, export_media))


def download_analysis_report(match_id: int, request: Request, db: Session = Depends(get_db)):
    """Portable report rebuilt from the authenticated owner's saved evidence."""
    from pathlib import Path
    from analysis_product_routes import EVIDENCE_DIR
    user, match = _owned_match(match_id, request, db)
    snapshot = analysis_snapshot(db, match)
    base_url = str(request.base_url).rstrip('/')
    from services.video_action_report import attach_export_clips
    export_media = [{**row, 'file_url': base_url + f'/matches/{match.id}/evidence/{row["id"]}'}
                    for row in snapshot['artifacts'] if row.get('artifact_type') == 'clip'
                    and row.get('file_path') and (EVIDENCE_DIR / Path(row['file_path']).name).is_file()]
    attach_export_clips(snapshot['video_actions'], export_media)
    return TEMPLATES.TemplateResponse(request, 'analysis_report_portable.html',
                                      portable_report_context(db, match, snapshot, export_media), headers={'Content-Disposition': f'attachment; filename="rapport-match-{match.id}.html"',
                'Cache-Control': 'private, no-store'})
