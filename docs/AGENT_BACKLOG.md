# AGENT_BACKLOG — agent d'amélioration continue

Mémoire de l'agent horaire. Lire en entier au début de chaque passage (l’archive : seulement par recherche).
Objectif final : analyse de match complète, logique, juste et exhaustive depuis
(1) un fichier importé, (2) plusieurs fichiers importés (parties vidéo d'un même match
ou fichiers de stats), (3) un lien YouTube.

## Environnement de l'agent (important pour aller vite)

- La session cloud de l'agent **n'a pas d'accès réseau pour pip** : `fastapi` et `sqlalchemy`
  ne sont pas installés. Seuls les tests purs (`analytics/`, services sans SQLAlchemy) tournent
  localement : `cd source && python -m pytest -q tests/test_analytics_*.py`.
- **Passage 145 : pip fonctionne de nouveau** (`pip install -q -r source/requirements.txt pytest-xdist`) → suite complète
  locale possible : `cd source && PYTHONPATH=. DATABASE_URL=sqlite:///$TMP/ci.db UPLOAD_DIR=$TMP/up EVIDENCE_DIR=$TMP/ev python -m pytest -q`
  (~3 min, séquentiel ; `-n` impossible : base SQLite partagée). 4 échecs ENVIRONNEMENTAUX attendus localement
  (`rapidocr-onnxruntime==1.4.4` introuvable pour ce Python : `test_analysis_measurement_recovery` ×3,
  `test_ocr_lazy_preprocessing` ×1) — verts en CI. Parcours de bout en bout réel (sans simulation) faisable avec
  TestClient + vidéo synthétique ffmpeg : très utile pour trouver des défauts d'affichage.
  **Passage 169 : vérifier aussi dans Chromium** (Playwright préinstallé) : lancer `python -m uvicorn main:app --port 8765`
  (mêmes variables d'environnement), se connecter via `page.request.post('/login', {form:…})`, puis `page.goto` ; le JS
  (`premium-product.js` redirige `/matches/{id}` vers le rapport !) change ce que voit l'utilisateur.
- **Passage 302 : la CI de main était ROUGE depuis 1,5 jour sans être vue** (ffmpeg 8 sur le runner, 6.1 en local).
  Au début de CHAQUE passage : `gh api "repos/azertyuiop95200/aquametric-waterpolo/actions/workflows/v12-ci.yml/runs?branch=main&per_page=1" --jq '.workflow_runs[0].conclusion'`
  → si `failure`, c'est la priorité n°1 (lire les lignes `FAILED` du job). Environnement proche de la CI : `uv venv -p
  /usr/bin/python3.12 $TMP/v312` + `uv pip install -r source/requirements.txt pytest`, ffmpeg 9 extrait de la roue
  `imageio-ffmpeg==0.8.2` (`pip download --no-deps`, dézipper, copier le binaire sous le nom `ffmpeg` dans un dossier mis
  en tête du PATH).
- Vérification complète = CI GitHub. Méthode utilisée : pousser une branche `agent/<item>`,
  lancer `gh api -X POST repos/azertyuiop95200/aquametric-waterpolo/actions/workflows/v12-ci.yml/dispatches -f ref=agent/<item>`,
  attendre (~2–3 min), lire la conclusion
  (`gh api "repos/.../actions/workflows/v12-ci.yml/runs?branch=agent/<item>&per_page=1"`),
  puis seulement si `success` : `git push origin agent/<item>:main` (fast-forward) et supprimer la branche.
- Suite locale : utiliser des `UPLOAD_DIR` / `EVIDENCE_DIR` NEUFS à chaque exécution (un dossier réutilisé fait
  échouer `test_agent_import_pipeline` ×2 : fichiers `*_parts.json` attendus mais déjà présents, constaté passage 150).
- D'autres agents/humains poussent des branches `r25-*` etc. : toujours `git fetch` + rebase avant push.
- La suppression de branche distante (`git push --delete`) est refusée (HTTP 403) : laisser les branches `agent/*`, ne pas réessayer.

## Carte du code (parcours import → analyse → rapport)

Ordre d'enregistrement des routes (FastAPI : la PREMIÈRE route qui correspond gagne) :
1. `security.py::install_security` inclut `premium_ingest_routes`, `rapid_analysis_routes`,
   `match_stats_routes`, etc. → **`POST /matches` réel = `premium_ingest_routes.premium_create_match`**.
2. `extensions.py::install_extensions` → `priority_analysis_routes.install_priority_analysis_routes`
   (routes produit : `/analysis/url/create` = `analysis_input_routes_v3`, `/analysis/start`,
   capture navigateur `capture_turbo_routes_v16`, résultat `analysis_result_clean_v2`…).
   `analysis_input_routes_v2.create_flexible_uploaded_match` est enregistrée sur `POST /matches`
   mais **masquée** par la route premium (code mort de fait).
3. `main.py` : routes historiques (masquées quand une route antérieure existe).

| Étape | Fichier |
|---|---|
| Formulaire nouvelle analyse | `templates/match_new.html`, `static/analysis-input-mobile.js` |
| Import fichier vidéo | `premium_ingest_routes.py` (`premium_create_match`, `_save_upload`) ; envoi par morceaux `static/resumable-upload.js` → `resumable_upload_routes.py` (champ `video_envois`) |
| Lien YouTube | `analysis_input_routes_v3.py` → `/matches/{id}/analysis/browser-capture` (partage d'onglet, `capture_turbo_routes_v16.py` + bases v5/v13…) |
| Analyse vidéo fichier | `video_action_routes.upload_analysis_background` → `services/complete_analysis_runner.py` + `services/deep_analysis_sequences.py` ; actions IA `services/video_action_runner.py` (fournisseur Gemini optionnel) |
| Rapport principal | `analysis_result_clean_v2.py` + `templates/analysis_result_clean_v2.html` (+ `analysis_all_measurements.html`, `analysis_scoreboard_evidence.html`) ; snapshot `services/analysis_product.py` |
| Progression | `services/capture_report_progress.py::report_progress`, `/matches/{id}/analysis/progress` |
| Codage statistique + rapport stats complet | `match_stats_routes.py`, `analytics/` (pur Python : `events.py`, `app_bridge.py`, `cli.generate_report`, `report.py`), `templates/match_coding.html` |
| Événements vérifiés | `services/event_evidence.py::verified_events` |
| Export | `/matches/{id}/analysis/report.html`, `/export.zip`, `/statistiques.csv` |

## Backlog priorisé

> **Archivage (passages 433, 461, 483, 504, 520, 548 et 569)** : les items terminés jusqu’à P2-1439 (passage 548) et les plus anciens items P0 faits (passage 569), les journaux avant le passage 561, P2-1213 / P1-975 (journaux jusqu'au passage 511) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [x] **SONDE PASSAGE 582 (faite)** : trois liens YouTube capturés partie par partie, deux recouvrements (vidéo 2 reprend 30 s / 20 s avant la fin de la 1, vidéo 3 35 s / 25 s avant la fin de la 2 ; lectures toutes les 4 s / 13 s), buts dans les passages communs, codage importé (pur Python puis TestClient page Statistiques). Justes : deux recouvrements mesurés et dits, lectures revues marquées. Défaut : **P1-1546**.
- [x] **P1-1546 BUT CODÉ À L'INSTANT OÙ IL SE REVOIT (DÉBUT DE LA PARTIE / DU LIEN SUIVANT QUI REPREND AVANT LA FIN DU PRÉCÉDENT) : « BUT LU AU TABLEAU … SANS BUT CODÉ — BUT OUBLIÉ AU CODAGE »** (sonde 582 : les lectures du passage revu sont ignorées depuis P1-1534 / P1-1544, mais l'instant codé y restait : le but de la 1re fois filmée n'avait plus de but codé à moins de 20 s) **FAIT** : `services/analysis_diagnostics.mark_refilmed_observations` garde la fenêtre sur chaque lecture marquée (`refilmed_window` = [début, fin] de la 2ᵉ fois filmée) ; `analytics/scoreboard_clock._refilmed_windows` / `_unrefilmed` : dans `_event_instant`, un instant vidéo codé dans une fenêtre est ramené au même moment de la 1re fois filmée (− durée du recouvrement) pour tous les contrôles du codage (buts lus sans but codé, buts codés sans changement du tableau, coupure du déroulé, buts décalés). Vaut pour les fichiers importés (P1-1534) comme pour les liens YouTube (P1-1544). Lectures non marquées (ancienne analyse) : inchangé ; but vraiment oublié : toujours signalé. Test `tests/test_refilmed_goal_coded_in_replay_p1_1546.py` (4 dont 1 de bout en bout ; 3 échouent sans le correctif).
- [x] **SONDE PASSAGE 581 (faite)** : match en deux liens YouTube, partie 1 capturée (Q1–Q2, but de Granville, 1–0), puis fichier vidéo des Q3–Q4 ajouté par « Ajouter la vidéo du match » (`/video/attach`) et analysé (lectures simulées), codage importé ; TestClient page résultat + page Statistiques. Défaut : **P2-1545**. Page Statistiques : rien de faux (but de Q1 sans instant vidéo, contrôle du but de Q3 juste).
- [x] **P2-1545 LIEN YOUTUBE CAPTURÉ (Q1–Q2) PUIS FICHIER VIDÉO DES Q3–Q4 AJOUTÉ : LE RAPPORT DISAIT « PÉRIODES Q1, Q2 ABSENTES DE LA VIDÉO » ET « BUT N° 1 MARQUÉ AVANT LE DÉBUT DE LA VIDÉO, NON FILMÉ » SANS UN MOT DE LA CAPTURE QUI LES AVAIT LUES** (passage 581) **FAIT** : le fichier importé remplace le lien (`attach_match_video`, `match_youtube_parts` vide dès qu'il y a un fichier) ; l'agrégat des captures (`_youtube_parts_aggregate`) n'est plus utilisé dès que l'analyse du fichier est la plus récente. `services/analysis_diagnostics.youtube_captures_not_in_file(captures, observations_fichier)` (pur) : périodes lues (≥ 3 lectures stables, hors passage revu) sur la dernière capture de chaque partie mais absentes des lectures du fichier → « Capture du lien YouTube non reprise dans ce rapport (partie 1 du lien : Q1, Q2 lues au tableau, dernier score lu 1–0 en Q2) : le fichier vidéo importé remplace le lien et ne filme pas ces périodes (Q1, Q2). Rien n’en est compté ici (chronologies différentes, jamais fusionnées) ; pour l’analyser, ajouter la vidéo de ces périodes au fichier (« Ajouter des parties à la vidéo », au début) ou la coder ». Ajouté au message du diagnostic (`services/analysis_product._note_youtube_captures_not_in_file`, clé `youtube_captures_not_in_file`) seulement pour un fichier importé déjà analysé (lectures stables), analyse non périmée, sans agrégat. Rien si le fichier couvre toutes les périodes, ou pas encore analysé. Test `tests/test_youtube_capture_then_file_p2_1545.py` (3, dont 1 de bout en bout). Non fait (volontaire) : fusionner les lectures de la capture avec celles du fichier (deux chronologies différentes, risque de faux).
- [x] **SONDE PASSAGE 580 (faite)** : deux liens YouTube capturés partie par partie dont le second reprend 40 s (lectures toutes les 4 s) ou 20 s (lectures toutes les 13 s) avant la fin du premier, but de Granville dans le passage commun, codage importé (pur Python `aggregate_captures` + `board_goals_messages`, puis TestClient page Statistiques). Défaut : **P1-1544**.
- [x] **SONDE PASSAGE 579 (faite)** : `tools/sonde_deux_fichiers.py --chevauchement --chevauchement-variante chrono|joueur|seul2` (but du passage commun codé dans Partie2.xml à 1:44 au lieu de 1:45 / avec la buteuse #7 au lieu de #4 / seulement dans Partie2.xml). `chrono` : **défaut P1-1543**. `joueur` : 2–1 gardé, mais dit à l'import (« même instant que … détails différents — à vérifier »), contrôles de cohérence (« 2 buts codés au même instant — doublon probable ») et contrôle du score (« écart à vérifier ») : laissé ainsi (quelle buteuse garder ? ambigu, test P1-1541 voulu). P2-1542 traité par le passage 578.
- [x] **P1-1543 PARTIES VIDÉO QUI SE RECOUVRENT, BUT DU PASSAGE COMMUN CODÉ DANS LES DEUX TIMELINES AVEC UN CHRONO QUI DIFFÈRE D'1–2 S : COMPTÉ DEUX FOIS (2–1 AU LIEU DE 1–1)** (P1-1541 exigeait des valeurs identiques ; P2-1472 disait seulement « 1 but de trop, rien n'est retiré ») **FAIT** : `analytics/app_bridge._refilmed_near_goal` (appelé après `_refilmed_twin` dans `_merge_rows`) : buts seulement (hors tirs au but), toutes les valeurs identiques sauf chrono et instant vidéo, écart de chrono 1–2 s (`REFILMED_NEAR_CLOCK_S`), instants dans deux parties CONSÉCUTIVES, celui de la partie précédente dans ses 120 dernières secondes et l'autre dans les 120 premières de la suivante (`REFILMED_EDGE_S`), une seule candidate → ligne retirée par `_drop_refilmed_twins`, note « … avec un chrono un peu différent (01:45 dans Partie1.xml, 01:44 ici) : passage filmé deux fois (parties qui se recouvrent), but compté une seule fois, au chrono de Partie1.xml — à vérifier ». Vérifié de bout en bout : 1–1, contrôle du score concordant, temps en tête G 0:45 / égalité 6:55. Écart 5 s, autre joueuse, loin des bords, même partie, vidéo d'un seul tenant : inchangé. **Test P2-1472 mis à jour** (même scénario : le but n'est plus « 1 but de trop » mais compté une fois, avec la même cause « passage filmé deux fois ») — décision justifiée : deux buts d'une même joueuse à 2 s de jeu n'existent pas. Test `tests/test_overlapping_parts_clock_differs_p1_1543.py` (3).
- [x] **P1-1544 DEUX LIENS YOUTUBE QUI SE RECOUVRENT (VIDÉO 2 REPRISE 40 S AVANT LA FIN DE LA VIDÉO 1), BUT DU PASSAGE COMMUN CODÉ : « BUT LU AU TABLEAU (0–0 → 1–0) … SANS BUT CODÉ — BUT OUBLIÉ AU CODAGE »** (sonde 580, pur Python puis TestClient : le recouvrement était mesuré et dit dans les limites (P1-1043), mais les lectures du passage revu — score redescendu puis remonté — n'étaient pas marquées comme relecture : P1-1534 / P2-1542 ne valaient que pour les fichiers importés ; lectures espacées de 13 s : recouvrement de 20 s non mesuré du tout ; page Statistiques muette) **FAIT** : `services/youtube_parts.aggregate_captures` : repli `analysis_diagnostics._junction_clock_reversal` (span = décalage de la vidéo précédente) quand `measured_overlap` ne trouve pas 3 chronos communs ; nouvelle clé `automatic["overlap_windows"]` (`parts`, `seconds`, `junction_second` = début de la vidéo suivante, `method`, `kind`="youtube" ; `overlaps` inchangé) ; `mark_refilmed_observations` appliqué aux observations agrégées ; phrase des limites « (chrono du tableau qui recule à la jonction, dans la même période) » + « Les lectures du tableau du passage revu (début de la vidéo 2) ne servent pas aux contrôles du codage. » ; `services/analysis_product.analysis_snapshot` → `diagnostics["youtube_overlaps"]` ; `match_stats_routes` meta `fichiers_recouvrement` = `uploaded_overlaps` sinon `youtube_overlaps` ; `analytics/report` : avis `#fichiersRecouvrement` « Vidéos YouTube qui se recouvrent (…) : la vidéo 2 reprend environ 0:40 avant la fin de la vidéo 1… ». Vidéos qui se suivent : rien. Test `tests/test_youtube_parts_overlap_p1_1544.py` (5 dont un de bout en bout : 2 liens, 2 captures `MatchCapturePart` + `AutonomousAnalysis`, codage importé, page Statistiques ; 4 échouent sans le correctif). NB : numéro 1543 pris en parallèle par le passage 579 (branche `agent/p1-1543`).
- [x] **SONDE PASSAGE 578 (faite)** : `tools/sonde_deux_fichiers.py --chevauchement` (Partie1.mp4 Q1 3:00 → 1:30 + Partie2.mp4 Q1 1:50 → 0:20 : 20 s en commun ; but de Granville #4 à Q1 1:45 dans le recouvrement, codé dans Partie1.xml ET Partie2.xml ; but de Lille à Q1 1:00). Défauts : **P1-1541**, **P2-1542**. Juste, vérifié à la main après correctifs : temps en tête G 0:45 / égalité 6:55 sur 7:40.
- [x] **P2-1542 PARTIES VIDÉO QUI SE RECOUVRENT DE 20 S, LECTURES DU TABLEAU ESPACÉES (~13 S) : RIEN NE DISAIT LE RECOUVREMENT** (page résultat et page Statistiques muettes : `measured_overlap` exige 3 chronos communs, un seul lu) **FAIT** : `services/analysis_diagnostics._junction_clock_reversal` (repli de `uploaded_parts_overlaps`, clé `method` = « reversal ») : deux dernières lectures du fichier k et deux premières du suivant, même période, chrono qui tourne normalement de chaque côté (± 2 s), chrono plus haut d'au moins 3 s au début du suivant, score jamais plus haut → recouvrement = écart de chrono + vidéo écoulée (≤ durée du fichier). Phrases : diagnostic « (chrono du tableau qui recule à la jonction, dans la même période) » ; page Statistiques `#fichiersRecouvrement` « (chrono du tableau qui recule à la jonction) » et fin corrigée (« une action codée dans les deux fichiers avec les mêmes valeurs n’est comptée qu’une fois (dit à l’import), mais codée avec un chrono ou une joueuse différents elle serait comptée deux fois »). Fichiers qui se suivent, chrono arrêté, autre période, score plus haut : rien. Vérifié de bout en bout (sonde `--chevauchement`) : « reprend environ 20 s avant la fin du fichier 1 », score 1–1 inchangé. Test `tests/test_overlap_clock_reversal_p2_1542.py` (3).
- [x] **P1-1541 PARTIES VIDÉO QUI SE RECOUVRENT, BUT DU PASSAGE COMMUN CODÉ DANS LES DEUX TIMELINES : COMPTÉ DEUX FOIS (2–1 AU LIEU DE 1–1)** (seul avis : « recouvrement entre fichiers à vérifier, détails différents » et « 2 buts codés au même instant — doublon probable » ; déroulé, temps en tête, contrôle du score « écart » faux) **FAIT** : `analytics/app_bridge._refilmed_twin` (dans `_merge_rows`, sources différentes) : toutes les valeurs identiques sauf l'instant vidéo, instants dans deux parties DIFFÉRENTES de la vidéo assemblée (`part_offsets`, ≥ 2 parties), une seule candidate, instant non encombré → ligne marquée `_refilme`, retirée après le fichier par `_drop_refilmed_twins` (APRÈS `_drop_reimported_file` : un fichier entier en double garde son message P1-1533), comptée comme doublon ; note (Points à vérifier) « Partie2.xml : même action que Partie1.xml (P1 01:45, but Granville #4), codée dans deux parties vidéo différentes (fichier 1 à 1:15, fichier 2 à 0:05) : passage filmé deux fois (parties qui se recouvrent), action comptée une seule fois — à vérifier » (`REFILMED_MARK`, nom d'équipe par `match_stats_routes._overlap_team_names`). Même partie, valeur différente, vidéo d'un seul tenant : inchangé. Vérifié de bout en bout : 1–1, temps en tête G 0:45 / égalité 6:55 sur 7:40 (juste), contrôle du score concordant. Test `tests/test_overlapping_parts_coded_twice_p1_1541.py` (4).
- [x] **P2-1540 POINTS CLÉS MUETS SUR LE CODAGE POURSUIVI APRÈS L'ARRÊT DE LA VIDÉO** (lacune vue passage 576 : « meilleure période » comptait le but de Lille codé après l'arrêt de la vidéo à P3 7:00 sans réserve) **FAIT** : `analytics/report.py` (points clés, après la réserve P2-1500/P2-1523) : quand `S['codage_apres_video']['buts']` > 0 et qu'un point de comparaison des périodes est affiché → « Vidéo arrêtée à P3 7:00 : 1 but codé ensuite, non filmé (non vérifiable par la vidéo ni par le tableau de score), compté dans la meilleure période et la régularité ci-dessus. » Sans but après l'arrêt, ou sans arrêt de vidéo : rien. Vérifié aussi sans colonne `video_s` (fichier de stats seul) : avis, déroulé et liste des buts corrects. Test ajouté dans `tests/test_coded_after_video_end_p2_1536.py`.
- [x] **SONDE PASSAGE 576 (faite)** : `tools/sonde_un_fichier_pause.py --reimport-after-parts --q3-codage [--q3-oubli]` (partie Q3 60 s avec but de Granville à 30 s, XML réimporté avec ce but à Q3 7:30 et un but de Lille à Q3 6:30, APRÈS l'arrêt de la vidéo à Q3 7:00 ; `--q3-oubli` : but de Granville de Q3 filmé absent du XML). Justes, vérifiés à la main : temps en tête G 16:30 / égalité 1:00 sur 17:30 (codage jusqu'à la fin de P3), contrôle du score « à la fin de la vidéo le codage donnait 3–1, comme le tableau », instant vidéo du but de Lille retiré à l'import (au-delà de la vidéo). Défauts : P2-1536, P2-1537, P2-1538, P2-1539.
- [x] **P2-1536 VIDÉO ARRÊTÉE PENDANT LE TEMPS CODÉ, CODAGE POURSUIVI AU-DELÀ : RIEN NE LE DISAIT SUR LA PAGE STATISTIQUES** (déroulé « sur 17:30 de jeu, dont 6:31 non filmées » alors que les 7:00 de fin de P3 codées ne sont pas filmées non plus ; but codé après la vidéo affiché « – » sans explication) **FAIT** : `analytics/cli.coded_after_video_end(fin_video, rows, goals, period_s)` (période de fin ≤ dernière période codée, actions codées > 10 s après) → `S['codage_apres_video']` (`actions`, `buts`, `non_filme`) ; `report` : avis `#codageApresVideo` « Vidéo arrêtée à P3 7:00 (dernière lecture du tableau), mais le codage continue après : 1 action codée plus tard (dont 1 but), pendant des moments non filmés (7:00 de jeu codé après l'arrêt de la vidéo) : … ne peuvent pas être vérifiées par la vidéo ni par le tableau de score » ; déroulé « vidéo arrêtée à P3 7:00 : 7:00 de jeu codées ensuite, non filmées » (plus « jeu filmé ») ; liste des buts « codé après la fin de la vidéo (P3 7:00) : but non filmé, non vérifiable par la vidéo » (`.apresVideo`). Test `tests/test_coded_after_video_end_p2_1536.py` (2).
- [x] **P2-1537 BUT FILMÉ OUBLIÉ AU CODAGE QUAND LE CODAGE CONTINUE APRÈS L'ARRÊT DE LA VIDÉO : DÉROULÉ SANS COUPURE** (`--q3-oubli` : « Granville 10:00, égalité 7:30 » sans réserve) **FAIT** : `analytics/scoreboard_clock.board_goal_cut` : partie couverte par le codage prolongée jusqu'à la dernière action codée en temps écoulé (`covered`, chrono lu à la fin du passage au tableau ≥ 20 s avant) ; but codé non situé de l'AUTRE équipe ignoré quand le côté du bandeau est prouvé (avant : bloquait toute coupure à moins de 60 s) ; `report.score_flow_html` : borne P2-1536 omise quand la coupure précède l'arrêt de la vidéo. Résultat : « Déroulé du score (buts codés) jusqu'à P3 7:32 … sur 9:58 de jeu … but de Granville lu au tableau (2–1 → 3–1 …) absent du codage », liste des buts « score codé, à vérifier ». Test `tests/test_board_cut_coding_past_video_end_p2_1537.py`.
- [x] **P2-1538 CONTRÔLE DU SCORE EN ÉCART : SCORE CODÉ À LA FIN DE LA VIDÉO NON COMPARÉ AU TABLEAU** (seulement « des buts manquent ou sont attribués à la mauvaise équipe ») **FAIT** : `analytics/app_bridge.score_check` : note P2-1484 (`_video_end_note`) aussi pour le statut « ecart » (sans score de départ ni tirs au but) ; phrase « … le codage donnait 2–1, alors que le tableau affichait 3–1 : à vérifier (…) ; le but codé après ce moment n'a pas été filmé et n'explique pas cet écart ». Test dans le même fichier.
- [x] **P2-1539 CONTRÔLE « BUT LU AU TABLEAU SANS BUT CODÉ » (P2-1386) MUET DANS LE MÊME CAS** **FAIT** : `scoreboard_clock.board_goals_without_coded_goal` : passage au tableau après le dernier instant situé gardé si une action codée NON située a lieu au moins 20 s de jeu après le chrono lu (comparaison période / chrono, sans durée de période). Page Statistiques et page résultat : « But lu au tableau (2–1 → 3–1) entre 237,6 s et 240,8 s de vidéo, sans but codé à moins de 20 s — but oublié au codage… ». Variante sans oubli : rien (vérifié). Test dans le même fichier.
- [x] **P2-1535 PARTIE AJOUTÉE FILMÉE MAIS NON CODÉE (Q3) : LA PAGE STATISTIQUES NE DISAIT PLUS « VIDÉO ARRÊTÉE À P3 7:00 »** (sonde 574 : seulement « P3, P4 sans action codée » ; `cli.filmed_end` exige une période de fin codée) **FAIT** : `analytics/cli.filmed_end_uncoded(fin_video, rows)` (période de fin > dernière période codée, Q1–Q4, chrono > 0) → `S['fin_video_non_codee']` (seulement si `filmed_end` ne borne rien) ; `report` : avis `#finVideoNonCodee` « Vidéo arrêtée à P3 7:00 (dernière lecture du tableau), après la dernière période codée (P2) : début de P3 filmé mais non codé (score et actions de ces moments absents des statistiques) ; fin de P3 et P4 non filmées » (« P3 et début de P4 filmés mais non codés » si une période entière est filmée sans codage) ; points clés P2-1218 complétés (« vidéo arrêtée à P3 7:00 : moments filmés non codés jusque-là, suite non filmée »). Vérifié de bout en bout (`sonde_un_fichier_pause.py --reimport-after-parts`). Test `tests/test_filmed_end_uncoded_period_p2_1535.py` (2).
- [x] **SONDE PASSAGE 574 (faite)** : nouvel outil versionné `source/tools/sonde_un_fichier_pause.py` (UN fichier : Q1 1:30 → 0:00, pause filmée `--pause` s au bandeau figé ou retiré `--pause-board blank`, puis Q2 8:00 → 6:30 ; timeline XML ; `--reimport-after-parts` ajoute Q3.mp4 à la fin, `--position 1` ajoute une partie AVANT, `--no-reimport`) ; `sonde_deux_fichiers.py --doublon video-reenc` (copie de Q1 RÉENCODÉE). Justes, vérifiés à la main : pause filmée (figée ou bandeau retiré : temps en tête G 2:00 / égalité 1:00 sur 3:00, disettes 2:10 / 2:10, aucun faux morceau), réimport du même XML après ajout de Q3 (« 3 doublons entre fichiers ignorés »), partie ajoutée au début (instants codés décalés de 89 s, déroulé juste). Défaut : **P1-1534**. Vu, non traité (mineur) : après ajout de Q3 non codée, la page Statistiques ne dit plus « vidéo arrêtée à P3 7:00 » (seulement « P3, P4 sans action codée »).
- [x] **P1-1534 MÊME PARTIE VIDÉO IMPORTÉE DEUX FOIS (COPIE RÉENCODÉE, DONC NON REFUSÉE) : « BUT OUBLIÉ AU CODAGE », DÉROULÉ COUPÉ « SCORE CODÉ FAUX À PARTIR DE P1 1:04 », BUTS « SCORE CODÉ, À VÉRIFIER »** (le recouvrement était mesuré et dit sur la page résultat, P2-1470, mais les lectures du tableau du passage revu — score redescendu à 0–0 puis remonté — passaient pour un nouveau but) **FAIT** : `services/analysis_diagnostics.mark_refilmed_observations(observations, overlaps)` (fenêtre `junction_second` → `+ seconds`, copie marquée `is_replay` / `replay_reason="refilmed_overlap"`, ignorée par `usable_readings` / `_score_readings`) appliquée dans `analysis_product._note_uploaded_overlaps` (nouveau dict `automatic`, cache intact) ; page Statistiques : avis `#fichiersRecouvrement` (`meta['fichiers_recouvrement']` = `uploaded_overlaps` du diagnostic → `S['fichiers_recouvrement']` → `report`) ; phrase du diagnostic complétée. Test `tests/test_refilmed_part_board_readings_p1_1534.py` (4).
- [x] **SONDE PASSAGE 573 (faite)** : `tools/sonde_deux_fichiers.py` étendu : `--doublon video|xml|xml2|both` (3ᵉ fichier = copie renommée de Q1.mp4 / Q1.xml / Q2.xml) et `--reimport NOM` (Q2.xml réimporté sous un autre nom en mode « Ajouter », bandeau écrit dans `reimport.txt`) ; la page d'import (`?import=1`, bandeau) est aussi écrite (`import.txt`). Vidéo en double : refusée avec un message clair (déjà fait) ; copie de Q1.xml : dédoublonnée (instants vidéo identiques, partie 1 sans décalage) et dite « 1 doublon entre fichiers ignoré » ; copie de Q2.xml (même import ou réimport) : **défaut P1-1533**. Doublons de liens YouTube : déjà refusés (« vidéo déjà listée »).
- [x] **P1-1533 FICHIER DE STATS IMPORTÉ DEUX FOIS (« Q2.xml » + « Q2 copie.xml », ou réimport « Ajouter » sous un autre nom) : CHAQUE BUT COMPTÉ DEUX FOIS (3–2 au lieu de 2–1)** (la copie, au nom différent de la partie vidéo, n'est pas rattachée à la partie 2 → instants vidéo différents → doublons exacts non reconnus ; seul avis : « recouvrement à vérifier ») **FAIT** : `analytics/app_bridge._drop_reimported_file` (appelé par `merge_csv_files` après chaque fichier) : fichier dont TOUTES les actions gardées (≥ 2) ont un unique jumeau dans un fichier précédent (codage existant compris) avec exactement les mêmes valeurs hors `video_s`, et instants vidéo tous décalés d'un même écart (± 1 s, ≠ 0) → lignes retirées (comptées en doublons), avis « Q2 copie.xml : mêmes actions que « Q2.xml » (mêmes valeurs, instants vidéo tous décalés de −1:30) : fichier déjà importé, ses 2 actions ignorées (sinon comptées deux fois) — à vérifier », avis « même instant que » de ces lignes retirés. Une action nouvelle, une valeur différente (P3-1170), une seule action ou des écarts différents (P1-319) : inchangé. Essai écarté : refus des fichiers au contenu identique octet pour octet → cassait les feuilles par période identiques dont la période est lue dans le nom (q1.csv / q2.csv, P0-944, P1-952, P2-798, P2-805). Test `tests/test_identical_stats_file_twice_p1_1533.py` (5).
- [x] **SONDE PASSAGE 572 (faite)** : `tools/sonde_deux_fichiers.py` (durée 7:00, Q2 à 6:00, but de Lille pendant le début de Q2 non filmé ; variantes codé à Q2 7:10 / instant 1 s, et reprise normale Q2 7:00 avec but de Lille codé 6:20) + Chromium (uvicorn sur la base de la sonde, aucune erreur JS) sur `/analysis/result` et `/statistiques`. (a) libellé « P1 0:00 → P2 5:56 » : P2-1530 ; (b) but codé à un chrono non filmé : déjà signalé par P2-1527 dans la liste des buts (page Statistiques et résultat) : rien à corriger ; (c) P2-1531, P2-1532. Reprise normale : temps en tête G 2:00 / égalité 1:00 sur 3:00, vérifiés à la main : justes. Vu, non traité (P3, changerait un test voulu) : chronologie unifiée « P1 01:00 » (codé) à côté de « P1 1:00 (tableau) ».
- [x] **P2-1530 MORCEAU NON FILMÉ « P1 0:00 → P2 5:56 » ET « SCORE CODÉ FAUX À PARTIR DE P1 0:00 »** (durée réglée, morceau prouvé ; sonde 572 (a)) **FAIT** : `analytics/report._gap_from` : morceau sur deux périodes dont la dernière lecture est ≤ 0:01 → « début de P2 » (« début de P2 → P2 5:56 », « mesuré jusqu'à début de P2 », points clés, liste des buts). Lecture plus tôt (P1 0:30) ou même période : inchangé. Test `tests/test_gap_label_period_end_p2_1530.py` (2).
- [x] **P2-1531 RAPPORT D'ANALYSE (CHROMIUM, SCÉNARIO P2-1528) : « FIN DE Q1 ET DÉBUT DE Q2 : DERNIER CHRONO LU 0:00 » ET CONTRÔLE DU SCORE « (Q1 0:00 → Q2 5:56 …) » ALORS QUE LA FIN DE Q1 EST FILMÉE** (sonde 572 (c)) **FAIT** : `services/analysis_diagnostics` (morceau `period_junction`, dernière lecture ≤ 0:01) → « début de Q2 : dernier chrono lu 0:00 à … » ; `analytics/app_bridge.unfilmed_goal_pieces` → « début de Q2 → Q2 5:56 ». Fin de Q1 vraiment manquante : inchangé (test P2-1261). Test `tests/test_junction_label_period_end_read_p2_1531.py` (échoue sans le correctif).
- [x] **P2-1532 « SCORE CODÉ FAUX À PARTIR DE DÉBUT DE P2 », « MESURÉ JUSQU'À DÉBUT DE P2 »** (Chromium, sonde 572) **FAIT** : `analytics/report._gap_at(_FROM|_UNTIL, g)` → « à partir du début de P2 », « jusqu'au début de P2 » (chrono : « jusqu'à P2 5:00 » inchangé) ; 4 appels. Test ajouté dans `tests/test_gap_label_period_end_p2_1530.py`.
- [x] **SONDE PASSAGE 571 (faite)** : script désormais VERSIONNÉ : `source/tools/sonde_deux_fichiers.py` (Q1.mp4 + Q2.mp4 à bandeau, Q1.xml / Q2.xml Sportscode, vraie analyse, pages Statistiques / Résultat / report.html écrites en .html + .txt ; options `--duree 7:00`, `--q2-start 360`, `--lille-goal-unfilmed`, `--code-lille 6:30`, `--lille-video-s 1`). « Codage non enregistré sur cet appareil » vu dans TestClient : faux positif (avis `hidden` par défaut, affiché seulement par le script si une copie locale non enregistrée existe, P2-525) : rien à corriger. Scénario durée RÉGLÉE à 7:00, 2ᵉ fichier commencé à Q2 6:00, but de Lille pendant le début de Q2 non filmé : contrôle du score, liste des buts, déroulé (variante codée à Q2 6:30 : temps en tête G 1:20 / égalité 1:36 sur 2:56, vérifiés à la main) justes. Défauts : P2-1528, P2-1529.
- [x] **P2-1528 DURÉE DE PÉRIODE RÉGLÉE : « SI LES PÉRIODES DURENT PLUS DE 5:59 » RESTAIT AU CONDITIONNEL** (fenêtre de but P1-1525 et contrôle des buts lus P1-1526, alors que le morceau manquant est sûr) **FAIT** : `scoreboard_clock.video_jump_between(…, period_s=)` / `board_goals_messages(…, period_s=)` → « début de P2 non filmé (environ 61 s de jeu, périodes de 7:00) » (rien si la durée réglée explique la reprise) ; `autonomous_engine.infer_candidates(…, period_s=)` → `_across_period_jump_note` « le début de Q2 n'est pas filmé (environ 61 s de jeu, périodes de 7:00) » ; durée prise par `services/analysis_product._explicit_period_s(db, match, observations)` (jamais le 8:00 par défaut non confirmé, P2-1262) dans `rapid_match_analysis`, `match_stats_routes._clock_check_html`, `analysis_result_clean_v2._stats_summary` (`coding_summary(…, set_period_s=)`, clé du cache comprise). Durée non réglée : inchangé. Test `tests/test_set_period_unfilmed_start_p2_1528.py` (2).
- [x] **P2-1529 POINTS CLÉS : MORCEAU ABSENT DE LA VIDÉO OÙ LE SCORE A CHANGÉ NON DIT** (P2-1523 ne voyait que les morceaux sans but) **FAIT** : `analytics/cli.generate_report` → `S['trous_video_avec_but']` (`filmed_gaps` dans le temps codé) ; `report.key_points` : « P1 0:00 → P2 5:56 non filmé (1:04 de jeu, 1 but marqué pendant ce morceau, selon le tableau) : … comparent des périodes toutes incomplètes ». Test `tests/test_key_points_scored_unfilmed_piece_p2_1529.py` (échoue sans le correctif).
- [x] **SONDE PASSAGE 570 (faite)** : piste du 569, TestClient de bout en bout, vraie analyse : Q1.mp4 (90 s, Q1 1:30 → 0:00, but G à 30 s) + Q2.mp4 (90 s, Q2 6:00 → 4:30, bandeau DÉJÀ 1–1 : but de Lille pendant le début de Q2 non filmé ; but G à 70 s) + Q1.xml / Q2.xml Sportscode, durée non réglée. Variante b : but de Lille non codé (score codé 2–0) ; variante a : codé à Q2 7:10 avec instant vidéo 1 s du fichier 2. Justes : déroulé (« 1 but marqué pendant un morceau absent de la vidéo (début de P2 (si …) → P2 5:56) et absent du codage, score codé faux ensuite »), liste des buts « score codé, à vérifier », diagnostic P2-1524 « score lu 1–0 avant, 1–1 après : but(s) dans ce morceau », variante a : score 2–1 concordant, temps en tête hors morceau. Défauts : P1-1525, P1-1526, P2-1527. Script : `/tmp` non versionné (ffmpeg drawtext `enable='between(t,a,b)'` par couche de score, `POST /matches` `video_file` ×2 + `files` ×2 ; l'URL de redirection est `/matches/{id}/statistiques?import=1`).
- [x] **P1-1525 FENÊTRE DE SCORE À CHEVAL SUR UN SAUT DE LA VIDÉO : « BUT PROBABLE À LA SIRÈNE » ET « INSTANT AFFINÉ PAR LA VISION : 90,9 S » À LA JONCTION DES FICHIERS** (passage 570, variante b) **FAIT** : `services/autonomous_engine._across_period_jump_note(prev, row, time_scale)` (branches P1-536 / P1-541 de `infer_candidates`) : Qp+1 lue dès un chrono tel que `clock_after + vidéo écoulée + 20 s < 480`, ou fin de Qp manquante (chrono restant > vidéo écoulée + 20 s, affirmé) → « Mais Q1 est lue pour la dernière fois à 0:00 et Q2 dès 5:56, 3,2 s de vidéo plus tard (saut de la vidéo) : si les périodes durent plus de 5:59, le début de Q2 n'est pas filmé et le but a pu y être marqué, hors de la vidéo (pas forcément à la sirène) : instant non affiné, à vérifier. » ; `evidence['unfilmed_jump']` → `complete_analysis_runner` n'affine plus l'instant. Vraie reprise (Q2 7:58) : inchangé. Test `tests/test_across_period_jump_p1_1525.py` (4).
- [x] **P1-1526 CONTRÔLE DU SCORE : « LE CODAGE S'ARRÊTE AVEC LA VIDÉO : DES BUTS DES MOMENTS FILMÉS MANQUENT AU CODAGE » ALORS QUE LE BUT MANQUANT EST CELUI DU MORCEAU NON FILMÉ ; CONTRÔLE DES BUTS LUS « BUT OUBLIÉ AU CODAGE » SANS DIRE LE SAUT** (passage 570, variante b) **FAIT** : `analytics/app_bridge.unfilmed_goal_pieces(diag)` (morceaux prouvés `unfilmed_gaps` + supposés `assumed_period_starts`, score qui monte) → `score_check(…, unfilmed_pieces=)` (page Statistiques et page résultat) : écart égal EXACTEMENT aux buts de ces morceaux (par équipe si côtés prouvés), sans vidéo commencée avec un score ni tirs au but → statut « partiel » : « Le score codé (2–0) correspond aux buts marqués pendant la vidéo si les périodes durent 8:00 (durée non réglée) : le tableau affiche 2–1 à 180 s, dont le but marqué pendant un morceau absent de la vidéo (début de Q2 (si les périodes durent 8:00) → Q2 5:56, score lu 1–0 avant, 1–1 après), qui ne se voit pas et ne peut pas être codé depuis elle (…) ». `analytics/scoreboard_clock.video_jump_between` → message P2-1386 « … à un saut de la vidéo (P1 0:00 puis P2 5:56 en 3,2 s de vidéo : début de P2 non filmé si les périodes durent plus de 5:59) : le but a pu être marqué pendant ce morceau absent de la vidéo… ». Test `tests/test_unfilmed_goal_score_check_p1_1526.py` (3).
- [x] **P2-1527 BUT CODÉ AVEC INSTANT VIDÉO MAIS AU CHRONO SITUÉ DANS UN MORCEAU ABSENT DE LA VIDÉO : LIEN « ▶ » SANS RÉSERVE** (passage 570, variante a : Lille Q2 7:10 à 1 s du fichier 2) **FAIT** : `analytics/cli.events_in_unfilmed(events, trous, rows, …)` (morceaux `filmed_gaps` avec ou sans but, marge 5 s) → `S['buts_hors_video']` → `report.goals_table` « chrono codé dans un morceau absent de la vidéo (début de P2 (si les périodes durent 8:00) → P2 5:56) : ce but ne se voit pas à cet instant, à vérifier » (`.horsVideo`) ; page résultat : `analysis_result_clean_v2._mark_off_video` → chronologie codée (`e.hors_video`). Test `tests/test_goal_coded_in_unfilmed_piece_p2_1527.py` (3).
- [x] **P2-1524 RAPPORT D'ANALYSE : DEUXIÈME FICHIER COMMENCÉ EN COURS DE Q2 (Q2 5:56 JUSTE APRÈS Q1 0:00), DURÉE NON RÉGLÉE : RIEN N'EN ÉTAIT DIT** (passage 569, sonde ci-dessous ; la page Statistiques le disait sous l'hypothèse de 8:00 depuis P2-1522, le rapport `/analysis/result` non : P2-1261 exige une durée réglée) **FAIT** : `services/analysis_diagnostics.analysis_diagnostics` : quand `period_s` est None, `analytics/cli.assumed_period_starts(observations, None, 480, known=gaps, any_period=True)` (nouveau paramètre : Qp pas forcément codée) → « Début de Q2 peut-être absent de la vidéo : Q1 lue jusqu'à sa fin, puis Q2 lue dès 5:56 (saut de la vidéo) : 2:04 de jeu non filmées si les périodes durent 8:00 (durée de période non réglée, supposée ; la régler dans « Coder le match » pour l’affirmer) ; score lu inchangé (1–0) avant et après » (ou « score lu a–b avant, c–d après : but(s) dans ce morceau »). Clé séparée `assumed_period_starts` : jamais ajouté à `unfilmed_gaps` (morceaux prouvés), donc page Statistiques inchangée. Durée réglée : inchangé (P2-1261). Q2.mp4 commencé à Q2 8:00 : rien (vérifié de bout en bout). Test `tests/test_diagnostics_assumed_period_start_p2_1524.py` (3).
- [x] **SONDE PASSAGE 569 (faite)** : piste du 568, TestClient de bout en bout, vraie analyse : Q1.mp4 (90 s, Q1 1:30 → 0:00, but G à 30 s) + Q2.mp4 (90 s, Q2 6:00 → 4:30, but L à 40 s, but G à 70 s) + Q1.xml / Q2.xml Sportscode (Period / Clock / Team / Player / Result), durée non réglée. Justes (page Statistiques) : score 2–1, « Morceau du match absent de la vidéo : début de P2 (si les périodes durent 8:00) → P2 5:56 (2:04 de jeu) » (1re lecture Q2 à 3 s du début du fichier : borne lue, honnête), temps en tête G 4:00 / égalité 1:00 « sur 5:00 de jeu, dont 2:04 non filmées… », plus longue période sans marquer 4:10 / 4:10 (vérifiés à la main), points clés « périodes toutes incomplètes » (P2-1521 / P2-1523), liste des buts avec fichier, arrêts 1 (50 %). Variante Q2 commencé à 8:00 : 3:00 de jeu filmé, G 2:00 en tête, aucun morceau supposé (justes). Défaut : P2-1524 (rapport d'analyse muet). Script de sonde : non versionné (à refaire : ffmpeg drawtext deux couches de score `enable='between(t,a,b)'`, `POST /matches` avec `video_file` ×2 + `files` ×2, puis lire `/matches/1/statistiques` et `/matches/1/analysis/result`).
- [x] **P2-1521 POINTS CLÉS : « … COMPARENT UNE PÉRIODE INCOMPLÈTE À DES PÉRIODES ENTIÈRES » ALORS QU'AUCUNE PÉRIODE CODÉE N'EST ENTIÈRE** (passage 567, même sonde : P1 codée à partir de 1:30, P2 jusqu'à 6:30) **FAIT** : `analytics/report.key_points` : périodes réglementaires comparées toutes coupées (`debut_video` / `fin_video`) → « comparent des périodes toutes incomplètes (aucune période codée n'est entière) » ; deux coupées + d'autres → « des périodes incomplètes à une période entière / des périodes entières » ; une seule coupée : inchangé (test P2-1500 intact). Test `tests/test_key_points_all_periods_partial_p2_1521.py` (2).
- [x] **P2-1520 CONTRÔLE DU CHRONO CODÉ D'UN BUT : « PÉRIODE, CHRONO OU INSTANT VIDÉO À VÉRIFIER » SANS DIRE LEQUEL ALORS QUE LE SCORE LU TRANCHE** (passage 567, piste du 566, même sonde : variantes chrono faux / instant vidéo faux) **FAIT** : `analytics/scoreboard_clock.coding_vs_board(…, observations=)` → `_which_is_wrong` : instant vidéo à ≤ 8 s d'un changement de score lu et chrono codé situé (`video_second_at`) à > 20 s de tout changement → « chrono codé à vérifier (à cet instant vidéo, le score lu au tableau passe de 1–0 à 1–1) » (« période ou chrono codés » si la période diffère) ; l'inverse → « instant vidéo du but à vérifier (le chrono codé P2 07:20 est lu au tableau vers 129,5 s de vidéo, où le score lu passe de 1–0 à 1–1) » ; sinon (autre action, rien de sûr, pas de scores) message inchangé. Un but s'écrit « Lille but codé … » (comme P2-1385). Branché : page Statistiques (`_clock_check_html`), page résultat / report.html (`app_bridge._board_checks`). Test `tests/test_clock_check_which_is_wrong_p2_1520.py` (3, échouent sans le correctif).
- [x] **P2-1519 DEUX FICHIERS VIDÉO (Q1.mp4 COMMENCÉ À Q1 1:30, Q2.mp4 À Q2 8:00), DURÉE DE PÉRIODE NON RÉGLÉE : DÉBUT DE Q1 NON FILMÉ JAMAIS DIT, « ÉGALITÉ 7:30 (SUR 9:30 DE JEU FILMÉ) » ALORS QUE 6:30 NE L'ÉTAIENT PAS** (passage 567, sonde ci-dessus ; P2-1469 exigeait une durée RÉGLÉE, P2-1262) **FAIT** : `services/analysis_diagnostics.observed_period_floor` (plus grand chrono Q1–Q4 confirmé par la lecture suivante de la même période, on garde le plus petit des deux : borne basse) ; `video_start_in_period(obs, None)` l'utilise comme durée minimale (`period_floor` dans le résultat) ; message « Vidéo commencée en cours de Q1 (… période d'au moins 7:53 : chrono lu à Q2 7:53 à 96,3 s) : début de Q1 non filmé, au moins 383 s de jeu » ; durée réglée : inchangé. Page Statistiques : avis `#debutVideo`, déroulé « égalité 1:00 (sur 3:00 de jeu filmé : vidéo commencée à P1 1:30, vidéo arrêtée à P2 6:30 …) », disettes 2:10 / 2:10, points clés « P1 codée seulement à partir de 1:30 ». Test `tests/test_video_start_period_floor_p2_1519.py` (3) ; test P2-1469 « durée non réglée : rien » intact (aucune lecture au-dessus de 5:30).
- [x] **SONDE PASSAGE 567 (faite)** : piste du 566, TestClient de bout en bout : Q1.mp4 (90 s, bandeau « GRANVILLE a - b LILLE  Q1 m:ss », Q1 1:30 → 0:00, but G à 30 s) + Q2.mp4 (90 s, Q2 8:00 → 6:30, but L à 40 s, but G à 70 s) + Q1.xml / Q2.xml Sportscode (instants relatifs à chaque fichier, nommés comme les parties : P2-1394 les place), envoyés ensemble par `POST /matches`, vraie analyse (~10 s). Justes : score 2–1, liste des buts (« ▶ 2:10 fichier 2 · 0:40 »), contrôle tableau, chronologie unifiée (buts candidats 28,9–32,1 / 128,4–131,6 / 157,3–160,5 s, changement de période candidat à la jonction), comparatif, exclusion, fin de vidéo P2 6:30. Variantes « chrono faux » (Clock 7:45) et « instant vidéo faux » (15 s) : déroulé / liste des buts justes (P2-1517 / P2-1518). Défauts : P2-1519, P2-1520, P2-1521. Variante Q2.mp4 commencé à Q2 6:00 : P2-1522.
- [x] **P2-1523 POINTS CLÉS : PÉRIODE AVEC UN MORCEAU ABSENT DE LA VIDÉO ET NON CODÉ COMPARÉE COMME ENTIÈRE** (passage 568, suite de P2-1522) **FAIT** : `analytics/report.key_points` : chaque morceau de `trous_video_sans_but` (P2-1501 / P2-1522 : score inchangé au tableau, aucune action codée dedans) rend sa (ses) période(s) incomplète(s) : « début de P2 → P2 6:00 non filmé (2:00 de jeu, non codé) : meilleure période et régularité ci-dessus comparent une période incomplète à des périodes entières. » (et « toutes incomplètes » / « à une période entière » comme P2-1521). Test `tests/test_key_points_unfilmed_piece_p2_1523.py` (2).
- [x] **P2-1522 DEUX FICHIERS, LE 2ᵉ COMMENCÉ EN COURS DE Q2 (Q2 6:00), DURÉE NON RÉGLÉE : « SUR 5:00 DE JEU FILMÉ » COMPTAIT LES 2:00 DU DÉBUT DE Q2 NON FILMÉES** (passage 567, variante de sonde ; fait passage 568) **FAIT** : `analytics/cli.assumed_period_starts(observations_tableau, rows, period_s, known=trous_video)` (côté page Statistiques seulement, diagnostic intact : test P2-1261 inchangé) : Qp (2–4) codée, dernière lecture de Qp-1 à ≤ 20 s de la fin (ou fin de Qp-1 déjà dite non filmée par le diagnostic, alors score inchangé seulement : jamais un but compté deux fois), 1re lecture de Qp à ≤ 10 s de vidéo de la précédente (saut de la vidéo) et confirmée par la suivante, > 20 s de jeu manquant sous la durée de la page, scores lus avant / après → morceau `period_start` avec `assumed_length`, ajouté aux `trous_video` de `generate_report` (déroulé, `trous_score_inchange`, avis `#morceauxNonFilmes`, ou coupure si but). Texte : « sur 5:00 de jeu, dont 2:00 non filmées où le score lu au tableau n'a pas changé (début de P2 (si les périodes durent 8:00) → P2 6:00) » ; hypothèse omise quand la durée est réglée (`meta['duree_periode_reglee']`, `match_stats_routes._period_length_set`). Ancienne vidéo (`stale_source`) : rien. Test `tests/test_assumed_period_start_gap_p2_1522.py` (5, dont la page Statistiques).
- [x] **SONDE PASSAGE 566 (faite)** : piste du 565, TestClient de bout en bout : vidéo 150 s à bandeau (« GRANVILLE a - b LILLE  Q1 m:ss », Q1 2:30 → 0:00, but G à 30 s / 2:00, but L à 100 s / 0:50) + timeline Sportscode XML (instants vidéo + Period/Clock/Team/Player/Result, 5 instances) envoyées ensemble par `POST /matches`, vraie analyse (8 s). Variante 1 : but de Lille à l'instant vidéo juste (100 s) mais « Clock 1:20 » → déroulé « temps de jeu en tête : Granville 0:40 » (vrai 1:10) sans réserve ; seul le contrôle du chrono codé le disait (P2-1517). Variante 2 : chrono juste (0:50), instant vidéo 70 s → déroulé juste, messages P2-1385 / P2-1386 justes, mais lien « ▶ 1:10 » de la liste des buts sans réserve (P2-1518). Score, contrôle tableau, comparatif, arrêts (67 %), supériorités, chronologie unifiée (buts candidats 27,2–30,6 s / 98,7–102,1 s) : justes.
- [x] **P2-1517 BUT À L'INSTANT VIDÉO JUSTE MAIS AU CHRONO CODÉ FAUX : DÉROULÉ DU SCORE (CALCULÉ AU CHRONO CODÉ) SANS RÉSERVE** (passage 566, sonde ci-dessus ; P2-1514 ne voyait que les buts sans passage au tableau à ± 20 s de leur instant) **FAIT** : `analytics/scoreboard_clock.board_goal_shifts` : les paires appariées un à un (instant vidéo CODÉ, jamais un instant déduit du chrono) dont le chrono codé tombe à plus de 20 s de la fenêtre lue (même période) sont aussi rendues ; logique P2-1514 déplacée dans `_lonely_shifts` (inchangée) ; message « chrono codé différent du tableau : but de Lille codé à P1 1:20, lu au tableau entre P1 0:51 et 0:47 (…) » + ligne de la liste des buts (P2-1515). Test `tests/test_board_goal_shift_video_matched_p2_1517.py` (échoue sans le correctif). NB : ne pas nommer une variable `video` dans `board_goal_shifts` (déjà utilisée dans la boucle).
- [x] **P2-1518 LISTE DES BUTS : LIEN « ▶ » D'UN BUT À L'INSTANT VIDÉO CODÉ LOIN DU BUT LU AU TABLEAU (CHRONO JUSTE) SANS RÉSERVE** (passage 566, variante 2) **FAIT** : `board_goal_shifts(…, video_only=True)` (paires P2-1514 au chrono juste, avec `video_code`) → `cli.generate_report` `S['buts_video_decales']` → `report.goals_table` : « ▶ 1:10 instant vidéo codé ; but lu au tableau entre 96,0 s et 100,0 s de vidéo, à vérifier » (`.videoDecalee`). Déroulé inchangé (juste, au chrono). Test ajouté dans `tests/test_board_goal_shift_video_matched_p2_1517.py`.
- [x] **SONDE PASSAGE 565 (faite)** : piste du 564, sonde pure `generate_report` + lectures du tableau (Q1 2:00 → 0:00, but G à 1:30, but L à 0:40) avec le but de Lille codé à 1:10 (26 s trop tôt, même total). Avant : aucune coupure P2-1509 (normal), déroulé « temps de jeu en tête : Granville 0:20 » sans réserve ; seuls les messages P2-1385 / P2-1386 au-dessus, sans lien avec le déroulé. NB : un but codé à moins de 20 s d'un AUTRE passage au tableau (déjà expliqué par un autre but codé) était compté comme proche : appariement un à un nécessaire. Un décalage < 20 s reste toléré (choix P2-1386).
- [x] **P2-1514 BUT CODÉ AU MAUVAIS MOMENT (MÊME NOMBRE DE BUTS QUE LE TABLEAU) : DÉROULÉ DU SCORE (TEMPS EN TÊTE, DISETTES, DERNIÈRE MINUTE) CALCULÉ AU CHRONO CODÉ SANS RÉSERVE** (passage 565, sonde ci-dessus) **FAIT** : `analytics/scoreboard_clock.board_goal_shifts(events, observations, period_s, overtime_s, a_side)` : appariement un à un (le plus proche d'abord, ≤ 20 s, même équipe si côté du bandeau prouvé) des buts codés (instant vidéo ou chrono situé, P2-1506) et des passages au tableau ; buts lus restants appariés dans l'ordre aux buts codés restants seulement si les deux listes ont la même longueur (par équipe si côté prouvé) et chaque paire est dans la même période ; rien si un but codé restant tombe sur un passage restant de l'autre équipe (équipe à vérifier) ou si le chrono n'est pas lu. `cli.generate_report` (sans coupure P2-1509) → `deroule_score['buts_decales']` ; `report.score_flow_html` : « chrono codé différent du tableau : but de Lille codé à P1 1:10, lu au tableau entre P1 0:44 et 0:40 (1–0 → 1–1, entre 76 s et 80 s de vidéo) — temps en tête, plus longue période sans marquer et buts de dernière minute calculés d'après le chrono codé, à vérifier » (`#butsDecales`). Test `tests/test_board_goal_shift_score_flow_p2_1514.py`.
- [x] **P2-1516 P2-1514 AFFIRMAIT « CHRONO CODÉ DIFFÉRENT DU TABLEAU » QUAND SEUL L'INSTANT VIDÉO DU BUT CODÉ ÉTAIT DÉCALÉ** (passage 565, relecture : timeline Sportscode avec `video_s` faux mais chrono juste → déroulé juste, calculé au chrono) **FAIT** : `board_goal_shifts` ignore la paire quand le chrono codé tombe dans la fenêtre du tableau (± 20 s) ; les messages P2-1385 / P2-1386 restent seuls. Test ajouté dans `tests/test_board_goal_shift_score_flow_p2_1514.py` (échoue sans le correctif).




  Sonde associée (pure Python) : séance de tirs au but codée dans deux fichiers de stats (« TAB ») → dédoublonnée juste par `merge_csv_files` : rien à corriger.
  Sonde associée (pure Python) : morceau non filmé en fin de Q4 puis prolongations (P5 / P6, `overtime_s` 180 ou absent) avec but dedans → bornes justes, phrase « (P4 2:00 → fin de P4, Prol. 1 1:00 → fin de Prol. 1) » juste : rien à corriger.
  Sonde associée (capture YouTube ×2) : observations déjà remises à l'échelle de la source (`live_frame_match_analysis` : `wall × rate`), `unfilmed_gaps(rate=1)` juste — rien à corriger.

- [~] **P2-1106 (NON FAIT, voulu)** Tableaux d'équipes de QUELQUES quarts importés ensemble (« Q1.csv » + « Q2.csv », sans Q3 / Q4) : refusés « P4 manquante » /
  « déclarer la période » (sans actions) ou non enregistrés (avec actions). Les garder comme un par un (P1-1091) a été essayé et marche, mais contredit 4 tests
  voulus (`test_match_in_several_sheets_p0_944::test_sheets_of_quarters_named_by_their_file`, `test_team_sheet_periods_p2_513`, `test_team_sheet_merge_p2_511`,
  `test_stats_preview_team_periods_p2_731` : refus explicite) : retiré. À décider par un humain. (Les feuilles PAR JOUEUSE, elles, sont gardées : P2-1105.)
- [~] **P1-1092 (NON FAIT, voulu)** Feuilles par joueuse en FICHIERS « Granville_Q1.csv » … « Lille_Q4.csv » : l'import refuse et la page demande la période
  de chaque fichier (P0-953 : « règle P2-516 gardée », test `test_roster_and_team_quarter_sheets_p1_952::test_files_per_team_and_quarter_ask_for_the_period`).
  Une lecture automatique (comme les onglets du même nom) a été essayée et marche (somme exacte), mais contredit ce test : retirée. À décider par un humain :
  lire ces fichiers tout seuls (comme « Q1.csv » … depuis P1-1001) ou garder la question.

- [~] **P0-886 LE TRAVAIL FAIT SUR `main` N'ARRIVE PROBABLEMENT PAS À L'UTILISATRICE — décision humaine** (passage 431) D'après le document de projet Claude
  « 08_tracking_aquametric_README » (3/12/2026), le site utilisé est `aquametric-ultimate-guest.onrender.com`, construit depuis la branche
  **`feature/elite-performance-2026`**, et le logiciel du PC vient de `auto-calib-local` (puis `match-complet`, active le 21/12). P1-530 surveille un AUTRE service
  (`aquametric-polo-coach`). Mesuré le 21/12 : `main` a 1 724 commits absents de `feature/elite-performance-2026` (dernier commit 3/12), qui en a 497 absents de
  `main` ; 1 575 / 287 avec `match-complet`. **À décider par un humain** : (a) déployer `main` sur le site utilisé, après y avoir fusionné ce qui manque (PR
  #104/#105 : fiches joueuses), ou (b) dire à l'agent sur quelle branche travailler. L'agent ne change ni Render ni la branche déployée (règle).
  PISTE pour l'agent, sans déploiement : préparer sur une branche `agent/…` la fusion de `feature/elite-performance-2026` dans `main`, testée, SANS la pousser sur main.


- [~] **P0-10 PRIORITÉ HAUTE — Suivi vidéo : distances, cartographies, reconstitution 3D dans le rapport réel.**
  Le code existe (`analytics/pipeline.py` vidéo → mètres, `spatial.py` cartes/bloc/distances, `shot_context.py` 3D du
  tir) mais n'était utilisable qu'en ligne de commande (`analytics/cli.py --video --calibration`). Étapes :
  (a) FAIT (conversation du 2026-12-02) — banc d'essai synthétique à vérité connue (`tests/synthetic_pool_video.py`,
      `tests/test_tracking_pipeline_synthetic.py`) + corrections : lissage qui tirait les bouts de piste vers (0,0),
      pistes coupées à la moindre absence (liaison globale avec tolérance 0,6 s), objets fixes retirés ;
  (b–d) FAIT (même conversation) — `tracking_routes.py` (+ `services/tracking_setup.py` pur, `templates/match_tracking.html`,
      table `MatchTracking`) : page `/matches/{id}/suivi` (image de la vidéo importée, 18 repères réglementaires à cliquer,
      ≥ 4, erreur mesurée dès 5 repères, refus motivés), `POST /matches/{id}/suivi/lancer` → `pipeline.run` en tâche de
      fond → `UPLOAD_DIR/.tracking/match_{id}.json` ; `/statistiques` passe le suivi à `generate_report` (sections
      occupation/bloc/distance suivie par équipe, 3D des tirs codés avec `video_s`), bandeau « à vérifier », changement de
      côté à la mi-temps (`spatial.orient_frames`, instant saisi ou déduit du codage, sinon « inconnu » écrit) ; liens
      depuis la page résultat et le rapport stats ; match YouTube seul = explication, 409.
  (e) robustesse vraie vidéo (reflets, éclaboussures, têtes au-dessus de l'eau = décalage de projection, plans
      serrés/changements de caméra, coupures de réalisation qui cassent la compensation de caméra) — mesurer sur une
      vraie vidéo calibrée avant de présenter des chiffres ; (f) suivi aussi pour les matchs en plusieurs fichiers
      (vidéo assemblée : vérifier les changements de cadrage entre parties) ; (g) export .zip : joindre le résumé du suivi.
  (f) FAIT passage 12 : vidéo importée en plusieurs fichiers (manifeste `.parts.json`) → `tracking_routes._run_parts` :
      calibration automatique + suivi PAR PARTIE (`services/tracking_setup.part_segments/merge_segment_results`),
      pistes renumérotées partie×100000 (jamais reliées d'une partie à l'autre), partie non calibrable = « non mesurée »
      avec sa raison (qualité `calibration_par_partie`, message de fin) ; aucune partie calibrable = échec explicite.
      Équipe A = bonnet le plus foncé dans chaque partie (`analytics.teams`) : à vérifier si l'éclairage change.
  (e) PARTIEL passage 27 : garde-fou `analytics/camera_motion.plausible` — une homographie image→image clé incompatible
      avec une caméra qui pivote/zoome (changement de plan, ralenti, miroir, zoom > ×8, coin au-delà de l'horizon ou
      écrasement > 20 entre coins) = image perdue (compte « images_perdues ») au lieu de positions fausses ; panoramique
      de ±50° depuis l'image clé accepté. `tests/test_analytics_camera_plausible.py`.
  (e) PARTIEL passage 30 : décalage de la tête au-dessus de l'eau corrigé — `analytics/head_height.py` retrouve la caméra
      depuis l'homographie de calibration (Zhang une vue : pixels carrés, centre optique au milieu ; refus motivé si
      focale non estimable, normes incohérentes = image recadrée, hauteur hors 1–40 m) et ramène chaque position vers le
      pied de la caméra (facteur (H_c − h)/H_c, h = 0,12 m supposé). Activé par `hauteur_tete_m` que
      `tracking_setup.validate_calibration` pose pour le site ; le banc synthétique (têtes dessinées dans le plan) n'est
      pas concerné. Ligne `correction_hauteur_tete` dans la qualité du suivi (« appliquée … » / « non appliquée : raison »),
      par partie en multi-fichiers. `tests/test_analytics_head_height.py` (caméra connue retrouvée à 5 cm près, erreur
      divisée par > 4). RESTE (vraie vidéo nécessaire) : valeur réelle de h à mesurer, reflets/éclaboussures.
  (g) FAIT passage 12 : export `.zip` → `08_suivi_video/` (`analytics/tracking_export.py` : LISEZMOI, `pistes.csv`,
      `suivi_positions.json`) ; absence écrite dans `07_statistiques/README.txt`.
  Lien YouTube seul : impossible sans fichier (pas de téléchargement serveur) — le dire dans l'interface.

- [~] **P0-14 Tracking 3D avec caméra mobile + section tactique** (demande utilisateur, match GWP CNM de Granville :
  caméra sur trépied qui panoramique et zoome, bord proche jamais visible).
  FAIT (branche `agent/calibration-auto-tactique`) :
  `tracking3d/autocalib.py` — calibration SANS CLIC : recalage image à image sur le décor fixe (ORB hors de l'eau,
  homographies RANSAC, H = K2·R·K1⁻¹ pour une caméra qui pivote), ajustement global orientation + focale (continuité
  du zoom), boucles par l'apparence entre images clés toutes les 2 s (supprime la dérive ≈ 2,3° → ≈ 2,5 px),
  verticale par les bords verticaux des panneaux (LSD), repères = ligne d'eau du bord opposé (rouge 0-2 m, jaune
  jusqu'à 5/6 m), pose caméra par moindres carrés ; vidéos longues par fenêtres de 2 min (`auto_calibrate_long`,
  `PiecewiseTrack`), une fenêtre sans les deux extrémités est raccordée à sa voisine (`_link_to`). Sur 2 min réelles
  du Q1 : caméra ≈ (11,7 ; −9,4 ; 4,6) m, erreur ≈ 0,8° (≈ 0,3 m), contrôle visuel bon.
  `tracking3d/pipeline.py` — accepte un `CameraTrack`/`PiecewiseTrack` (`camera_at(t)`) : caméra par image pour la
  détection, ballon suivi dans une caméra virtuelle fixe (même centre optique), vidéo annotée reprojetée ; appelle la
  section tactique en fin d'analyse (jamais bloquante). Compatible avec l'ancienne caméra fixe.
  `tracking3d/tactics.py` — situations (Lupo 2012), possession sans ballon (mouvement en transition, géométrie en
  attaque placée), formations 3-3 / arc / 4-2 (affectation hongroise), postes, systèmes défensifs (pressing, mixte,
  zone, M, Brescia, compacte, boîte en infériorité), contrôle de l'espace par Voronoï (Hochstein 2022), forme
  collective, chronologie, observations de préparation → `resultats/tactique.json` + `rapport_tactique.html`.
  `tracking3d/tactics_viz.py` — séquences parlantes rejouées en 3D (visualiseur autonome hors connexion) et
  cartographies SVG (placement attaque/défense, côté du ballon, carte des actions).
  Tests : `tests/test_tracking3d_tactics.py` (match simulé retrouvé, rapport illustré, cas sans données, pose caméra
  retrouvée, sérialisation des pistes caméra). Validation simulée : 84-92 % selon le bruit (0,3-0,8 m).
  RESTE : (a) FAIT (constaté passage 13 : `tracking3d_routes.py` appelle `auto_calibrate_long`) routes/UI pour lancer la calibration auto (une version existe sur le PC de l'utilisateur, faite par une
  autre session : `tracking3d_routes.py` qui appelle `auto_calibrate_long`, non poussée) ; (b) essai sur le PC du Q1
  en 1080p a échoué (« deux extrémités non vues ») avant l'ajout du raccord — à refaire, journal
  `calibration_auto.log` prévu ; (c) détection : la plage rouge gardienne capte la peau, régler les plages bonnets sur
  des images 1080p (sinon la section tactique a 0 % de couverture) ; (d) ballon rose/magenta : couleur à choisir.

- [~] **P0-887 FUSION DE `match-complet` (version active sur le PC, PR #121) AVEC `main` — PRÊTE, À VALIDER PAR L'UTILISATRICE** (passage 432)
  Branche **`agent/fusion-match-complet`** : contient tout `match-complet` (287 commits) ET tout `main` (1 577 commits) ; 20 fichiers en conflit résolus. Se
  fusionne sans conflit dans l'une comme dans l'autre. NON poussée sur `main` ni `match-complet` (décision humaine, P0-886). CI : voir le journal.
  Choix faits (rien de supprimé) :
  (1) rapport : deux rendus, `analytics/report.py` (match codé / importé) et `analytics/report_video.py` (rapport complet du logiciel local), choix par
  `generate_report(..., rendu=)` ; (2) Tracking 3D : `Config.profil` = « site » (réglages de `main`, mesurés sur le banc synthétique) ou « local »
  (R33–R80, réglés sur le match GWP–CNM ; mis tout seul si `AQUAMETRIC_LOCAL=1`) : écume / bonnets blancs, possession, vols refusés, classement des actions,
  cadence 15 i/s ; (3) `replay_ball` garde maintenant les caméras (P2-311) et la mi-temps.
  Défauts trouvés en fusionnant, corrigés dans la branche : pages du logiciel local en erreur si une partie du match a été supprimée ;
  ballon JAUNE toujours pris pour un ballon tricolore (déjà vrai sur `match-complet`, dont 4 tests échouent en local).
  **À VÉRIFIER SUR LE VRAI MATCH AVANT USAGE** : (a) couleur du ballon choisie au lancement automatique : le jaune passe avant le tricolore s'il est vu dans
  la moitié des images (les plots jaunes de GWP–CNM peuvent tromper ; avertissement affiché) ; (b) mêmes actions et numéros qu'avant sur Q1–Q4.
  RESTE : fusionner les deux profils après mesure sur une vraie vidéo annotée ; `report_video` n'a pas les « non mesuré » de `report` ;
  `feature/elite-performance-2026` (site en ligne) : 109 fichiers en conflit, non commencé. Tant que rien n'est décidé, refaire la fusion de `main` dans
  cette branche de temps en temps (sans conflit au 21/12).
  Passage 559 : main (7ef61d9) fusionné (42ebe69) ; conflits : `analytics/cli.py` (generate_report : `rendu` / `fiabilite` ET `team_sheet`, `with_team_sheet`
  appliqué aux deux rendus), `analytics/events.py` (deux fonctions gardées), `tracking3d/detect.py`, `tracking3d/pipeline.py` (`detect_job` : masques choisis par
  le fil principal, P2-1237, ET indices R50 / tri du ballon R38 ; `detect_raw(frame)` sans `hints` quand il n'y en a pas). 1 447 tests ciblés verts.

### P1 — justesse / sécurité
- [ ] **P1-530 SITE EN LIGNE FIGÉ DEPUIS 3 MOIS — action humaine Render** (voir d'abord P0-886 : ce n'est peut-être plus le site utilisé) (passage 307) Le contrôle « Verify live
  AquaMetric V12.2 Render » (`live-render.yml`) lit `https://aquametric-polo-coach.onrender.com/health` : le site sert
  `git_commit` = **bb1b3ce** (« Persist truthful V16 report publication latency », 15/09/2026), **1 328 commits derrière
  main** (bc6b14f, 16/12). Dernier succès du contrôle : 04/09/2026. Aucune correction des ~300 passages de l'agent
  (import de stats, multi-fichiers, YouTube en plusieurs liens…) n'est donc visible des utilisateurs du site.
  L'image Docker se construit (« AquaMetric V12.2 Web Smoke » VERT sur chaque commit) : la cause est côté tableau de bord
  Render (déploiement automatique coupé, service suspendu, branche ou dépôt différent, minutes de build gratuites
  épuisées…), inaccessible depuis la session de l'agent (hôte onrender.com refusé par le proxy). **À faire par un
  humain** : tableau de bord Render → service `aquametric-polo-coach` → onglet Events (dernier déploiement et son erreur),
  Settings → Build & Deploy (branche `main`, Auto-Deploy « On Commit »), puis « Manual Deploy → Deploy latest commit ».
  Critère : `/health` renvoie le commit de main et `live-render.yml` redevient vert. L'agent ne touche ni `render.yaml`
  ni les workflows de déploiement (règle). `live-browser-capture-e2e.yml` (étape « Wait for this commit … on active
  Render ») rouge pour la même raison.

- [ ] **P1-534 CI « AquaMetric Reference Match Video Smoke » rouge depuis au moins le 11/12 (humain)** (passage 309)
  Échec dans l'étape d'installation : `yt-dlp: command not found` (jamais présent dans `requirements.txt` ni
  `install_dependencies.py` : le téléchargement YouTube côté serveur est volontairement absent). Aucun test du produit
  exécuté. L'agent ne modifie pas ce workflow (téléchargement YouTube = décision humaine / CGU) : soit retirer l'étape
  yt-dlp / bgutil du workflow, soit le désactiver. Les autres CI de main sont vertes (hors P1-31 mobile, P1-530 Render).

- [ ] **P1-31 CI « Mobile Regression » et « Verify live Render » rouges AVANT ce passage** (déjà rouges sur 0c7a96d et
  plus tôt) : Mobile Regression échoue sur « sidebar navigation is not vertically scrollable » (probablement le menu
  simplifié de P0-12, trop court pour défiler) ; Verify live = site Render (hors dépôt). Ne pas affaiblir le test :
  vérifier si la barre latérale doit rester défilable sur petit écran (overflow-y:auto) ou si l'assertion est devenue
  sans objet, et le documenter. La CI de l'agent (v12-ci) reste la référence pour pousser.
  Passage 14 : analysé — le CSS garde `overflow-y:auto` (v12.css, v121-hotfix.css) ; le menu simplifié tient en entier sur
  390×844, donc `scrollHeight>clientHeight` est faux par construction. Remplacer l'assertion par « chaque lien atteignable
  (dernier lien visible après défilement) ; défilement exigé seulement si le menu déborde » a été REFUSÉ par le garde-fou
  de l'agent (modification d'un test = risque d'affaiblissement). **Décision humaine requise** : soit valider ce
  remplacement dans `.github/workflows/v121-mobile-regression.yml`, soit rallonger le menu. L'agent ne retouche plus ce test.
  Passage 61 : la correction existe dans la PR #111 (`agent/mobile-menu-test`, ouverte par le compte du propriétaire le
  3 déc.) : le test déplie « Plus d'outils » (24 liens), exige le défilement puis la visibilité du dernier lien — assertion
  conservée, pas affaiblie ; ses contrôles `test-mobile-and-core` et `test-integrated-source` sont VERTS. **Reste : fusion
  de la PR #111 par un humain** (l'agent ne fusionne pas de PR).

- [~] **P1-644 Paire de bonnets CLAIRS perdue sous compression JPEG forte** (passage 363, constaté ; PARTIEL passages 364 et 365, voir ci-dessous) Deux
  joueuses à bonnet blanc l'une derrière l'autre (1,2 à 2,6 rayons d'écart), image JPEG qualité 70–85 : souvent 0
  bonnet détecté (ni l'une ni l'autre), avant comme après P1-643 ; un bonnet blanc seul est vu. Cause probable : le
  liseré clair (désaturé par le sous-échantillonnage de la chrominance) autour des visages relie les deux bonnets et
  les visages en une forme qui échoue aux filtres (taille / remplissage / rapport). En MJPG (banc du suivi) le cas est
  juste. Piste : retirer du masque « clair » les pixels voisins de la peau avant les composantes, ou ouvrir
  (morphologie) le masque clair ; mesurer sur le banc P2-307 (rappel / fausses têtes) et sur une vraie vidéo H.264.
  Critère : paire claire JPEG 70 → 2 bonnets pour r = 8–10 px, banc P2-307 inchangé.
  PARTIEL (passage 364) : `detect` retire du masque clair les pixels voisins de la peau (dilatation 3×3) ET un peu
  saturés (S ≥ 25 ; un vrai bonnet blanc a S ≈ 0). Paires claires JPEG 70/85, r = 8–10 : 26 bonnets sur 32 (11
  avant), plus aucun cas à 0 (5 sur 16 avant) ; reste 6 cas à 1 bonnet (paire encore fusionnée : k = 1,3 et 1,9).
  Effets de bord mesurés : bonnet blanc seul sous JPEG centré juste (avant : 3 px trop bas, 16 px à r = 14 / q 70) ;
  banc P2-307 (H.264) rappel 0,978 → 0,993, fausses têtes 1,38 → 0,82 par image. Essai écarté : retirer TOUT voisin
  de peau (casse la paire claire non compressée de P1-643, r = 8, k = 1,3). `tests/test_light_pair_jpeg_p1_644.py`
  (3 tests, échouent tous sans le correctif). Reste : les 6 cas à 1 bonnet (critère complet non atteint).
  SUITE (passage 365, travail parallèle rebasé sur 364) : seconde chance dans `detect` pour les formes claires
  ALLONGÉES (≥ 1,3) non coupées (rejetées ou acceptées comme un seul bonnet) : TOUT voisin de peau (3×3) retiré de
  cette seule forme, composantes refaites, `_split_touching_caps(cover=.65)` (disques rétrécis par le retrait) ; la
  forme n'est remplacée que si DEUX bonnets ou plus y sont trouvés (une tache rejetée ne devient jamais un bonnet ;
  essai sur toutes les formes rejetées : +3 fausses têtes en haut d'image sur le banc → écarté). Sonde 30 cas (r = 6-10,
  k = 1,3-2,6, q 70/85) : 14 faux → 9 ; r = 8-10 : tous justes dès k = 1,6 (k = 1,9 réparé). Banc P2-307 : détections
  IDENTIQUES image par image (rappel 0,993, fausses têtes 0,82). `tests/test_light_pair_retry_p1_644.py` (3 tests, celui
  de la paire échoue sans la seconde chance). RESTE (critère complet non atteint) : k = 1,3 (bonnets presque superposés,
  3 cas r = 8-10) ; r = 6 relève de la fusion même couleur < 17 px (P1-643). Non vérifié sur vraie vidéo H.264.
  SUITE (passage 524) : `detect` — (a) seconde chance ouverte dès 1,2 d'allongement (forme claire 25×32 px = 1,28 : jamais retraitée) ;
  (b) dans la seconde chance SEULEMENT et pour une forme plus HAUTE que large, col de la carte de distance accepté jusqu'à 0,99 × le petit sommet
  (`_split_touching_caps(col=…)` ; le bonnet de devant, posé sur le visage de celle de derrière, perd ses bords une fois le liseré retiré : col 8,0
  pour un sommet 8,2) ; ellipses couchées laissées à 0,9 (un 1er essai coupait une ellipse claire 2:1 sous JPEG 70) ; (c) `_drop_chin_rims` ne retire
  plus un morceau d'une même forme coupée (le bonnet de devant rétréci était pris pour le liseré du menton). Grille paires (clair + foncé, r 6–12,
  k 1,2–2,6, sans compression / JPEG 70 / 85, 252 cas) : 200 → 214 justes, 0 cas devenu faux, jamais plus de 2 bonnets ; ellipses + visage (clair /
  foncé, 504 cas) : 5 coupées à tort AVANT comme APRÈS (toutes foncées JPEG 60, préexistantes) ; banc P2-307 IDENTIQUE (rappel 0,9931, fausses
  têtes 0,8167 / image). `tests/test_light_pair_close_p1_644.py` (4 tests, le 1er échoue sans le correctif). RESTE : r = 8, k = 1,3, JPEG 70 (aucun
  col : plateau de la carte de distance, non séparable) ; r = 6 (P1-643) ; foncées JPEG 60 coupées à tort (ellipse couchée + visage) ; vraie vidéo.
- [~] **P1-1411 PAIRE DE BONNETS CLAIRS SOUS JPEG 50–60 (compression de téléphone / H.264 en mouvement) : PERDUE MÊME À 1,6–1,9 RAYON** (passage 524, constaté ;
  PARTIEL passage 525) Grille paires (clair + foncé, r 6–12, k 1,2–2,6, JPEG 50 / 60) : **99 → 117 justes sur 168**, 0 cas devenu faux, jamais > 2 têtes ;
  sans compression / JPEG 70 / 85 : 214 → 214 ; ellipses + visage (clair / foncé, r 5–12, 3 allongements, debout / couchée, 5 qualités) : IDENTIQUES ;
  banc P2-307 IDENTIQUE (rappel 0,9931, fausses têtes 0,8167 / image). `services/local_object_tracking.detect`, seconde chance P1-644 : (a) liseré clair
  DÉSATURÉ (S < 25, non retiré avec le liseré de peau) d'un ou deux pixels autour des visages → ouverture 3×3 du masque de la seconde chance, SEULEMENT pour
  une forme plus haute que large, largeur ≥ 16 px (720p), ≤ 110 px et 2 600 px² (limite de `_split_touching_caps`) — essais écartés : ouverture partout
  (L6 k 1,9 JPEG 60 perdu), ouverture 5×5 (banc P2-307 : rappel 0,974, fausses têtes 0,95), formes couchées comprises (ellipse claire 2:1 r 6 JPEG 60 coupée
  en deux) ; (b) forme d'origine d'un bonnet trouvé = composante la plus présente dans sa boîte (`_comp_under`, au lieu du seul centre, tombé dans un trou) ;
  (c) bout de liseré sous le visage de devant, retiré jusque-là comme bord de menton de la grande forme (P1-639), retiré avec la forme remplacée (sinon 3e
  tête : L12 k 1,3 JPEG 50). Chacun des trois est nécessaire (sans (c) : 3 têtes ; sans (b) : +6 seulement). `tests/test_light_pair_low_jpeg_p1_1411.py`
  (3 tests, le 1er échoue sans le correctif). RESTE : r = 6 px (P1-643), paires à 1,2 rayon, L7 / L8 à 1,2–1,4, L9 k 1,6 JPEG 60, L6–L7 k 2,2 ; PRÉEXISTANT
  (avant comme après) : ellipse claire couchée 2:1 r 6 JPEG 50 et 3 ellipses foncées JPEG 50–60 coupées en deux ; non vérifié sur vraie vidéo H.264.
### P2 — exhaustivité
- [~] **P2-202** (passage 143) Lecture des numéros de bonnet (`services/cap_number_vision.py`, non branchée) — **évaluée, NE PAS BRANCHER en l'état**. (a) FAIT : `sample_cap_numbers` lisait 56 images régulières (une toutes les ~45 s sur un match de 40 min), toujours au-delà de la fenêtre de continuité de 8 s de `_compatible` : aucune lecture répétée possible, donc aucun numéro jamais retenu → lecture par paires rapprochées (`BURST_GAP_S` = 2 s, même budget d'images). `tests/test_cap_number_bursts_p2_202.py` (2 tests, le 1er échoue sans le correctif ; lecture isolée toujours rejetée, `identity_status` = `player_indeterminate`). (b) BLOQUÉ : essai sur image synthétique 1280×720 (eau bleue bruitée, 3 bonnets blancs « 7 », « 12 », « 3 » de ~32 px) : **23 s de calcul par image** (Tesseract psm 11 sur l'image entière agrandie ×3), **0 numéro sur 3 lu, 2 faux numéros** (« 4 », « 17 ») sur le bruit de l'eau avec confiance 0,70–0,82. Brancher cette brique fabriquerait des bonnets. Piste : détecter d'abord les bonnets (blobs/YOLO des joueuses), OCR seulement sur de petites vignettes autour de la tête, exiger ≥ 3 lectures concordantes ; évaluer sur vraies vidéos 1080p avant tout affichage (même condition que P0-10 (e)).
### P3 — nettoyage / optimisation
- [ ] **P3-1** Code mort : `capture_turbo_routes_v4…v15` — VÉRIFIÉ passage 3 : chaîne d'héritage v4→v5→…→v16, toutes
  importées (et par des tests + `live-browser-capture-e2e.yml`) : pas supprimables sans aplatir la chaîne (gros chantier).
  `analysis_input_routes_v2.create_flexible_uploaded_match`/`create_flexible_url_analysis` masquées,
  `templates/analysis_result.html` (encore rendu par `analysis_product_routes.py:385` et lu par un test) ;
  `browser_capture_v4.html` est le gabarit RÉEL de la capture (ne pas supprimer). Supprimer seulement après preuve d'absence d'usage.
  Passage 24 : `analysis_input_routes_v2` réduit à `_category`/`_free_team` (seul import restant, par v3) — les routes
  masquées `create_flexible_url_analysis`/`create_flexible_uploaded_match`, `_save_upload`, `_scope_query` retirées
  (aucun import ni enregistrement, vérifié par grep + CI).
  Passage 150 (aplatissement par étapes) : (a) `capture_turbo_routes_v4.turbo_browser_capture_page` (jamais
  importée ni enregistrée, la page est rendue par V5+) et ses ré-exports inutilisés retirés ; (b) couche V8 (42 lignes,
  correctifs HTML post-rendu) fusionnée dans V7 (`_patch_match_id_prebuffer_and_pause_cap`), V9 importe de V7,
  `capture_turbo_routes_v8.py` supprimé ; test source `test_browser_capture_v8_async_quality` lit V7 (assertions
  inchangées). Méthode pour la suite : script d'inventaire (fonctions de chaque vN sans référence interne ni import
  externe) → seule V4-page était morte ; les autres couches s'enchaînent toutes. Prochaines fusions candidates : V6
  dans V5 ou V7 (patchs HTML), V9→V10 ; garder les fichiers listés dans `live-browser-capture-e2e.yml` (v11…v16).
  (c) Inventaire AST (imports `from vN import` + attributs `vN.x`) : la route /finish servie est V16→…→V10 et V10 a
  sa propre finalisation → `turbo_finish_capture` de V4 (module entier), V5, V6, V7 (+ `_finalize_capture_job`) et V9
  étaient du code mort (~600 lignes) : retirés, `capture_turbo_routes_v4.py` supprimé. Imports de V7 lus comme
  `v7.normalize_browser_capture` / `v7.run_*` par V10/V14/V16 (et remplacés par les tests) gardés (`# noqa`).
  Tests source `test_browser_capture_v8_async_quality` (V7 / V9) : assertions de finalisation réorientées vers V10
  (module réellement servi), plafond V7 176/40 vérifié par comportement sur `_final_scan_budget`. Reste mort :
  `capture_turbo_routes.turbo_browser_capture_page` / `turbo_progress_frame` / `turbo_finish_capture` (base).
  (d) FAIT passage 150 : ces 3 fonctions mortes de la base retirées (+ imports inutilisés) ; test source
  `test_browser_capture_fast_x2` réorienté (réception d'image servie = V5, finalisation = V10, pré-analyse = base).
  Inventaire AST après (a)–(d) : plus aucune fonction morte dans la chaîne. Bilan : 13 fichiers → 12 (v4, v8 retirés),
  ~1 000 lignes mortes en moins. Suite : fusions de couches vivantes (V6→V7, V9→V10…) = déplacement de code, gain
  surtout de lisibilité ; à faire seulement avec CI + `live-browser-capture-e2e.yml` verts à chaque étape.
  (e) FAIT passage 151 : couche V9 (progression en direct sans plateau à 85 %, statut final qui ignore les jobs
  terminés d'une capture antérieure) fusionnée dans V10 (code déplacé tel quel) ; V10 importe directement de V7, V11
  importe de V10 ; `capture_turbo_routes_v9.py` supprimé ; test source `test_v9_removes_85_plateau…` lit V10
  (assertion inchangée). 12 → 11 fichiers. Prochaine fusion candidate : V6 dans V7 (V7 importe V6).
  (f) FAIT passage 151 : couche V6 (périmètre « match entier », garde de fin de segment, sondage de progression
  finale) fusionnée dans V7 (code déplacé tel quel ; anciennes routes V6 renommées `_v6_page` / `_v6_status`, toujours
  enveloppées par celles de V7) ; V7 importe directement de V5 ; `capture_turbo_routes_v6.py` supprimé ; tests
  `test_turbo_segment_boundaries_v10` / `test_capture_scope_and_final_progress_v8` importent de V7 (assertions
  inchangées). 11 → 10 fichiers. Suite possible : V5 dans V7, puis V11→V12… (fichiers de `live-browser-capture-e2e.yml`).
  (g) FAIT passage 152 : couche V5 (preuve de pixels réels, bandeaux OCR multi-matchs, choix de plage, portée
  `scope_*`) fusionnée dans V7 (code déplacé tel quel ; routes V5 renommées `_v5_page` / `_v5_status` / `_v5_frame`,
  `turbo_create_session` / `turbo_append_chunk` gardent leur nom car ré-exportées vers V10 ; `_json_body` en double
  retiré) ; `priority_analysis_routes` bascule la porte OCR des bandeaux sur V7 (`_capture_v5` = alias de V7) ;
  tests source (`test_rating_labels`, `test_browser_capture_fast_x2`, `test_analysis_measurement_recovery`) lisent V7,
  assertions inchangées (sauf nom `def _v5_frame`). 10 → 9 fichiers. Suite possible : V11→V12… (fichiers de
  `live-browser-capture-e2e.yml` : CI e2e comme juge).
  (h) FAIT passage 209 : couche V11 (chien de garde après /finish, marqueur `browser_capture_finalize_v11` dans
  l'historique) fusionnée dans V12 (code déplacé tel quel ; routes V11 renommées `_v11_page` / `_v11_status` /
  `_v11_finish`, toujours enveloppées par celles de V12 ; `_body` en double retiré) ; V13 / V14 / V15 / V16 lisent
  `_finalize_marker` / `_close_finalize_marker` dans V12 (`v14.v12`, `v15.v14.v12`) ; `capture_turbo_routes_v11.py`
  supprimé ; test source `test_v11_has_independent_post_finish_watchdog…` lit V12 (assertions inchangées). 9 → 8
  fichiers. NON modifié (règle : workflows) : l'entrée `source/capture_turbo_routes_v11.py` des `paths` de
  `live-browser-capture-e2e.yml` devient sans objet (inoffensive) — à retirer lors d'une prochaine retouche humaine du
  workflow. Suite possible : V13 dans V14 (même méthode, CI e2e déclenchée à la main sur la branche).
  (i) FAIT passage 210 : couche V13 (horodatage des images live, finalisation accélérée depuis ces images
  `_core_fast_finalize_job`, enrichissement `_enrich_after_report`) fusionnée dans V14 (code déplacé tel quel ; journal
  `log13` garde le nom `aquametric.browser_capture.v13` ; route V13 /finish renommée `_v13_finish`, enveloppée par celle
  de V14 ; statut/pages/session/morceaux = V12 directement ; `_body` en double retiré ; import
  `materialize_deep_sequence_pack` gardé car remplacé par un test) ; V16 lit `v15.v14.v10.v7` / `v15.v14._enrich_after_report`,
  `priority_analysis_routes` (régénération des extraits) importe `_enrich_after_report` de V14 ; tests : cibles de
  `monkeypatch` `v14.v13` → `v14` (3 fichiers), 2 assertions de source « V14 importe V13 » → « V14 contient
  `_core_fast_finalize_job` » (même garantie). 8 → 7 fichiers. Entrée `source/capture_turbo_routes_v13.py` des `paths`
  de `live-browser-capture-e2e.yml` sans objet (inoffensive, workflow non modifié). Suite possible : V15 dans V16 ou
  V12 dans V14.
  (j) FAIT passage 211 : couche V15 (durée de mosaïque déduite de la géométrie de capture `_probe_with_capture_hint`,
  chien de garde durable `.v15-finalization-start`, relance navigateur au lieu de l'échec « 2 minutes ») fusionnée dans
  V16 (code déplacé tel quel ; journal `log15` garde le nom `aquametric.browser_capture.v15` ; routes V15 renommées
  `_v15_page` / `_v15_finish` / `_v15_status`, session V15 = `_v15_create_session` (= V14), toujours enveloppées par
  celles de V16 ; `_body` en double retiré) ; V16 importe directement V14 ; tests : `test_browser_capture_v15_stall_rescue`
  importe V16 sous le nom `v15` (assertions inchangées), cibles de `monkeypatch` `v16.v15.v14` → `v16.v14` (2 fichiers).
  7 → 6 fichiers. Entrée `source/capture_turbo_routes_v15.py` de `live-browser-capture-e2e.yml` sans objet (workflow
  non modifié). Suite possible : V12 dans V14, puis V10 / V7.
  (k) FAIT passage 212 : couche V12 (et ex-V11 qu'elle contenait : chien de garde après /finish, marqueur
  `browser_capture_finalize_v11`, gardes de fin navigateur/serveur `_end_guard_decision`) fusionnée dans V14 (code
  déplacé tel quel ; journal `log11` garde le nom `aquametric.browser_capture.v11` ; routes V12 statut / fin renommées
  `_v12_status` / `_v12_finish` (`_v12_finish` et `_v11_finish` n'étaient déjà plus appelées depuis V13 — gardées car
  « déplacement tel quel », candidates au retrait après inventaire AST) ; page et session V12 gardent leur nom public
  `turbo_browser_capture_page` / `turbo_create_session` ; `turbo_append_chunk` / `turbo_progress_frame` lus directement
  dans V10 ; `_body` en double retiré) ; V16 lit `v14._close_finalize_marker` ; tests : `test_browser_capture_v12_end_guard`
  importe `_end_guard_decision` de V14, test source V11 lit V14 (assertions inchangées). 6 → 5 fichiers. Entrée
  `source/capture_turbo_routes_v12.py` de `live-browser-capture-e2e.yml` sans objet (workflow non modifié ; les `grep`
  `v12EndGuard` du workflow restent valides : le HTML servi est inchangé). Suite possible : retrait de `_v11_finish` /
  `_v12_finish` mortes (inventaire AST), puis V10 / V7.
  (l) FAIT passage 212 : `_v11_finish` / `_v12_finish` retirées de V14 (~95 lignes mortes : la route /finish servie est
  V16 → `v14.turbo_finish_capture` → `_v13_finish`, qui enregistre lui-même le marqueur et `_close_finalize_marker`) ;
  vérifié par grep (aucun appel ni import) ; l'assertion source `background_tasks.add_task(_close_finalize_marker` reste
  vraie (présente dans `_v13_finish` / `turbo_finish_capture`). Suite possible : V10 dans V14 ou V7 dans V10.
  (m) FAIT passage 213 : couche V10 (préchauffage YouTube adaptatif, `_final_scan_budget`, finaliseur vidéo
  `_fast_finalize_capture_job`) fusionnée dans V14 (code déplacé tel quel ; routes V10 renommées `_v10_page` /
  `_v10_status` / `_v10_progress_frame`, journal `log10` garde le nom `aquametric.browser_capture.v10`) ; le /finish de
  V10 (masqué depuis V13, aucun appel ni import, vérifié par grep) retiré ; V14 importe V7 directement, V16 lit
  `v14.v7.*` ; `capture_turbo_routes_v10.py` supprimé. Tests : import `_final_scan_budget` et lectures de source
  réorientés vers V14 ; l'assertion `"analysis_percent": 89.0` (passage de main du /finish V10 mort) devient `91.0`
  (passage de main du /finish réellement servi, toujours > plafond live 87,5 %). 5 → 4 fichiers de capture (base, V7,
  V14, V16). Suite possible : V7 dans V14 (868 lignes, nombreux points de remplacement `v7.x` des tests) — gain faible.
## Journal

### 2026-12-27 ~16:40–17:20 UTC (passage 581)
- Audit : CI de main verte (8909d76). Passage 580 terminé (dernier commit 16:06) ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13).
- Sonde : lien YouTube capturé (partie 1 = Q1–Q2) puis fichier des Q3–Q4 ajouté au match. Item : **P2-1545** [x] (rapport muet sur la capture YouTube des périodes absentes du fichier).
- Tests : 1 fichier ajouté (3 tests, dont 1 de bout en bout) ; aucun test existant modifié. Suite complète locale 7 730 passés, 0 échec (rapidocr désélectionné, ~24 min).
- Lacunes vues, non traitées : après « Ajouter la vidéo du match » et AVANT la fin de l'analyse du fichier, la page résultat montre encore l'agrégat des captures YouTube comme analyse automatique (dernière analyse = capture) sans dire que le fichier est en cours d'analyse (P3, transitoire) ; la page Statistiques ne reprend pas la note P2-1545 (rien de faux dessus).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : trois liens YouTube dont deux recouvrements ; fichier importé + lien YouTube capturé des mêmes périodes (doublon).

### 2026-12-27 ~15:40–16:50 UTC (passage 580)
- Audit : CI de main verte (f2b31c0). Passage 579 encore EN COURS (marque de 14:45, toujours actif : il a poussé P1-1543 pendant ce passage) → sujet distinct choisi (liens YouTube, pas fichiers importés) ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13).
- Sonde : deux liens YouTube capturés partie par partie qui se recouvrent (40 s / lectures 4 s ; 20 s / lectures 13 s), but dans le passage commun, codage importé. Item : **P1-1544** [x] (faux « but oublié au codage », recouvrement non mesuré si lectures espacées, page Statistiques muette).
- Tests : 1 fichier ajouté (5 tests, dont 1 de bout en bout) ; aucun test existant modifié. Suite complète locale 7 724 passés, 0 échec (rapidocr désélectionné, ~21 min) ; CI GitHub `agent/p1-1544` VERTE avant la poussée. Piège : numéro P1-1543 pris en parallèle par le passage 579 (branche du même nom : push refusé) → renuméroté P1-1544 ; après rebase sur P1-1543 (fichiers disjoints : `app_bridge.py`), tests ciblés du recouvrement (37) verts, CI de main à surveiller au passage suivant.
- Lacunes vues, non traitées : pour les liens YouTube, les actions candidates du passage revu ne sont pas marquées doublons (P2-1471 : seulement `uploaded_overlaps`) — sans objet tant que les captures YouTube n'ont pas d'actions vidéo ; le diagnostic de la page résultat ne reprend pas le recouvrement YouTube (il est dans les limites de l'analyse automatique, suffisant).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : trois liens YouTube dont deux recouvrements, ou un lien YouTube + un fichier vidéo importé du même match.

### 2026-12-27 ~14:40–15:30 UTC (passage 579)
- Audit : CI de main en cours sur f2b31c0 au départ (verte avant). Passage 578 : P1-1541 poussé à 14:05, P2-1542 alors en cours (poussé par le 578 pendant ce passage, rebase sans conflit de code). Sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde de bout en bout (variantes du recouvrement). Item : **P1-1543** [x].
- Tests : 1 fichier ajouté (3 tests) ; `test_refilmed_near_duplicates_p2_1472.py` mis à jour vers le comportement plus juste (but compté une fois au lieu de « 1 but de trop »). NB : la suite complète locale dure ~12 min (> limite de 10 min d'un appel) : la lancer en arrière-plan (`nohup … &`) et lire le fichier de sortie.
- Lacunes vues, non traitées : variante `joueur` (même chrono, buteuse différente) : 2–1 gardé, signalé à trois endroits ; chronologie « P1 01:00 » vs « P1 1:00 (tableau) » (P3).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube dont un en double partiel.

### 2026-12-27 ~13:40–14:50 UTC (passage 578)
- Audit : CI de main en cours sur 3173a2a au départ (verte avant). Passage 577 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde de bout en bout (`sonde_deux_fichiers.py --chevauchement`, nouvelle option) : deux parties vidéo d'une même période qui se recouvrent de 20 s, but du passage commun codé dans les deux timelines. Items : **P1-1541** [x] (but compté deux fois : 2–1 au lieu de 1–1), **P2-1542** [x] (recouvrement non dit, lectures espacées).
- Tests : 2 fichiers ajoutés (7 tests) ; aucun test existant modifié. Suite complète locale verte deux fois (7 716 puis 7 719 réussis, rapidocr désélectionné ; ~19 min séquentiel désormais) ; CI GitHub `agent/p1-1541` et `agent/p2-1542` avant chaque poussée sur main. Piège : P1-1541 retirait chaque ligne d'une copie de fichier avant P1-1533 (message « fichier déjà importé » perdu) → retrait différé après `_drop_reimported_file`.
- Lacunes vues, non traitées : chronologie « P1 01:00 » vs « P1 1:00 (tableau) » (P3, test voulu) ; même action codée dans les deux parties avec un chrono décalé d'1–2 s (codeurs différents) : toujours comptée deux fois (« même instant » non atteint, aucun avis) — piste : rapprocher par le recouvrement mesuré (P2-1542) les instants vidéo des deux parties.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : recouvrement avec chrono codé décalé d'1–2 s entre les deux timelines ; deux liens YouTube dont un en double partiel.

### 2026-12-27 ~12:40–13:20 UTC (passage 577)
- Audit : CI de main en cours sur 004c474 au départ (verte avant). Passage 576 terminé ; aucun item EN COURS ; P2-1540 marqué et poussé avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Item : **P2-1540** [x] (points clés : réserve sur les buts codés après l'arrêt de la vidéo). Sonde « fichier de stats sans instants vidéo qui dépasse la vidéo » faite en pur Python : justes (avis, déroulé, liste des buts).
- Tests : 1 test ajouté ; aucun test existant modifié. Piège rencontré : nom de variable `nb` déjà utilisé plus haut dans `key_points` (UnboundLocalError) → renommé. Suite complète locale verte (rapidocr désélectionné) ; CI GitHub `agent/p2-1540` avant la poussée sur main.
- Lacunes vues, non traitées : chronologie « P1 01:00 » vs « P1 1:00 (tableau) » (P3, test voulu).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube dont un en double partiel (même passage rediffusé) avec timeline XML.

### 2026-12-27 ~11:40–12:25 UTC (passage 576)
- Audit : CI de main verte (6485064). Passage 575 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde de bout en bout (`sonde_un_fichier_pause.py`, nouvelles options `--q3-codage` / `--q3-oubli`) : partie Q3 ajoutée, codage réimporté qui va au-delà de l'arrêt de la vidéo. Items : **P2-1536** [x], **P2-1537** [x], **P2-1538** [x], **P2-1539** [x].
- Tests : 2 fichiers ajoutés (6 tests) ; aucun test existant modifié. Suite complète locale : 7 707 réussis, 0 échec (rapidocr désélectionné) ; CI GitHub `agent/p2-1536` puis `agent/p2-1539` VERTES avant chaque poussée sur main.
- Lacunes vues, non traitées : points clés muets sur le codage après l'arrêt de la vidéo (mineur, l'avis et le déroulé le disent) ; chronologie « P1 01:00 » vs « P1 1:00 (tableau) » (P3, test voulu).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube dont un en double partiel (même passage rediffusé) avec timeline XML ; codage par fichier de stats (sans instants vidéo) qui dépasse la vidéo.

### 2026-12-27 ~10:40–11:10 UTC (passage 575)
- Audit : CI de main verte (57fb08d). Passage 574 terminé ; aucun item EN COURS ; item marqué et poussé avant le code. Environnement : pip OK, 2 processeurs.
- Item : **P2-1535** [x] (vidéo arrêtée dans une période filmée mais non codée, partie Q3 ajoutée : arrêt de la vidéo et moments filmés non codés dits sur la page Statistiques et dans les points clés). Vérifié de bout en bout avec `tools/sonde_un_fichier_pause.py --reimport-after-parts` (pages d'import, de réimport et Statistiques ; la page résultat le disait déjà).
- Tests : 1 fichier ajouté (2 tests) ; aucun test existant modifié. Locaux : 1 240 tests (rapport / Statistiques / fin de vidéo / points clés) verts ; CI GitHub `agent/p2-1535` VERTE avant la poussée sur main.
- Lacunes vues, non traitées : chronologie « P1 01:00 » vs « P1 1:00 (tableau) » (P3, test voulu).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube dont un en double partiel (même passage rediffusé) avec timeline XML ; partie ajoutée puis codée en partie seulement (Q3 codée jusqu'à 7:30, vidéo jusqu'à 7:00).

### 2026-12-27 ~09:40–10:20 UTC (passage 574)
- Audit : CI de main verte (d88dbe1). Passage 573 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sondes de bout en bout (TestClient, vraie analyse) : fichier unique avec pause filmée (bandeau figé / retiré), réimport du même XML après ajout d'une partie, partie ajoutée au début, même partie importée deux fois réencodée. Item : **P1-1534** [x] (passage filmé deux fois : lectures du tableau du passage revu ignorées par les contrôles du codage, avis sur la page Statistiques).
- Tests : 1 fichier ajouté (4 tests) ; aucun test existant modifié. Suite complète locale : 7 711 réussis, 4 échecs environnementaux attendus (rapidocr), 33 ignorés (22 min). Poussé sur main ; CI de main à vérifier au prochain passage.
- Lacunes vues, non traitées : après ajout d'une partie Q3 non codée, la page Statistiques ne dit plus « vidéo arrêtée à P3 7:00 » (`cli.filmed_end` exige que la dernière période filmée soit codée) — dire « début de P3 filmé, non codé » (P2) ; chronologie « P1 01:00 » vs « P1 1:00 (tableau) » (P3).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; lacune « P3 filmée non codée » ci-dessus ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube dont un en double partiel (même passage rediffusé) avec timeline XML.

### 2026-12-27 ~08:40–09:35 UTC (passage 573)
- Audit : CI de main verte (68b93ee ; f1c96d8 `[skip ci]`). Passage 572 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde de bout en bout « trois fichiers dont un en double » (outil versionné étendu : `--doublon`, `--reimport`) + vérification Chromium du bandeau d'import (réimport « Ajouter », aucune erreur JS). Item : **P1-1533** [x] (fichier de stats importé deux fois : buts comptés deux fois → copie ignorée et dite).
- Tests : 1 fichier ajouté (5 tests) ; aucun test existant modifié. Un premier essai (refus des fichiers identiques octet pour octet) cassait 5 tests de feuilles par période (période lue dans le nom) : abandonné avant poussée. Locaux : 3 732 tests d'import / fusion / nouvelle analyse verts ; CI GitHub `agent/p1-1533` VERTE avant la poussée sur main.
- Lacunes vues, non traitées : une vidéo en double réencodée (contenu différent) n'est pas reconnue (seuls les fichiers identiques le sont) ; chronologie « P1 01:00 » vs « P1 1:00 (tableau) » (P3).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : fichier unique coupé à la mi-temps (pause filmée) avec timeline XML ; même journal importé pour un match à une seule vidéo puis réimporté après « Ajouter des parties ».

### 2026-12-27 ~07:40–08:10 UTC (passage 572)
- Audit : CI de main verte (871dc0e). Passage 571 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde de bout en bout (outil versionné) + vérification Chromium de la page résultat et de la page Statistiques (scénario P2-1528). Items : **P2-1530** [x], **P2-1531** [x], **P2-1532** [x] (libellés des morceaux non filmés commençant à une fin de période lue à 0:00, prépositions).
- Tests : 2 fichiers ajoutés (4 tests) ; aucun test existant modifié. Ciblés locaux verts (~2 300 : analytics, trous, non filmé, score, points clés, périodes, résultat) ; CI GitHub `agent/p2-1531` utilisée comme vérification complète (P2-1530 poussé seul sur main avant, CI de main vérifiée ensuite).
- Lacunes vues, non traitées : chronologie unifiée « P1 01:00 » vs « P1 1:00 (tableau) » (P3, test voulu).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : fichier unique coupé à la mi-temps (pause filmée) avec timeline XML ; trois fichiers dont un en double (même partie importée deux fois).

### 2026-12-27 ~06:40–07:30 UTC (passage 571)
- Audit : CI de main verte (e0acb78). Passage 570 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde de bout en bout avec un outil désormais versionné (`source/tools/sonde_deux_fichiers.py`). Items : **P2-1528** [x] (durée réglée : début de période non filmé affirmé), **P2-1529** [x] (points clés : morceau non filmé avec but). « Codage non enregistré » : faux positif de TestClient (avis caché par défaut).
- Tests : 2 fichiers ajoutés (3 tests) ; aucun test existant modifié. Ciblés : ~2 470 tests (moteur de candidats, rapports, page Statistiques, résultat) verts, sauf 3 échecs environnementaux attendus (rapidocr) ; CI GitHub `agent/p2-1528` (les deux commits) VERTE avant la poussée sur main (run du 1er commit annulé : remplacé).
- Lacunes vues, non traitées (mineures) : avec durée réglée, le morceau prouvé s'écrit « P1 0:00 → P2 5:56 » (ailleurs « début de P2 → P2 5:56 ») ; « environ 61 s » compte les 3,2 s de vidéo du saut comme filmées (borne basse, honnête).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube capturés + deux timelines XML par partie (adapter `tools/sonde_deux_fichiers.py`) ; vérifier dans Chromium la page résultat du scénario P2-1528.

### 2026-12-27 ~05:40–06:30 UTC (passage 570)
- Audit : CI de main verte (206ad40 ; 68c3e28 verte sur `agent/p2-1524`). Passage 569 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde de bout en bout (2ᵉ fichier commencé à Q2 6:00 avec un but pendant le début de Q2 non filmé). Items : **P1-1525** [x], **P1-1526** [x], **P2-1527** [x].
- Tests : 3 fichiers ajoutés (10 tests) ; aucun test existant modifié. Tests ciblés locaux verts (≈ 380) ; suite locale complète trop lente cette fois (bloquée vers 23 % par les tests ffmpeg/webm, en parallèle des sondes) : CI GitHub `agent/p1-1525-1526` utilisée comme vérification complète avant la poussée sur main.
- Lacunes vues, non traitées : la page Statistiques affiche « Codage non enregistré sur cet appareil » juste après un import par `POST /matches` dans TestClient (probablement normal : codage restauré côté navigateur ; à vérifier dans Chromium) ; le contrôle du chrono codé ne dit rien d'un but codé à un chrono non filmé (Q2 7:10) quand le tableau est entre deux périodes à son instant vidéo.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube capturés + deux timelines XML par partie ; même scénario (but au saut) avec durée de période réglée à 7:00 (morceau prouvé, P2-1261) ; vérifier « Codage non enregistré » dans Chromium.

### 2026-12-27 ~04:40–05:30 UTC (passage 569)
- Audit : CI de main verte (206ad40). Passage 568 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde de bout en bout (vraie vidéo à bandeau, Q2.mp4 commencé à Q2 6:00, durée non réglée) : P2-1522 / P2-1523 justes dans la page Statistiques réelle. Item : **P2-1524** [x] (rapport d'analyse : début de Q2 peut-être non filmé, dit sous l'hypothèse de 8:00). Archivage du backlog (185 Ko → ~66 Ko : 78 items P0 faits et journaux 540–560 vers l'archive).
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Suite locale complète : 7685 passés, 33 ignorés, 4 échecs environnementaux attendus (rapidocr) ; CI GitHub `agent/p2-1524` VERTE avant la poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube capturés + deux timelines XML par partie ; variante avec but pendant le début de Q2 non filmé (bandeau 1–0 → 1–1 au saut) de bout en bout.

### 2026-12-27 ~03:40–04:30 UTC (passage 568)
- Audit : CI de main verte (206ad40). Passage 567 terminé ; aucun item EN COURS ; P2-1522 marqué et poussé avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Items : **P2-1522** [x] (début de Q2 non filmé entre deux fichiers, durée non réglée : dit sous l'hypothèse de la durée de la page, plus « jeu filmé »), **P2-1523** [x] (points clés : morceau non filmé et non codé rend la période incomplète).
- Tests : 2 fichiers ajoutés (7 tests) ; aucun test existant modifié. Ciblés : ~960 tests (rapports, page Statistiques, points clés) verts ; CI GitHub `agent/p2-1522` (tous les commits) VERTE avant la poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube capturés + deux timelines XML par partie ; vérifier de bout en bout (vidéo réelle à bandeau) la variante Q2.mp4 commencé à Q2 6:00 après P2-1522.

### 2026-12-27 ~02:40–03:20 UTC (passage 567)
- Audit : CI de main en cours sur 2ca58df au départ (verte avant). Passage 566 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde (TestClient, de bout en bout) : Q1.mp4 + Q2.mp4 à bandeau + Q1.xml / Q2.xml Sportscode (instants relatifs) ; variantes chrono faux / instant vidéo faux / Q2 commencée à 6:00. Items : **P2-1519** [x] (début de période non filmé dit sans durée réglée, borne basse lue au tableau ; déroulé borné), **P2-1520** [x] (contrôle du chrono codé : le score lu dit si chrono ou instant vidéo est à vérifier), **P2-1521** [x] (points clés : toutes les périodes codées incomplètes), **P2-1522** [ ] (piste, essai annulé : aurait changé un test P2-1261).
- Tests : 3 fichiers ajoutés (8 tests) ; aucun test existant modifié. Ciblés : ~950 tests (diagnostics, tableau, points clés, rapports) verts (rapidocr : échecs environnementaux attendus) ; CI GitHub `agent/p2-1521` (tous les commits) VERTE avant la poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P2-1522 ; reste P1-1411 / P1-644. Sonde possible : deux liens YouTube capturés + deux timelines XML par partie.

### 2026-12-27 ~01:40–02:35 UTC (passage 566)
- Audit : CI de main verte (fd650cf ; ee830f6 `[skip ci]`). Passage 565 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde (TestClient, de bout en bout) : vidéo à bandeau + timeline Sportscode XML, un but au chrono faux (variante 1) ou à l'instant vidéo faux (variante 2). Items : **P2-1517** [x] (déroulé à vérifier quand seul le chrono codé est faux, instant vidéo juste), **P2-1518** [x] (liste des buts : lien vidéo d'un but à l'instant codé décalé « à vérifier »).
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Ciblés : 1 482 tests (analytics, tableau, déroulé, rapports) verts ; suite complète locale 7 658 passés, 0 échec (rapidocr désélectionné) ; CI GitHub `agent/p2-1518` (les deux commits) VERTE avant la poussée sur main (run `agent/p2-1517` annulé : remplacé).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Pistes : le message « Contrôle du chrono codé … période, chrono ou instant vidéo à vérifier » pourrait dire lequel quand un but lu au tableau tranche (instant apparié → chrono) ; P2-1517 n'est calculé que sans coupure P2-1509 ; sonde possible : même chemin avec deux fichiers vidéo (Q1.mp4 + Q2.mp4) et timeline aux instants relatifs à chaque partie.

### 2026-12-27 ~00:40–01:40 UTC (passage 565)
- Audit : CI de main verte avant le départ (run de fd650cf en cours, précédents verts). Passage 564 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde (pure `generate_report` + lectures du tableau, piste du 564) : but de Lille codé 26 s trop tôt, même total. Items : **P2-1514** [x] (déroulé du score « à vérifier » : chrono codé différent du tableau, appariement un à un), **P2-1515** [x] (liste des buts : chrono lu au tableau dans la ligne du but), **P2-1516** [x] (rien quand seul l'instant vidéo est décalé, chrono juste).
- Tests : 1 fichier ajouté (4 tests) ; aucun test existant modifié. Ciblés : 1 377 tests (tableau, déroulé, analytics) verts ; suite complète locale 7 654 passés, 0 échec (rapidocr désélectionné) ; CI GitHub `agent/p2-1516` (tous les commits du passage) VERTE avant la poussée sur main (run `agent/p2-1515` annulé : remplacé). NB : la suite locale prend ~22 min sur cette machine (2 processeurs) : la lancer en arrière-plan dès le 1er commit.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Pistes : `board_goal_shifts` n'apparie que des paires de la même période et listes de même longueur (prudent) ; un décalage < 20 s reste toléré sans réserve (tolérance P2-1386) ; sonde possible de bout en bout (TestClient) d'une vidéo à bandeau + timeline Sportscode avec chrono faux sur un but, pour voir la page Statistiques complète.

### 2026-12-26 ~23:40 – 2026-12-27 ~00:35 UTC (passage 564)
- Audit : CI de main en cours sur 2a94e1c au départ (verte avant). Passage 563 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde (TestClient, de bout en bout) : capture d'un lien (session → morceaux → finish, `playback_rate=1`) + stats.csv importé sans le but de Lille ; variantes : but de Lille codé pour Granville, but de Granville après l'oubli. Items : **P2-1509** [x] (déroulé coupé au but lu au tableau absent du codage), **P2-1510** [x] (liste des buts : score codé après la coupure « à vérifier »), **P2-1511** [x] (changements en tête / égalisations / écarts / séries comptés jusqu'à la coupure, aussi pour P2-1474), **P2-1512** [x] (par équipe quand le côté du bandeau est prouvé ; jamais un « trou non filmé »), **P2-1513** [x] (pas de coupure si un but codé ne peut pas être situé).
- Tests : 4 fichiers ajoutés (10 tests) ; aucun test existant modifié. Ciblés : ~620 tests (statistiques, tableau, déroulé) verts ; suite complète locale 7 648 passés, 0 échec (rapidocr désélectionné) ; CI GitHub `agent/p2-1512` puis `agent/p2-1513` VERTES avant chaque poussée sur main (runs `agent/p2-1509` / `-1511` annulés : remplacés).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Pistes : la coupure P2-1509 ne voit que les buts lus PENDANT la partie couverte par le codage (normal) ; « Par période » et totaux restent ceux du codage (écart déjà signalé) ; sonde possible : même chemin avec timeline Sportscode (instants vidéo) et un but codé 25 s trop tard (même total → pas de coupure, message P2-1386 seul : vérifier que c'est suffisant).

### 2026-12-26 ~22:40–23:40 UTC (passage 563)
- Audit : CI de main en cours sur 40616b7 au départ (verte avant). Passage 562 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs. NB : le dépôt GitHub a été renommé `aquametric-Waterpolo` (redirection automatique, `gh api` sur l'ancien nom fonctionne).
- Sonde (TestClient, de bout en bout) : UNE vidéo continue Q1 1:00 → 0:00, pause au tableau figé 30 s, Q2 8:00 → 7:00, + stats.csv envoyés ensemble ; variantes : but attribué à la mauvaise équipe, but oublié. Items : **P2-1502** [x] (report.html : lignes rejetées), **P2-1503** [x] (cadrage / arrêts adverses sans le tir rejeté), **P2-1504** [x] (points clés : supériorité écourtée), **P2-1505** [x] (but sans instant vidéo pour la mauvaise équipe), **P2-1506** [x] (buts sans instant vidéo confrontés au score lu), **P2-1507** [x] (périodes non codées après la fin de la vidéo n'expliquent pas l'écart), **P2-1508** [x] (message « période ou chrono » pour un codage sans instant vidéo).
- Tests : 7 fichiers ajoutés (15 tests) ; aucun test existant modifié (P2-1506 : paramètre `placed_goals` par défaut False pour garder le contrat P2-1385 / P2-1386 testé). Ciblés : ~1 400 tests (rapport, tableau, contrôle du score, codage) verts ; CI GitHub `agent/p2-1508` (tous les commits du passage) VERTE avant la poussée sur main ; suite complète locale : 7 642 passés, 0 échec (rapidocr désélectionné) (runs intermédiaires `agent/p2-1502` / `-1504` / `-1506` annulés : remplacés).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Pistes : contrôle P1-64 (`coding_vs_board`) toujours réservé aux lignes avec `video_s` (normal : sans instant vidéo, le chrono codé EST la position) ; sonde possible : capture YouTube + fichier de stats avec un but oublié (même chemin, à confirmer de bout en bout).

### 2026-12-26 ~21:40–22:30 UTC (passage 562)
- Audit : CI de main verte (df3ab93). Passage 561 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sonde (TestClient, de bout en bout, hors contrôle du score) : 2 fichiers vidéo (Q1.mp4 + Q2.mp4, bandeau, vraie analyse) + stats.csv envoyés ensemble. Items : **P2-1497** [x] (suites de temps mort / exclusion coupées par la fin de la vidéo), **P2-1498** [x] (« jeu filmé » faux à travers un morceau non filmé sans but), **P2-1499** [x] (chrono situé entre deux lectures espacées de 8 à 15 s si la fenêtre certaine ≤ 3 s : 8 / 8 lignes codées situées au lieu de 4), **P2-1500** [x] (points clés : période codée en partie), **P2-1501** [x] (avis du morceau non filmé sur la page Statistiques).
- Tests : 4 fichiers ajoutés (10 tests) ; aucun test existant modifié. Ciblés : ~700 tests (rapport, tableau, codage) verts ; CI GitHub par branche (`agent/p2-1497` … `agent/p2-1501`) VERTE avant chaque poussée sur main. NB : la base SQLite par défaut (`source/aquametric.db`) réutilisée fait échouer `test_rules_2025_p1_888` (e-mail déjà inscrit) : toujours lancer les tests avec un `DATABASE_URL` neuf.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Pistes : changement de période candidat placé à la 1re lecture de la nouvelle période (123 s) plutôt qu'à la jonction des fichiers (120 s) — fenêtre juste, à affiner ; `clock_at` / `video_second_at` : vérifier sur un vrai match (arrêts de jeu fréquents) que les paires 8–15 s ne sont admises que chrono courant.

### 2026-12-26 ~20:40–21:35 UTC (passage 561)
- Audit : CI de main verte (df3ab93). Passage 560 terminé ; aucun item EN COURS ; P2-1495 marqué et poussé avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Items (pistes du 560) : **P2-1495** [x] (but lu au tableau au bord de la vidéo vu par les contrôles P2-1386 / P2-1387), **P2-1496** [x] (bornage de P2-1386 au codage : voulu, documenté).
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Ciblés : 1 468 tests verts ; suite complète locale : 7 618 passés, 0 échec (rapidocr désélectionné : environnemental) ; CI GitHub `agent/p2-1495` VERTE avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Les contrôles tableau / codage sont désormais très fouillés : prochaines sondes plutôt de bout en bout (Chromium) sur les 3 entrées, hors contrôle du score.
