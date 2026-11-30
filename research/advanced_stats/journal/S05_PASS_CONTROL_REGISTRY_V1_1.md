# S05 — registre complémentaire v1.1 — 2026-11-29
Base b94cee693562fb19836af49746f8f3d94bf9c7c3; correctif PR75 7a54dc5; test de concordance 86a6647fc42b2d4a52a687a3ee10cca970529b99. Destinataire I. Registre historique stats-advanced a99cfcba conservé. Aucun nouvel indicateur.

## Chaîne
Preuve candidate: VideoActionAnalysis.segments_json, segment.result.actions / ball_control, normalisés par video_action_runner; video_action_report canonicalise les actions comptées et borne les intervalles au segment. pass_ledger(counted), control_report(control_rows) -> snapshot.video_actions.pass_ledger / ball_control. Web et HTML: pass_control_rows.html, section passControl. ZIP: 03_events/pass_control.json contient les deux objets complets; CSV pass_network.csv et ball_control_intervals.csv sont des projections, pas un export exhaustif. automatic_video_actions.csv conserve les preuves des actions (second, confidence, evidence, identity_evidence, team_evidence, receiver_cap_number, receiver_evidence, pass_method). JSON snapshot: contrat à vérifier par I sur endpoint public autorisé; test actuel compare snapshot interne et JSON ZIP. Pas de modification snapshot.

## Clés atomiques
P = pass_ledger.teams[side]; B = ball_control.teams[side]; C = ball_control. side = for/against/unknown. n = nombre de candidats admissibles du côté (types pass_complete, assist, key_pass, bad_pass, pass_unknown; hors replay, conflit, non compté). k = réussites (trois premiers types). Toutes les mesures sont limitées à l'échantillon candidat, couverture sportive inconnue. Bonnet avec preuve, pas identité confirmée. JSON ZIP: toutes les clés ci-dessous. W = web/HTML; N = pass_network.csv; D = ball_control_intervals.csv; — = pas de projection dédiée constatée.

| Clé | Formule / unité | n / dénominateur | Absence | Projection |
|---|---|---|---|---|
| P.attempts | n, compte | n / aucun | null si n=0 | W |
| P.completed | k, compte | n / aucun | null si n=0 | W |
| P.failed | bad_pass, compte | n / aucun | null si n=0 | W |
| P.unknown | pass_unknown, compte | n / aucun | null si n=0 | W |
| P.completion_pct | round(100*k/n,1), % | n / n | null si n=0 ou issue inconnue | W |
| P.sent[cap] | tentatives avec émettrice prouvée, compte | n / aucun | clé absente | — |
| P.received[cap] | réussites avec receveuse prouvée distincte de passeuse, compte | k / aucun | clé absente | — |
| P.players[].cap | union bonnets sent/received, identifiant | n / aucun | liste vide | W |
| P.players[].sent | compteur sent du bonnet | n / aucun | zéro dans ligne existante, pas zéro match | W |
| P.players[].received | compteur received du bonnet | k / aucun | idem | W |
| P.network[].from | bonnet émetteur prouvé | k / aucun | liste vide | W,N |
| P.network[].to | bonnet receveur prouvé distinct | k / aucun | liste vide | W,N |
| P.network[].count | réussites de paire orientée | k / aucun | aucune ligne | W,N |
| P.methods[mode] | fréquence méthode, compte | n / aucun | objet vide; mode unknown si absent | W |
| P.unattributed_passers | n - somme sent, compte | n / aucun | null si n=0 (PR75) | W |
| P.unattributed_receivers | k - somme received, compte | k / aucun | null si n=0 (PR75) | W |
| pass_ledger.scope | observed_candidates_only, texte | — | constant | W (texte) |
| C.observed_video_seconds | union des intervalles admissibles, s | durée union / aucun | 0 = aucune durée observée, pas absence de contrôle réel | W si intervalles |
| C.conflicting_video_seconds | union des conflits équipe/identité, s | durée union / aucun | 0 = aucun conflit observé | W si intervalles |
| C.excluded_intervals | nombre de lignes rejetées | lignes entrantes / aucun | 0 = aucun rejet | W si intervalles |
| B.control_video_seconds | somme durées disjointes du côté, s | durée union / aucun | null si aucune durée du côté | W |
| B.unattributed_video_seconds | durée côté - somme joueurs, s | durée côté / aucun | null si aucune durée côté | — |
| B.players[].cap | bonnet attribué unique, identifiant | durée côté / aucun | liste vide | W |
| B.players[].control_video_seconds | somme durées du bonnet, s | durée côté / aucun | aucune ligne | W |
| C.intervals[].start_second | début vidéo, s | intervalle / aucun | aucune ligne | W,D |
| C.intervals[].end_second | fin vidéo, s | intervalle / aucun | aucune ligne | W,D |
| C.intervals[].seconds | fin - début, arrondi 3 décimales, s | intervalle / aucun | aucune ligne | D |
| C.intervals[].side | côté unique ou unknown | intervalle / aucun | aucune ligne | W,D |
| C.intervals[].cap_number | bonnet unique avec preuve | intervalle / aucun | null, CSV vide | W,D |
| C.intervals[].status | identified/unresolved_cap/identity_conflict/team_conflict/unknown_team | intervalle / aucun | aucune ligne | W,D |
| C.scope | candidate_visible_control_video_time, texte | — | constant | W (texte) |

Contrôle: confiance >=0.65 et <=1, preuve non vide, bornes finies, hors replay/conflit. Union demi-ouverte, pas de remplissage des trous; conflit interéquipes vers unknown, conflit bonnets conserve côté. Temps vidéo != chrono réglementaire. Pas de taux de possession extrapolé. Les CSV dédiés ne couvrent pas les agrégats; ne pas prétendre exhaustivité. Les alias team.basic.pass_attempts et pass_completion_pct sont couverts par test HTTP historique; autres alias à auditer avant validation S05 entière.

## Passation
Test synthétique source/tests/test_s05_pass_export_contract.py : comparaison objets JSON complets et lignes CSV avec snapshot, cas non vide et absent, présence section HTML. CI à consulter sur SHA final; aucune exécution locale revendiquée. Le test HTML ne vérifie pas chaque cellule. I: vérifier endpoint JSON, alias et couverture CSV, corriger workflow live obsolète séparément. Prochaine famille après validation de ce contrat: compositions lot12. Objectif 112, fiches, cartes, tactique, 3D conditionnelle inchangés. Aucun score de jalon ajouté.

## Validation 2026-11-30 — passation I
HEAD testé 1f22cca9c8c61adc32e146d447ed76cec3f00c4c. CI 46323141729, job 141535677815 : 12 exécutions réussies en 1.493 s (5 tests hérités exécutés deux fois, 2 tests S05 distincts). Cas non vide et manquant OK après normalisation JSON. CI générale 46323141759 : verify et calibrated-http verts; live-release-fourteen rouge, assertion /health attend 9fe9e0eaf95efce21e389843f0380819ab2caf14 mais reçoit b94cee693562fb19836af49746f8f3d94bf9c7c3 avec ok=true. I seul doit corriger le gate partagé. Scope synthétique, aucune précision sportive ni point de jalon. Prochain contrat : compositions lot12, après résolution du gate. Aucun changement de code dans ce commit de preuve.
