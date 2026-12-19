from __future__ import annotations
from services.event_perspective import event_perspective

from collections import Counter
from dataclasses import dataclass, asdict

from services.accords import nb, pl
from services.event_labels import phase_label
from services.research_knowledge import TACTICAL_LIBRARY

PHASE_START_EVENTS = {
    "power_play_start": "power_play",
    "penalty_kill_start": "penalty_kill",
    "counterattack_start": "counterattack",
    "defensive_recovery_start": "defensive_recovery",
}

# P1-202 : « block » = contre DÉFENSIF de l'équipe, pas un tir (il gonflait les tirs et faussait la réussite au tir).
SHOT_EVENTS = {"goal", "shot_on_target", "shot_off_target", "shot_blocked"}
LOSS_EVENTS = {"turnover", "bad_pass"}
PASS_EVENTS = {"pass_complete", "assist"}


def _meta(event):
    meta = getattr(event, "context_meta", None)
    return {
        "perspective": event_perspective(event),
        "phase_tag": getattr(meta, "phase_tag", "auto") if meta else "auto",
    }


def _confidence(event_count: int, explicit_phase_count: int, tracking_ready: bool = False) -> str:
    if tracking_ready and event_count >= 20:
        return "HIGH CONFIDENCE"
    if explicit_phase_count >= 2 and event_count >= 8:
        return "MODERATE"
    if event_count >= 4:
        return "PRELIMINARY"
    return "INSUFFICIENT DATA"


MATCH_CONTEXT_LABELS = {"close": "match serré", "unbalanced": "match déséquilibré", "intermediate": "écart intermédiaire", "unknown": "contexte inconnu"}


def _pct(n, d):
    return round(100 * n / d, 1) if d else None


