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

> **Archivage (passages 433, 461, 483 et 504)** : les items terminés jusqu'à P2-1213 / P1-975 (journaux jusqu'au passage 495) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [ ] **P2-1396 SONDE LIENS YOUTUBE EN 2 PARTIES + JOURNAUX PAR PARTIE (page de codage)** EN COURS 2026-12-25T03:50Z (passage 520)
- [x] **P2-1394 UN JOURNAL PAR PARTIE VIDÉO (« Q1.csv » + « Q2.csv » avec « Q1.mp4 » + « Q2.mp4 »), SANS COLONNE « partie », video_s RELATIF À CHAQUE FICHIER : LU COMME INSTANT DE LA VIDÉO ASSEMBLÉE** (passage 519, sonde réelle TestClient : actions Q2 à 7 s / 11 s placées dans la partie 1, sans un mot) `analytics/app_bridge.py::_relative_to_named_part` (+ `merge_csv_files(part_spans=…)`, `match_stats_routes._part_spans` : noms/débuts/durées des parties en attente d'assemblage — `pending_parts(…, names)` depuis `premium_ingest_routes` — ou du manifeste de la vidéo assemblée). Seulement si le nom du fichier de stats est EXACTEMENT celui d'UNE partie (extension à part, casse ignorée), sans colonne « partie », et que ses instants ne tiennent QUE relatifs (tous ≤ durée de la partie, au moins un avant son début) : partie posée, début ajouté, dit (« instants vidéo lus relatifs à la partie vidéo 2 « Q2.mp4 » … »). Tenant des deux façons : gardés absolus et dit (« … OU à la vidéo assemblée … colonne « partie » = 2 »). `tests/test_per_part_journals_named_like_parts_p2_1394.py` (création, absolus inchangés, ambigu, nom exact requis / colonne prioritaire, après assemblage via manifeste).
- [x] **P2-1395 JOURNAL PAR PARTIE NOMMÉ AUTREMENT QUE SA VIDÉO (« journal_partie2.csv ») : INSTANTS RELATIFS LUS ABSOLUS SANS UN MOT** (passage 519) `app_bridge._note_file_times` / `_part_relative_hint` : match à ≥ 2 parties vidéo (importées ou liens YouTube), fichier dont TOUTES les périodes sont postérieures à celles d'un autre mais dont les instants FINISSENT avant les siens → signalé (« colonne « partie » ou nommer le fichier comme sa partie »), rien n'est changé. Test dans le même fichier (+ aucun signalement sans parties ou avec instants cohérents).
- [x] **P2-1393 ÉCART CONSTANT CHRONO CODÉ / TABLEAU LIMITÉ À UNE PARTIE DE LA VIDÉO : NON LOCALISÉ** (passage 518, même sonde : Q2 codée 25 s trop tôt, Q1 juste → « Écart constant d'environ 24 s … sur 3 des 5 événements contrôlés », sans dire lesquels). `analytics/scoreboard_clock.py::_shift_span` : « (de 96 s à 145 s de vidéo ; les 2 événement(s) contrôlé(s) avant concordent : décalage limité à ce morceau de la vidéo — une partie ou un fichier codé à part ?) » ; événements en écart mêlés à des concordants : « mêlés à des événements qui concordent » (jamais « limité ») ; tous en écart : message inchangé. Signalé seulement. `tests/test_constant_offset_span_p2_1393.py` (3 tests).
- [x] **P2-1392 JOURNAL « partie » IMPORTÉ DEPUIS LA PAGE DE CODAGE PENDANT L'ASSEMBLAGE DES PARTIES : REFUS QUI PARLAIT DE LIENS YOUTUBE** (passage 518, reste du P2-1390) `match_stats_routes._assembling_parts_hint` (après `merge_csv_files` dans `_coding_import`) : match à vidéo importée sans `video_path` ET analyse en cours (`workflow_active`) → « partie 2 inconnue : … (les parties vidéo importées sont en cours d’assemblage) — réimporter ce fichier quand l’analyse de la vidéo a démarré… ». Lignes toujours refusées. `tests/test_import_during_parts_assembly_p2_1392.py` (échoue sans le correctif).
- [x] **P1-1391 INSTANT VIDÉO NÉGATIF RELATIF À SA PARTIE (« -10 » EN PARTIE 2) : ACCEPTÉ ET PLACÉ À LA FIN DE LA PARTIE PRÉCÉDENTE** (passage 518, même sonde) `_apply_part_offset` ajoutait le décalage AVANT la validation P1-222 : -10 en partie 2 (début à 90 s) devenait 80 s, dans la partie 1 (lien vidéo, tableau lu et contrôles au mauvais endroit). Désormais refusé : « video_s négatif (-10) dans la partie 2 — instant vidéo relatif au début de la partie, à vérifier ». « -0 » / 0 gardés ; partie 1 : refus P1-222 inchangé. `tests/test_negative_relative_part_video_s_p1_1391.py` (3 tests, 2 échouent sans le correctif).
- [x] **P2-1390 NOUVELLE ANALYSE AVEC PLUSIEURS FICHIERS VIDÉO (Q1.mp4 + Q2.mp4) + JOURNAL À COLONNE « partie » : TOUTES LES LIGNES DE LA PARTIE 2 REJETÉES** (passage 518, sonde de bout en bout réelle : 2 vidéos 90 s bandeau « GRANVILLE a - b LILLE  Qn m:ss » PIL 20 px CRF 30 + journal `partie`/`video_s` relatif, RapidOCR) Les stats créées avec le match étaient importées AVANT l'assemblage des parties (tâche de fond) : « partie 2 inconnue : le match a 1 partie vidéo calée (aucune vidéo assemblée en plusieurs parties) » → toute la Q2 hors du score et des statistiques (« partiel : périodes 2, 3, 4 non codées »). `premium_ingest_routes._pending_part_offsets` (durée ffprobe de chaque partie enregistrée, cumulée dans l'ordre d'assemblage, comme `concat_parts` ; rien si une durée est inconnue ou si une partie doit être convertie) + `match_stats_routes.pending_parts` / `_PENDING_PARTS` lus par `_part_offsets` et `_video_duration` SEULEMENT pendant cet import (match sans `video_path`). APRÈS (même sonde) : les 4 lignes de Q2 importées ; codage de Q2 décalé de 25 s signalé « Écart constant d'environ 24 s … synchronisation à vérifier », « but lu au tableau sans but codé proche » et « Lille but codé … le tableau montre un but de Granville » (P2-1386 / P2-1387). `tests/test_new_match_parts_stats_part_column_p2_1390.py` (2 tests, échouent sans le correctif). Reste (P2-1392) : import depuis la page de codage PENDANT l'assemblage — refus désormais expliqué.
- [x] **P1-1388 CÔTÉS DU BANDEAU JAMAIS PROUVÉS SOUS RAPIDOCR (MOTEUR EN LIGNE) : SCORE COLLÉ AUX NOMS (« GRANVILLE2-1LILLE »)** (passage 517, bout en bout réel : vidéo 120 s, bandeau « GRANVILLE 2 - 1 LILLE  Q2 6:00 » PIL DejaVu Sans Mono Bold 20 px, 640×360 CRF 30, + journal de stats à la création du match, `AQUAMETRIC_OCR_BACKEND=rapidocr`). Les 16 lectures à 96–98 % étaient « GRANVILLE2-1LILLE Q25:00 » : `analysis_diagnostics.scoreboard_sides` coupait les mots sur `[^\w]+` seulement → mots « GRANVILLE2 » / « 1LILLE », aucun nom reconnu → « Ordre gauche/droite du bandeau, équipes à confirmer », score codé jamais comparé dans l'ordre des équipes (P2-577 / P2-578), candidats sans équipe, P2-1387 jamais actif. Coupure ajoutée entre lettres et chiffres. APRÈS (même vidéo) : « Gauche du bandeau : Granville, droite : Lille … sur 16 lectures », contrôle du score « dans l'ordre du score codé », but codé pour la mauvaise équipe signalé. Ordre mélangé / sans noms : toujours rien. `tests/test_glued_names_sides_p1_1388.py` (3 tests, 2 échouent sans le correctif).
- [x] **P2-1387 BUT CODÉ POUR UNE ÉQUIPE PENDANT QUE LE TABLEAU MONTRE UN BUT DE L'AUTRE : AUCUN CONTRÔLE** (passage 517, suite P2-1386) `analytics/scoreboard_clock.py::coded_goal_team_mismatch` (+ `_board_goal_changes`, commun avec P2-1386) : seulement quand le côté du bandeau de l'équipe A est PROUVÉ par les noms lus (`coded_team_side`) ; but codé à moins de 20 s d'UN SEUL passage S → S + 1 du tableau, du côté de l'autre équipe, et aucun but codé de cette autre équipe proche → « Lille but codé à 30 s de vidéo ; au même moment le tableau montre un but de Granville (2–1 → 3–1 entre 30 s et 36 s) — équipe du but à vérifier. » Branché dans `analysis_result_clean_v2._stats_summary` (cohérence de la page résultat) et `match_stats_routes._clock_check_html` (`#goalBoardCheck`). `tests/test_coded_goal_team_mismatch_p2_1387.py` (3 tests). Constaté en bout en bout : côtés JAMAIS prouvés sous RapidOCR (lecture collée) → P1-1388.
- [x] **P2-1386 BUT LU AU TABLEAU SANS AUCUN BUT CODÉ PROCHE : NON LOCALISÉ** (passage 517, suite P2-1385) `score_check` disait seulement « score codé 2–1, tableau 3–2 » sans dire OÙ manquait le but. `analytics/scoreboard_clock.py::board_goals_without_coded_goal` / `board_goals_messages` : passage de S à S + 1 but (chaque score lu ≥ 2 fois de suite à ≥ 65 %, hors replay / pause) sans but codé à moins de 20 s de la fenêtre entre les deux lectures → « But lu au tableau (3–1 → 3–2) entre 60 s et 66 s de vidéo, sans but codé à moins de 20 s — but oublié au codage, ou instant vidéo du but codé à vérifier. » Seulement à l'intérieur de la partie de la vidéo couverte par le codage (premier → dernier événement codé avec instant vidéo, ± 20 s) et si au moins un but codé a un instant vidéo ; score qui redescend ou saute de plusieurs buts, lecture isolée : rien. Mêmes branchements que P2-1385 (`#codingCoherence`, `#goalBoardCheck`). Jamais ajouté au codage. `tests/test_board_goal_without_coded_goal_p2_1386.py` (3 tests).
- [x] **P2-1385 BUT CODÉ À UN INSTANT OÙ LE SCORE LU AU TABLEAU NE CHANGE PAS : AUCUN CONTRÔLE** (passage 517, sonde stats importées + vidéo analysée) Le contrôle P1-64 (`coding_vs_board`) ne comparait que période / chrono codés ; un but codé en trop, à un mauvais instant vidéo ou sur un autre fichier passait sans un mot dès que le total codé concordait avec le tableau (`score_check`). `analytics/scoreboard_clock.py::coded_goals_vs_board` : but codé (tir « but », hors tirs au but, instant vidéo connu) signalé seulement si le score est lu IDENTIQUE au moins deux fois de suite de 20 à 90 s AVANT, deux fois de 20 à 90 s APRÈS, et à chaque lecture fiable (≥ 65 %, hors replay / pause) entre les deux ; marge de 20 s = délai d'affichage / but noté en retard (jamais signalé). ≥ 3 buts contrôlés dont ≥ 60 % en écart → un seul message « synchronisation à vérifier ». Branché dans `app_bridge._board_checks` (cohérence de la page résultat, `#codingCoherence`) et `match_stats_routes._clock_check_html` (`#goalBoardCheck` du rapport /statistiques). Jamais corrigé ni retiré du codage. `tests/test_coded_goal_vs_board_p2_1385.py` (6 tests).
- [x] **P1-1382 SIGLE DE DROITE LU AVEC UN CHIFFRE (« LI1 ») COLLÉ ENTRE LE SCORE ET LE CHRONO (« GRA2:1LI1205:00 ») : NI SCORE NI CHRONO** (passage 516, reste du P1-1377) `services/scoreboard_ocr.py::_last_letter_digit_after_score` (dans `_repair_digit_in_known_name`, noms connus seulement) : paire de score à tiret / deux-points / point médian IMMÉDIATEMENT devant, nom connu moins sa dernière lettre, chiffre ressemblant à cette lettre (table P1-1370), puis un chrono (minutes collées comprises) → sigle rendu ; « 205:00 » est ensuite séparé par P1-1377 → 2–1, chrono 5:00. Sans noms, sans paire, sans chrono, chiffre non ressemblant (« LI8 ») : rien changé. Limite : « GRA2-1LI15:00 » devient « LIL5:00 » (« LI » + « 15:00 », chrono impossible, n'était pas lu non plus). `tests/test_right_name_digit_after_score_p1_1382.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P1-1381 « 2Q » LU « 20 » JUSTE DEVANT LE CHRONO, SANS PÉRIODE LUE : FAUX 2–20 (TESSERACT, BANDEAU CLAIR 11 px CRF 44)** (passage 516, reste du P1-1378) `parse_scoreboard_text` : exactement deux nombres, le premier ≤ 9, le second 20 / 30 / 40 collé devant le chrono (`_QUARTER_AS_SCORE_RE`, un caractère parasite « ( » / « | » toléré), aucune période lue → aucun score (le vrai second nombre est perdu : rien deviné ; ces lectures, sous 65 %, apparaissaient dans « Lectures plus récentes, moins sûres »). Gardés : score à tiret ailleurs (« GRA 2 - 1 LIL 20 5:42 » → 2–1), « HOME 12 AWAY 20 », « 2 LIL 10 5:42 », période lue, « 20 » pas devant le chrono. `tests/test_quarter_read_as_score_p1_1381.py` (3 tests, 2 échouent sans le correctif).
- [x] **P2-1380 SONDE HORS OCR : IMPORT MULTI-FICHIERS DE STATS À LA CRÉATION DU MATCH** (passage 516) TestClient, match « Lille – Granville » : 2 journaux par mi-temps (+ vidéo), recouvrement MT1 + match entier, même fichier deux fois, un fichier par équipe sans colonne équipe, A/B + noms, ordre inversé, classeur à onglets « Q1… », « 1er quart… », « Période 1… », recouvrement partiel (buteuse différente au même instant). TOUT juste : scores, doublons ignorés et comptés dans le bandeau, recouvrement « à vérifier » + contrôle « 2 buts au même instant — doublon probable », temps en tête / séries / plus longue période sans marquer recalculés à la main = justes, tir « rate » rejeté avec réussite surestimée dite. Aucun défaut trouvé → pas de code.
- [x] **P1-1378 CHIFFRES DU SCORE LUS COMME DES LETTRES ENTRE LES DEUX NOMS CONNUS (« GRA Z- I LIL Q2 6:00 », TESSERACT) : AUCUN SCORE** (passage 515, même banc, bandeau en ligne 13 px CRF 44 sous `AQUAMETRIC_OCR_BACKEND=tesseract` : 2 images sur 8 sans score). `services/scoreboard_ocr.py::_letter_pair_between_known_names` (en tête de `_repair_digit_in_known_name`, noms connus seulement) : entre un nom d'une équipe et un nom de l'autre (au plus 3 mots d'écart), RIEN d'autre que deux caractères isolés séparés par un tiret / deux-points, dont au moins une lettre de la table Z→2, I / l / | →1, O / o →0, S→5, B→8 → rendus en chiffres. « GRA A - I LIL », « GRA Z I LIL » (sans séparateur), « GRA 2- LT LIL », autre mot entre les noms, sans noms : rien changé. APRÈS : Tesseract en ligne 13 px CRF 44 6 → 7 sur 8 (« GRA 2- LT LIL » reste sans score) ; RapidOCR inchangé. `tests/test_letter_score_between_known_names_p1_1378.py` (10 tests, 4 échouent sans le correctif). Reste (Tesseract, bandeau clair 11 px CRF 44) : « 2Q » lu « 20 » pris pour le score de droite (« GRA 2 Lees (TL 20 5:42 » → 2–20 à 60 %, « GRA 2: 2 LIL 20 » → 2–2 à 47 %) : sous le seuil de retenue (65 %), non traité.
- [x] **P1-1377 BANDEAU CLAIR « GRA 2 : 1 LIL  2Q » À PETITES LETTRES (11 px, 360p, CRF 44, RAPIDOCR) : 2 IMAGES SUR 8 PERDUES, FAUX 1–20 POSSIBLE** (passage 515, même banc que P1-1375, fond (235,235,235,200), texte (20,20,20)) (a) « GRA2:1LIL:205:42 » à 89 % : deux-points parasite collé au nom devant le chrono à trois chiffres de minutes → `_IMPOSSIBLE_MINUTES_RE` ne séparait pas (« : » en lookbehind) ; un « : » derrière une LETTRE ne bloque plus (derrière un chiffre, « 1:205:42 », si). (b) « GR42:1LIL205:00 » (« A » lu « 4 », score collé) : la paire « 42:1 » justifiait la séparation de « 20 » → FAUX 1–20 (sans les noms aussi) : `_has_score_pair` exige deux nombres ≤ 30 (utilisé par P1-1350 et P1-1355). (c) avec les noms connus : `_last_letter_digit_before_score` (dans `_repair_digit_in_known_name`) rend « GR4 » au sigle « GRA » seulement si une paire de score à tiret / deux-points / point médian suit immédiatement le chiffre mal lu (même table de ressemblance que P1-1370) → « GR42:1LIL205:00 » = 2–1. APRÈS : clair 11 px CRF 44 6 → 8 sur 8 ; en ligne / sans tiret 11 px CRF 44 : 8/8 inchangés ; clair 11 px / 13 px CRF 38 : 8/8 inchangés. `tests/test_clear_banner_glued_reads_p1_1377.py` (9 tests, 7 échouent sans le correctif) ; sous-ensemble OCR / score / période / noms / YouTube 1 793 passés, 5 échecs ENVIRONNEMENTAUX connus.
- [x] **P1-1376 IMAGE DE TRANSITION JUSTE APRÈS UN BUT RELUE AVEC L'ANCIEN SCORE ET UN CHRONO IMPOSSIBLE : LE BUT TOMBAIT HORS DE SA FENÊTRE** (passage 515, banc recréé : bandeau en ligne 13 px CRF 44, 640×360, 10 i/s) À 64,1 s le bandeau affichait 3–2 et 4:55, mais l'image mal compressée (chiffre « 2 » à demi effacé, fantôme du « 4 ») était lue « GRA3-1LILQ23:55 » à 88 % : dernière lecture de l'ancien score, elle bornait la fenêtre « entre 64,1 s et 76,9 s » alors que le but était à 60 s. Son chrono était déjà oublié comme impossible (`_forget_impossible_low_clocks`, P1-872 : `clock_rejected`) mais la lecture restait le début de la fenêtre. `services/autonomous_engine.py::_bracket_start` : dernière lecture de l'ancien score au chrono oublié → la fenêtre part de la lecture précédente du même score (même période) ; `evidence.bracket_start_widened_from` + phrase « Lecture de l'ancien score à 64,1 s écartée comme début de fenêtre : son chrono est incompatible… ». Fenêtre seulement ÉLARGIE ; nature du candidat (but compté / fenêtre à vérifier) inchangée. Voisines incohérentes ou sans chrono : rien changé. `tests/test_ghost_frame_bracket_start_p1_1376.py` (4 tests, le 1er échoue sans le correctif).
- [x] **P1-1375 TIRET DU SCORE LU « · » (POINT MÉDIAN) ET Q2 COLLÉ AU CHRONO (« GRA 2·1LIL025:47 ») : IMAGE PERDUE (RAPIDOCR, 11 px CRF 44)** (passage 515, banc recréé : bandeau en ligne « GRA 2 - 1 LIL  Q2 5:47 », PIL DejaVu Sans Mono Bold 11 px, 640×360, eau animée bruitée, H.264 CRF 44, 2-1 → 3-1 à 30 s → 3-2 à 60 s, `scan_local_video` + `sample_scoreboard_observations(max_samples=16)` avec les noms, `AQUAMETRIC_OCR_BACKEND=rapidocr` ; script non versionné). Zone auto 28 px. Les 3 lectures de l'image à 12,8 s (« GRA 2·1LIL025:47 », « GRA2 · 1.LIL 025:47 ») : le décollage de « 02 » collé au chrono (P1-1350) exige un score à tiret ou deux-points lu ailleurs, et « · » n'en était pas un → ni chrono, ni période, ni score. `services/scoreboard_ocr.py::_DASH_OR_COLON_PAIR_RE` : « · » et « • » comptent comme séparateur ; un point collé derrière le second chiffre (« 1.LIL ») n'empêche plus la paire (un point suivi d'un chiffre, « 1.5 », si). Le point simple entre deux chiffres (« 2.1 », chrono à dixièmes possible) n'est toujours PAS un séparateur. APRÈS : en ligne 11 px CRF 44 7 → 8 sur 8 ; en ligne 13 px CRF 44, 11 px CRF 38, sans tiret 11 / 13 px CRF 44 : inchangés (8/8 sauf l'image de transition du P1-1376). `tests/test_middle_dot_score_glued_quarter_p1_1375.py` (6 tests, 4 échouent sans le correctif) ; sous-ensemble OCR / score / période / chrono 1 381 passés, 5 échecs ENVIRONNEMENTAUX connus (Tesseract 5.3.4 : p1_810, p1_567, p2_1285 ×3).
- [x] **P1-1371 ZONE DÉTECTÉE AUTOMATIQUEMENT AU RAS D'UN BANDEAU À PETITES LETTRES (11 px, 360p, CRF 44) : SCORE PERDU SUR 8 IMAGES SUR 8** (passage 514, reste « zone trop serrée » du P1-1360 ; même banc que P1-1370, bandeau en ligne « GRA 3 - 1 LIL  Q2 5:22 ») Zone auto de 22 px de haut dont les bords gauche / droit tombent sur le texte : RapidOCR ne lisait que « GRA2 LIL Q25:38 », « Q25:28 », « LIL Q24:44 » (0 score sur 8). `services/scoreboard_ocr.py::_padded_small_zone` (dans `read_frame_observation`, APRÈS `_split_scoreboard` / `_joined_band`, seulement sans score) : zone principale de moins de 32 px de haut relue sur la même image avec une marge de 20 % puis 40 % de sa hauteur (au moins 4 px), gardée seulement si la relecture donne un score (lecture réelle ; retenue toujours par lectures répétées). APRÈS : en ligne 11 px CRF 44 0 → 4 justes, 0 fausse ; sans tiret 11 px CRF 44 7 → 8 justes ; 13 px CRF 44 / 11 px CRF 38 : 7/7, 8/8 inchangés ; Tesseract inchangé (6 justes / 0 fausse en ligne ; sans tiret 7 justes / 1 fausse « 3 GRA 14LIL 2nd $:22 » → 3–14, PRÉEXISTANTE, non traitée). `tests/test_padded_small_zone_p1_1370.py` (5 tests, 2 zones réelles `tests/data_rapid_banner/inline11px_crf44_tight_zone_*.png`) ; `test_word_period_labels_p1_835.py` : le faux moteur (réponses par largeur d'image) répond « sans texte » à une largeur inconnue (relecture avec marge), assertions inchangées.
- [x] **P1-1370 SIGLE CONNU LU AVEC UN CHIFFRE À LA PLACE DE SA PREMIÈRE / DERNIÈRE LETTRE (« 6RA » pour « GRA ») : FAUX 3–6** (passage 514, banc du P1-1360 recréé : bandeau sans tiret « 2 GRA  1 LIL  2nd 6:00 » PIL DejaVu Sans Mono Bold 11 / 13 px, 640×360, eau animée bruitée, CRF 38 / 44, 2-1 → 3-1 à 30 s → 3-2 à 60 s, `scan_local_video` + `sample_scoreboard_observations(max_samples=16)` avec les noms, `AQUAMETRIC_OCR_BACKEND=rapidocr` ; script non versionné). Zone auto ici de 22–24 px (la zone de 16 px du P1-1360 non reproduite). 11 px CRF 44 : « 3 6RA 1 LIL Znd 5:23 » → faux 3–6 (2 lectures sur 8). `services/scoreboard_ocr.py::_edge_digit_name` (appelé dans `_repair_digit_in_known_name`, noms connus seulement) : mot ENTIER de la longueur d'un nom connu (≥ 3 lettres), un seul chiffre, à son bord, ressemblant à la lettre remplacée (6/G, 5/S, 0/O-Q-D, 1/I-L, 2/Z, 8/B, 7/T, 4/A), reste identique au nom et pas lui-même un nom connu → rendu au nom. « GRA3 », « 3GRA » (plus longs) jamais touchés ; sans noms : inchangé (3–6). APRÈS : 11 px CRF 44 5 justes / 2 fausses → 7 justes / 0 fausse ; 11 px CRF 38, 13 px CRF 38 / 44 : 8/8 inchangés. `tests/test_edge_digit_known_name_p1_1370.py` (9 tests, échouent sans le correctif) ; sous-ensemble OCR / score / période / moteur local 1 504 passés.
- [x] **P1-1365 SIGLE CONNU LU AVEC UN CHIFFRE À LA PLACE D'UNE LETTRE (« G8A » pour « GRA ») : FAUX 2–8 À 75 % (RAPIDOCR)** (passage 513, reste noté au P1-1360) « 2G8AILT2md5:34 » (bandeau sans tiret « 2 GRA 1 LIL 2nd », 11 px CRF 44) → 2–8. `services/scoreboard_ocr.py::_repair_digit_in_known_name` (en tête de `parse_scoreboard_text`) : avec les noms connus seulement (alias + sigles de diffusion ≥ 3 lettres, `_pair_teams`), un chiffre ENTOURÉ de lettres, à l'intérieur d'un nom (jamais sa 1re ni sa dernière lettre), toutes les autres lettres identiques → rendu à la lettre du nom. « 2G8AILT2md5:34 » → aucun score ; « 3G8A1LIL2nd » 3–8 → 3–1 ; « GRA 3 L1L 2 » → 3–2 ; « L1LLE 4 GRA 2 » → 4–2 (sans noms : 1–4, inchangé). Score collé entre deux noms (« GRA3LIL2 ») intact. Sans noms : rien changé. `tests/test_digit_in_known_name_p1_1365.py` (12 tests). Sous-ensemble OCR / score / période / moteur local 1 665 passés ; 5 échecs ENVIRONNEMENTAUX identiques sans le correctif (Tesseract 5.3.4 local : `test_overlay_crop_keeps_clock_p1_810`, `test_secondary_score_labels_p1_567::test_real_tesseract_second_leg_banners`, `test_three_line_scoreboard_zone_p2_1285` ×3).
- [x] **P1-1360 « 2nd » MAL LU (« 2d », « 2md ») ET COLLÉ AU NOM : FAUX 2–2 À 69–71 % (ZONE DÉTECTÉE AUTOMATIQUEMENT)** (passage 512, banc du P1-1350 passé par `scan_local_video` + `sample_scoreboard_observations`) Bandeau sans tiret 11 px CRF 44, zone auto « top_left » de 16 px de haut : « 2GRA2d6:00 », « 2GRATUF2d5:47 » → 2–2 (vrai 2–1). `services/scoreboard_ocr.py::_GLUED_MISREAD_ORDINAL_RE` : chiffre 1–4 collé à une lettre puis à une ou deux minuscules (n, d, nd, md, rn, m, rd) juste devant un chrono → retiré (ni score, ni période affirmée). Score collé réel (« 3GRA1LIL2d5:25 » → 3–1) gardé. `tests/test_glued_misread_ordinal_p1_1360.py` (10 tests). Reste : « 2G8AILT2md5:34 » → 2–8 à 75 % (« GRA » lu « G8A ») : chiffre entre deux majuscules = lettre mal lue OU score collé (« GRA3LIL ») → non tranché sans les noms ; piste : avec les noms connus, mot à distance 1 d'un sigle (« G8A » ≈ « GRA ») → chiffre non retenu. Clair 13 px CRF 38 en zone auto : 8/8 justes.
- [x] **P1-1355 BANDEAU CLAIR « 2Q » À PETITES LETTRES (RAPIDOCR) : « GRA3:1LIL 205:20 » LU À 95–97 % MAIS IMAGE PERDUE (CHRONO À 3 CHIFFRES DE MINUTES)** (passage 512, banc du P1-1350) « 2Q » lu « 20 » et collé au chrono → « 205:20 », impossible. `services/scoreboard_ocr.py::_IMPOSSIBLE_MINUTES_RE` : chrono à trois chiffres de minutes (jamais derrière un chiffre / « : » / « . ») → les deux premiers chiffres séparés (ni période ni score affirmés : « 20 » peut être « 2Q » ou un chrono de possession), seulement si un score à tiret ou deux-points est lu ailleurs (« GRA 2 LIL 205:53 » ne devient jamais 2–20) ; chronos de 10 min (« Q1 10:00 », « 1Q10:00 ») intacts. Banc bandeau clair (4 configurations × 16 images) : 21 → 47 justes ; 11 px CRF 38 et 13 px CRF 38 : 2 → 16 et 8 → 16. Fausses : 2 → 3, toutes au 11 px CRF 44 (« 3 » lu « 2 » par le moteur à 87–90 %, 3 images de suite juste après le but) : le but 2–1 → 3–1 peut y être daté ~15 s trop tard (aucun but inventé ni perdu : la suite de scores ne redescend jamais). `tests/test_impossible_clock_minutes_p1_1355.py` (12 tests, 1 zone réelle `tests/data_rapid_banner/clear13px_crf38_2q_520_3_1.png`).
- [x] **P1-1350 RAPIDOCR (moteur en ligne) : BANDEAU À PETITES LETTRES (11–13 px) EN 360p CRF 38 / 44 : IMAGES PERDUES ET FAUX SCORES À 80–95 %** (passage 512, lacune notée aux passages 509 / 511) Banc recréé (PIL DejaVu Sans Mono Bold 11 et 13 px, 640×360, eau animée bruitée, H.264 CRF 38 / 44, 5 bandeaux : en ligne « GRA 3 - 1 LIL  Q2 5:20 », long en bas « GRANVILLE … LILLE  P2 », trois lignes, clair « GRA 3 : 1 LIL  2Q », sans tiret « 3 GRA  1 LIL  2nd » ; 2-1 → 3-1 à 30 s → 3-2 à 60 s ; `read_frame_observation` toutes les 5,5 s avec les noms du match ; 320 images ; script non versionné). AVANT : 212 justes, 11 FAUSSES (dont 8 à 80–95 % sur le bandeau sans tiret, une 3–36 à 86 %). Causes et correctifs (`services/scoreboard_ocr.py`) : (a) « GRA3-1LIL025:20 » (Q2 lu « 0 », collé au chrono) : ni chrono ni période, image perdue → `_GLUED_MISREAD_QN_RE` (0 / Q0 / QO + 2 à 4 collé à un chrono à une minute 0–8, jamais derrière un chiffre, un seul cas, sans vrai libellé de période, ET seulement si un score à tiret ou deux-points est lu ailleurs) ; (b) « GRA3 LIL2. 02.4:36 » → faux 3–36 : `_score_clean_text` retirait « 2. 02 » comme chrono à point → un chrono à deux-points présent : seuls les chronos à deux-points sont retirés ; (c) « GRA 2 : 1 LIL 20 5:59 » avec les noms connus : la paire au centre n'acceptait que le tiret (paire attendue 2–20) → « : » accepté (`_strip_label_between_known_teams`) ; (d) « 3GRAILIL2nd5:25 » (« 1 » lu « I », « 2nd » collé au nom) → faux 3–2 / 2–2 : `_GLUED_ORDINAL_PERIOD_RE` sépare l'ordinal collé à une lettre juste devant un chrono ou en fin de lecture (→ aucun score, jamais deviné). APRÈS : 225 justes, 3 fausses — toutes des chiffres mal lus par le moteur (« 3 » lu « 2 » à 87–90 %, 4 s après le but : « GRA2-1LIL025:26 », « GRA 2 :1:LIL20:5:25 »), lectures isolées plus basses que leurs voisines, écartées par la suite de scores qui ne redescend jamais (`autonomous_engine`). `tests/test_glued_misread_quarter_p1_1350.py` (34 tests, 3 zones réelles `tests/data_rapid_banner/*11px_crf44*.png`). Reste : sans tiret, « GRANVILLE31LILLEP25:20 » (tiret perdu, 13 px CRF 44 : 13 images sur 16 perdues) NON traité exprès (« 31 » = 3–1 ou 13–1 / 1–3 avec un chiffre perdu : rien deviné) ; bandeau clair 11–13 px : 8–12 images sur 16 sans lecture ; « 2Q » lu « 20 » laissé période inconnue (possible chrono de possession 20).
- [x] **P1-1345 BANDEAU À LOGOS EMPILÉS SOUS FORTE COMPRESSION (TESSERACT) : FAUX SCORE PRÉSENTÉ AU-DESSUS DU SEUIL DE RETENUE** (passage 511, banc recréé : PIL DejaVu Sans Mono Bold, « [carré rouge] score / [carré jaune] score / Q2 chrono » et variante ronds + chrono à droite, eau animée bruitée, 2-1 → 3-1 à 30 s → 3-2 à 60 s, 360p / 720p, CRF 34 / 40 / 44, lecture `read_frame_observation` toutes les 1,5 s avec les noms du match ; scripts non versionnés). RapidOCR : 0 fausse. Tesseract : 6 fausses dont DEUX au-dessus de 65 % : « TE \5 1 Q2 5:29 » → 5–1 à 75 % (360p CRF 44, vrai 3–1 ; lecture non propre, relectures sans logos « 3 1 2 5:29 » / « 2 1 ») et « — 2 il 4 Q2 5:56 » → 2–4 à 66 % (720p CRF 44, vrai 2–1 ; lecture « propre », jamais relue, relecture sans logos « 2 1 Q2 5:56 » à 95 %). `services/scoreboard_ocr.py::_logo_masked_read` : (a) `_period_digit_before_clock` : relecture qui perd le « Q » (« 3 1 2 5:29 ») lue « 3 1 Q2 5:29 » si la 1re lecture a lu la période 2 ET le même chrono ; (b) score propre à ≥ 65 % avec des bribes d'une ou deux lettres (`_logo_noise_tokens` : « il », « Hl », hors suffixes de période) → relu sans logos pour VÉRIFIER seulement ; (c) lecture (non propre, ou propre à bribes) à ≥ 65 % que TOUTES les relectures propres contredisent → texte gardé, confiance ramenée à 50 % (`_contradicted`) : jamais retenue seule, jamais substituée (règle P2-1300 : jamais un autre score). Lectures sous 65 % inchangées (test P2-1305 « rien n'est changé » intact). APRÈS : 0 lecture fausse au-dessus de 65 % sur le banc ; justes inchangées, aucune lecture juste ramenée sous le seuil ; 1 368 tests OCR / score verts. `tests/test_logo_contradicted_read_p1_1345.py` (8 tests, 2 zones réelles `tests/data_logo_banner/stk360_crf44_30s.png`, `stk720_crf44_3s.png`). Reste : fausses lectures SOUS 65 % (« @3 ia: a2 5:19 » → 3–2, « a2 » = Q2 non reconnu ; « 2 o Hl Q2 5:49 » → 2–0) : signalées « moins sûres » si relues, jamais retenues.
- [x] **P1-1342 COLONNE ÉQUIPE ÉCRITE AVEC LE CODE DE DIFFUSION À 3 LETTRES (« GRA », « LIL ») POUR UN MATCH SAISI « Granville – Lille »** (passage 510, suite P1-1341) Chaque ligne était refusée (P2-1311 ne lit que l'initiale des mots d'un nom complet ; sinon déclaration P2-1319). `analytics/app_bridge.py::team_acronym(..., prefix=True)` → `_team_prefix_side` : case en MAJUSCULES de exactement 3 lettres (sans point), égale au début d'un mot distinctif (≥ 4 lettres, hors `_GENERIC_TEAM_WORDS`) du nom d'UNE seule équipe et début d'aucun mot de l'autre, hors mots courants d'un fichier (`_PREFIX_STOP` : PER, TIR, EXC, PEN, CON, ARR, PAS…). Activé SEULEMENT dans les colonnes équipe (journal `_clean_row`, `team_sheet._side`, `box_score` ×2) ; noms de fichier, boutons de timeline, cases de type / joueuse inchangés (risque « TIR », « ROU »…). « Granville – Grasse » / « Lille – Lille Métropole » : toujours refusé (déclaration P2-1319). `tests/test_team_prefix_code_column_p1_1342.py` (5 tests) ; 2 562 tests import / analytics verts.
- [x] **P1-1341 SIGLE DE DIFFUSION À 3 LETTRES (« GRA », « LIL ») NON RECONNU POUR UN MATCH SAISI « Granville – Lille »** (passage 510, constaté au P1-1340) `_team_aliases` exige un début de nom d'au moins 4 lettres : les garde-fous des noms connus (P1-576, P2-1280, P1-1340) et le côté prouvé du bandeau (P2-577) ne servaient pas sur les bandeaux à sigles de 3 lettres. `services/scoreboard_ocr.py::broadcast_side_aliases` (alias + 3 premières lettres de chaque mot non générique de ≥ 4 lettres ; jamais un sigle commun aux deux équipes — « Granville / Grasse », « Lille / Lille Métropole » — ni un mot de bandeau courant `_BROADCAST_PREFIX_STOP` : PER, FIN, SET, TOT…, ni un libellé de statistique). Gardés dans un contexte à part `_KNOWN_PREFIXES`, lus SEULEMENT pour trouver la paire qui suit les noms (`_pair_teams` dans `_strip_label_between_known_teams` et `_period_pair_outside_noise`) et dans `analysis_diagnostics.scoreboard_sides` ; jamais pour décoller un score d'un nom (1er essai : « NICO » pour « Nicosie » décollé en « NIC » + 0, test P1-824 rouge → séparé) ni dans `coded_team_side` (comparaison de deux noms). `tests/test_broadcast_prefix_aliases_p1_1341.py` (4 tests) ; 1 291 tests OCR / diagnostics verts ; banc P1-1335 (zones réelles) vert aussi avec les seuls noms « Granville » / « Lille ».
- [x] **P1-1340 FAUSSE LECTURE « 7 GRA 3 LIL 1 2nd » → 7–3 (TESSERACT) : NOMS CONNUS IGNORÉS QUAND UNE PÉRIODE EST LUE** (passage 510, noté au P1-1335) `parse_scoreboard_text` n'appelait `_strip_label_between_known_teams` que sans période lue. Désormais, période lue (hors « Q1 » mal lu), la paire des noms connus est calculée SANS modifier la lecture (`period_pair`) ; si le score lu en diffère : aucun score, sauf exactement trois nombres propres dont le seul en trop est hors des noms (avant le premier nom ou après le score du second ; score au centre : n'importe où hors des noms) → `_period_pair_outside_noise`, paire retenue. « 7 GRA 3 LIL 1 2nd » → 3–1 ; « 4 GRA 3 LIL 1 Q2 5:09 » → 3–1 ; « CNM 4 TOL 2 GWP 3 Q2 » (statistique intercalée) : faux 4–2 → aucun score. Sans noms connus : inchangé. `tests/test_known_names_with_period_p1_1340.py` (4 tests, 2 échouent sans le correctif) ; 1 155 tests OCR / tableau verts. Constaté : un sigle de diffusion à 3 lettres (« GRA », « LIL ») n'est PAS un alias des noms saisis « Granville » / « Lille » (préfixe ≥ 4 lettres exigé) : les noms connus ne servent donc pas sur ces bandeaux en vrai (le banc P1-1335 passait « GRA » / « LIL » en noms) → P1-1341.
- [x] **P1-1335 BANC DU BANDEAU SOUS RAPIDOCR (moteur du site en ligne, `AQUAMETRIC_OCR_BACKEND=rapidocr` dans render.yaml)** (passage 509) Les sondes P2-1280 à P2-1310 n'avaient tourné que sous Tesseract. Banc recréé (PIL DejaVu Sans Mono Bold, fond semi-transparent sur eau animée bruitée, H.264 CRF 38, 720p + 360p, 9 bandeaux : en ligne, long en bas, sans tiret « 2nd », chrono de possession, clair à « : », deux et trois lignes, logos empilés, écusson en ligne ; 2-1 → 3-1 à 30 s → 3-2 à 60 s ; `scan_local_video` + `sample_scoreboard_observations` avec les noms du match ; RapidOCR 1.4.4 sous Python 3.12). AVANT : RapidOCR 119 justes sur 144, 0 fausse, TROIS bandeaux 360p jamais lus (0/8 : long en bas, possession, logos empilés) ; Tesseract 140 justes, 3 fausses. Causes et correctifs (`services/scoreboard_ocr.py`) : (a) zone d'une ligne de ~21 px de haut : le détecteur ne voit que « P25:35 » → `_small_band_upscaled` (zone < 32 px agrandie vers ~64 px, 960 px de large au plus) relue dans `_onnx_with_rescale`, la lecture AVEC score l'emporte, puis `_ocr_utility` (agrandie, « 2Q6:08 » est parfois relu « 206:08 » : sans ce choix le bandeau clair perdait 4 lectures sur 7) ; (b) « Q25:3505GRA3-1LIL » (chrono de possession collé au chrono) → `_CLOCK_GLUED_SHOT_RE` sépare les deux chiffres suivant les secondes (00 à 30) seulement si un nom puis un score à tiret suivent ; (c) bandeau à logos sans nom : la relecture P1-837 exigeait un mot de chaque équipe → permise sans aucun mot, échelle ×2 ajoutée (0,7 / 1,5 / 2,0 ; même chrono, même période, exactement deux nombres). APRÈS : RapidOCR 143/144, 0 fausse ; Tesseract inchangé (140, 3 fausses : « 7 GRA 3 LIL 1 2nd », « GRA 3. LIL 7 », « 4 1 » à 92 % sur logos empilés 360p — non traité). CRF 44 360p (6 bandeaux) : 0 → 14 justes sur 48, 0 fausse. `tests/test_rapidocr_banner_bench_p1_1335.py` (17 tests dont 3 sur vraies zones `tests/data_rapid_banner/*.png`, ignorés sans RapidOCR ; 13 échouent sans le correctif). Reste : sous RapidOCR en CRF 44 360p, bandeau en ligne / trois lignes / long en bas / clair encore 0–1 lecture sur 8 ; fausses lectures Tesseract ci-dessus.
- [x] **P2-1330 PAGE « CODER LE MATCH » : SIGLES GARDÉS VISIBLES ET EFFAÇABLES HORS IMPORT** (passage 508, priorité notée au passage 507) Les sigles gardés (P2-1320) n'étaient visibles que dans la pré-lecture d'un import. `match_stats_routes.coding_page` : `kept_acronyms` → bloc `#keptAcronymsCoding` (`templates/match_coding.html`, au-dessus du formulaire d'import) « LUC = notre équipe (Lille …) » / « GWP = adversaire (Granville) », un bouton « Oublier ce choix » par sigle → `POST /matches/{id}/codage/sigles/effacer` (`sigle` ; vide = tous ; sigle inconnu → 404 ; propriétaire seulement ; verrou `codage` ; ligne supprimée quand vide). Codage et imports déjà faits inchangés ; le sigle est redemandé au prochain import. `tests/test_kept_acronym_coding_page_p2_1330.py` (2 tests).
- [x] **P2-1325 BANDEAU D'IMPORT : SIGLES LUS AVEC UN CHOIX GARDÉ NON RAPPELÉS** (passage 507, suite P2-1320) Un choix gardé ancien et faux n'était visible que dans la pré-lecture (JS). `match_stats_routes._coding_import` : `kept_info` (`kept_acronyms` = sigles gardés non redits à cet import) ajouté aux 3 résumés `_remember_import` ; `stats_report` → `_kept_acronyms_html` `#keptAcronyms` « Sigle lu avec le choix gardé d’un import précédent : LUC = notre équipe (à changer dans la liste du sigle au prochain import si c’est faux). » Rien pour un sigle déclaré à cet import. Réponses JSON inchangées. `tests/test_kept_acronym_import_banner_p2_1325.py`.
- [x] **P2-1320 SIGLE DÉCLARÉ GARDÉ PAR MATCH POUR LES IMPORTS SUIVANTS** (passage 507, suite P2-1319 : « LUC = notre équipe » était à redire à chaque import). Nouvelle table `match_stat_models.MatchDeclaredAcronyms` (create_all, JSON `{'luc': 'A'}`, supprimée avec le match par `services/match_deletion` générique, ajoutée à la liste de nettoyage de `/stats/import/new` en échec). `match_stats_routes._merged_acronyms` (dans `_coding_import`, donc les 3 entrées) : gardés − « non précisé » (`analytics/app_bridge.cleared_acronyms`, « LUC= ») + déclarés à cet import (prioritaires) ; ligne seulement ajoutée à la session → écrite avec l'import réussi, jamais par un import refusé (400). NB : « ajouter » dont toutes les lignes sont refusées RÉUSSIT (codage gardé) et enregistre donc l'effacement choisi. Pré-lecture (`match_id` d'un match de l'utilisatrice) : sigles gardés appliqués + `sigles_gardes` `{"LUC": "A"}` (clé présente seulement si non vide, cf. piège P2-1319) ; `static/stats-swap-files.js` : liste présélectionnée « … ; choix gardé d'un import précédent », « non précisé » envoie alors « LUC= » (efface). Jamais repris pour un AUTRE match (mêmes équipes comprises). Vérifié dans Chromium (page de codage : liste LUC = notre équipe présélectionnée, aucune erreur JS). `tests/test_kept_declared_acronym_p2_1320.py` (4 tests).
- [x] **P2-1319 SIGLE DE CLUB DÉCLARÉ À L'IMPORT POUR UN MATCH SAISI AVEC DES NOMS COURTS (« LUC = Lille ? »)** (noté passage 505, FAIT passage 506) `analytics/app_bridge.py` : `parse_declared_acronyms` (« LUC=A », ValueError si mal formé / deux équipes), `with_declared_acronyms` range les sigles sous la clé `#sigle:luc` (`ACRONYM_KEY`, ignorée par `short_team_name` / `padded_team_name`), lue SEULEMENT par `team_acronym` (case en MAJUSCULES, 2 lettres permises si déclaré : une joueuse « Luc » n'est jamais une équipe) ; `import_questions(..., acronyms=True)` ajoute `'sigle'` (codes lus dans les refus P2-1311 / P2-1318, regex `_ACRONYM_REFUSALS`) — paramètre facultatif pour garder la forme de réponse attendue par les anciens tests. Routes : `sigles_fichiers: list[str]` sur `/matches/{id}/codage/import`, `/stats/import/new`, `/stats/import/preview` et `premium_create_match` (+ relais `_import_stats_with_new_match`) ; la pré-lecture renvoie `sigle_a_preciser` SEULEMENT s'il est non vide (tests d'égalité exacte du JSON). `static/stats-swap-files.js` (commun aux 3 formulaires) : une liste « Sigle « LUC » : non précisé / notre équipe / adversaire » par sigle demandé, pré-lecture refaite au choix (vérifié dans Chromium : 2 listes, ordre du fichier, choix gardé). Messages de refus : « ou déclarer à l'import l'équipe de ce sigle ». Test : `tests/test_declared_acronym_p2_1319.py` (7 tests, CSV « LUC / GWP » pour « Lille – Granville » refusé sans déclaration, importé 2 – 1 avec).
- [x] **P2-1318 REFUS DES COLONNES « LUC ; GWP » POUR UN MATCH SAISI AVEC DES NOMS COURTS : « FICHIER D'UNE SEULE ÉQUIPE » (FAUX) ET QUESTION D'ÉQUIPE POSÉE** (passage 505, constaté au P2-1317) `app_bridge` (refus « colonnes obligatoires absentes : equipe ») : exactement deux en-têtes en sigle (2–6 majuscules, « N° » retiré) → « colonnes « LUC » et « GWP » : une par équipe ? un sigle de club n'est lu que si le nom COMPLET du club est saisi… » ; la question d'équipe à l'import n'est plus posée (marqueur `TEAM_QUESTION_MARKERS` absent). Fichier d'une seule équipe inchangé. `tests/test_acronym_columns_refusal_p2_1318.py` (2 tests, 1 échoue sans le correctif).
- [x] **P2-1317 JOURNAL À UNE COLONNE PAR ÉQUIPE TITRÉE PAR LE SIGLE (« LUC ; GWP », « N° LUC ; N° GWP »)** (passage 505) Match saisi avec les noms complets : « colonnes obligatoires absentes : equipe ». `app_bridge._team_columns_header` : en-tête réduit à un seul mot lu par `acronym_sides` (P2-1316). Jamais pour « Lille – Granville ». `tests/test_acronym_team_columns_p2_1317.py` (2 tests, échouent sans le correctif). Constaté, non changé : le refus pour « Lille – Granville » dit « fichier d'une seule équipe » (message générique, à préciser).
- [x] **P2-1316 BLOCS DE FEUILLE DE TOTAUX TITRÉS PAR LE SIGLE (« LUC », « Statistiques GWP (bleus) », « L.U.C. ») ET FEUILLE PAR QUART « Buts LUC.csv »** (passage 505, sonde après P2-1315) Match saisi avec les noms complets : « colonne equipe absente » / feuille par quart non lue. `analytics/app_bridge.py::acronym_sides(raw, aliases)` (sigles en majuscules lus par `team_acronym`) branché dans `box_score._title_words_team` (titre réduit à un seul mot après les mots de remplissage) et `quarter_columns` (`_stat` retire le sigle, `sides_in` l'ajoute). Jamais pour « Lille – Granville » ni « Buts luc.csv ». `tests/test_acronym_block_title_p2_1316.py` (3 tests, 2 échouent sans le correctif).
- [x] **P2-1315 SIGLE SEUL DU CLUB DANS UN NOM DE FICHIER (« LUC.csv »), UN BOUTON DE TIMELINE (« LUC Shot »), LA CASE DE TYPE (« LUC Tir ») OU LA CASE JOUEUSE (« LUC #7 », « GWP 4 »)** (passage 505, reste noté au P2-1311) Pour un match saisi avec les noms COMPLETS, ces fichiers / boutons étaient refusés alors que la même colonne équipe était lue. `analytics/app_bridge.py` : `upper_words(raw)` (mots entièrement en MAJUSCULES de la case d'origine, avant passage en minuscules) ; `split_team_words(…, upper=…)` lit un de ces mots par `team_acronym` (boutons `timeline_xml._split_team_button`, case de type `_team_in_type`, case joueuse `team_in_player`) ; `team_side` + `team_acronym` (« LUC #7 », « GWP 4 ») ; `team_from_name` (« LUC.csv ») ; `team_and_period_in_name` (« LUC Q1.csv », « Stats GWP 20-12-2026.csv », box score `_name_team`) — seulement si le mot est en majuscules dans le nom du fichier. Jamais : « Luc Shot » / « luc.csv » (prénom ?), match saisi « Lille – Granville », sigle d'aucune équipe. `tests/test_acronym_file_name_button_p2_1315.py` (6 tests). Non traité : sigle proposé à confirmer à l'import pour un match saisi avec nom court.
- [x] **P2-1310 « Y2 » LU POUR « Q2 » DEVANT LE CHRONO : PÉRIODE INCONNUE, SCORE NON PROPRE** (passage 504, reste noté au P2-1305 : « 3-1 Y2 5:09 » → période None, nombres [3, 1, 2], score non propre donc relectures / retenue compromises). `services/scoreboard_ocr.py::_MISREAD_QN_RE` : préfixe « Y » ajouté (comme 0 / O / Q0 / QO ; Q2 à Q4 seulement, juste devant le chrono, sans vrai libellé de période ailleurs, un seul candidat, jamais au bout d’un mot : « TROY2 5:09 » inchangé). `tests/test_misread_y_period_p2_1310.py` (3 tests, 2 échouent sans le correctif) ; 1 305 tests OCR / chrono / période verts.
- [x] **P2-1311 COLONNE ÉQUIPE ÉCRITE AVEC LE SIGLE SEUL DU CLUB (« LUC », « GWP », « CNM »)** (passage 504, noté aux passages 501–503) Pour un match saisi avec le nom COMPLET (« Lille Université Club – Granville Water Polo »), chaque ligne « LUC » / « GWP » était refusée. `analytics/app_bridge.py::team_acronym` : case en MAJUSCULES de 3 à 6 lettres (« L.U.C. », « L. U. C. » acceptés ; « Luc », « L U C » non), égale aux initiales des mots du nom complet d’UNE seule équipe (≥ 3 mots, mots de liaison sautés : « Cercle des Nageurs de Marseille » = CNM, « Pays d’Aix Natation » = PAN), jamais un mot du nom de l’autre équipe. Branchée seulement sur les colonnes équipe : journal d’événements (`_clean_row`), box score (`box_score.py`, deux chemins), tableau d’équipes (`team_sheet._side`) — PAS sur `short_team_name` (utilisé pour reconnaître des lignes d’équipe parmi des noms de joueuses : « LUC » / « Luc » serait pris pour une équipe). Match saisi « Lille – Granville » : toujours refusé (aucun nom complet), et le refus dit désormais « si c’est le sigle d’un club, saisir pour le match son nom complet… » (`unknown_team_hint`, cases en majuscules de 2 à 6 lettres ; message d’origine inchangé sinon). `tests/test_team_acronym_column_p2_1311.py` (18 tests). Non traité : sigle proposé comme choix à confirmer à l’import (question `import_questions`) ; sigle dans un NOM DE FICHIER ou un bouton de timeline.
- [x] **P2-1305 BANDEAU EN LIGNE À ÉCUSSON (suite P2-1300) : LECTURES FAUSSES 1–7, 3–20, 2–10, 3–10** (passage 503, sonde recréée : PIL DejaVu Sans Mono Bold, bandeau semi-transparent « [écusson rouge à bande blanche] 2 - 1 [rond jaune/vert] Q2 6:00 » sur eau animée bruitée, 2-1 → 3-1 à 30 s → 3-2 à 60 s, 7 vidéos 360p / 540p / 720p, CRF 34–42, + variante écusson sans bande ; lecture `scan_local_video` + `sample_scoreboard_observations(max_samples=24)`). AVANT : 4 lectures FAUSSES sur 56 (1–7 à 60 %, 3–20, 2–10 à 61 %, 3–10 à 82 %). Causes et correctifs (`services/scoreboard_ocr.py`) : (a) `_logo_masked` : le liseré bleuté laissé par la compression autour des chiffres blancs, regroupé par la dilatation, formait une tache ÉPARSE dont l'enveloppe convexe effaçait le haut du chrono (« 4:31 » relu « 4:21 », relecture écartée → faux 3–20 gardé) → tache de densité < 35 % de son enveloppe (`_LOGO_SOLIDITY`) : seuls ses pixels colorés sont effacés, sans marge. (b) « CE - 1@ 02 6:00 7 » (écusson lu « CE », bruit après le chrono) → 1–7 : la règle « jamais un autre score » gardait le faux ; exception unique : 1re lecture aux nombres DE PART ET D'AUTRE du chrono (`_score_sides_of_clock` == (1, 1), « 02 » devant le chrono retiré) et au moins deux relectures sans logos, toutes d'accord, aux deux nombres AVANT le chrono ; un vrai bandeau « 3 Q2 6:00 1 » garde sa lecture. (c) rond collé lu « 0 » sur un score PROPRE (« 2-10 Q2 5:35 ») : jamais relu → score propre à deux chiffres (10–19) relu sans logos, corrigé seulement si au moins deux relectures, toutes d'accord, retirent le chiffre collé (`_logo_glued`). APRÈS : 2 lectures fausses sur 56 (2–10 à 54 %, 3–10 à 82 % : relectures en désaccord « Pal 1 OO » lu 1–0, ou chrono relu « 5:69 » → rien changé, voulu) ; 720p CRF 38 8/8 (avant 6/8) ; écusson sans bande 720p : 7/8 + 1 sans score (avant 8/8 : relecture sans logos « 3 - 4 » en désaccord → rien retenu, pas de faux). `tests/test_crest_banner_p2_1305.py` (8 tests, 5 échouent sans le correctif ; 2 zones réelles `tests/data_logo_banner/row720_crest_*.png`). Reste : « Y2 » pour Q2 devant le chrono non reconnu (« 3-1 Y2 5:09 », non propre) ; un seul des deux nombres peut perdre son chiffre collé (un vrai 12–10 n’est jamais relu 2–1).
- [x] **P2-1300 BANDEAU À LOGOS D'ÉQUIPE (SANS NOM TEXTE) : LOGO LU COMME UN CARACTÈRE, AUCUN SCORE** (passage 502, sonde : PIL + DejaVu Sans Mono Bold, bandeau semi-transparent sur eau animée bruitée, H.264 CRF 34–42, 720p / 360p, 4 vidéos, lecture `scan_local_video` + `sample_scoreboard_observations(max_samples=24)` avec les noms du match). Bandeau empilé « [carré rouge] 2 / [carré jaune] 1 / Q2 6:00 » : lu « m2 mi Q2 6:00 », « | Bl Q2 6:00 » → 0 score tant que le score de l'équipe B était à 1 (5 lectures sur 8 sans score) ; bandeau en ligne « [écusson rouge à bande blanche] 2 - 1 [rond jaune/vert] Q2 6:00 » : « ‘12 - 1002 6:00 », « W3-2002 4:56 » → 0 à 2 scores sur 8 (et un 12–1 à 47 %, sous le seuil de retenue). `services/scoreboard_ocr.py` : `ocr_image` → `_ocr_image_plain` (inchangé) + `_logo_masked_read` : seulement si la lecture a un chrono ou une période mais pas de score propre (ou ≥ 20 buts) ET que `_logo_masked` trouve des taches de couleur saturée de la taille d'un logo (bandes de teinte de 30° se chevauchant de 15°, morceaux proches regroupés pour l'écusson coupé par sa bande blanche, enveloppe convexe remplie de la couleur médiane du bandeau ; surface > 50 % de la largeur ou > 40 % de l'aire — eau, fond coloré — jamais effacée). Relecture (chaîne complète + deux seuillages) retenue seulement si : score PROPRE sous 20 buts, même chrono que la 1re lecture, toutes les relectures propres d'accord, et — si la 1re lecture avait un score — le même score ou ce score sans le chiffre parasite du logo (12–1 → 2–1) ; jamais un autre score (« 3–2 » relu « 2–2 » refusé : cas réel de la sonde, d'où cette règle). Après : empilé 720p / 360p 8/8 justes ; en ligne 720p 3/8 (avant 0), 360p 5/8 (avant 2) ; AUCUNE lecture fausse ajoutée. `tests/test_logo_scoreboard_p2_1300.py` (9 tests ; 4 zones réelles découpées par le moteur dans `tests/data_logo_banner/*.png`, les 4 échouent sans le correctif). Reste : bandeau en ligne 720p encore lu « P2 - 1002 » sur 5 images sur 8 (écusson lu avant le masque : la 1re lecture n'a pas de chrono propre « Q2 » mais la relecture n'est pas propre non plus) — piste : relire sans logos même quand la 1re lecture a un score propre MAIS qu'un logo touche un nombre.
- [x] **P2-1295 FEUILLE DE TOTAUX PAR JOUEUSE (BOX SCORE) / JOURNAL NOMMÉ « LILLE_UC.csv », « Granville WP.csv » : « COLONNE EQUIPE ABSENTE »** (passage 501, sonde box score avec sigles de club pour un match « Lille – Granville » : colonne équipe « LILLE UC » / « LILLE U.C. », titres de bloc « LILLE UC », « Statistiques LILLE U.C. », « LILLE UC (blancs) », « GRANVILLE WP - bonnets bleus », ligne de bascule, tableaux côte à côte, onglet « m.xlsx › LILLE UC », lignes « Total LILLE UC » comparées aux lignes lues : TOUT juste). Seul défaut : l'équipe tirée du NOM DE FICHIER exigeait le nom exact (P2-53) → « LILLE_UC.csv », « Granville WP.csv », « Lille Universite Club - stats.csv » refusés alors que les mêmes mots en titre ou en colonne étaient lus. `analytics/app_bridge.py::padded_team_name` (nom saisi + mots génériques de club seulement, via `short_team_name` + contrôle que le nom saisi entier est dans le nom du fichier) branché dans `team_from_name` (journaux / feuilles d'événements, `roster_sheet`) et `team_and_period_in_name` (box score `_name_team`, « Granville WP Q1.csv » = B, Q1 ; un quart seul n'est toujours pas pris pour les totaux, P1-919). Jamais : nom plus court (« Nice.csv » pour « CN Nice », P2-53 intact), numéro en plus (« Granville_2.csv »), deux équipes dans le nom, « LILLE_UC.csv » pour « Lille – Lille Métropole » (garde-fou P2-1267). Même sonde, feuille par quart SANS statistique dans le tableau (P0-969, « Bonnet ; Nom ; Q1 … Q4 », statistique dite par le nom) : « Buts Granville WP.csv », « buts_LILLE_UC.csv », « CN Granville exclusions.csv » non lus (statistique cherchée dans « buts wp ») → `analytics/quarter_columns.py::_stat` retire avec le nom de l'équipe les mots de club qui lui sont collés (sauf si ce nom est contenu dans celui de l'autre équipe) ; `convert.sides_in` lit le nom le plus long d'abord (« Buts Lille Metropole.csv » pour « Lille – Lille Métropole » = B ; avant A et B, aucune équipe). « Buts Granville 2.csv » toujours refusé. `tests/test_club_acronym_file_name_p2_1295.py` (5 tests dont un parcours `/codage/import` → `#boxScoreSummary` « 3 joueuses, buts 3 – 1 » ; échouent sans le correctif).
- [x] **P2-1290 CHRONO LU FAUX DE QUELQUES SECONDES SOUS FORTE COMPRESSION (« 5:05 » pour 5:09) REPRIS TEL QUEL POUR DATER UN ÉVÉNEMENT** (passage 500, constaté aux passages 498–499 : CRF 44–45 en 360p, confiance 75–88 %). `analytics/scoreboard_clock.clock_at` prenait une lecture à ±0,5 s de l'instant telle quelle (chemin « exact »), même impossible face à ses voisines → temps de jeu « (tableau) » faux de 4 s dans la chronologie du rapport (`analysis_result_clean_v2._add_board_clock`) et pour les timelines datées par la seule vidéo (`app_bridge`). `usable_readings` → `_drop_isolated_misreads` : une lecture est écartée seulement si ses deux voisines (même période, à moins de 16 s l'une de l'autre) sont compatibles entre elles ET qu'elle est physiquement impossible face à l'une d'elles (chrono qui remonte de plus de 1,5 s, ou descend plus vite que la vidéo) ; jamais corrigée : l'instant est daté par les voisines cohérentes, ou reste « à vérifier ». Arrêts / relances, changements de période, voisines éloignées, deux lectures fausses de suite : rien n'est écarté (jugement sur la liste d'origine, sans effet domino). Déjà protégés (vérifié) : morceaux non filmés `_unfilmed_gap` / `period_end_gaps` (corroboration par les voisines). `tests/test_isolated_clock_misread_p2_1290.py` (4 tests, le 1er échoue sans le correctif).
- [x] **P2-1285 BANDEAU SUR TROIS LIGNES (« GRA 3 » / « LIL 1 » / « Q2 5:22 ») PLUS HAUT QUE LES ZONES DE RECHERCHE : 0 LECTURE DU SCORE** (passage 499, sonde bandeaux réalistes sur deux / trois lignes : PIL DejaVu Sans Mono Bold, fond semi-transparent sur eau animée bruitée, H.264 CRF 34–44, 720p et 360p ; 10 vidéos, lecture par `scan_local_video` + `sample_scoreboard_observations` avec les noms du match). Deux lignes (score empilé + Q2/chrono à droite, « GRA 3 - 1 LIL » / « Q2 2:09 », bandeau clair empilé) : 8/8 justes, aucune fausse. Trois lignes (équipe + score par ligne, période + chrono dessous, bloc de 150 px en 720p = 21 % de la hauteur) : les zones `_SCOREBOARD_REGIONS` font 20 % → ligne du chrono coupée, aucune zone ne la contenait (P1-551 ne cherchait qu'une zone existante plus grande) → 360p : 0 lecture ; 720p : 2 lectures de bruit (4–4, 2–5 à 21–29 %). `services/vision_baseline.py::_taller_zone` : zone du haut / du bas coupée sans zone contenante → agrandie vers le centre jusqu'à 32 % (`_TALLER_ZONE_H`), gardée seulement si l'incrustation n'y est plus coupée. Après : 8/8 justes pour les 5 variantes trois lignes (haut gauche 720p / 360p, bas gauche, haut droite, noms longs « GRANVILLE 3 » / « 2nd ») ; chronos illisibles (« 5:89 », « 6:86 ») toujours refusés. Bout en bout multi-fichiers à résolutions différentes (Q2a 720p 45,4 s + Q2b 360p 45 s, bandeau trois lignes) : « Dernier score relu : 3–2 à 90,2 s », buts candidats 2-1 → 3-1 (fichier 1 · 00:30) et 3-1 → 3-2 (fichier 2 · 00:14), vrais 30 s et 60 s ; buts déjà au score à la 1re lecture signalés. `tests/test_three_line_scoreboard_zone_p2_1285.py` (6 tests, 2 échouent sans le correctif). Constaté, non changé : CRF 44 en 360p → un chrono faux de 4 s (« 5:05 » pour 5:09, 88 %), même classe que le passage 498 ; libellé « ▶ 00:40 » pour un lien à 40,96 s (arrondi par défaut voulu, P3-377).
- [x] **P2-1280 SONDE BANDEAU RÉALISTE (police à chasse fixe DejaVu Sans Mono, fond semi-transparent sur une eau animée et bruitée, H.264 CRF 30–45, 360p à 720p)** (passage 498) Banc : `scan_local_video` + `sample_scoreboard_observations` avec les noms du match (7 vidéos : bandeau en haut « GRA 3 - 1 LIL Q2 2:09 », en bas « GRANVILLE 3 - 1 LILLE P2 », « GRA 3 LIL 1 2nd », chrono de possession « Q2 2:09 05 GRA 3-1 LIL », bandeau clair « GRA 3 : 1 LIL 2Q ») puis rapport réel de bout en bout (TestClient). Bandeaux sombres : AUCUNE lecture fausse. Défauts corrigés : (a) score AU CENTRE entre les deux noms connus suivi d'un nombre parasite (« GRA 3 - 1 LIL 02 2:09 », « … LIL 28 2:09 ») : `_strip_label_between_known_teams` prenait le nombre après le second nom pour son score (paire attendue 3–2 / 3–28) et refusait le vrai 3–1, lu sans les noms → exactement deux nombres (tiret facultatif) entre les deux noms = paire attendue (ordre du bandeau). (b) « Q2 » lu « 02 » / « O2 » / « QO2 » juste devant le chrono : période inconnue (« 01 » était déjà lu Q1) → `_MISREAD_QN_RE` (Q2 à Q4, préfixes 0 / O / Q0 / QO seulement, jamais après « SERIE », jamais si un vrai libellé existe ; un caractère parasite devant le chrono « (2:09 » toléré) ; substitution simple, pas le chemin strict du Q1. `tests/test_centre_score_misread_period_p2_1280.py` (3 tests). (c) Rapport du bandeau clair : « Lectures plus récentes, moins sûres : 33–2 relu 4 fois » citait l'erreur de lecture mais jamais le 3–1 relu 4 fois (le but candidat confirmé 2–1 → 3–1) → `analysis_diagnostics.later_uncertain_scores` (tous les scores < 65 % relus ≥ 2 fois, avec première et dernière lecture) ; `#laterUncertainScore` les cite dans l'ordre de la vidéo quand il y en a plusieurs (« 3–1 relu 4 fois, de 32,0 s à 57,7 s ; 33–2 relu 4 fois, de 64,1 s à 86,5 s. Non retenus comme score… ») ; phrase d'origine inchangée pour un seul ; clé `later_uncertain_score` inchangée. `tests/test_all_later_uncertain_scores_p2_1280.py` (2 tests).
- [x] **P2-1281 BANDEAU CLAIR À SÉPARATEUR « : » (« GRA 3 : 2 LIL ») SOUS H.264 : SCORE À 33 BUTS LU, BON SCORE JAMAIS RELU** (passage 498, même sonde) Tesseract lisait « GRA 33:2LIL 2Q 1:44 » (deux-points pris pour un 3, texte sombre sur fond clair) ; un chrono étant lu, `ocr_image` ne tentait aucun autre prétraitement alors que le seuillage d'Otsu lisait « GRA 3: 2 LIL 2Q 1:44 » (65–77 %). `services/scoreboard_ocr.py::_retry_variants` : seulement quand la 1re lecture (chrono ou période) donne un score d'au moins 20 buts (`_DOUBTFUL_SCORE`, aucun coût sinon), les deux prétraitements suivants sont lus ; une lecture sous 20 buts, avec chrono ou période, au score propre OU d'une confiance au moins égale, la remplace ; sinon lecture d'origine gardée (un vrai 21–2 reste 21–2). Banc bandeau clair : 4 lectures fausses sur 8 → 1 (« 2–2 » à 52 %, sous le seuil de retenue) ; bandeaux sombres inchangés (0 fausse). `tests/test_doubtful_score_reread_p2_1281.py` (3 tests, 2 échouent sans le correctif). Banc à recréer : PIL + DejaVuSansMono-Bold, rectangle (235,235,235,200), texte (20,20,20), 640×360 CRF 42.
- [x] **P2-1270 TIMELINE XML / CSV : BOUTONS ET CASES « LILLE UC Shot », « Granville 4 », « LILLE UC #7 » REFUSÉS OU MAL COUPÉS** (passage 497, sonde d'import timeline Sportscode / Nacsport pour un match saisi « Lille – Granville ») (a) Bouton « <club avec sigle> <action> » : `_split_team_button` ne lisait que le nom EXACT → « LILLE UC Shot » coupé en « lille » + type « uc shot » (action refusée), « Granville WP Shot » en type « wp shot ». Nouvelle lecture commune `analytics/app_bridge.py::split_team_words` (nom exact, A / B, ou `short_team_name` P2-1267 ; un nom lu en entier l'emporte sur son seul début / sa seule fin : « Lille Metropole Shot » pour « Lille – Lille Metropole » = B, avant refusé) utilisée aussi par `_team_in_type` (CSV sans colonne équipe, « LILLE UC Tir » dans la case de type, P2-367). (b) Type donné par un groupe, aucun groupe équipe ni joueuse, boutons = joueuse d'une équipe (« LILLE UC #7 », « Granville 4 », « 7 - Lille ») : action refusée « équipe … ni A / B » → `app_bridge.team_in_player` remplit équipe ET bonnet (bonnet nu après le nom lu seulement si le nom est une équipe du match ; un bouton qui est déjà un nom d'équipe entier, « Nice 2 », reste l'équipe). (c) Même lecture pour un CSV SANS colonne équipe dont la case joueuse porte l'équipe (« LILLE UC #7 ») : avant « colonnes obligatoires absentes : equipe » ; au moins la moitié des cases doivent se lire ainsi (comme P2-367 bis). (d) « Lille - Dupont (9) » (équipe + nom + bonnet) : équipe, bonnet et nom (nom en note pour une timeline, comme P2-136). (e) Action sans équipe : « equipe doit être A ou B » → « équipe absente : ni colonne équipe remplie, ni nom d'une des deux équipes du match reconnu dans la case de type ou de joueuse… ». Jamais deviné : « Paris 3 », « Natation Shot », « Lille UC » pour « Lille – Lille Métropole » restent refusés. Non traité : libellés de timeline SANS groupe (« Q1 », « 7:30 », « Goal » : restent des notes, refus « Period / Clock » explicite). `tests/test_xml_team_button_club_acronym_p2_1270.py` (8 tests ; échouent sans le correctif).
- [x] **P2-1272 ÉQUIPE RÉPÉTÉE DANS LA CASE JOUEUSE (« LILLE UC #7 », « Granville 4 ») AVEC UNE COLONNE ÉQUIPE** (passage 497, même sonde) Nom « LILLE UC » donné à la joueuse 7, joueuse « Granville 4 » distincte du bonnet 4 (tableau des joueuses dédoublé), « Lille 5 » sur une ligne Granville attribuée à Granville. `app_bridge._file_rows` (avec `team_in_player`) : même équipe → bonnet (et nom « Lille - Dupont (9) ») ; équipe CONTRAIRE → action gardée, joueuse non attribuée, note « joueuse « Lille 5 » d'une autre équipe que la colonne équipe : non attribuée ». Même lecture pour la passeuse (« Lille 3 » → 3 ; équipe adverse → non attribuée, dit) et la gardienne (« Granville #1 » face à un tir de Lille → 1 ; équipe inattendue : case laissée telle quelle, lecture d'avant). `tests/test_team_repeated_in_player_cell_p2_1272.py` (3 tests).
- [x] **P3-1271 EN-TÊTE « Crono » / « Cronómetro » NON LU** (passage 497, même sonde, timeline espagnole « Periodo / Crono / Equipo / Jugadora / Resultado ») : refus « colonnes obligatoires absentes : chrono ». `HEADER_SYNONYMS` : crono, cronometro, crono_partido, crono_partita → chrono (comme « Chrono » / « Chronomètre »). « Tiempo » / « Tempo » seuls restent ambigus. `tests/test_crono_header_p3_1271.py`.
- [x] **P2-1267 NOM D'ÉQUIPE DU FICHIER AVEC SIGLE DE CLUB (« LILLE UC », « Lille Université Club », « Lille U.C. ») : LIGNES REFUSÉES** (passage 496, sonde d'import CSV) Pour un match saisi « Lille – Granville », « GRANVILLE WP » était lu mais chaque ligne « LILLE UC » refusée (« ni A / B ni le nom exact ») : import déséquilibré (0–1 au lieu de 3–1). `analytics/app_bridge.py` : `_GENERIC_TEAM_WORDS` + uc, universite, universitaire, university, univ, etudiant(s), asptt, es, ec, cs, ca, sa, ss, ssd, asd ; `_team_words` (sigles à points recollés « C.N. » → cn, apostrophe = séparation : « PAYS D AIX » = « Pays d'Aix Natation ») ; même nom à la ponctuation près = lu ; NOUVEAU garde-fou dans `short_team_name` : si les mots distinctifs de la case sont aussi dans le nom de l'AUTRE équipe (« Lille UC » pour « Lille – Lille Métropole ») → refusé (avant : lu A dès que le reste était générique). Non traité (jamais deviné) : sigle seul (« LUC », « GWP »), ordre inversé (« Marseille CN »). `tests/test_club_acronym_team_name_p2_1267.py` (15 tests, 6 échouent sans le correctif).
- [x] **P3-1268 LIEN « CODER À LA MAIN » : « Lille #MARTIN Léa tir_rate »** (passage 496, même sonde) `match_stats_routes.py::_recode_player` : « # » seulement devant un numéro de bonnet ; type et issue sans « _ » (« tir rate », « hors cadre »). `tests/test_recode_label_player_name_p3_1268.py`.
- [x] **P3-1269 « PÉRIODES RÉGLEMENTAIRES SANS ÉVÉNEMENT CODÉ : 2 » LU COMME UN NOMBRE** (passage 496, même sonde : une seule période, la P2, sans action) `analytics/report.py` (`#periodesNonCodees`) : « P2 », « P3, P4 ». Assertion de `tests/test_analytics_coding_summary.py` mise à jour à l'identique (« P3, P4 — … »).
- [x] **P2-1266 BUTS ENTRE Q1 ET Q3 (Q2 ABSENTE) : « FIN DE Q1 OU DÉBUT DE Q3 » SEULEMENT** (passage 495, même sonde après P2-1265) Le libellé P2-1259 oubliait la période entière sautée, où ces buts ont le plus probablement été marqués. `services/analysis_diagnostics.py::goals_reconciliation` : « … fin de Q1, Q2 (absente de la vidéo) ou début de Q3) » (« Q2 et Q3 (absentes…) » si deux périodes sautées) ; périodes consécutives inchangées. `tests/test_goals_range_skipped_period_p2_1266.py` (2 tests).
- [x] **P2-1265 SCORE COLLÉ AU NOM DE L'ÉQUIPE (« GRAS — 4 LIL ») : AUCUN SCORE LU** (passage 495, sonde de bout en bout Q1.mp4 + Q3.mp4, bandeau « GRA 5 - 4 LIL Q3 8:00 » dessiné par OpenCV) Tesseract collait le score au nom et lisait le 5 comme un S (« GRAS — 4 LIL », « GRA6—-—S LIL ») : toute la Q3 sans score retenu, seule une lecture < 65 % « 9–4 » signalée. `services/scoreboard_ocr.py::_unglue_known_team_digits` (appelé en tête de `parse_scoreboard_text`) : avec les noms CONNUS du match seulement (`known_team_names`), un mot = nom connu (≥ 3 lettres, mot entier non connu) + 1–2 caractères chiffres (ou S/O/I/Z/B → 5/0/1/2/8), éventuellement tiret + second nombre, est décollé ; symétrique devant le nom (« 4LIL », « SLIL »). Mot contenant « : » jamais touché ; « LILLE » inchangé. `tests/test_glued_team_score_p2_1265.py` (2 tests) ; 57 fichiers de tests OCR verts (892 tests).
- [x] **P2-1262 DÉBUT DE PÉRIODE SIGNALÉ À TORT AVEC LA DURÉE 8 MIN ENREGISTRÉE PAR DÉFAUT** (passage 495) Lacune du P2-1261 : la page de codage enregistre `period_s` = 480 dès la 1re sauvegarde (sélecteur à 8 min) → un match à 4 × 7 min voyait « début de Q2 … au moins 60 s absentes » à tort. `services/analysis_product.py::_explicit_period_s(db, match, observations)` : une ligne 480 s SANS prolongation n'est retenue que si `services/autonomous_engine.py::period_length_evidenced` la confirme (deux lectures consécutives cohérentes d'une même période, toutes deux > 7:00) ; sinon None (début non signalé, fin toujours signalée). Toute autre durée (7, 6 min…) ou une ligne avec prolongation reste prise telle quelle. Choix : pas de colonne « réglé par l'utilisateur » (create_all n'ajoute pas de colonne ; migration évitée). `tests/test_default_period_length_p2_1262.py` (4 tests).
- [x] **P2-1263 NOUVELLE ANALYSE VIDÉO / LIEN SANS FICHIER DE STATS : DURÉE DE PÉRIODE ET LONGUEUR DU TERRAIN IGNORÉES** (passage 495, sonde de bout en bout Q2.mp4 + Q1.mp4 réglés à 7 min) `premium_create_match` ne validait / n'enregistrait `duree_periode` / `longueur_terrain` qu'avec des fichiers de stats : un match 4 × 7 min importé en vidéo seule était codé (page de codage à 8 min) et analysé en 4 × 8, et le début de période absent (P2-1261) jamais signalé. Validés dans tous les cas (400 avant toute copie si invalides), enregistrés après création du match quand il n'y a pas de fichier de stats (sinon l'import le fait déjà). « 8 min (seniors) » = valeur vide → aucune ligne (défaut). Sonde : « fin de Q1 et début de Q2 : … (période réglée à 7:00), au moins 511 s » (391 + 420 − 298 − 2, juste). `tests/test_new_match_period_setting_video_p2_1263.py` (4 tests, 3 échouent sans le correctif). Le sélecteur reste dans le volet « Fichier(s) de statistiques » : son résumé dit désormais « Durée des périodes et longueur du terrain (comptent aussi pour une vidéo ou un lien seuls) … ».
- [x] **P2-1264 « MORCEAU ABSENT À L'INTÉRIEUR DES PÉRIODES FILMÉES » POUR UNE FIN / UN DÉBUT DE PÉRIODE** (passage 495, même sonde) Message du rapport faux pour les morceaux P2-1260 / P2-1261. `services/analysis_diagnostics.py` : « aux changements de période » (tous en fin / début), « à l’intérieur des périodes filmées ou à leurs changements » (mélange), inchangé sinon. `tests/test_unfilmed_gap_where_p2_1264.py` (3 tests).
- [x] **P2-1261 DÉBUT DE PÉRIODE ABSENT DE LA VIDÉO** (passage 494) Suite de P2-1260 : `services/autonomous_engine.py::period_end_gaps(…, period_s=None)` : première lecture de Qp+1 (Q2 à Q4 seulement ; prolongation exclue) à c' < durée réglée, corroborée par la suivante qui DÉCOMPTE → au moins (L − c') − vidéo écoulée de jeu manque ; si la fin de Qp manque aussi, UN morceau `period_junction` (c + L − c' − vidéo écoulée). Durée lue par `services/analysis_product.py::_explicit_period_s` (ligne `MatchStatSettings` existante, jamais le défaut) et passée à `analysis_diagnostics(period_s=…)`. Libellés « début de Q2 : premier chrono lu 6:00 à 32,0 s de la vidéo (période réglée à 8:00), au moins 118 s… » et « fin de Q1 et début de Q2 : … (période réglée à 7:00), au moins 508 s… » (le critère noté au passage 493 disait 448 s : erreur de calcul, 390 + 120 − 2 = 508). Texte d'en-tête de `#unfilmedGaps` complété. Limite connue : la page de codage enregistre `period_s` dès la 1re sauvegarde (sélecteur à 8 min par défaut) → un match à 4 × 7 min codé sans changer ce sélecteur verrait un début de période signalé à tort ; le libellé affiche donc la durée réglée utilisée. `tests/test_period_start_gap_p2_1261.py` (5 tests).
- [x] **P2-1256 VIDÉO LISIBLE AU DÉBUT MAIS DONT LA FIN MANQUE : ACCEPTÉE À L'IMPORT** (passage 493) Un MP4 à index en tête (« faststart ») dont l'envoi / le téléchargement / l'export s'est arrêté à mi-chemin s'ouvre et ses 12 premières images se lisent : `refused_at_import` l'acceptait, l'analyse ne couvrait qu'une partie du match présenté comme entier. `services/video_readable.py::truncated_extent` (ffmpeg : une image décodée au début ET aucune à 90 % de la durée annoncée de la PISTE VIDÉO — pas du conteneur, un son plus long ne déclenche rien ; recherche dichotomique de la partie lisible ; tout doute — pas de ffmpeg, erreur, délai, durée < 5 s — → accepté) branché dans `refused_at_import` (donc création, `/video/attach`, `/video/append`, `/video/replace`). Motif par fichier : `refusal_reason` + `premium_ingest_routes._refusal_list` (lu AVANT d'effacer les copies) → « Fichier vidéo illisible (« match.mp4 » : fichier incomplet : seul le début est lisible, environ 9 s sur 20 s annoncées — envoi, téléchargement ou export interrompu ?) ». Vérifié dans Chromium (page d'erreur + retour au formulaire). Essais : .mkv tronqué refusé (5 s sur 12), .avi tronqué accepté (sa durée annoncée suit les données : 6 s, rien de faux affiché). `tests/test_truncated_video_import_p2_1256.py` (7 tests, 6 échouent sans le correctif ; ffmpeg requis).
- [x] **P2-1257 RETOUR AU FORMULAIRE APRÈS UN REFUS : SOURCE « FICHIER » PERDUE** (passage 493, sonde Chromium) Après une vidéo refusée, « Revenir au formulaire » rétablissait équipes / réglages mais remettait la source sur « lien » (`#desktopSource` / `#phoneSource` sans attribut name, non gardés par `static/match-new-draft.js`) : le champ fichier à rechoisir était masqué. Ces deux sélecteurs sont désormais gardés et rétablis (événement change → volet fichier réaffiché). `tests/test_match_new_draft_source_p2_1257.py` (Chromium, téléphone et ordinateur ; échouent sans le correctif).
- [x] **P2-1258 « DERNIER SCORE RELU : 3–2 À 17,0 s » ALORS QUE LE BANDEAU ÉTAIT RELU 3–2 JUSQU'À 39,8 s** (passage 493, sonde de bout en bout) Les lectures plus récentes du MÊME score sous 65 % n'étaient mentionnées nulle part (P2-544 ne signale que les scores DIFFÉRENTS). `services/analysis_diagnostics.py` : `latest_repeated_score.weak_same_count / weak_same_until` ; `templates/analysis_scoreboard_evidence.html` `#latestScoreWeakSame` « Relu ensuite à l’identique, avec une confiance moindre (< 65 %), 2 fois jusqu’à 39,8 s. » Score retenu et instant inchangés. `tests/test_latest_score_weak_same_p2_1258.py` (2 tests).
- [x] **P2-1259 BUTS À RETROUVER DANS UN INTERVALLE QUI ENJAMBE UN CHANGEMENT DE PÉRIODE** (passage 493, sonde multi-fichiers Q1 + Q2) « buts n° 4 à 5, entre 29,9 s et 32,0 s · revoir » envoyait chercher sur 2 s de vidéo des buts marqués pendant un passage non filmé. `goals_reconciliation` : `periods` (période de la dernière lecture sans le but / de la première avec) ; si différentes, le libellé ajoute « (lu en Q1 puis en Q2 : changement de période entre ces deux lectures, ces buts ont pu être marqués pendant un passage absent de la vidéo, fin de Q1 ou début de Q2) ». `tests/test_goals_range_period_change_p2_1259.py` (2 tests).
- [x] **P2-1260 FIN DE PÉRIODE ABSENTE DE LA VIDÉO NON SIGNALÉE** (passage 493) Seuls les trous À L'INTÉRIEUR d'une période étaient listés (P2-569). `services/autonomous_engine.py::period_end_gaps` : dernière lecture en jeu de Qp (chrono restant c, corroborée par une lecture précédente de Qp qui DÉCOMPTE — un chrono qui monte est ignoré), puis Qp+1 lu deux fois ; au moins c − vidéo écoulée de jeu manque (borne basse : la pause et les arrêts ne font que l'allonger) ; seuil 20 s. Ajouté à `unfilmed_gaps` du diagnostic : « fin de Q1 : dernier chrono lu 6:30 à 30,0 s, puis Q2 dès 32,0 s de la vidéo, au moins 388 s de jeu absentes » ; message « au moins N s ». Rien n'est compté. `tests/test_period_end_gap_p2_1260.py` (3 tests). Non traité : DÉBUT de période absent (demande la durée de période réglée : `_period_settings`).
- [x] **P2-1254 `/video/attach` (1re VIDÉO D'UN MATCH YOUTUBE / SANS VIDÉO) : FICHIER ILLISIBLE ACCEPTÉ SANS REFUS IMMÉDIAT** (passage 492) Un fichier illisible était rattaché, l'analyse échouait en arrière-plan, puis il fallait le « remplacer » (P1-359). `premium_ingest_routes.py::attach_match_video` : après `_store_uploads`, chaque fichier / partie passe à `services/video_readable.py::refused_at_import` (nouveau : lisible par OpenCV, ou à CONVERTIR à l'import avec une piste vidéo connue de ffprobe — un .mkv/.avi/codec non navigateur que ffmpeg rendra lisible n'est pas refusé ; aussi utilisé désormais par `/video/append` P2-1253 et `/video/replace` P2-1251) → 400 « Fichier vidéo illisible (« Q2.mp4 » : aucune image décodable). Rien n’a été importé ; le match garde son lien et son codage… », copies effacées (envoi par morceaux remis de côté, `_undo_stored` dans l'ordre naturel de `_store_uploads`), aucun job, match inchangé ; formulaire `#attachMatchVideo` déjà `data-form-draft`. `tests/test_attach_unreadable_video_p2_1254.py` (4 tests, 2 échouent sans le correctif). Faux octets → `tiny_mp4` dans `test_agent_import_pipeline` (×3 ; contenu assemblé comparé à `tiny_mp4(33/34)` ; un test neutralise `match_stats_routes._video_duration` = 200 s, durée du manifeste simulé, car la vraie vidéo de 0,6 s faisait retirer l'instant codé à 95 s — comportement P1-225 correct), `test_parts_append_state_p2_1250`, `test_single_youtube_duration_p2_221`, `test_youtube_timebase_after_attach_p1_318` : aucune assertion affaiblie.
- [x] **P2-1255 CRÉATION DU MATCH (`POST /matches`, entrées 1 et 2) : VIDÉO ILLISIBLE ACCEPTÉE** (passage 492) `premium_create_match` créait le match avec un fichier illisible ; l'échec n'apparaissait qu'après l'analyse (puis « remplace-le », P1-359). Après `_store_uploads`, chaque fichier / partie passe à `refused_at_import` (P2-1254) AVANT `Match(...)` → 400 « Fichier vidéo illisible (« Q2.mp4 » : aucune image décodable). Aucun match n’a été créé… », copies effacées (envoi par morceaux remis de côté) ; saisie rétablie au retour par `static/match-new-draft.js` (P2-1239). `tests/test_new_match_unreadable_video_p2_1255.py` (3 tests, 2 échouent sans le correctif). Tests adaptés sans affaiblir : faux octets → `tiny_mp4` quand la vidéo est accessoire (p2_579, p1_351, p1_356, p2_722, p2_527, p2_253, p1_809, agent_import_pipeline ×2, extended : contenu servi comparé au fichier enregistré, l'analyse réelle convertissant mp4v → H.264) ; tests dont l'OBJET est l'échec en aval (P1-344/345, P2-119 conversion .mkv, partie illisible à l'assemblage, P1-350 suivi, P1-359 / P2-1251 remplacement) : `refused_at_import` neutralisé pour la seule création (fichier qui passe le contrôle des 12 premières images mais échoue ensuite — cas toujours possible, et matchs créés avant ce contrôle).
- [x] **P2-1253 AJOUT DE PARTIES (`/video/append`) : PARTIE ILLISIBLE ACCEPTÉE SANS CONTRÔLE IMMÉDIAT** (passage 491) Une partie illisible (export incomplet, faux .mp4) n'était découverte qu'à l'assemblage en arrière-plan (« Ajout impossible », fichier non nommé). `premium_ingest_routes.py::append_match_video` : après le contrôle des doublons, chaque partie passe à `video_decodes` → 400 « Partie illisible (« Q3.mp4 » : aucune image décodable). Rien n’a été ajouté ; la vidéo déjà importée est conservée… », copies effacées (envoi par morceaux remis de côté), aucun job ni assemblage. Tests : `tests/test_append_unreadable_part_p2_1253.py` (2 tests, le 1er échoue sans le correctif) ; nouvel utilitaire `tests/tiny_video.py::tiny_mp4(shade)` (vraie petite vidéo mp4v, différente selon `shade`). Faux octets remplacés par `tiny_mp4` dans `test_agent_import_pipeline` (×2, `needs_conversion` neutralisé pour garder le chemin d'assemblage d'origine ; ordre vérifié sur le contenu relevé à l'assemblage, car l'analyse réécrit ensuite une vraie vidéo), `test_concurrent_analysis_start_p1_351`, `test_parts_append_state_p2_1250` : aucune assertion affaiblie. `/video/attach` (1re vidéo d'un match YouTube) NON couvert : flux P1-359 « illisible : remplace-le » existant ; nombreux tests à faux octets.
- [x] **P2-1251 REMPLACEMENT D'UNE VIDÉO ILLISIBLE PAR UN FICHIER LUI AUSSI ILLISIBLE : ACCEPTÉ SANS AVIS** (passage 490) `POST /matches/{id}/video/replace`
  acceptait un remplaçant illisible : ancien fichier effacé, analyse relancée en échec, et la page redisait « illisible : remplace-le » sans dire
  que c'était le NOUVEAU fichier. `premium_ingest_routes.py::replace_unreadable_match_video` : chaque fichier (ou partie) passé à `video_decodes`
  avant tout remplacement → 400 « Le fichier choisi pour remplacer la vidéo est lui aussi illisible (« Q2.mp4 » …). Rien n’a été remplacé… »,
  copies effacées, aucune analyse relancée (page d'erreur HTML vérifiée ; formulaire `data-form-draft`). `tests/test_replace_still_unreadable_p2_1251.py`
  (2 tests, échouent sans le correctif). NON étendu à `/video/append` / `/video/attach` : les tests existants y envoient de faux octets (assemblage
  simulé) — un ajout illisible y est déjà annoncé « Ajout impossible » (P2-1250) ou « illisible : remplace-le » (P1-359).
- [x] **P3-1252 JOURNAL DE CODAGE : CHRONO « ⚠ MÊME CHRONO » ILLISIBLE EN THÈME SOMBRE** (passage 490) `#b45309` sur `#1b1e22` = contraste 2,9:1 →
  `#fbbf24` en `prefers-color-scheme:dark` (`templates/match_coding.html`). `tests/test_coding_same_clock_dark_p3_1252.py` (contraste ≥ 4,5:1 dans les 2 thèmes).
- [x] **P2-1250 AJOUT DE PARTIES À UNE VIDÉO IMPORTÉE : RIEN N'INDIQUAIT L'ASSEMBLAGE EN COURS NI SON ÉCHEC** (passage 489) Sonde Chromium iPhone 13
  (2 fichiers Q2+Q1 importés depuis le téléphone → page résultat, puis « Ajouter des parties » avant la partie 2) : après l'envoi, l'étape 1 disait
  seulement « Fichier vidéo importé. » avec le tableau des parties d'AVANT (ajout pris pour perdu) ; un ajout en échec (« Ajout impossible : … La vidéo
  déjà importée est conservée telle quelle ») n'était écrit nulle part. `analysis_result_clean_v2.py::_parts_append_state` (messages de
  `append_match_video` / `append_parts_background`, lus jamais devinés) + `#partsAppending` / `#partsAppendFailed` dans l'étape 1.
  `tests/test_parts_append_state_p2_1250.py` (2 tests, échouent sans le correctif). Vérifié sans défaut dans la même sonde : import de 2 fichiers
  dans le désordre classés Q1, Q2 ; insertion avant la partie 2 → Q1, Q3, Q2 avec débuts corrects ; aucun débordement à 390 px, aucune erreur JS ;
  rapport statistique d'un CSV importé à 390 px sans débordement.
- [x] **P2-1249 JOURNAL DE CODAGE : ACTIONS SANS VIDÉO AU MÊME CHRONO NON REPÉRABLES** (passage 489) Suite des P1-1244 / P2-1245 : l'avis « même chrono »
  ne s'affichait qu'une fois à la saisie ; dans le journal rien ne distinguait les actions à corriger. `templates/match_coding.html` :
  `sameClockGroups()` (même période + même chrono, sans instant vidéo, hors TAB) → chrono préfixé « ⚠ » et surligné (`data-same-clock`, info-bulle
  « Même chrono que N autre(s) action(s)… ») + compteur `#sameClockInfo` au-dessus du journal (« simultané possible : faute + exclusion… »).
  Signalé seulement. `tests/test_coding_same_clock_journal_p2_1249.py` (3 tests dont 2 Chromium, échouent sans le correctif).
- [x] **P2-1248 LIENS YOUTUBE DES PARTIES (PAGE DE CODAGE) REFUSÉS : « REVENIR AU FORMULAIRE » PERDAIT LES LIENS TAPÉS** (passage 488 ; marqué
  d'abord « P2-1246 », numéro pris en parallèle par le P3-1246 du passage 487) `POST /matches/{id}/youtube/parts` refusé (lien non YouTube, doublon,
  vidéo déjà codée retirée → 409 « cocher Retirer… ») : retour à la page de codage avec le volet refermé et la liste enregistrée d'avant ; les liens
  tapés (téléphone) étaient perdus. Formulaire `#ytPartsSave` marqué `data-form-draft` (`templates/match_coding.html`) : volet `#ytPartsForm`
  rouvert, liste tapée et case « Retirer… » rétablies une seule fois ; `static/form-draft.js` : formulaire sans champ fichier → avis « Saisie de
  l'envoi précédent rétablie : corriger le point signalé, puis renvoyer » (plus « Fichiers à choisir de nouveau »). Cache `?r=20261223b`.
  `tests/test_youtube_parts_draft_restored_p2_1248.py` (2 tests dont 1 Chromium iPhone 13 ; les 2 échouent sans le correctif).
- [x] **P2-1245 CODAGE AU BORD DU BASSIN SANS VIDÉO : CHRONO FIGÉ, TOUTES LES ACTIONS AU MÊME INSTANT** (passage 487)
  Suite du P1-1244 : sans vidéo (ou lecteur YouTube bloqué), « Restant » ne bougeait jamais : chaque action prenait le même chrono (évolution du
  score et temps en tête faux). `templates/match_coding.html` : bouton « ▶ Chrono » / « ⏸ Arrêter » (chrono restant en direct, horloge système,
  arrêt à 0:00, arrêté au changement de période ; ne tourne que vidéo en pause et jamais pendant une saisie dans le champ : une vidéo en lecture
  garde la main). Une action sans instant vidéo qui reprend le même période + chrono que la précédente est signalée dans `#msg` (« ⚠ même chrono
  que l'action précédente… ») — rien n'est corrigé en devinant. `tests/test_coding_live_clock_p2_1245.py` (3 tests dont 2 Chromium, échouent sans le correctif).
- [x] **P2-1247 CODAGE SANS VIDÉO LISIBLE : BARRE D'ESPACE INUTILE** (passage 487) Espace (lecture/pause) ne faisait rien sans vidéo ; désormais,
  sans vidéo chargée ou lecteur YouTube en échec, elle démarre / arrête le chrono en direct (indication « Espace = lecture/pause (sans vidéo :
  chrono en direct) »). Test Chromium ajouté au fichier du P2-1245.
- [x] **P3-1246 LISTES DE L'IMPORT DE STATS COUPÉES À 390 PX** (passage 487, lacune vue au passage 486) (numéro P3-1246 distinct du P2-1246 du passage 488) Choix par défaut raccourcis (≤ 40 caractères :
  « Notre équipe (Home/Away, bonnet) : ? », « Fichiers sans colonne équipe : ? », « Colonne « Temps » : sens non précisé ») dans `match_coding.html`,
  `match_new.html`, `analysis_result_clean_v2.html` ; listes de la page de codage en `flex:1 1 230px`. Mesuré dans Chromium 390 px : tous les
  libellés tiennent. `tests/test_import_select_labels_short_p3_1246.py`.
- [x] **P1-1244 CODAGE SANS CHRONO (TOUTES LES ACTIONS AU MÊME INSTANT) : ÉVOLUTION DU SCORE ET TEMPS EN TÊTE PRÉSENTÉS COMME MESURÉS** (passage 486)
  Même sonde (lecteur YouTube indisponible, chrono du tableau jamais réglé) : 4 actions toutes à P1 8:00, dont un but de chaque équipe ; rapport :
  « 1 égalisation… temps en tête : égalité 8:00 » et « Aucune incohérence détectée ». `analytics/consistency.py` (contrôle 4') : buts des deux
  équipes au même instant (impossible : reprise au centre) et ≥ 80 % des actions datées (≥ 4) au même instant → « chrono non saisi ou non
  synchronisé ? … non fiables : corriger les instants » dans les contrôles de cohérence. Signalé seulement. `tests/test_consistency_same_instant_p1_1244.py`
  (2 tests ; le 1er échoue sans le correctif ; exclusions compensées au même instant non signalées).
- [x] **P1-1242 CODAGE : « VOIR LE RAPPORT » TOUCHÉ JUSTE APRÈS UNE ACTION → RAPPORT SANS CETTE ACTION** (passage 486)
  Sonde Chromium iPhone 13 du parcours lien YouTube (téléphone : lien + 2e partie → page résultat → « Coder le match », lecteur YouTube bloqué :
  repli honnête « codage au chrono du tableau ») : 4 actions codées puis « Voir le rapport » aussitôt → rapport « 0 événement codé ». Cause :
  enregistrement différé de 1,5 s ; au départ de la page, seul l'envoi keepalive de `beforeunload` partait, en course avec le chargement du
  rapport (et alerte « Quitter le site ? »). `templates/match_coding.html` : lien interne quitté avec des modifications en attente → enregistrer
  d'abord puis ouvrir la page (échec : rester, message dans `#saveinfo`) ; envois mis à la file (`push` attend l'envoi déjà parti au lieu de
  renvoyer l'ancienne révision → 409) ; action codée PENDANT un envoi : page gardée « non enregistrée » (`gen`). Profite aussi à l'import
  « Ajouter » (`await push()` existant). `tests/test_coding_report_link_saves_first_p1_1242.py` (3 tests dont 2 Chromium ; 2 échouent sans le correctif).
  Vérifié sans défaut dans la même sonde : page résultat d'un lien YouTube en 2 parties sur téléphone (390 px, aucun débordement, aucune erreur
  console, « Lien enregistré … aucun pixel reçu » honnête, partie 2 « début non calé » expliquée).
- [x] **P2-1243 FORMULAIRES VIDÉO DE LA PAGE RÉSULTAT (IMPORTER / REMPLACER / AJOUTER DES PARTIES) REFUSÉS : RETOUR SANS VOLET NI RÉGLAGE** (passage 485)
  `#attachMatchVideo`, `#replaceMatchVideo`, `#appendMatchVideo` marqués `data-form-draft` : après un refus (format, taille, disque…), le volet
  « Ajouter des parties » est rouvert avec la position choisie (« avant la partie 2 »…) et l'avis « Fichiers à choisir de nouveau ». Piège corrigé :
  `resumable-upload.js` annule l'envoi natif pour envoyer par morceaux (`data-envoi="1"`, puis `form.submit()`), ce que `form-draft.js` prenait
  pour un envoi annulé (brouillon jamais gardé) ; script déplacé en bas de page (hors des volets conditionnels). 2 tests Chromium ajoutés au fichier
  du P2-1241 (envoi repris par morceaux simulé : 1 échoue sans le correctif ; envoi annulé : aucun brouillon).
- [x] **P2-1241 IMPORT DE STATS D'UN MATCH EXISTANT REFUSÉ PAR LE SERVEUR : « REVENIR AU FORMULAIRE » PERDAIT LES RÉGLAGES ET REFERMAIT LE VOLET** (passage 485)
  Suite du P2-1239 : `POST /matches/{id}/codage/import` refusé (sens de la colonne « Temps » à préciser, fichier illisible…) → page d'erreur → retour
  à la page résultat avec le volet « Importer un fichier de stats » REFERMÉ (page longue sur téléphone : il fallait le retrouver) et les réglages
  (mode, notre équipe, équipe des fichiers, sens du temps) remis à zéro ; idem page de codage. Nouveau `static/form-draft.js` générique pour tout
  formulaire `data-form-draft` (id obligatoire) : saisie gardée à l'envoi (jamais les fichiers ; tout autre envoi de la page efface le brouillon ;
  envoi annulé par la confirmation « Remplacer » ignoré), rétablie UNE fois après la page d'erreur (même marque `aquametric.formErrorBack`), volets
  `<details>` parents rouverts, formulaire centré, avis « Fichiers à choisir de nouveau… ». Branché sur `#statsImportForm`
  (`analysis_result_clean_v2.html`) et `#codingImportForm` (`match_coding.html`). `tests/test_stats_import_draft_restored_p2_1241.py` (3 tests dont 2
  Chromium iPhone 13 ; 1 échoue sans le correctif).
- [x] **P2-1240 PAGE RÉSULTAT : « 1 LECTURE DU SCORE » ANNONCÉE SANS JAMAIS DIRE LAQUELLE** (passage 484) Sonde du P2-1239 (2 vidéos importées) :
  « 1 lecture du score (sur 4 lectures OCR du bandeau…) » mais aucun score affiché, car une lecture n'est montrée que retenue (relue ≥ 2 fois à ≥ 65 %)
  ou « moins sûre » (relue ≥ 2 fois sous 65 %) ; seule trace : le tableau replié des lectures. `services/analysis_diagnostics.py` → `unretained_score`
  (lecture en jeu la plus récente, hors ralentis / pauses, avec confiance et nombre de lectures identiques), seulement sans score retenu ni « moins
  sûr » ; `templates/analysis_scoreboard_evidence.html` `#unretainedScore` « Aucun score retenu : la lecture la plus récente, 0–8 à 4,0 s (confiance
  81 %), lue une seule fois, … non retenue comme score, à vérifier (peut-être une erreur de lecture) ». Jamais utilisée comme score.
  `tests/test_unretained_score_shown_p2_1240.py` (3 tests, échouent sans le correctif).
- [x] **P2-1239 « NOUVELLE ANALYSE » REFUSÉE PAR LE SERVEUR : « REVENIR AU FORMULAIRE » RAMENAIT UN FORMULAIRE VIDE** (passage 484)
  Sonde Chromium iPhone 13 d'un fichier Excel de club (« Période, Temps, Équipe, Bonnet, Action, Résultat ») : refus honnête « sens de la colonne
  Temps à préciser », mais le lien de la page d'erreur (et le bouton retour) rendait `/matches/new` vide (champs en `autocomplete="off"`, non restaurés
  par le navigateur) : équipes, compétition, date, réglages, liens à retaper sur téléphone. Désormais la saisie (sans les fichiers, impossibles à
  remettre) est gardée dans l'onglet à l'envoi (`static/match-new-draft.js`, sessionStorage) et rétablie UNE fois, seulement si la page d'erreur d'un
  POST venu de ce formulaire a été affichée (marque posée par `templates/form_error.html`, absente quand l'envoi a déjà créé le match) ; mode
  téléphone / ordinateur et volets rétablis, avis « Saisie précédente rétablie… fichiers à choisir de nouveau ». Envoi réussi puis retour : rien de
  rétabli. `tests/test_match_new_draft_restored_p2_1239.py` (3 tests dont 2 Chromium ; 2 échouent sans le correctif).
  Vérifié sans défaut dans la même sonde : rapport statistique de l'Excel (comptes recalculés à la main : tirs 10 / 16, cadrés 90 % / 63 %, arrêts 5 / 4,
  supériorités 0/8 déduites du minutage, pas d'un « 0 » inventé) ; menu « Exporter » à 390 px ; 2 vidéos + Excel importés ensemble sur téléphone →
  rapport statistique puis page résultat : chronologie assemblée (fichier 1 00:00–00:08, fichier 2 00:08–00:17), candidats « à vérifier » situés dans
  leur fichier, aucune erreur console, aucun débordement.

- [x] **P2-1238 TRACKING 3D : LECTURES DES NUMÉROS DE BONNET DÉPENDANTES DU MINUTAGE DES FILS OCR** (passage 483)
  `pipeline.py` décidait à l'image k qu'un numéro était « confirmé » (plus de lecture pour la piste) d'après les lectures DÉJÀ terminées par les fils
  Tesseract (`harvest()` non bloquant) : un Tesseract rapide confirmait tôt, un lent laissait relire → nombre de lectures, votes et identités différents
  d'une machine ou d'une exécution à l'autre. Désormais seules comptent les lectures lancées jusqu'à l'image k − `ocr_lag` (= `ocr_every`), attendues
  si besoin (`harvest(upto=…)`) ; les lectures récupérées plus tôt sont ignorées pour cette décision. `tests/test_tracking3d_ocr_deterministic_p2_1238.py`
  (lecteur simulé instantané vs 80 ms : mêmes lectures et mêmes CSV ; échoue sans le correctif). Seul `Future.done()` du code (grep) : plus d'autre
  décision dépendant du minutage. Calibration auto multi-fenêtres (`autocalib.py`) : fenêtres indépendantes, `pool.map` ordonné → déterministe.

- [x] **P2-1237 `test_tracking3d_memory_p1_833::test_one_frame_queue_and_worker_same_results` INSTABLE — CAUSE TROUVÉE ET CORRIGÉE** (passages 481, 482)
  Cause (mesurée passage 482, contrairement à la conclusion du 481) : chaque fil de détection appliquait `set_camera_if_moved` à SES images ; selon la
  répartition, une image (ici les images 11 et 31, bassin bougé < 1 px) gardait les masques d'une caméra plus ancienne ou les recalculait → masques
  différents de 500 à 900 pixels (102 répartitions sur 300 tirages aléatoires), d'où un octet différent dans `trajectoires.csv` de temps en temps.
  Correctif : le fil principal décide, dans l'ordre des images, quelle caméra porte les masques (`Detector.mask_planner`, même règle à 1 px) et la
  passe au fil (`Detector.use_masks_of`) : résultat identique à 1 fil quelle que soit la répartition (`tracking3d/detect.py`, `tracking3d/pipeline.py`).
  `tests/test_tracking3d_masks_deterministic_p2_1237.py` (3 tests : 60 répartitions aléatoires ; pipeline 2 et 7 fils à tour de rôle = mêmes
  masques image par image et mêmes CSV ; le cas 2 fils échoue sans le correctif).
- [x] **P2-1236 « CRÉER UN EXTRAIT » / « EXTRAITS AUTOMATIQUES » (PAGE DU MATCH) : PAGE QUITTÉE VERS LE RAPPORT APRÈS ENVOI** (passage 481)
  `POST /matches/{id}/evidence` et `/evidence/auto` redirigeaient vers `/matches/{id}#evidence`, renvoyé au rapport par `premium-product.js` (statut
  dans `analysis_flow`) : l'extrait créé n'était pas montré → `/matches/{id}?workspace=1#evidence` (même correctif que P2-1234). `main.create_evidence`,
  `main.auto_create_evidence`. `tests/test_evidence_stays_on_match_p2_1236.py` (2 tests). Vérifié sans défaut : `/autonomy/run` → progression ;
  `video/at` → `#t=` (exclu de la redirection JS) ; `POST /matches` → `/matches/{id}` (voulu : ouvre le résultat).
- [x] **P2-1235 PAGE DU MATCH D'UN MATCH YOUTUBE (LECTEUR INTÉGRÉ) : AUCUN LIEN VERS LA CAPTURE NI L'IMPORT** (passage 481) Le lecteur YouTube
  intégré était seul : rien n'indiquait que ses images ne sont pas analysées. Sous le lecteur (si aucun fichier importé) : `#embedVideoActions`
  « Vidéo lue ici depuis YouTube : ses images ne sont pas analysées dans cette page » + « Analyser le lien (partage d'onglet, sur ordinateur) »
  (`/analysis/browser-capture`) + « Importer le fichier vidéo du match » (`result#attachVideoDetails`). `templates/match_detail.html`. Test ajouté dans
  `tests/test_manage_video_link_p2_1232.py`.

- [x] **P2-1234 « AJOUTER UN ÉVÉNEMENT VÉRIFIÉ » (PAGE DU MATCH) : PAGE QUITTÉE VERS LE RAPPORT APRÈS ENVOI** (passage 480) `POST /matches/{id}/events`
  redirigeait vers `/matches/{id}`, que `premium-product.js` renvoie au rapport quand le statut est dans `analysis_flow` : l'événement enregistré n'était
  pas montré. Redirection → `/matches/{id}?workspace=1#matchTimeline` (`?workspace` désactive la redirection JS ; section « Chronologie » `id="matchTimeline"`).
  `main.add_event`, `templates/match_detail.html`. `tests/test_add_event_stays_on_match_p2_1234.py` (1 test).
- [x] **P2-1233 PAGE DU MATCH D'UN LIEN NON YOUTUBE : AUCUN LIEN D'IMPORT** (passage 480) Seulement « Ouvrir la vidéo en ligne » (pas de lecteur) →
  `#onlineVideoOnly` « … — lien non lisible dans cette page. Importer le fichier vidéo du match » (`result#attachVideoDetails`, volet ouvert par P2-1228).
  `templates/match_detail.html`. Test ajouté dans `tests/test_manage_video_link_p2_1232.py`.

- [x] **P2-1232 LIENS « AJOUTER / GÉRER LA VIDÉO » / « AUCUNE VIDÉO POUR CE MATCH » : PAGE SANS FORMULAIRE D'IMPORT** (passage 479)
  L'espace d'analyse détaillé (`/match-analysis/{id}`, lien « Workspace détaillé » de la bibliothèque) envoyait « Ajouter / gérer la vidéo » vers
  `/matches/{id}`, qui n'a AUCUN formulaire d'import (et redirige vers le rapport si le statut est dans `analysis_flow`) ; la page du match d'un match
  sans vidéo disait « Aucune vidéo pour ce match » sans lien. Les deux mènent à `result#attachMatchVideo` (`#attachVideoDetails`, volet ouvert par
  P2-1228, pour un match à lien). `templates/match_analysis_workspace.html`, `templates/match_detail.html`. `tests/test_manage_video_link_p2_1232.py`
  (2 tests, échouent sans le correctif). Décision : les liens « Page du match » des pages annexes (vision, tactique, rapport, autonomie,
  intelligence) qui tombent sur le rapport quand le statut est dans `analysis_flow` sont VOULUS (le rapport est la page du match du parcours produit).
  Lacune restante (mineure) : page du match d'un lien NON YouTube (pas de lecteur) : seulement « Ouvrir la vidéo en ligne », pas de lien d'import.

- [x] **P2-1231 LISTE DES MATCHS / TABLEAU DE BORD : MATCH YOUTUBE « LIEN ENREGISTRÉ » SANS INDICATION QU'AUCUNE VIDÉO N'EST ANALYSÉE** (passage 478)
  Statuts `source_link_saved` (match créé sur téléphone, ou fichier de stats + lien) et `url_reference_ready` (POST /matches avec lien : dossier de
  référence sans pixel) affichés « Lien enregistré » seul dans la liste des matchs, le tableau de bord et le calendrier → « Lien enregistré · vidéo non
  analysée » (`url_capture_required` garde « · à capturer »). Une capture finalisée ou un fichier importé change le statut (vérifié : v14/v15/v16,
  `analysis_product_routes`). `templates/_match_status.html`. `tests/test_match_status_link_saved_p2_1231.py` (1 test). Parcours réel TestClient
  (POST /matches + lien YouTube → `url_reference_ready`) : page résultat déjà juste (« aucun traitement vidéo n'a encore eu lieu »).

- [x] **P2-1230 PAGE RÉSULTAT D'UN MATCH YOUTUBE OUVERTE SUR TÉLÉPHONE : BOUTON PRINCIPAL = PARTAGE D'ONGLET IMPOSSIBLE** (passage 477) Sur un
  navigateur sans `getDisplayMedia` (ou hors contexte sécurisé), la page résultat affiche `#phoneCaptureNote`, ouvre `#attachVideoDetails`, rend le
  bouton d'import principal et le bouton `#captureTabLink` secondaire (« … (sur ordinateur) » s'il mène à la capture, idem pour les liens de la liste des parties). Ordinateur : inchangé.
  `templates/analysis_result_clean_v2.html`. `tests/test_result_page_phone_import_first_p2_1230.py` (3 tests dont 2 Chromium).

- [x] **P2-1229 RAPPORT PORTABLE D'UN MATCH MULTI-LIENS YOUTUBE : PARTIE D'ORIGINE DES CANDIDATS NON INDIQUÉE** (passage 476) La liste
  « Candidats automatiques » du rapport téléchargé (HTML / .zip) donnait l'instant (chronologie du match) sans la partie ; la page résultat disait déjà
  « Partie YouTube N ». Chaque candidat agrégé (clé `partie` posée par `youtube_parts._shift`) porte « (partie YouTube N, instant dans la chronologie
  du match) ». `templates/analysis_report_portable.html`. `tests/test_portable_report_candidate_part_p2_1229.py` (1 test, échoue sans le correctif).

- [x] **P2-1228 PAGE DE CAPTURE YOUTUBE OUVERTE SUR TÉLÉPHONE : MESSAGE NON ACTIONNABLE** (passage 476) Sans partage d'onglet (téléphone,
  tablette, navigateur ancien), la page disait seulement « Utilise un navigateur desktop compatible ou l’import vidéo », sans lien. Bloc
  `#captureUnsupported` (caché sinon) : explication (partage d'onglet = navigateur d'ordinateur), bouton `#copyCaptureLink` « Copier le lien de cette
  page (pour l’ordinateur) » (presse-papiers, sinon partage natif, sinon lien affiché à recopier ; `?partie=N` conservé), lien `#importMatchFileLink`
  vers `result#attachVideoDetails`, qui ouvre désormais le volet d'import du fichier du match. Lien non YouTube : seul le lien d'import est montré.
  `templates/browser_capture_v4.html`, `templates/analysis_result_clean_v2.html`. `tests/test_capture_page_phone_fallback_p2_1228.py` (2 tests dont
  Chromium sans `getDisplayMedia`, échouent sans le correctif).

- [x] **P2-1227 RAPPORT PORTABLE D'UN MATCH MULTI-LIENS YOUTUBE : PARTIES CAPTURÉES / ANALYSÉES NON INDIQUÉES** (passage 475) Le rapport
  téléchargé (`report.html`, et `01_report/report.html` du .zip) listait les liens des parties sans dire lesquelles avaient été capturées. Chaque partie a
  maintenant une ligne `.part-capture-status` (mêmes données que la page, `_part_captures`) : « partie non capturée — non mesurée, pas zéro » / « capture
  analysée · M:SS lues · N candidats automatiques à vérifier » (+ capture plus récente vide/en cours) / « capture enregistrée, analyse en cours ou sans
  mesure » / « capture terminée sans aucune mesure — non mesurée, pas zéro ». Paragraphe `#youtubePartsCoverage` : parties réellement agrégées dans les
  moments automatiques (`snapshot.youtube_capture_parts`, parties manquantes « non couvertes : non mesurées, pas zéro »), ou capture non rattachée
  (`youtube_unlinked_capture`) dont les captures de parties sont exclues. `templates/analysis_report_portable.html`.
  `tests/test_portable_report_part_captures_p2_1227.py` (1 test, échoue sans le correctif).

- [x] **P2-1226 MATCH EN PLUSIEURS LIENS YOUTUBE : PARTIE CAPTURÉE SANS AUCUNE ANALYSE COMPTÉE « CAPTURÉE » ; CAPTURE VIDE MASQUANT LA
  CAPTURE ANALYSÉE** (passage 474) (1) Une partie dont la session de capture est TERMINÉE (marqueur `.v16-report-ready.json`, enrichissement
  `complete`/`failed`) sans VisionAnalysis ni AutonomousAnalysis était comptée capturée (« Les N parties sont capturées », jamais reproposée) →
  `next_capture_step` la renvoie avec `retry: True` ; boutons `#captureTabLink` / `#nextPartCapture` « Recapturer la partie N (capture précédente sans
  mesure) » ; ligne de la partie « Capture terminée sans aucune mesure … non mesurée, pas zéro — la recapturer ». Session sans marqueur (en cours ou
  inconnue) : inchangé (« analyse en cours ou sans mesure », comptée capturée). (2) La page prenait la capture la plus récente de la partie même vide,
  alors que le rapport agrégé (`_youtube_parts_aggregate`) gardait la capture analysée précédente : la page garde désormais aussi la capture analysée
  (+ mention « la capture la plus récente n'a produit aucune mesure » / « … en cours d'analyse »). `analysis_result_clean_v2._part_captures`,
  `_capture_session_finished`, `services/youtube_parts.next_capture_step` / `capture_button`, `templates/analysis_result_clean_v2.html`.
  `tests/test_youtube_empty_part_capture_p2_1226.py` (2 tests, échouent sans le correctif).

- [x] **P2-1225 MATCH EN PLUSIEURS LIENS YOUTUBE : BOUTON PRINCIPAL « CAPTURER LA PARTIE 1 » APRÈS DES CAPTURES** (passage 473) Le bouton `#captureTabLink`
  (et « Reprendre sur ordinateur ») retombait sur « Capturer la partie 1 » dès que la partie suivante n'était pas calée OU que toutes les parties étaient
  capturées : recapture d'une partie déjà faite présentée comme l'étape suivante. `services/youtube_parts.capture_button` : rien capturé → partie 1 ;
  suivante calée → elle ; suivante non calée → « Partie N pas encore calée · voir la liste des parties » (`#youtubeParts`) ; tout capturé → « Les N parties
  sont capturées · recapturer une partie (liste des parties) ». `tests/test_youtube_capture_button_p2_1225.py` (2 tests). Enchaînement `#nextPartCapture`
  et redirection fin de capture → `result#youtubeParts` relus : sans défaut.

- [x] **P2-1224 MATCH EN PLUSIEURS LIENS YOUTUBE : BOUTONS « ANALYSER LE LIEN » / « REPRENDRE SUR ORDINATEUR » = CAPTURE CLASSIQUE DU LIEN PRINCIPAL
  PRÉSENTÉE COMME TOUT LE MATCH ; REFUS DE PARTIE ILLISIBLES** (passage 472) La capture sans `?partie=` (lien principal seul, rattachée à aucune partie)
  remplaçait, plus récente, l'agrégat des parties sans réserve. (1) `#captureTabLink` → « Capturer la partie N » (`?partie=` = prochaine partie calée,
  sinon 1), « Reprendre sur ordinateur » idem ; un seul lien : inchangé. (2) Page de capture classique d'un match à ≥ 2 liens : bandeau
  `#youtubeUnlinkedCapture` (lien principal seul, non recalé, lien « partie 1 »). (3) Rapport : 1re limite de la capture « Ce match a N liens YouTube, mais
  cette capture n'est rattachée à aucune partie… » (`snapshot["youtube_unlinked_capture"]`, `analysis_product._note_unlinked_capture_of_multi_link_match`) ;
  la priorité de la capture classique (P2-18 b2) N'EST PAS changée (une capture faite avant l'ajout des parties peut couvrir tout le match). (4)
  `?partie=2` non calée (409) / `?partie=9` (404) : pour un navigateur (`Accept: text/html`), page HTML `#youtubePartRefused` + liens vers la liste des parties (statuts inchangés ; avant : JSON
  brut / « Dossier de match indisponible ») ; autres clients : détail JSON inchangé (`test_unsaved_coding_notice_p2_525`, 1er essai CI rouge pour cette raison). `capture_turbo_routes_v16`, `templates/analysis_result_clean_v2.html`.
  `tests/test_youtube_multi_link_capture_p2_1224.py` (3 tests). Vérifié sans défaut : journaux d'actions SANS colonne équipe en fichiers / onglets
  « Nous Q1 » … « Eux Q4 » / « A Q1 » … : mêmes statistiques que le journal découpé par équipe, import sans question
  (`tests/test_keyword_team_period_journals_p2_1224.py`, 7 tests, verrou).
- [x] **P2-1223 ONGLETS / FICHIERS « NOUS Q1 » … « EUX Q4 » OU « A Q1 » … « B Q4 » (ÉQUIPE PAR MOT-CLÉ + PÉRIODE) : REFUSÉS** (passage 471)
  « Caen Q1 » … « Sète Q4 » acceptés (P0-953) ; « nous.csv » / « A.csv » seuls acceptés (P1-900) ; mais « Nous Q1 », « A Q1 » : « période(s) non lue(s) »
  + « colonne equipe absente ». `app_bridge.team_and_period_in_name` : AVEC une période dans le nom, reste du nom = « a » / « b » / « équipe a|b » ou un mot
  de `OUR_WORDS` / `THEIR_WORDS` (« nous », « eux », « adversaire », « equipe adverse »…) → équipe A / B ; tout autre mot (« Groupe A Q1 ») : inchangé
  (refus). Onglets d'un classeur : acceptés sans question (score = somme des 4 quarts, 6 – 2) ; fichiers séparés : période demandée comme pour
  « Caen Q1.csv » (P1-1092 inchangé), puis import 6 – 2. `tests/test_keyword_team_period_names_p2_1223.py` (3 tests, échouent sans le correctif).
- [x] **P2-1221 CLASSEUR EXCEL À 2 ONGLETS SANS COLONNE ÉQUIPE (« FEUIL1 » NOUS, « FEUIL2 » EUX) : AUCUN CHOIX PAR ONGLET** (passage 470) La
  pré-lecture ne nommait que « classeur.xlsx » (et le gardait même après déclaration) ; un seul choix commun mettait les deux onglets à la même
  équipe. Maintenant `equipe_a_preciser` = « classeur.xlsx › Feuil1 », « classeur.xlsx › Feuil2 » (≥ 2 onglets refusés faute d'équipe ; sinon le
  classeur entier, comme avant) ; onglet déclaré seul ou via « classeur.xlsx=A » retiré (`team_for`) ; la liste des fichiers ajoute un choix par onglet
  après le classeur (`teamLabel`), et un choix montré reste montré quand l'autre est choisi (valait aussi pour P2-1220). Feuilles par joueuse ET journaux
  d'actions, .xlsx et .ods. L'import lisait déjà ces déclarations. `analytics/app_bridge._sheet_labels`, `match_stats_routes.stats_import_preview`,
  `static/stats-swap-files.js`. `tests/test_per_sheet_team_p2_1221.py` (4 tests dont Chromium ; classeurs construits sans openpyxl, absent en CI — 1er essai CI rouge pour cette raison).