def analyze_match_tactics(match) -> dict:
    from services.event_evidence import verified_events
    events = sorted(verified_events(match.events), key=lambda e: e.second)
    tagged = [(e, _meta(e)) for e in events]
    counts_for = Counter(e.event_type for e, m in tagged if m["perspective"] == "for")
    counts_against = Counter(e.event_type for e, m in tagged if m["perspective"] == "against")
    explicit_phases = sum(1 for e, m in tagged if e.event_type in PHASE_START_EVENTS or m["phase_tag"] not in {"", "auto"})

    attack_shots = sum(counts_for[x] for x in SHOT_EVENTS)
    attack_goals = counts_for["goal"]
    opp_shots = sum(counts_against[x] for x in SHOT_EVENTS)
    opp_goals = counts_against["goal"]
    attack_losses = sum(counts_for[x] for x in LOSS_EVENTS)
    recoveries = counts_for["recovery"] + counts_for["interception"]

    headline = []
    if attack_shots:
        eff = _pct(attack_goals, attack_shots)
        headline.append({"label": "Réussite au tir (tags)", "value": f"{eff}%", "detail": f"{nb(attack_goals, 'but', 'buts')} sur {nb(attack_shots, 'tir tagué', 'tirs tagués')}"})
    if attack_losses:
        headline.append({"label": "Alertes de sécurité du ballon", "value": str(attack_losses), "detail": "pertes de balle + passes ratées vérifiées"})
    if recoveries:
        headline.append({"label": "Ballons gagnés", "value": str(recoveries), "detail": "récupérations + interceptions"})
    if opp_shots:
        headline.append({"label": "Réussite adverse (tags)", "value": f"{_pct(opp_goals, opp_shots)}%", "detail": "nécessite le codage des actions adverses"})

    remarks = []
    if attack_shots >= 5:
        eff = attack_goals / attack_shots
        if eff >= .45:
            remarks.append({"tone": "positive", "title": "L'efficacité à la finition est un point fort actuel", "text": "Les tirs tagués montrent une bonne réussite. Préservez le processus qui crée des tirs de qualité ; ne supposez pas que le résultat vient seulement de l'adresse au tir.", "evidence": f"{attack_goals}/{attack_shots} tirs tagués terminés par un but."})
        elif eff <= .25:
            remarks.append({"tone": "warning", "title": "Revoir le choix des tirs avant de mettre en cause l'exécution", "text": "Une faible réussite peut venir de la zone de tir, du contre défensif, du placement de la gardienne ou d'un tir précipité. Classez la cause sur les extraits avant de prescrire du travail de tir.", "evidence": f"{attack_goals}/{attack_shots} tirs tagués terminés par un but."})
    if attack_losses >= 4:
        remarks.append({"tone": "warning", "title": "La sécurité de la possession est à revoir", "text": "Des pertes de balle ou passes ratées répétées dégradent l'attaque et la transition défensive. Classez chaque perte : sous pression, en transition, à l'entrée au centre ou en supériorité.", "evidence": f"{nb(attack_losses, 'perte vérifiée', 'pertes vérifiées')} (pertes de balle + passes ratées)."})
    if counts_for["fast_recovery"] + counts_for["late_recovery"] >= 4:
        fr, lr = counts_for["fast_recovery"], counts_for["late_recovery"]
        remarks.append({"tone": "positive" if fr > lr else "warning", "title": "Le repli défensif a assez de preuves pour être revu", "text": "Comparez le temps de réaction après la perte, la protection de l'axe et le rétablissement des duels. Le suivi vidéo remplacera plus tard ces étiquettes subjectives par des secondes et des distances mesurées.", "evidence": f"{nb(fr, 'repli rapide', 'replis rapides')} contre {nb(lr, 'repli tardif', 'replis tardifs')} tagués."})

    sequences = build_phase_sequences(events)
    power = [x for x in sequences if x["phase"] == "power_play"]
    penalty_kill = [x for x in sequences if x["phase"] == "penalty_kill"]
    counter = [x for x in sequences if x["phase"] == "counterattack"]

    # Contextual phase KPIs. These are descriptive of the tagged sample, not
    # universal performance standards. Research uses similar dimensions (action
    # duration, passes, exclusions, shot origin/outcome) but competition context matters.
    if len(power) >= 3:
        pp_shots = sum(1 for x in power if x["shots_for"] > 0)
        # P1-199 : réussite = séquences conclues par AU MOINS un but (une supériorité finit au but) ; avant, la somme des
        # buts de la fenêtre de 35 s pouvait dépasser le nombre de séquences (> 100 %).
        pp_goals = sum(1 for x in power if x["goals_for"] > 0)
        pp_passes = sum(x["passes"] for x in power)
        pp_times = [x["time_to_first_shot"] for x in power if x["time_to_first_shot"] is not None]
        headline.append({
            "label": "Réussite en Zone+ (tags)",
            "value": f"{_pct(pp_goals, len(power))}%",
            "detail": f"{pp_goals}/{len(power)} séquences conclues par un but · {_pct(pp_shots, len(power))} % avec un tir tagué"
        })
        if pp_times:
            avg_pp_time = sum(pp_times) / len(pp_times)
            avg_pp_passes = pp_passes / len(power)
            remarks.append({
                "tone": "neutral",
                "title": "Le tempo en Zone+ peut être revu séquence par séquence",
                "text": "La moyenne n'est qu'un point de départ. Comparez les séquences à tir rapide et celles à circulation plus longue, la qualité des tirs et le déplacement de la défense avant de juger le tempo.",
                "evidence": f"{len(power)} séquences de Zone+ taguées · {f'{avg_pp_time:.1f}'.replace('.', ',')} s en moyenne avant le premier tir tagué · {f'{avg_pp_passes:.1f}'.replace('.', ',')} passes taguées par séquence."
            })

    if len(penalty_kill) >= 2:
        # P1-199 : séquences d'infériorité avec but encaissé (jamais plus que le nombre de séquences : stop % ≥ 0).
        conceded = sum(1 for x in penalty_kill if x["goals_against"] > 0)
        headline.append({
            "label": "Stops à 5 contre 6 (tags)",
            "value": f"{_pct(len(penalty_kill)-conceded, len(penalty_kill))}%",
            "detail": f"{conceded} {pl(conceded, 'séquence', 'séquences')} avec but encaissé sur {len(penalty_kill)} séquences d'infériorité taguées"
        })

    if len(counter) >= 3:
        c_goals = sum(x["goals_for"] for x in counter)
        c_losses = sum(x["losses_for"] for x in counter)
        c_shots = sum(x["shots_for"] for x in counter)
        remarks.append({
            "tone": "positive" if c_goals and c_losses == 0 else "warning" if c_losses > c_goals else "neutral",
            "title": "Les contre-attaques sont assez nombreuses pour être comparées",
            "text": "Séparez la qualité de la première réaction en transition de celle du tir final. Une contre-attaque manquée peut venir de l'occupation des couloirs, du timing de la relance, du choix de passe, de la finition ou du repli adverse.",
            "evidence": f"{len(counter)} contre-attaques taguées · {nb(c_shots, 'tir', 'tirs')} · {nb(c_goals, 'but', 'buts')} · {nb(c_losses, 'perte', 'pertes')}."
        })

    # Research shows close and unbalanced games can have different discriminating
    # indicators. Only use this lens if enough tagged goals exist to characterize margin.
    tagged_for_goals = counts_for["goal"]
    tagged_against_goals = counts_against["goal"]
    tagged_goal_total = tagged_for_goals + tagged_against_goals
    match_context = "unknown"
    if tagged_goal_total >= 8:
        margin = abs(tagged_for_goals - tagged_against_goals)
        match_context = "close" if margin <= 2 else "unbalanced" if margin >= 5 else "intermediate"
        remarks.append({
            "tone": "neutral",
            "title": f"Grille de lecture : {MATCH_CONTEXT_LABELS[match_context]} (score tagué)",
            "text": "N'appliquez pas la même référence tactique à tous les scores. Les matchs internationaux serrés et déséquilibrés font ressortir des indicateurs différents : AquaMetric garde l'écart au score comme contexte, pas comme raccourci sur la qualité des joueuses.",
            "evidence": f"Buts tagués : {tagged_for_goals}-{tagged_against_goals} ; écart {margin}."
        })
    if power:
        with_shot = sum(1 for x in power if x["shots_for"] > 0)
        goals = sum(x["goals_for"] for x in power)
        losses = sum(x["losses_for"] for x in power)
        tone = "warning" if with_shot < len(power) or losses else "neutral"
        remarks.append({
            "tone": tone, "title": "Le processus en Zone+ (supériorité) est désormais mesurable",
            "text": "Vérifiez que chaque supériorité crée un tir propre avant de juger la réussite finale. Les dispositifs et la qualité des couloirs nécessitent encore des preuves de suivi vidéo.",
            "evidence": f"{with_shot}/{len(power)} supériorités taguées avec un tir ; {nb(goals, 'but', 'buts')} ; {nb(losses, 'perte taguée', 'pertes taguées')}."
        })
    kill = penalty_kill
    if kill and any(x["opponent_events"] for x in kill):
        conceded = sum(x["goals_against"] for x in kill)
        remarks.append({
            "tone": "warning" if conceded else "positive", "title": "La défense à 5 contre 6 a des preuves de contexte adverse",
            "text": "Évaluez la rotation, le couloir de tir laissé, la géométrie du contre et la vision de la gardienne sur ces séquences. N'attribuez pas un stop au seul dispositif tant que le suivi vidéo ne confirme pas la forme défensive.",
            "evidence": f"{len(kill)} séquences d'infériorité taguées ; {nb(conceded, 'but adverse', 'buts adverses')} dans ce contexte."
        })
    if not remarks:
        remarks.append({"tone": "neutral", "title": "Pas encore assez de preuves tactiques vérifiées", "text": "Ajoutez les débuts de phase, le camp (équipe / adversaire) et les issues clés. AquaMetric n'invente volontairement aucune conclusion sur les dispositifs ou la qualité des décisions à partir de données éparses.", "evidence": f"{nb(len(events), 'événement vérifié disponible', 'événements vérifiés disponibles')}."})

    phase_cards = []
    for key in ["power_play", "penalty_kill", "counterattack", "defensive_recovery", "even_attack", "even_defence"]:
        seqs = [s for s in sequences if s["phase"] == key]
        lib = TACTICAL_LIBRARY.get(key, {})
        phase_cards.append({
            "key": key,
            "label": phase_label(key),
            "sequences": len(seqs),
            "principles": lib.get("principles", []),
            "patterns": lib.get("patterns", []),
            "requires_tracking_for": lib.get("requires_tracking_for", []),
            "summary": summarize_phase(key, seqs),
        })

    limitations = [
        "Les dispositifs comme 4-2, 3-3, pressing, zone en M ou 2-4 en retrait ne sont pas affirmés sans suivi des joueuses et du ballon ou codage explicite de l'analyste.",
        "Les conclusions tactiques actuelles reposent sur les événements vérifiés ; elles ne remplacent pas des données de position issues de la vision par ordinateur.",
        "Le contexte du match (écart au score, niveau adverse, temps morts, quart-temps, moment des exclusions) doit être ajouté avant que les comparaisons à des références deviennent solides.",
    ]

    return {
        "confidence": _confidence(len(events), explicit_phases),
        "event_count": len(events),
        "explicit_phase_count": explicit_phases,
        "headline": headline,
        "remarks": remarks,
        "phases": phase_cards,
        "sequences": sequences,
        "match_context": match_context,
        "research_lens": [
            "Les analyses notationnelles justifient de séparer jeu à égalité, contre-attaque et supériorité selon la durée, les passes, les exclusions / penaltys, l'origine et l'issue du tir.",
            "Les études sur le haut niveau féminin international retiennent les buts en supériorité, l'issue des contre-attaques, les interceptions / contres et les arrêts comme indicateurs discriminants utiles, pas comme des règles causales universelles.",
            "Les matchs serrés et déséquilibrés se lisent différemment ; le contexte du score est conservé avant toute comparaison."
        ],
        "limitations": limitations,
    }