- [x] **P3-1222 IMPORT RAPIDE DU CODAGE (`#imp`) SANS PÉRIODES / ÉQUIPES PAR FICHIER — vérifié, rien à faire** (passage 470) `#imp` passe les fichiers
  au formulaire complet (`handOff`, P3-520 : options par fichier, pré-lecture) ; l'envoi direct n'est qu'un secours pour navigateur sans `DataTransfer`.
- [x] **P2-1220 DEUX FEUILLES SANS COLONNE ÉQUIPE (« FEUILLE1.CSV », « FEUILLE2.CSV », UNE PAR ÉQUIPE) : IMPORT IMPOSSIBLE** (passage 469) Le
  choix « Fichiers sans colonne équipe » valait pour tous les fichiers (les deux feuilles à la même équipe, ou refus). Liste des fichiers : « Équipe de
  « feuille1.csv » (sans colonne équipe) : non précisée / notre équipe / adversaire », montrée quand la pré-lecture la demande pour ≥ 2 fichiers ;
  envoyée en `equipes_fichiers` (« nom=A|B », prioritaire sur le choix commun ; jamais devinée). `analytics/app_bridge` (`FileTeams`, `team_for`,
  `parse_declared_teams`, `declared_file_teams`), `box_score.parse_files`, `roster_sheet.read`, `merge_csv_files` ; routes `coding_import`,
  `/stats/import/new`, `/stats/import/preview` (fichier déclaré retiré de `equipe_a_preciser`), `premium_create_match` ; `static/stats-swap-files.js`.
  Vérifié dans Chromium (Nouvelle analyse → 2 choix montrés → statistiques 6 – 3). `tests/test_per_file_team_p2_1220.py` (5 tests).
- [x] **P2-1219 RAPPORT EXPORTÉ D'UN CODAGE PARTIEL + FEUILLE DU MATCH ENTIER : SCORE FINAL IMPORTÉ NON RAPPELÉ DANS L'AVERTISSEMENT** (passage 469)
  `#missingPeriods` du rapport portable (HTML / .zip) complété (`#missingPeriodsImportedScore`) : « Score final 6 – 3 (feuille par joueuse importée), sans
  chronologie : les périodes non codées n'y sont pas détaillées. » Même règle que P2-1217 (`_imported_final_score_safe`). `analysis_result_clean_v2.
  portable_report_context`, `templates/analysis_report_portable.html`. `tests/test_portable_report_imported_final_score_p2_1219.py` (2 tests).
- [x] **P2-1218 POINTS CLÉS D'UN CODAGE ARRÊTÉ AVANT LA FIN : « MARQUE AUTANT DANS CHAQUE PÉRIODE », « MEILLEURE PÉRIODE » SANS RÉSERVE** (passages
  468–469) P3, P4 sans action APRÈS la dernière codée. Décision : libellés existants (tests à 2 périodes) gardés, réserve ajoutée juste après, seulement
  si un point clé de période est dit : « Périodes P3, P4 sans aucune action codée : meilleure période et régularité ci-dessus ne comparent que les
  périodes codées (score de ces périodes inconnu). » Trou AVANT la dernière période : formulation P1-132 seule. `analytics/report.insights`.
  `tests/test_best_period_partial_coding_p2_1218.py` (3 tests).
- [x] **P2-1217 CODAGE PARTIEL + FEUILLE / TABLEAU DU MATCH ENTIER : SCORE FINAL IMPORTÉ ABSENT DE L'EN-TÊTE** (passage 468) En-tête « 2 – 1 · Score
  partiel : périodes 3, 4… » ; le 6 – 3 importé n'était qu'en fin de rapport. `#scorePartiel` complété : « Score final 6 – 3 (feuille par joueuse
  importée | tableau d'équipes importé), sans chronologie : les périodes non codées n'y sont pas détaillées. » Rien si la feuille / le tableau ne couvre
  qu'une partie du match (P1-1090 / P1-1104). `match_stats_routes._imported_final_score` (meta `score_final_importe`), `analytics/report.py`.
  Page d'analyse : `#heroScoreImported` après « score codé partiel : périodes 3, 4 non codées ».
  `tests/test_partial_coding_imported_final_score_p2_1217.py` (5 tests).