def build_phase_sequences(events):
    events = sorted(events, key=lambda e: e.second)
    starts = []
    current_phase = None
    last_second = None
    for i, e in enumerate(events):
        meta = _meta(e)
        explicit_start = PHASE_START_EVENTS.get(e.event_type)
        tagged_phase = meta["phase_tag"] if meta["phase_tag"] not in {"", "auto"} else None
        phase = explicit_start or tagged_phase
        # A phase tag describes the current sequence; it should not create a new
        # sequence on every event. Start only on an explicit start marker, a
        # phase change, or after a long gap.
        gap_reset = last_second is not None and e.second - last_second > 35
        if explicit_start or (phase and (phase != current_phase or gap_reset)):
            starts.append((i, e.second, phase))
            current_phase = phase
        elif phase:
            current_phase = phase
        if gap_reset and not phase:
            current_phase = None
        last_second = e.second
    sequences = []
    for n, (idx, second, phase) in enumerate(starts):
        next_second = starts[n + 1][1] if n + 1 < len(starts) else second + 35
        end_second = min(second + 35, next_second)
        seq_events = [e for e in events if second <= e.second < end_second]
        counts = Counter(e.event_type for e in seq_events)
        for_counts = Counter(e.event_type for e in seq_events if _meta(e)["perspective"] == "for")
        against_counts = Counter(e.event_type for e in seq_events if _meta(e)["perspective"] == "against")
        first_shot = next((e for e in seq_events if _meta(e)["perspective"] == "for" and e.event_type in SHOT_EVENTS), None)
        sequences.append({
            "phase": phase,
            "start": second,
            "end": end_second,
            "duration": round(end_second - second, 1),
            "events": len(seq_events),
            "opponent_events": sum(against_counts.values()),
            "passes": sum(for_counts[x] for x in PASS_EVENTS),
            "shots": sum(for_counts[x] for x in SHOT_EVENTS),
            "goals": for_counts["goal"],
            "losses": sum(for_counts[x] for x in LOSS_EVENTS),
            "shots_for": sum(for_counts[x] for x in SHOT_EVENTS),
            "shots_against": sum(against_counts[x] for x in SHOT_EVENTS),
            "goals_for": for_counts["goal"],
            "goals_against": against_counts["goal"],
            "losses_for": sum(for_counts[x] for x in LOSS_EVENTS),
            "blocks_for": for_counts["block"],   # P1-200 : un tir contré de l'équipe n'est pas un contre défensif
            "fast_recovery": for_counts["fast_recovery"],
            "late_recovery": for_counts["late_recovery"],
            "time_to_first_shot": round(first_shot.second - second, 1) if first_shot else None,
        })
    return sequences