- [x] **P2-1216 CODAGE DE BUTS SEULS COMPARÉ AU TABLEAU / À LA FEUILLE : « 13 DANS LE TABLEAU, 2 CODÉS » LU COMME UN DÉCOMPTE** (passage 468) Tirs
  manqués rejetés à l'import (issue « rate ») ou non codés : le rapport dit les tirs « non mesurés » mais les écarts les comptaient. Tableau d'équipes :
  « (seuls les buts de Caen sont codés : tirs manqués non codés) » (`team_sheet.coding_gaps`) ; feuille par joueuse (1–2 buts sous le seuil P1-252,
  toujours comparés) : message final « Tirs : seuls des buts sont codés (Caen) — … d'où probablement les écarts de tirs » (`box_score.compare_with_coding`).
  `tests/test_goals_only_gaps_said_p2_1216.py` (3 tests) ; `test_analytics_box_score` : liste exacte complétée du nouveau message (renforcé).
- [x] **P1-1215 COUVERTURE « BUTS ET SCORE ● MESURÉ » SANS RÉSERVE SUR UN CODAGE ARRÊTÉ À LA MI-TEMPS** (passage 468) En-tête « Score partiel :
  périodes 3, 4 sans aucun événement codé » mais couverture « Mesuré ». Note `#couverturePeriodes` au-dessus du tableau (« Périodes P3, P4 sans aucune
  action codée : « Mesuré » et « Partiel » ne valent que pour les périodes codées… »). Statuts NON changés : essayé (famille « Partiel » si période
  manquante) → 13 tests existants à fixture de codage partiel cassés ; décision : réserve écrite plutôt que statut. `analytics/report.py`.
  `tests/test_coverage_missing_periods_note_p1_1215.py` (3 tests).