def _seq(seqs) -> str:
    return nb(len(seqs), "séquence taguée", "séquences taguées")


def summarize_phase(key: str, seqs: list[dict]) -> str:
    if not seqs:
        return "Aucune séquence codée explicitement pour l'instant. Ajoutez les débuts de phase ou attendez le futur moteur de suivi."
    shots = sum(s["shots_for"] for s in seqs)
    goals = sum(s["goals_for"] for s in seqs)
    losses = sum(s["losses_for"] for s in seqs)
    shot_times = [s["time_to_first_shot"] for s in seqs if s["time_to_first_shot"] is not None]
    if key == "power_play":
        with_shot = sum(1 for s in seqs if s["shots_for"] > 0)
        base = f"{_seq(seqs)} · {with_shot} avec un tir · {nb(goals, 'but', 'buts')} · {nb(losses, 'perte', 'pertes')}"
    elif key == "penalty_kill":
        conceded = sum(s["goals_against"] for s in seqs)
        opp_shots = sum(s["shots_against"] for s in seqs)
        base = f"{_seq(seqs)} · {nb(opp_shots, 'tir adverse', 'tirs adverses')} · {nb(conceded, 'but encaissé', 'buts encaissés')} dans ce contexte"
    elif key == "counterattack":
        base = f"{nb(len(seqs), 'transition taguée', 'transitions taguées')} · {nb(shots, 'tir', 'tirs')} · {nb(goals, 'but', 'buts')} · {nb(losses, 'perte', 'pertes')}"
    elif key == "defensive_recovery":
        late = sum(s["late_recovery"] for s in seqs); fast = sum(s["fast_recovery"] for s in seqs)
        base = f"{nb(len(seqs), 'repli tagué', 'replis tagués')} · {fast} {pl(fast, 'rapide', 'rapides')} · {late} {pl(late, 'tardif', 'tardifs')} · {nb(sum(s['goals_against'] for s in seqs), 'but encaissé', 'buts encaissés')} dans ce contexte"
    else:
        base = f"{_seq(seqs)} · {nb(shots, 'tir', 'tirs')} · {nb(goals, 'but', 'buts')} · {nb(losses, 'perte', 'pertes')}"
    if shot_times:
        base += f" · {f'{sum(shot_times)/len(shot_times):.1f}'.replace('.', ',')} s en moyenne avant le premier tir tagué"
    return base