- [x] **P1-1214 FEUILLE PAR JOUEUSE + TABLEAU D'ÉQUIPES AUX TOTAUX DIFFÉRENTS : CONTRADICTION SILENCIEUSE** (passage 468) Tirs 13 sur la feuille,
  15 dans le tableau : points clés « 46 % (6/13) », tableau « 40 % », « Aucune incohérence détectée ». `team_sheet.box_gaps` (indicateur comparé seulement
  si toutes les lignes de l'équipe le donnent ; buts : seul un tableau PLUS PETIT est signalé) → point clé « ne concordent pas (à vérifier…) », note du
  comparatif (P2-1210), `#coherenceImports` en tête des contrôles de cohérence, « À vérifier » de la section tableau et du rapport exporté.
  Page d'analyse : `#boxTeamSheetGaps` sous « Feuille de totaux importée ». `match_stats_routes`, `analysis_result_clean_v2` (`_team_sheet_report`,
  `_team_sheet_summary`). `tests/test_box_team_sheet_gaps_p1_1214.py` (4 tests).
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


### 2026-12-24 ~03:40–04:20 UTC (passage 496)
- Audit : CI de main en cours sur 1a7b200 au départ ; passage 495 encore actif (son journal poussé à 03:5x, aucun item EN COURS) : P2-1267 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle : sondes de l'entrée « fichiers de stats » (2 CSV Q1-Q2 + Q3-Q4 au format club « Période;Temps;Équipe;N°;Action;Résultat », variantes Blanc/Bleu, Domicile/Extérieur, Home/Away, noms longs, colonne joueuse en noms) et du lien YouTube seul. Rapport statistique recalculé à la main (tirs, cadrage, arrêts %, temps en tête 12:18 / 2:55 / 16:47, plus longue disette, supériorités, exclusions ≤ 18 s) : TOUT JUSTE. Défauts trouvés : **P2-1267** [x], **P3-1268** [x], **P3-1269** [x].
- Constaté, non changé (voulu) : colonne « Temps » sans sens précisé → refus explicite ; « 0/1 supériorité » affiché quand aucun but dans les 20 s après l'exclusion (exact, P1-242) ; catégorie par défaut « Féminin » du formulaire (sélecteur requis, choix visible).
- Banc `bench_scoreboard_styles.py` (Tesseract, pas le moteur du site) relancé partiellement : 1 score faux « two crowd » (ROU 2 iNiC 4 lu 2–4 pour 2–1), connu (archive P1-824 : « score faux 5 » sous Tesseract) ; non traité.
- Tests : 2 fichiers ajoutés (16 tests), 1 assertion mise à jour (P3-1269, même rigueur). Suite complète locale : 7 081 passés, 24 ignorés (rapidocr désélectionnés, 21 min). CI GitHub VERTE sur `agent/p2-1267`, `agent/p2-1267b` (contient P3-1268), `agent/p3-1269` avant chaque poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; sondes d'import d'exports réels (Sportscode / Nacsport XML, feuilles FFN) ; banc du bandeau sous RapidOCR (Python 3.12).

### 2026-12-24 ~04:40–05:40 UTC (passage 497)
- Audit : CI de main verte (71dc4fb). Aucun item marqué EN COURS ; P2-1270 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle : sondes d'import de timelines XML (Sportscode / Nacsport : boutons par équipe, boutons par joueuse, groupes en anglais /
  espagnol / italien / portugais / allemand, Q1.xml + Q2.xml) et de CSV dont l'équipe est écrite dans d'autres cases, pour un match
  « Lille – Granville » avec les noms de club « LILLE UC » / « Granville WP ». Défauts trouvés et corrigés : **P2-1270** [x], **P2-1272** [x],
  **P3-1271** [x]. Vérifié juste : timeline anglaise complète (tir / issue but, arrêt, hors cadre, poteau, contre ; exclusion, penalty,
  perte, interception, temps mort, supériorité 6v5, contre-attaque, sprint gagné), Q1.xml + Q2.xml sans groupe période.
- Constaté, non changé (voulu) : libellés de timeline sans groupe (« Q1 », « 7:30 », « Goal ») restent des notes (refus « Period / Clock »
  explicite : chrono restant ou écoulé jamais deviné) ; « Tiempo » / « Tempo » seuls ambigus ; PDF refusés (P2-110) ; ligne d'arrêt avec la
  gardienne dans la colonne gardienne (au lieu de joueuse) refusée « gardienne renseignée seulement sur un tir » (comportement d'avant).
- Tests : 3 fichiers ajoutés (13 tests), aucun test existant modifié. Tests purs (analytics + services sans base, 3 624) verts après chaque
  étape ; suite complète locale : 7 092 passés (sur P2-1270 b) puis HEAD final : 7 099 passés, 24 ignorés (rapidocr désélectionnés, 21 min). CI GitHub VERTE sur
  `agent/p2-1270`, `agent/p2-1270b`, `agent/p2-1270c`, `agent/p2-1270d` (contient P3-1271), `agent/p2-1272`, `agent/p2-1272b` ; chacun poussé sur main après sa CI.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; banc du bandeau sous RapidOCR
  (Python 3.12) ; sonde de feuilles de totaux par joueuse (box score) avec noms de club à sigle et bonnets « Lille 7 ».

### 2026-12-24 ~05:40–06:40 UTC (passage 498)
- Audit : CI de main verte (b3637c0 / 83d97ce). Passage 497 encore actif au départ (P2-1270 EN COURS, journal poussé à 05:4x) : item DIFFÉRENT
  pris, P2-1280 marqué et poussé avant le code. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle : sonde du parcours vidéo avec des bandeaux RÉALISTES (priorité notée aux passages 495–496) : 8 vidéos générées (PIL, police à chasse
  fixe DejaVu Sans Mono, fond semi-transparent sur une eau animée et bruitée, H.264 CRF 30–45, 360p–720p), lecture par le vrai moteur
  (`scan_local_video` + `sample_scoreboard_observations`, noms du match connus) puis rapport réel de bout en bout (TestClient, `POST /matches`
  + `/analysis/start`). Bandeaux sombres (haut, bas, noms longs, « 2nd », chrono de possession) : AUCUNE lecture fausse. Items : **P2-1280** [x]
  (score au centre + nombre parasite refusé avec les noms ; « 02 » / « O2 » = Q2–Q4 ; tous les scores moins sûrs cités), **P2-1281** [x]
  (bandeau clair « 3 : 2 » : 33–2 lu, Otsu jamais tenté). Bout en bout bandeau clair : AVANT « Dernier score relu : 2–1 à 19,2 s », un seul but ;
  APRÈS « Dernier score relu : 3–2 à 89,8 s », les deux buts dans les bonnes fenêtres (28,8–32,0 s et 54,5–64,1 s ; vrais : 29,7 s et 59,4 s).
- Constaté, non changé : CRF 45 en 360p → chrono parfois faux de 3 s (« 2:38 » pour 2:35, 75 %) et un « 2–2 » à 44 % (sous le seuil) ;
  xdist inutilisable localement (base SQLite partagée) : `-p no:xdist` obligatoire puisque pytest-xdist est installé.
- Tests : 3 fichiers ajoutés (8 tests), aucun test existant modifié. Suite complète locale (P2-1280) : 7 102 passés, 24 ignorés (rapidocr
  désélectionnés, 22 min). CI GitHub VERTE sur `agent/p2-1280`, `agent/p2-1280b` (contient la suite P2-1280), `agent/p2-1281`, chacun poussé sur main après sa CI.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; même sonde réaliste en MULTI-FICHIERS
  (parties de résolutions différentes) et bandeau sur deux lignes ; banc du bandeau sous RapidOCR (Python 3.12).

### 2026-12-24 ~06:40–07:50 UTC (passage 499)
- Audit : CI de main en cours sur af0ffba au départ (8ef9546 verte). Passage 498 terminé (journal poussé) ; aucun item EN COURS ; P2-1285 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorité notée au passage 498) : sonde bandeaux réalistes sur DEUX et TROIS lignes + multi-fichiers à résolutions différentes.
  Deux lignes : tout juste. Trois lignes : 0 lecture (ligne du chrono coupée par les zones de 20 %) → **P2-1285** [x]. Bout en bout
  multi-fichiers 720p + 360p (TestClient, `POST /matches` deux `video_file` + `/analysis/start`, ~2 min) : score final, buts et instants par fichier justes.
- Sonde réutilisable (scratchpad, à recréer) : générateur PIL → ffmpeg rawvideo (5 i/s, 90 s, score 2-1 → 3-1 à 30 s → 3-2 à 60 s, Q2 depuis 6:00),
  lecture `scan_local_video` + `sample_scoreboard_observations(max_samples=24)` sous `known_team_names('Granville','Lille')`, `AQUAMETRIC_OCR_BACKEND=tesseract`.
- Tests : 1 fichier ajouté (6 tests), aucun test existant modifié. Suite complète locale : 7 113 passés, 24 ignorés (rapidocr désélectionnés, 27 min).
  CI GitHub VERTE sur `agent/p2-1285` avant la poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; chrono faux de quelques secondes sous forte
  compression (« 5:05 » pour 5:09) : vérifier la cohérence chrono / temps vidéo entre lectures voisines avant de s'en servir ; banc du bandeau sous
  RapidOCR (Python 3.12) ; bandeau à logos d'équipe (sans nom texte) + score.

### 2026-12-24 ~07:40–08:30 UTC (passage 500)
- Audit : CI de main en cours sur d20bf6f au départ (af0ffba verte). Passage 499 terminé (journal poussé) ; aucun item EN COURS ; P2-1290 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Item (priorité notée au passage 499) : **P2-1290** [x] chrono isolé lu faux de quelques secondes écarté avant de dater (chronologie du rapport,
  timelines datées par la vidéo). Morceaux non filmés déjà protégés (vérifié dans `autonomous_engine`).
- Tests : 1 fichier ajouté (4 tests), aucun test existant modifié. Suite complète locale : 7 117 passés, 24 ignorés (rapidocr désélectionnés, 20 min). CI GitHub VERTE sur `agent/p2-1290` avant la poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; bandeau à logos d'équipe (sans nom texte) + score ;
  banc du bandeau sous RapidOCR (Python 3.12) ; sonde de feuilles de totaux par joueuse (box score) avec sigles de club.

### 2026-12-24 ~08:40–09:15 UTC (passage 501)
- Audit : CI de main verte (d20bf6f). Passage 500 terminé (journal poussé) ; aucun item EN COURS ; P2-1295 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Item (priorité notée au passage 500) : sonde des feuilles de totaux par joueuse avec sigles de club → **P2-1295** [x] : colonnes, titres, onglets,
  lignes « Total LILLE UC », tableaux côte à côte déjà justes ; corrigés : équipe lue du NOM DE FICHIER (« LILLE_UC.csv », « Granville WP.csv »,
  journaux et feuilles par quart « Granville WP Q1.csv ») et feuille par quart « Buts Granville WP.csv » (statistique non reconnue). Effectifs
  (« Composition LILLE UC.csv », titres de bloc) vérifiés justes, non changés.
- Tests : 1 fichier ajouté (5 tests), aucun test existant modifié. Suite complète locale : 7 122 passés, 24 ignorés (rapidocr désélectionnés, 20 min).
  CI GitHub VERTE sur `agent/p2-1295` et `agent/p2-1295b`, chacun poussé sur main après sa CI.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; bandeau à logos d'équipe (sans nom texte) + score ;
  banc du bandeau sous RapidOCR (Python 3.12) ; sigle seul (« LUC », « GWP ») : jamais deviné, mais pourrait être proposé à l'import comme choix à confirmer.

### 2026-12-24 ~09:40–10:55 UTC (passage 502)
- Audit : CI de main verte (afe3c97). Passage 501 terminé (journal poussé) ; aucun item EN COURS ; P2-1300 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Item (priorité notée aux passages 499–501) : sonde bandeau à logos d'équipe sans nom texte → **P2-1300** [x] (relecture sans logos, règles
  anti-invention ; empilé 8/8 juste, en ligne amélioré, aucune lecture fausse ajoutée). Une 1re version acceptait « 2–2 » pour un « 3–2 » sale :
  vue sur la sonde, corrigée avant poussée (règle « jamais un autre score que celui lu »).
- Sonde réutilisable (scratchpad, à recréer) : générateur PIL → ffmpeg rawvideo (5 i/s, 90 s, 2-1 → 3-1 à 30 s → 3-2 à 60 s), dispositions « row »
  (écusson + score + rond + Q2 chrono) et « stack » (carré + score par ligne, période + chrono dessous).
- Tests : 1 fichier ajouté (9 tests) + 4 PNG, aucun test existant modifié. Suite complète locale : 7 131 passés, 24 ignorés (rapidocr désélectionnés, 18 min).
  CI GitHub VERTE sur `agent/p2-1300` avant la poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; bandeau en ligne à écusson 720p (5/8 encore
  sans score, voir P2-1300) ; banc du bandeau sous RapidOCR (Python 3.12) ; sigle seul (« LUC ») proposé à l'import comme choix à confirmer.

### 2026-12-24 ~10:40–11:45 UTC (passage 503)
- Audit : CI de main en cours sur 4e6ad82 au départ (afe3c97 verte). Passage 502 terminé (journal poussé) ; aucun item EN COURS ; P2-1305 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Item (priorité notée au passage 502) : sonde bandeau en ligne à écusson recréée → **P2-1305** [x] : la sonde a surtout montré des lectures FAUSSES
  (1–7, 3–20, 2–10, 3–10 : 4 sur 56), ramenées à 2 (relectures en désaccord, rien deviné) ; 720p CRF 38 8/8.
- Sonde réutilisable (scratchpad, à recréer) : `gen.py W H CRF sortie [plainlogo]` (PIL → ffmpeg rawvideo, 5 i/s, 90 s), `read.py` (OK / FAUX / sans par image).
- Tests : 1 fichier ajouté (8 tests) + 2 PNG, aucun test existant modifié. Suite complète locale : 7 138 passés, 24 ignorés (rapidocr désélectionnés, 21 min).
  CI GitHub VERTE sur `agent/p2-1305` (5573972) avant la poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; « Y2 » pour Q2 devant le chrono ;
  banc du bandeau sous RapidOCR (Python 3.12) ; sigle seul (« LUC ») proposé à l'import comme choix à confirmer.

### 2026-12-24 ~11:40–12:30 UTC (passage 504)
- Audit : CI de main verte (5573972). Passage 503 terminé (journal poussé) ; aucun item EN COURS. Backlog à 152 Ko → journaux 475–495 archivés
  (`docs/AGENT_BACKLOG_ARCHIVE.md`, 119 Ko ici) ; P2-1310 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items : **P2-1310** [x] « Y2 » pour Q2 devant le chrono ; **P2-1311** [x] sigle seul du club dans la colonne équipe (nom complet saisi), refus explicite sinon.
- Tests : 2 fichiers ajoutés (3 + 18 tests), aucun test existant modifié. Suite complète locale sur P2-1310 : 7 141 passés, 24 ignorés (rapidocr désélectionnés, 21 min) ; sous-ensemble import / équipes /
  box score / timeline avec P2-1311 : 2 684 passés, 22 ignorés. CI GitHub VERTE sur `agent/p2-1310` (a84feda) et `agent/p2-1311` (8ea69f7), chacun poussé sur main après sa CI.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; sigle proposé à l’import comme choix à confirmer
  (match saisi avec nom court) ; banc du bandeau sous RapidOCR (Python 3.12).

### 2026-12-24 ~12:40–13:50 UTC (passage 505)
- Audit : CI de main en cours sur a84feda / 8ea69f7 au départ (5573972 verte, puis 8ea69f7 verte). Passage 504 terminé (journal poussé) ; aucun item EN COURS ;
  P2-1315 marqué et poussé avant le code. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items (suite du P2-1311, sigle seul du club quand le nom complet est saisi) : **P2-1315** [x] nom de fichier, bouton de timeline, case de type, case joueuse ;
  **P2-1316** [x] titres de bloc de feuille de totaux, feuille par quart « Buts LUC.csv » ; **P2-1317** [x] colonnes par équipe « LUC ; GWP » ;
  **P2-1318** [x] refus expliqué pour ces colonnes avec des noms courts (plus de question d'équipe à tort). **P2-1319** [ ] noté (sigle à déclarer à l'import, plan écrit).
- Tests : 4 fichiers ajoutés (6 + 3 + 2 + 2 tests), aucun test existant modifié. Sous-ensembles locaux import / équipes / box score / timeline / analytics :
  2 136, 2 070, 1 961 puis 2 115 passés (22 ignorés) ; suite complète = CI GitHub sur `agent/p2-1315` puis `agent/p2-1318` (pile complète) avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P2-1319 (sigle déclaré à l'import) ; P1-644 (k = 1,3) ;
  banc du bandeau sous RapidOCR (Python 3.12).

### 2026-12-24 ~13:40–14:30 UTC (passage 506)
- Audit : CI de main en cours sur 532539f au départ (1b7207d verte). Passage 505 terminé (journal poussé) ; aucun item EN COURS ; P2-1319 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Item : **P2-1319** [x] sigle de club déclaré à l'import (« LUC = notre équipe ») pour un match saisi « Lille – Granville » : pré-lecture
  `sigle_a_preciser`, liste par sigle dans les 3 formulaires (même script), import via `sigles_fichiers` ; jamais deviné, jamais lu en minuscules.
- Piège noté : plusieurs tests comparent le JSON de `/stats/import/preview` et le retour d'`import_questions` par ÉGALITÉ EXACTE → toute nouvelle clé
  doit être facultative (présente seulement si non vide / paramètre opt-in), sinon 3 tests `p3_726` rouges.
- Tests : 1 fichier ajouté (7 tests), aucun test existant modifié. Sous-ensembles locaux import / équipes / sigles / pré-lecture / box score / stats :
  2 170 puis 1 604 passés (22 ignorés) ; Chromium : listes de sigles affichées et choix gardé. Suite complète = CI GitHub sur `agent/p2-1319` avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; banc du bandeau sous RapidOCR (Python 3.12) ;
  sigle déclaré à mémoriser par match pour les réimports (« ajouter ») — aujourd'hui à redire à chaque import.

### 2026-12-24 ~14:40–15:30 UTC (passage 507)
- Audit : CI de main verte (1ce2c49). Passage 506 terminé (journal poussé) ; aucun item EN COURS ; P2-1320 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items : **P2-1320** [x] sigle déclaré gardé par match (priorité notée au passage 506) ; **P2-1325** [x] bandeau d'import : sigles lus avec un choix gardé rappelés.
- Tests : 2 fichiers ajoutés (4 + 1 tests), aucun test existant modifié. Sous-ensembles locaux import / pré-lecture / sigles / rapport stats : 757 puis 768 passés,
  22 ignorés ; Chromium : choix gardé présélectionné. Suite complète = CI GitHub sur `agent/p2-1320` puis `agent/p2-1325` avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; banc du bandeau sous RapidOCR (Python 3.12) ;
  page « Coder le match » : afficher / effacer les sigles gardés hors import (aujourd'hui seulement via la pré-lecture d'un import).

### 2026-12-24 ~15:40–16:15 UTC (passage 508)
- Audit : CI de main verte (7cdff51). Passage 507 terminé (journal poussé) ; aucun item EN COURS ; P2-1330 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines. NB : le dépôt a été renommé `aquametric-Waterpolo`
  (redirection GitHub ; remote mis à jour localement, `gh api` sur l'ancien nom fonctionne encore).
- Item : **P2-1330** [x] sigles gardés affichés et effaçables depuis la page « Coder le match » (priorité notée au passage 507).
- Tests : 1 fichier ajouté (2 tests), aucun test existant modifié. Sous-ensemble local codage / sigles : 338 passés, 22 ignorés ;
  suite complète = CI GitHub sur `agent/p2-1330` (verte, ~20 min) avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; banc du bandeau sous RapidOCR (Python 3.12).

### 2026-12-24 ~16:40–17:50 UTC (passage 509)
- Audit : CI de main verte (1eabd63). Passage 508 terminé (journal poussé) ; aucun item EN COURS ; P1-1335 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Item : **P1-1335** [x] banc du bandeau sous RapidOCR (moteur du site en ligne, jamais sondé jusqu'ici) : 3 bandeaux 360p jamais lus → lus ;
  RapidOCR 119 → 143 justes sur 144, 0 fausse ; CRF 44 360p 0 → 14 sur 48, 0 fausse ; Tesseract inchangé.
- Environnement : RapidOCR s'installe sous Python 3.12 (`uv venv -p /usr/bin/python3.12` + `uv pip install -r requirements.txt pytest` +
  `uv pip install --no-deps rapidocr-onnxruntime==1.4.4`) → suite complète locale SANS les 4 échecs environnementaux : 7 119 passés, 114 ignorés (33 min).
  Banc : scripts de la sonde décrits dans l'item (à recréer, non versionnés). NE PAS faire `git stash` pendant une suite locale en arrière-plan.
- Tests : 1 fichier ajouté (17 tests), aucun test existant modifié ; CI GitHub sur `agent/p1-1335` verte avant poussée sur main.
- Nouvelles lacunes : sous RapidOCR, CRF 44 360p : bandeau en ligne, trois lignes, long en bas, clair : 0–1 lecture sur 8 ; sous Tesseract (logiciel local) :
  fausses lectures « 7 GRA 3 LIL 1 2nd » → 7–3 (les noms connus ne servent pas quand une période est lue), « 4 1 » sur logos empilés 360p.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; noms connus appliqués aussi quand la période est lue (« 7 GRA 3 LIL 1 2nd ») ;
  RapidOCR en CRF 44 360p ; P1-644 (k = 1,3).

### 2026-12-24 ~17:40–18:30 UTC (passage 510)
- Audit : CI de main en cours sur 7a48593 au départ (1eabd63 verte). Passage 509 terminé (journal poussé) ; aucun item EN COURS ; P1-1340 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items : **P1-1340** [x] noms connus consultés aussi quand la période est lue (« 7 GRA 3 LIL 1 2nd » → 3–1, statistique intercalée → aucun score) ;
  **P1-1341** [x] sigles de diffusion à 3 lettres (« GRA », « LIL ») reconnus pour lire le bandeau d'un match saisi « Granville – Lille » ;
  **P1-1342** [x] même code à 3 lettres lu dans la colonne équipe des fichiers de stats.
- Tests : 3 fichiers ajoutés (4 + 4 + 5 tests), aucun test existant modifié. Sous-ensembles locaux (Python 3.12 + RapidOCR) : OCR / diagnostics 1 291 passés,
  import / analytics 2 562 passés ; CI GitHub verte sur `agent/p1-1340`, `agent/p1-1341`, `agent/p1-1342` (empilées) avant chaque poussée sur main.
- Nouvelles lacunes : la vraie fausse lecture Tesseract « 4 1 » (logos empilés 360p) n'est pas reproductible sur les zones versionnées (banc à recréer) ;
  le code à 3 lettres n'est PAS lu dans les noms de fichier / boutons de timeline / cases de type (choix : risque « TIR », « ROU » = Rouen…).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; banc Tesseract logos empilés 360p (« 4 1 ») ; RapidOCR en CRF 44 360p ; P1-644 (k = 1,3).

### 2026-12-24 ~18:40–19:40 UTC (passage 511)
- Audit : CI de main verte (90d7957). Passage 510 terminé (journal poussé) ; aucun item EN COURS ; P1-1345 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Item : **P1-1345** [x] bandeau à logos empilés sous forte compression (Tesseract) : faux scores à 66–75 % (5–1 pour 3–1, 2–4 pour 2–1)
  ramenés à 50 % quand toutes les relectures sans logos les contredisent (jamais substitués) ; RapidOCR : 0 fausse sur le même banc.
- Tests : 1 fichier ajouté (8 tests, 2 zones réelles), aucun test existant modifié ; sous-ensemble OCR / score local 1 368 passés ;
  CI GitHub sur `agent/p1-1345` avant poussée sur main.
- Sonde RapidOCR CRF 44 360p (bandeau en ligne, long en bas, trois lignes, police 16 px à 360p) : 54–59 justes sur 55–59, 0 fausse →
  la lacune du passage 509 (0–1 sur 8) tient à des lettres plus petites (~13 px) ; non reproduite ici, banc d'origine à recréer à l'identique.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; RapidOCR CRF 44 360p avec lettres de ~13 px ;
  fausses lectures sous 65 % (« a2 » pour Q2 : préfixe A exclu volontairement pour Q2–Q4 au P2-1280) ; P1-644 (k = 1,3).

### 2026-12-24 ~19:40–20:45 UTC (passage 512)
- Audit : CI de main verte (90d7957). Passage 511 terminé (journal poussé) ; aucun item EN COURS ; P1-1350 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items : **P1-1350** [x] bandeau à petites lettres (11–13 px, 360p, CRF 38 / 44) sous RapidOCR : Q2 lu « 0 » collé au chrono, faux 3–36
  (chrono à point), score à deux-points au centre avec les noms, « 2nd » collé au nom (faux 3–2 / 2–2 à 80–95 %) ; banc 320 images :
  212 → 225 justes, 11 → 3 fausses ; **P1-1355** [x] chrono à trois chiffres de minutes (« 205:20 », bandeau clair « 2Q ») : clair 21 → 47 justes sur 64 ;
  **P1-1360** [x] « 2nd » mal lu « 2d » / « 2md » collé au nom (zone auto) : faux 2–2 supprimés.
- Tests : 3 fichiers ajoutés (34 + 12 + 10 tests, 4 zones réelles), aucun test existant modifié. Sous-ensemble local OCR / score / YouTube / moteur
  (Python 3.12 + RapidOCR, moteur par défaut) : 1 722 → 1 734 → 1 764 passés, 24 ignorés ; avec `AQUAMETRIC_OCR_BACKEND=rapidocr` forcé,
  `test_ocr_lazy_preprocessing` ×2 rouge AUSSI sans le correctif (environnemental : ne pas forcer cette variable pour la suite). CI GitHub verte sur
  `agent/p1-1350`, `agent/p1-1355`, `agent/p1-1360` (empilées) avant chaque poussée sur main.
- Nouvelles lacunes : fausses lectures restantes = chiffres mal lus par le moteur (« 3 » lu « 2 » à 87–90 %, clair 11 px CRF 44 : 3 images de suite → but
  daté ~15 s trop tard, aucun but inventé) ; « 2G8AILT2md5:34 » → 2–8 à 75 % (« GRA » lu « G8A ») ; tiret perdu « GRANVILLE31LILLE » non tranché exprès ;
  zone auto du bandeau sans tiret 11 px trop serrée (16 px de haut).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; « G8A » ≈ « GRA » avec les noms connus (P1-1360 reste) ;
  chiffre mal lu à forte confiance (relecture agrandie quand le score lu diffère de la lecture précédente ?) ; P1-644 (k = 1,3).

### 2026-12-24 ~20:40–21:10 UTC (passage 513)
- Audit : CI de main en cours sur fbcd5eb au départ (4dd0942 verte). Passage 512 encore actif (journal poussé à 20:4x, il a pris le numéro P1-1360 en même temps :
  conflit de marquage résolu en renumérotant mon item P1-1365). P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Item : **P1-1365** [x] nom / sigle connu lu avec un chiffre à la place d'une lettre intérieure (« G8A » pour « GRA ») : jamais un score (faux 2–8 / 3–8 supprimés).
- Tests : 1 fichier ajouté (12 tests), aucun test existant modifié. Sous-ensemble OCR / score / période / moteur local (Python 3.12 + RapidOCR) 1 665 passés ;
  5 échecs ENVIRONNEMENTAUX locaux identiques sans le correctif (Tesseract 5.3.4 : p1_810, p1_567 « second leg », p2_1285 ×3). CI GitHub verte sur `agent/p1-1365`
  avant poussée sur main.
- Nouvelles lacunes : sans les noms du match, « GRA 3 L1L 2 » reste lu 3–1 et « L1LLE 4 GRA 2 » 1–4 (rien deviné sans noms ; avec noms : justes).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; zone auto trop serrée du bandeau sans tiret 11 px (P1-1360 reste) ;
  chiffre mal lu à forte confiance (relecture agrandie quand le score diffère de la lecture précédente) ; P1-644 (k = 1,3).

### 2026-12-24 ~21:40–22:40 UTC (passage 514)
- Audit : CI de main verte (2812fea). Passage 513 terminé (journal poussé) ; aucun item EN COURS ; P1-1370 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items : **P1-1370** [x] sigle connu lu avec un chiffre à la place de sa première / dernière lettre (« 3 6RA 1 LIL » → faux 3–6) ;
  **P1-1371** [x] zone auto de 22 px au ras du texte (bandeau en ligne 11 px CRF 44) relue avec une marge : 0 → 4 justes sur 8, 0 fausse.
- Tests : 2 fichiers ajoutés (9 + 5 tests, 2 zones réelles) ; `test_word_period_labels_p1_835.py` : faux moteur complété pour une largeur inconnue
  (assertions inchangées). Sous-ensembles locaux (Python 3.12 + RapidOCR) 1 504 / 1 747 / 532 passés ; CI GitHub verte sur `agent/p1-1370` et
  `agent/p1-1371` avant chaque poussée sur main.
- Nouvelles lacunes : Tesseract « 3 GRA 14LIL 2nd $:22 » → 3–14 (préexistant ; « 14 » collé au nom indiscernable d'un vrai 14 sans le contexte) ;
  bandeau en ligne 11 px CRF 44 : 3 images sur 8 encore sans lecture du tout.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; images sans lecture du bandeau 11 px CRF 44 ; chiffre mal lu à
  forte confiance (relecture agrandie quand le score diffère de la lecture précédente) ; P1-644 (k = 1,3).

### 2026-12-24 ~22:40–23:35 UTC (passage 515)
- Audit : CI de main verte (0ba7e4f, puis a5fea01). Passage 514 terminé (journal poussé) ; aucun item EN COURS ; P1-1375 marqué et poussé avant le code.
  Le dépôt a été renommé `azertyuiop95200/aquametric-Waterpolo` (push et `gh api` sur l'ancien nom fonctionnent par redirection).
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items : **P1-1375** [x] tiret lu « · » + Q2 collé au chrono (« GRA 2·1LIL025:47 ») : image perdue → relue (RapidOCR en ligne 11 px CRF 44 : 7 → 8 sur 8) ;
  **P1-1376** [x] image de transition juste après un but (ancien score + chrono impossible) : ne borne plus le début de la fenêtre du but (but à 60 s hors de « 64,1 – 76,9 s ») ;
  **P1-1377** [x] bandeau clair 11 px CRF 44 : « LIL:205:42 » séparé, paire « 42:1 » impossible ne justifie plus la séparation (faux 1–20), « GR4 » + score rendu au sigle (6 → 8 sur 8) ;
  **P1-1378** [x] « GRA Z- I LIL » (Tesseract) : chiffres lus comme lettres entre les deux noms connus → 2–1.
- Banc recréé (non versionné) : 8 vidéos 90 s (en ligne / sans tiret / clair, 11–13 px, CRF 38 / 44), 8 images chacune. RapidOCR : 61 → 63 justes sur 64 (reste
  l'image de transition à 64,1 s, ancien score lu, désormais sans effet sur la fenêtre du but) ; Tesseract : 1 image de plus, fausses < 65 % inchangées.
- Tests : 4 fichiers ajoutés (6 + 4 + 9 + 10 tests), aucun test existant modifié. Suite complète locale (Python 3.12 + RapidOCR) : 7 222 passés, 8 échecs
  ENVIRONNEMENTAUX (Tesseract 5.3.4 local, identiques sur le code d'avant le passage : p1_810, p1_567, p2_1285 ×3, p1_561, p1_551 ×2). CI GitHub verte sur
  `agent/p1-1375` … `agent/p1-1378` (empilées) avant chaque poussée sur main.
- Nouvelles lacunes : Tesseract bandeau clair 11 px CRF 44 : « 2Q » lu « 20 » pris pour le score de droite (2–20 à 60 %, 2–2 à 47 %), sous le seuil de retenue ;
  « GRA 2- LT LIL » (Tesseract) sans score ; « GR42:1LI1205:00 » (nom de droite ET chrono collés) sans score.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; « 20 » (2Q mal lu) collé devant le chrono pris pour un score (Tesseract) ;
  sonde hors OCR (rendements décroissants sur le bandeau : 63/64 sur le banc RapidOCR) — parcours multi-fichiers stats + vidéo, rapport exhaustif ; P1-644 (k = 1,3).

### 2026-12-24 ~23:40 – 2026-12-25 00:20 UTC (passage 516)
- Audit : CI de main en cours sur 4c2d760 au départ (91a0bc4 verte, puis 4c2d760 verte). Passage 515 terminé (journal poussé) ; aucun item EN COURS ; P2-1380 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items : **P2-1380** [x] sonde multi-fichiers de stats à la création du match (8 cas) : aucun défaut ; **P1-1381** [x] « 2Q » lu « 20 » devant le chrono → plus de faux 2–20 ;
  **P1-1382** [x] « GRA2:1LI1205:00 » (sigle de droite + chrono collés) → 2–1.
- Tests : 2 fichiers ajoutés (3 + 2 tests), aucun test existant modifié. Sous-ensemble OCR / score / période / chrono / noms local (Python 3.12 + RapidOCR) : 1 848 passés, 5 ignorés.
  CI GitHub verte sur `agent/p1-1382` (empilée sur `agent/p1-1381`) avant poussée sur main. NB : la CI dure désormais ~20 min (pas 2–3) ; la suite locale complète
  séquentielle dépasse 40 min dans cette session : préférer le sous-ensemble ciblé + CI.
- Nouvelles lacunes : aucune sur le parcours multi-fichiers de stats sondé. « GRA 2- LT LIL » (Tesseract) toujours sans score.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; sonde du rapport vidéo de bout en bout avec stats importées + vidéo réellement analysée
  (réconciliation buts codés / bandeau) ; P1-644 (k = 1,3).

### 2026-12-25 ~00:40–01:45 UTC (passage 517)
- Audit : CI de main en cours sur 38e0c03 au départ (4c2d760 verte, puis 38e0c03 verte). Passage 516 terminé (journal poussé) ; aucun item EN COURS ; P2-1385 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Sonde de bout en bout RÉELLE (priorité notée au passage 516) : TestClient sur `main:app`, `POST /matches` avec vidéo Q2 synthétique (PIL DejaVu Sans Mono Bold 20 px, 640×360,
  CRF 30, 90 à 150 s, 2-1 → 3-1 à 30 s → 3-2 à 60 s) + journal de stats, `AQUAMETRIC_OCR_BACKEND=rapidocr`, analyse complète, page résultat et /statistiques lues (script non versionné).
- Items : **P2-1385** [x] but codé à un instant où le score lu ne change pas → signalé ; **P2-1386** [x] but lu au tableau sans but codé proche → localisé ;
  **P2-1387** [x] but codé pour l'autre équipe que celle du but lu au même moment → signalé (côtés prouvés) ; **P1-1388** [x] côtés du bandeau jamais prouvés sous RapidOCR
  (« GRANVILLE2-1LILLE ») → prouvés (16 lectures sur 16 dans la sonde).
- Tests : 4 fichiers ajoutés (6 + 3 + 3 + 3 tests), aucun test existant modifié. Sous-ensemble lectures / cohérence / diagnostics / rapport (≈ 1 140 tests) : 2 échecs ENVIRONNEMENTAUX
  connus (Tesseract 5.3.4 local : p1_561, p1_567). CI GitHub verte sur chaque branche `agent/p2-1385`, `agent/p2-1386`, `agent/p1-1388` (empilées) avant poussée sur main.
- Nouvelles lacunes : aucune de plus sur ce parcours. Vérifié : avec des sigles « GRA » / « LIL » collés (« GRA3-2LIL »), les côtés sont désormais prouvés et
  `coded_team_side` rend « left » (les libellés `left_team` / `right_team` sont les noms saisis du match, pas le texte du bandeau).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; sonde bout en bout multi-fichiers vidéo (Q1 + Q2) + stats avec codage décalé d'une partie ; P1-644 (k = 1,3).

### 2026-12-25 ~01:40–02:40 UTC (passage 518)
- Audit : CI de main en cours sur abdf38e au départ (8ab6fd1 verte). Passage 517 terminé (journal poussé) ; aucun item EN COURS ; P2-1390 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Sonde de bout en bout RÉELLE (priorité notée au passage 517) : TestClient sur `main:app`, `POST /matches` avec Q1.mp4 + Q2.mp4 (PIL DejaVu Sans Mono Bold 20 px, 640×360,
  CRF 30, 90 s chacune, 0-0 → 1-0 → 1-1 puis 1-1 → 2-1 → 2-2) + journal `partie` / `video_s` relatif, Q2 codée 25 s trop tôt, `AQUAMETRIC_OCR_BACKEND=rapidocr`
  (RapidOCR à installer à part dans le venv : `uv pip install rapidocr-onnxruntime==1.4.4`).
- Items : **P2-1390** [x] lignes « partie 2 » rejetées à la création du match multi-fichiers → importées (décalages mesurés avant l'assemblage) ;
  **P1-1391** [x] instant négatif relatif à sa partie refusé ; **P2-1392** [x] refus pendant l'assemblage expliqué ; **P2-1393** [x] écart constant localisé.
  APRÈS (même sonde) : Q2 importée, « Écart constant d'environ 24 s … (de 96 s à 145 s de vidéo ; les 2 … avant concordent : décalage limité à ce morceau…) ».
- Tests : 4 fichiers ajoutés (2 + 3 + 1 + 3 tests), aucun test existant modifié. Sous-ensembles locaux (Python 3.12) : import / parties / nouvelle analyse 308 passés ;
  tests `partie` / `video_s` (150 fichiers) verts ; CI GitHub sur `agent/p2-1390`, `agent/p2-1392`, `agent/p2-1393` (empilées) avant poussée sur main.
- Nouvelles lacunes : aucune de plus sur ce parcours (buts candidats, fenêtres et changements de période justes sur les 2 fichiers).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; même sonde avec deux journaux (un par partie, sans colonne « partie », video_s relatif à
  chaque fichier : lu comme absolu ?) ; liens YouTube en 2 parties + journal « partie » ; P1-644 (k = 1,3).

### 2026-12-25 ~02:40–03:30 UTC (passage 519)
- Audit : CI de main en cours sur b0f6b4c au départ (verte ensuite). Passage 518 terminé ; aucun item EN COURS ; P2-1394 puis P2-1395 marqués et poussés avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Sonde (priorité notée au passage 518) : `POST /matches` avec Q1.mp4 (20 s) + Q2.mp4 (12 s) + Q1.csv / Q2.csv sans colonne « partie » (video_s relatif) → Q2 lue
  à 7 s / 11 s (dans la partie 1), import « 0 ligne rejetée », aucun avertissement. Même défaut depuis la page de codage après l'assemblage.
- Items : **P2-1394** [x] journal nommé comme sa partie vidéo → relatif reconnu (27 s / 31 s) et dit, ambigu gardé et signalé ; **P2-1395** [x] journal nommé
  autrement → incohérence périodes / instants signalée, rien de deviné.
- Tests : 1 fichier ajouté (6 tests), aucun test existant modifié. Local (Python 3.12) : 77 fichiers parties / video_s / fusion / nouvelle analyse = 362 passés, 3 ignorés.
  CI GitHub verte sur `agent/p2-1394` puis `agent/p2-1395` (empilée, test manifeste compris) avant poussée sur main. NB : le sous-ensemble « tout fichier
  mentionnant partie/merge » (324 fichiers) est trop long localement (> 1 h) : préférer un filtre sur les NOMS de fichiers de test + CI.
- Nouvelles lacunes : aucune de plus sur ce parcours (instants « m:ss » et classeurs .xlsx nommés comme la partie : vérifiés).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; sonde liens YouTube en 2 parties avec durées relevées + journaux par partie
  (P2-1395 côté YouTube : vérifier le message sur la page de codage) ; P1-644 (k = 1,3).
