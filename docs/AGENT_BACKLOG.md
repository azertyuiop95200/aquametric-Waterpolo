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

> **Archivage (passages 433 et 461)** : les items terminés avant le passage 452 (journaux avant le 453) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [ ] **P2-1238 TRACKING 3D : LECTURES DES NUMÉROS DE BONNET DÉPENDANTES DU MINUTAGE DES FILS OCR** EN COURS 2026-12-23 14:45 UTC (passage 483)
  `pipeline.py` décide à l'image k si le numéro d'une piste est « confirmé » (plus de lecture) d'après `t.numbers`, rempli par `harvest()` non bloquant :
  selon la vitesse des fils Tesseract, une piste est relue ou non → votes et identités différents d'une exécution à l'autre.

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
- [x] **P2-1213 FEUILLE PAR JOUEUSE + TABLEAU D'ÉQUIPES : INDICATEURS DU SEUL TABLEAU (EXCLUSIONS…) RAPPELÉS NULLE PART DANS LES SECTIONS** (passage 467)
  Après le rappel P2-1205 (sommes de la feuille), 2e rappel `id="<section>TableauEquipes"` « Tableau d'équipes importé aussi, indicateurs absents de la
  feuille par joueuse … — Exclusions commises : Caen 5, Sète 6. » (phrase finale dite une fois). `match_stats_routes` (boucle `_SHEET_SECTION_STATS`).
  `tests/test_box_and_team_sheet_section_notes_p2_1213.py` (2 tests).
- [x] **P2-1212 TABLEUR D'ÉQUIPES DE L'APPLI RÉIMPORTÉ : « RÉUSSITE AU TIR % », « ARRÊTS % » DITS « INDICATEUR NON RECONNU »** (passage 467) Ligne dont
  le libellé contient « % » : « pourcentage non importé (taux recalculé à partir des totaux du tableau) » ; totaux inchangés ; autres lignes inconnues :
  message P2-1198 inchangé. `analytics/team_sheet.read_team_sheet`. `tests/test_team_sheet_percent_rows_p2_1212.py`.
- [x] **P2-1211 COMPARATIF DU TABLEAU D'ÉQUIPES : « ARRÊTS % » SEULEMENT DANS LES POINTS CLÉS** (passage 467) Ligne « Arrêts % (arrêts / (arrêts + buts
  de l'adversaire)) » sous « Arrêts gardienne » (section « Tableau de totaux par équipe importé » et comparatif d'un tableau seul), même calcul et arrondi
  que `team_sheet.key_points` ; absente sans arrêts. Tableur `tableau_equipes.csv` inchangé (réimportable : une ligne calculée y serait « non reconnue »).
  `analytics/team_sheet.comparison_html`. `tests/test_team_sheet_save_rate_row_p2_1211.py` (2 tests).
- [x] **P2-1210 FEUILLE PAR JOUEUSE + TABLEAU D'ÉQUIPES : COMPARATIF 6 – 3 SANS RENVOI AU TABLEAU 7 – 3** (passage 467) En tête du comparatif de la
  feuille : `id="cmpFeuilleTableau"` « Un tableau de totaux par équipe est aussi importé (buts Caen 7 – 3 Sète, il compte des buts absents des lignes de
  joueuses) … Voir le tableau » (lien `#tableauEquipes`). `match_stats_routes._box_only_comparison`. `tests/test_box_comparison_points_to_team_sheet_p2_1210.py`.
- [x] **P2-1209 FEUILLE PAR JOUEUSE + TABLEAU D'ÉQUIPES : SCORE 7 – 3 DIT « SOMME DES BUTS DES JOUEUSES » (6 – 3)** (passage 467) Le score complété
  par le tableau (buts sans joueuse, `complete_goals` P0-926) était attribué à la feuille par joueuse (en-tête de la page d'analyse, « Feuille de totaux
  importée … buts », « Score final » du rapport exporté). Maintenant « tableau d'équipes importé, qui compte aussi des buts sans joueuse (feuille par
  joueuse : 6 – 3) » ; feuille seule : inchangé. `analysis_result_clean_v2._box_score_summary` (`goals_from_team_sheet`, `player_goals`), 2 templates.
  `tests/test_box_goals_from_team_sheet_said_p2_1209.py` (2 tests).
- [x] **P2-1208 RAPPORT EXPORTÉ (HTML / .ZIP) D'UN MATCH À FEUILLE PAR JOUEUSE : SEULEMENT « 5 JOUEUSES, BUTS 6 – 3 »** (passage 467) Tableaux
  `id="boxScoreTeams"` (totaux par équipe = somme des lignes, Arrêts % si `save_rate`) et `id="boxScorePlayers"` (une ligne par joueuse, colonnes
  fournies ; « – » = absent, jamais 0 ; temps de jeu / +/- / fautes par période renvoyés au rapport statistique). `analysis_result_clean_v2._box_score_summary`,
  `analysis_report_portable.html`. `tests/test_portable_report_box_tables_p2_1208.py`.
- [x] **P2-1207 FEUILLE PAR JOUEUSE SEULE : « ARRÊTS % » ABSENT DES POINTS CLÉS (ET DU COMPARATIF SANS BUTS ENCAISSÉS)** (passage 467) Points clés :
  « Arrêts % (arrêts / (arrêts + buts encaissés par les gardiennes)) : Caen 75 % (9/12) » (`save_rate`) ; feuille sans colonne buts encaissés :
  arrêts / (arrêts + buts de l'adversaire) comme le tableau d'équipes (P2-1199), aussi en ligne du comparatif et du tableur `comparatif_feuille`,
  seulement si TOUTES les lignes adverses donnent les buts (cellule vide = inconnu, jamais 0). `analytics/box_score.save_rate_vs_goals`, `key_points`,
  `comparison_html`, `teams_csv`. Avec un tableau d'équipes du même match, ses buts (buts sans joueuse) priment (`match_stats_routes._box_goals`,
  `team_sheet.complete_goals` : Sète 6/13 et non 6/12). `tests/test_box_save_rate_vs_goals_p2_1207.py` (4 tests).
- [x] **P2-1206 TABLEAU D'ÉQUIPES « STATISTIQUE ; A ; B » : LIGNES « 1re MI-TEMPS » / « MT2 » DITES « INDICATEUR NON RECONNU »** (passage 466) et le
  tableur `tableau_equipes.csv` (dit réimportable) perdait le score par mi-temps. Lues si les deux mi-temps somment au score (sinon « score par mi-temps
  non lu : 5 + 11 – 4 + 9 ≠ score 11 – 9 », « 2e mi-temps absente », jamais deviné) ; écrites dans le tableur quand il n'y a pas de score par période.
  `analytics/team_sheet.read_team_sheet`, `teams_csv`. Test dans `tests/test_team_sheet_halves_p2_1203.py`.
- [x] **P2-1205 FEUILLE DE TOTAUX PAR JOUEUSE SEULE : MÊMES SECTIONS TOUT EN « – »** (passage 466) Rappel P2-1204 avec les sommes par équipe des lignes
  lues (« Feuille de totaux importée (somme des lignes de joueuses…) — Arrêts gardienne : Caen 7, Sète 5 ») + « Statistiques individuelles » renvoie à
  « Feuille de match importée » (`id="joueusesFeuille"`). `match_stats_routes` (bloc `cmp_box`). Test dans `tests/test_team_sheet_defense_p2_1204.py`.
- [x] **P2-1204 TABLEAU D'ÉQUIPES SEUL : SECTIONS TIRS / SUPÉRIORITÉ / POSSESSIONS / PASSES / DÉFENSE TOUT EN « – »** (passage 466) alors que le tableau
  donne tirs, arrêts, exclusions, buts en supériorité… : en tête de chaque section concernée, `id="<section>Tableau"` « Tableau d'équipes importé (tel
  qu'importé… « – » : absent, jamais zéro) — Arrêts gardienne : Caen 6, Sète 9 · … Le contenu ci-dessous ne compte que les actions codées. » ; rien
  si le tableau ne donne aucun indicateur de la section ; jamais avec un codage. `match_stats_routes._SHEET_SECTION_STATS`, `_team_sheet_section_note`.
  `tests/test_team_sheet_defense_p2_1204.py` (3 tests).
- [x] **P2-1203 TABLEAU D'ÉQUIPES PAR MI-TEMPS : SCORE DE CHAQUE MI-TEMPS PERDU** (passage 466) « Caen MT1 ; Caen MT2 ; Sète MT1… » : seul le total
  était gardé, « Dynamique par période » disait « Aucune action codée ». `mi_temps` gardé (JSON relu), « Score par mi-temps (Caen – Sète) : 1re mi-temps
  5 – 4 · 2e mi-temps 6 – 5 » (statistiques, section du tableau, page d'analyse, rapport exporté via `periods_text`) ; jamais réparti en quarts.
  `analytics/team_periods._add_up`, `team_sheet.to_json/from_json/periods_text`. `tests/test_team_sheet_halves_p2_1203.py` (3 tests).
- [x] **P2-1202 TABLEAU D'ÉQUIPES SEUL : « COUVERTURE DES 12 FAMILLES » DISAIT « BUTS ET SCORE ○ NON MESURÉ »** (passage 466) sous un en-tête « 11 – 9 »
  importé. Familles données par le tableau → « ◐ Partiel — Tableau d'équipes importé : buts par équipe (totaux sans chronologie ni joueuse) — manque :
  codage action par action » ; absentes : « Non mesuré » ; familles mesurées par le codage / feuille par joueuse : inchangées.
  `analytics/advanced.with_team_sheet`, `cli.generate_report(team_sheet=)`, `match_stats_routes`. `tests/test_team_sheet_coverage_p2_1202.py` (3 tests).
  Vérifié au passage : tableaux PAR QUART (`team_periods.read`) signalent déjà les lignes non reconnues (« « Supériorités » non lu ») — rien à faire.
- [x] **P2-1201 RAPPORT EXPORTÉ (HTML / .ZIP) D'UN MATCH À TABLEAU D'ÉQUIPES : TABLEAU ABSENT, « AUCUN SCORE FINAL NE PEUT ÊTRE DÉDUIT »** (passage 465)
  Section `id="teamSheetReport"` (score, score par période, indicateurs « – » = absent, à vérifier, non lus) ; « Score final 11 – 9 : celui du tableau
  de totaux par équipe importé » (après la feuille par joueuse et le codage complet). `analysis_result_clean_v2._team_sheet_report`,
  `analysis_report_portable.html`. `tests/test_portable_report_team_sheet_p2_1201.py` (2 tests).
- [x] **P2-1200 « DYNAMIQUE PAR PÉRIODE » D'UN MATCH À TABLEAU D'ÉQUIPES SEUL** (passage 465) Seulement « Aucune action codée » alors que le tableau
  donne le score par période : `id="periodesTableau"` « Score par période (Caen – Sète) : P1 3 – 2 · … (tableau d'équipes importé, tel qu'importé) ».
  `match_stats_routes` (après `generate_report`). Test dans `tests/test_team_sheet_comparatif_p2_1199.py`.
- [x] **P2-1199 MATCH À TABLEAU D'ÉQUIPES SEUL : « COMPARATIF DES ÉQUIPES » TOUT EN « – » ET « PAS ASSEZ DE DONNÉES CODÉES »** (passage 465)
  Comparatif du tableau inséré en tête de la section (`id="cmpComparatifTableau"`, comme la feuille par joueuse P2-261 ; section de fin inchangée) ;
  points clés : réussite au tir (tirs donnés et ≥ buts) et % d'arrêts = arrêts / (arrêts + buts adverses). Jamais avec un codage.
  `match_stats_routes._box_only_comparison`, `analytics/team_sheet.key_points`. `tests/test_team_sheet_comparatif_p2_1199.py` (4 tests).
- [x] **P2-1198 TABLEAU D'ÉQUIPES : LIGNE / COLONNE NON RECONNUE PERDUE EN SILENCE** (passage 465) « Supériorités ; 7 ; 5 », « Possessions »,
  « Temps morts »… disparaissaient (le rapport disait ensuite « indicateur absent du tableau »). Maintenant dans `non_lus` : « « Supériorités » (7 / 5) :
  indicateur non reconnu, ignoré » / « colonne « Possessions » : … » (score, total, périodes, lignes vides non signalés) ; affiché dans la section
  « Tableau d'équipes importé » et le README de 07_statistiques. `analytics/team_sheet.read_team_sheet`. `tests/test_team_sheet_unknown_rows_p2_1198.py` (3 tests).
  Piste : lire « Supériorités » (occasions) comme `tirs_sup` ? NON (occasions ≠ tirs en supériorité) — laisser non lu.
- [x] **P3-1197 HISTORIQUE / « MON ÉQUIPE » : SCORE D'UN CODAGE D'UNE SEULE ÉQUIPE NON MARQUÉ** (passage 465) « Lille : aucune action codée, score non
  mesuré » comme « Vos matchs » (P3-81). `analysis_history.html`, `my_team.html`. Test P3-81 étendu à `/analysis-history` et `/my-team`.
- [x] **P3-1196 HISTORIQUE / « MON ÉQUIPE » : MATCH À TABLEAU D'ÉQUIPES SEUL SANS MENTION NI LIEN STATISTIQUES** (passage 465) « tableau d'équipes »
  (+ bouton Statistiques dans l'historique). `extensions.analysis_history_page`, `main.my_team_page`. `tests/test_team_sheet_lists_p3_1196.py`.
- [x] **P3-1195 « VOS MATCHS » : VIDÉO EN PLUSIEURS PARTIES NON SIGNALÉE** (passage 464) Colonne Vidéo « YouTube (3 liens) » / « Fichier importé
  (2 fichiers) » ; une seule partie : inchangé. `main._video_part_counts`, `matches.html`. `tests/test_matches_list_video_parts_p3_1195.py`.
- [x] **P3-1194 EN-TÊTE DU RAPPORT STATISTIQUE : DATE « 2026-11-14 »** (passage 464) Les autres pages écrivent « 14/11/2026 » : `analytics/report._date_fr`
  (date libre gardée telle quelle). `tests/test_stats_report_date_fr_p3_1194.py`.
- [x] **P2-1193 DOSSIER .ZIP D'UN MATCH YOUTUBE EN PLUSIEURS LIENS : 06_sources/source.txt NE DONNAIT QUE LE 1er LIEN** (passage 464)
  `06_sources/youtube_parts.csv` (partie, lien, video_id, debut_s — vide = non calé —, duree_s) + phrase du README, seulement à partir de 2 liens.
  `services/analysis_product.build_analysis_zip`. Test dans `tests/test_portable_report_youtube_parts_p2_1192.py`.
- [x] **P2-1192 RAPPORT EXPORTÉ D'UN MATCH YOUTUBE EN PLUSIEURS LIENS : PARTIES 2… PERDUES** (passage 464, entrée 3) « Source enregistrée » citait le
  seul 1er lien : toutes les parties listées dans l'ordre avec leur début (ou « non calé »), aussi dans 01_report du .zip. `portable_report_context`
  (+ `youtube_parts`), `analysis_report_portable.html`. `tests/test_portable_report_youtube_parts_p2_1192.py`.
- [x] **P2-1191 PAGE D'ANALYSE : « PAS ENCORE DE DONNÉES (IMPORTE OU CAPTURE LA VIDÉO) » ALORS QUE LA VIDÉO EST IMPORTÉE** (passage 464, entrées 1/2)
  Résumé « Analyse vidéo automatique » : « analyse de la vidéo importée en cours » (statut en file / en cours) ou « vidéo importée : aucune donnée
  automatique enregistrée (lancer ou relancer l'analyse) » ; sans vidéo : inchangé. `analysis_result_clean_v2.html`.
  `tests/test_auto_summary_imported_video_p2_1191.py`.
- [x] **P2-1190 RAPPORT EXPORTÉ D'UNE VIDÉO IMPORTÉE NON ANALYSÉE : « LE LIEN SEUL NE PERMET PAS D'OBSERVER LE MATCH »** (passage 464, match en
  2 fichiers vidéo + 2 fichiers de stats) Aucun lien n'existait : avis « Vidéo importée mais non analysée » (`id="importedVideoNotAnalysed"`) ; lien
  seul : avis inchangé (P1-326). `analysis_report_portable.html`. `tests/test_portable_report_imported_video_p2_1190.py`.
- [x] **P2-1189 « MEILLEURE PÉRIODE » COMPARAIT UNE PROLONGATION À UNE PÉRIODE DE 8 MIN** (passage 463, noté passage 462) « Meilleure période :
  P1, P2, P3 et P4 à égalité » (prolongation sans but) ou « Prol. 1 (3 buts) » : comparaison limitée aux périodes réglementaires dès qu'une prolongation
  est codée, avec « (périodes réglementaires ; prolongations, plus courtes, non comparées) » / « chaque période réglementaire ». Sans prolongation :
  inchangé. `analytics/report.py` (insights). `tests/test_best_period_overtime_p2_1189.py` (3 tests).
- [x] **P2-1188 LISTES DE MATCHS : « 5 ACTIONS CODÉES » COMPTAIT LA SÉANCE DE TIRS AU BUT** (passage 463, priorité du passage 462) Tableau de bord
  (« Reprendre »), « Vos matchs », historique, page équipe, bibliothèque, « Mon équipe » : « 2 actions codées + 3 tirs au but » (même règle que le
  bandeau P2-1187) ; match codé avec sa seule séance : « 5 tirs au but », lien Statistiques conservé. `main.CodedCount` (int + `shootout`, `label`),
  `_coded_counts` relit le CSV des seuls codages contenant `tirs_au_but`. `tests/test_coded_counts_shootout_p2_1188.py` (4 tests).
- [x] **P2-1187 « 15 ACTIONS CODÉES » COMPTAIT LA SÉANCE DE TIRS AU BUT** (passage 462, page du match relue contre la page d'analyse) Bandeau
  « statistiques codées » (page du match, rapport coach, intelligence, tactique…) : « 10 actions codées + 5 tirs au but (3 – 1, hors score) » ;
  JSON (`coded_stats_json`) : `actions` hors séance + `shootout_shots` / `shootout_goals`. `services/coded_stats_notice.py`,
  `_coded_stats_notice.html`. `tests/test_coded_notice_shootout_p2_1187.py` (3 tests). Laissé : historique (`_coded_counts`) compte encore tout.
- [x] **P2-1186 « CODER À LA MAIN : PROL. 5 0:00 » POUR UN TIR AU BUT REJETÉ** (passage 462, Chromium : match prolongations + séance) Défaut introduit
  par P2-1182 (avant : « P9 0:00 », faux aussi) : période 9 → « Tirs au but », pré-remplit l'option « TAB » de la page de codage.
  `match_stats_routes._recode_links_html / _recode_query`. Test ajouté à `test_coding_second_overtime_p2_1182.py`.
- [x] **P2-1185 « FORMAT VIDÉO OBSERVÉ (P1… P5) » DES MESURES AUTOMATIQUES** (passage 462) Période 5 / 6 lue au tableau → « Prol. 1 / 2 ».
  `static/automatic-video-measurements.js`. `tests/test_observed_periods_overtime_p2_1185.py`.
- [x] **P2-1184 « CHRONOLOGIE CODÉE » DE LA PAGE D'ANALYSE : PÉRIODE « 5 » / « 6 »** (passage 462) Tableau `codedTimeline` de
  `analysis_result_clean_v2.html` → « Prol. 1 / 2 » (TAB et 1–4 inchangés ; valeur `timeline.periode` inchangée).
  `tests/test_coded_timeline_overtime_p2_1184.py`.
- [x] **P2-1183 « P5 » RESTANT : TEMPS LU AU TABLEAU ET LISTES DE PÉRIODES DES FEUILLES** (passage 462, recherche des « P{n} » bruts) Chronologie
  vidéo « P5 2:00 (tableau) » et « reçue(s) : P1, P5 » (feuilles par joueuse / tableaux par période) → « Prol. 1 ». `analysis_result_clean_v2._add_board_clock`,
  `match_stats_routes._period_list`. `tests/test_period_labels_misc_p2_1183.py` (2 tests).
- [x] **P2-1182 PAGE « CODER LE MATCH » SANS 2e PROLONGATION** (passage 462, priorité du passage 461) Sélecteur « 1…5, TAB » : la période 6 ne pouvait
  pas être codée (ni corrigée sur place, ni pré-remplie par « Coder à la main ») ; liste affichait « 5 ». Options « Prol. 1 » (5) / « Prol. 2 » (6),
  libellés dans la liste, correction « 1 à 6 », `_recode_query` 1–6, liens « Coder à la main : Prol. 1 2:00 Lyon tir ». Valeurs enregistrées
  inchangées (5 / 6). `tests/test_coding_second_overtime_p2_1182.py` (3 tests) ; `test_coding_clock_edit_p2_484` : regex attendue [1-5] → [1-6]
  (comportement volontairement étendu, contrôle conservé).
- [x] **P2-1181 TABLEUR PAR PÉRIODE : « 5 » POUR LA PROLONGATION** (passage 462, noté P2-1179) Colonne « libelle_periode » (« P1 »… « Prol. 1 ») ajoutée en
  DERNIÈRE colonne ; « periode » numérique inchangée (relue par P2-490 / P2-491, vérifié par réimport). `stats_export.periods_csv`.
  `tests/test_periods_csv_label_p2_1181.py` (2 tests ; le README de 07_statistiques de l’export explique les deux colonnes).
- [x] **P2-1180 RAPPORT DU DOSSIER : « PÉRIODES 1…6 », « P5 02:00 », « PTAB 00:00 »** (passage 461, export .zip d'un match prolongations + séance)
  `01_report/report.html` (et la page d'analyse) écrivaient les numéros internes alors que le rapport statistique dit « Prol. 1 » et qu'une séance n'a
  pas de chrono. `coding_summary` donne `period_labels` (numéros `periods` inchangés), templates portable / clean_v2 l'utilisent ; chronologie
  unifiée : « Prol. 1 02:00 », « Tirs au but ». `services/unified_timeline._coded_match_time`. `tests/test_timeline_overtime_labels_p2_1180.py` (2 tests).
- [x] **P2-1179 TABLEUR PAR PÉRIODE ABSENT DU MENU « EXPORTER » DE LA PAGE STATISTIQUES** (passage 461) `statistiques_periodes.csv` existait (export
  .zip, page vidéo) mais pas dans ce menu : liens « Tableur par période » (+ Excel FR) ajoutés. `tests/test_stats_menu_periods_csv_p2_1179.py`.
  Noté, laissé : la colonne « periode » y vaut 5 / 6 pour « Prol. 1 / 2 » (numéros relus par l'import P2-490, ne pas changer sans colonne en plus).
- [x] **P2-1178 SÉANCE DE TIRS AU BUT ÉCRITE DANS LA COLONNE SITUATION REJETÉE** (passage 461, sonde du fichier de séance) Situation « Tirs au but »,
  « TAB », « Shootout », « PSO », « Shoot-out », période vide (ou « 5 » / « P5 ») et chrono vide : avant, chaque tir rejeté « periode manquante » /
  « chrono manquant » (séance perdue). Période « T.A.B. » (points) : avant « periode illisible ». Lus comme « TAB » en période (n° 9, chrono 0:00) ;
  avec un chrono écrit : lecture native inchangée ; action autre qu'un tir : toujours refusée. `app_bridge` (bloc SHOOTOUT_PERIODS).
  `tests/test_shootout_in_situation_column_p2_1178.py` (12 tests). Laissé : type « Shootout » / « Tir au but » (P2-361, refus expliqué).
- [x] **P2-1177 TABLEUR DES ÉQUIPES SANS LA SÉANCE DE TIRS AU BUT** (passage 461, export relu contre le rapport) Match nul 4–4 exporté sans vainqueur.
  3 lignes en fin de `statistiques_equipes.csv` (et Excel FR) seulement si une séance est codée : « Tirs au but : buts / tirs / vainqueur » ; tirs
  vides si seuls les buts sont codés (P1-258) ; vainqueur « oui / non » seulement s'il est acquis (P1-1176), sinon vide. `stats_export._shootout_rows`.
  `tests/test_teams_csv_shootout_p2_1177.py` (4 tests).
- [x] **P1-1176 « VAINQUEUR : LYON » AFFIRMÉ SUR UNE SÉANCE NON CONCLUE** (passage 461, match en 3 fichiers : 2 mi-temps + séance) Séance 3–2 après
  4 tirs chacune : l'en-tête disait « vainqueur : Lyon » alors que la cohérence disait « résultat pas encore acquis » (Nice pouvait égaliser). Le
  vainqueur n'est affirmé que s'il est acquis selon le règlement (`consistency.shootout_winner_acquired`, même règle que P2-1062), sinon « Lyon en tête,
  vainqueur non acquis d'après les tirs codés » ; séance codée avec ses seuls buts : inchangé. `tests/test_shootout_winner_not_acquired_p1_1176.py` (4 tests).
  Vérifié sans défaut : match 4 périodes + 2 prolongations + séance en 3 fichiers (score, périodes « Prol. 1/2 », séance hors score, tir en trop signalé,
  temps morts, supériorité, CSV équipes / joueuses cohérents avec la page).
- [x] **P2-1175 SITUATIONS « EM », « JP », « HALF COURT », « FRONT COURT », « ÉGALITÉ NUMÉRIQUE » INCONNUES** (passage 460, sonde des situations)
  Avant : tir rejeté « situation inconnue ». « EM » (extra man) = supériorité ; les autres = jeu placé. « Transition », « SH », « 7v6 », « EX », « PP »,
  « Set play » (P2-447) restent refusés. `SITUATION_SYNONYMS`. `tests/test_situation_wording_p2_1175.py` (11 tests).
- [x] **P2-1174 TYPES « 5M FOUL », « MUTUAL EXCLUSION », « ENTERS » / « LEAVES » INCONNUS** (passage 460, sonde des types) « 5m foul » / « 5 m foul » /
  « Five meter foul » / « Faute de penalty » = faute de penalty concédée (comme « Penalty foul » ; « Drawn » → équipe adverse) ; « Mutual exclusion »
  = double exclusion (même refus expliqué) ; « Enters » / « Leaves » = entrée / sortie. « Change », « In », « Out », « Drive » restent inconnus.
  `tests/test_type_wording_p2_1174.py` (11 tests). Sondes sans défaut : « Sub in / out », « Swim-off », « Sprint lost », « TO » (ambigu, refusé),
  « Challenge » / « VAR », « Turnover (bad pass) », « Ball under », « Penalty won / drawn », « Kickout drawn », « Double / Simultaneous exclusion ».
- [x] **P2-1173 ISSUES DE TIR « NETTED », « PARRIED », « SHOT BLOCKED », « MISSED HIGH », « HORS CADRE (AU-DESSUS) » REJETÉES** (passage 460, sonde
  des issues) Avant : « issue de tir inconnue », tir rejeté. Lues (but / arrêt / contré / hors cadre) ; « High », « Short », « Corner », « Air ball »
  seuls restent refusés ; « Saved - Corner » reste refusé (cellule issue + situation, décision P2-365, test inchangé). `ISSUE_SYNONYMS`.
  `tests/test_shot_outcome_wording_p2_1173.py` (17 tests). Vérifié : une ligne « Exclusion » / « Perte » / « Interception » avec une issue de tir
  (« but ») garde l'action, l'issue n'entre dans aucun compte et l'import le signale (« issue non utilisée … colonne décalée ? »).
- [x] **P2-1172 TIR « HIT THE BAR » / « OFF THE POST » / « UPRIGHT » / « POTEAU SORTANT » REJETÉ** (passage 460, sonde des issues) En ISSUE de tir
  (le type « Hit the bar » était déjà lu) : avant, « issue de tir inconnue », tir rejeté (réussite au tir surestimée). = poteau ; « Goal / In off the
  post » = but ; « Bar down » et « Frame » restent refusés (ambigus) ; sur une passe : jamais lus. `ISSUE_SYNONYMS`.
  `tests/test_post_bar_wording_p2_1172.py` (16 tests). Sondes sans défaut : « Ejection drawn », « Goalie save », « Brutality » (exclusion + penalty),
  « Shot clock violation », « Offside », « 2m violation », « Field block », « Exclusion with substitution », cartons refusés avec raison.
- [x] **P2-1171 TIREUSE DU PENALTY (« PENALTY TAKER », « TAKER », JSON « penalty: {taker: 5} ») NON LUE** (passage 460, priorité du passage 459)
  Avant : colonne listée non lue = but de penalty sans tireuse. `TAKER_HEADERS` (+ variantes bonnet, préférées au nom ; « penalty: {taker: {number}} »
  lu via `json_events._player_second_level`). Lue SEULEMENT si le type écrit est un penalty devenu tir de penalty (issue de tir) ; sur un penalty
  concédé / obtenu, ou un « Shot » + situation penalty : listée non lue comme avant ; différente de la joueuse de la ligne = ligne rejetée « qui a tiré
  le penalty ? » ; « oui » / « non » jamais une tireuse. `app_bridge._penalty_taker`. `tests/test_penalty_taker_p2_1171.py` (5 tests).
- [x] **P3-1170 LIENS « CODER À LA MAIN » : ÉQUIPE AFFICHÉE « A » / « B »** (passage 460, rapport statistique d'un match complet importé) Libellé
  « P1 2:19 A #10 tir rate » (code interne) au lieu de « Lyon » ; nom du codage / du match maintenant affiché, lien inchangé (« equipe=A »,
  pré-remplissage). `match_stats_routes._recode_links_html(…, names)`. Idem recouvrement entre fichiers « même instant que a.csv (P2 01:45, tir A) »
  → « tir Lyon » (`_overlap_team_names`, à l'import). `tests/test_recode_label_team_name_p3_1170.py` (4 tests).
- [x] **P2-1166 SPRINT « WIN » / « LOSS » REJETÉ** (passage 459, sonde des issues) Avant, « Sprint, Win » rejeté alors que « Won » était lu ; « Loss » =
  « Lost » (sprint retourné vers l'adversaire). `ISSUE_SYNONYMS`. `tests/test_sprint_win_loss_p2_1166.py` (2 tests). Sondes sans défaut : penalty
  « Drawn / Earned » et exclusion « Drawn » retournés vers l'équipe fautive ; interception / contre « Failed » refusés avec raison.
- [x] **P1-1165 TIR D'ISSUE « COMPLETE » COMPTÉ BUT** (passage 459, sonde des issues) « Shot, Complete » (mot de PASSE : colonne décalée ? tir cadré ?) était lu
  « réussie » puis « but » (P2-240) = but inventé au score. Refusé avec l'issue écrite (`app_bridge`, avant `_qualified_shot_issue`) ; « Successful » /
  « Réussi » sur un tir restent des buts ; « Complete » sur une passe reste réussie. `tests/test_shot_complete_not_goal_p1_1165.py` (7 tests).
- [x] **P2-1164 PASSE « UNSUCCESSFUL » / « FAIL » / « OUT » / « BLOCKED » REJETÉE** (passage 459, sonde des issues) Passe ou relance d'issue « Unsuccessful »,
  « Fail », « Failure », « Not completed », « Out », « Out of bounds », « Blocked » : avant, rejetée « issue de passe : ratee ou reussie » (alors que
  « Inaccurate », « Failed » étaient lus). Ajoutés à `PASS_FAILED_WORDS` (passe ratée). Tirs inchangés (« Unsuccessful » / « Fail » sur un tir : toujours
  refusés, issue précise demandée). `tests/test_pass_failed_words_p2_1164.py` (12 tests). « Shot, Complete » : voir P1-1165.
- [x] **P1-1163 GARDIENNE RANGÉE DANS L'OBJET « SAVE » D'UN TIR** (passage 459, sonde JSON) « event: Shot, result: Saved, save: {goalkeeper: 1} » (ou
  « {number, name} ») et colonnes « Save goalkeeper » / « Save goalie » / « Saving goalkeeper » : avant, non lues (arrêt sans gardienne). Synonymes de
  `gardienne`. `tests/test_save_goalkeeper_p1_1163.py` (6 tests). Sondes laissées volontairement : « penalty: {taker: 5} » (tireuse ou fautive selon
  l'issue ? non lu, listé), « block: {shooter: 9} » / « sprint: {opponent: 3} » (adversaire, listé non lu).
- [x] **P1-1162 ISSUE RANGÉE DANS L'OBJET DE L'ACTION → TIR REJETÉ « ISSUE MANQUANTE »** (passage 459, entrées 1/2, sonde JSON) « shot: {outcome: Goal} »,
  StatsBomb « shot: {outcome: {id: 97, name: Goal}} », « pass: {outcome: Complete} », colonnes « Shot outcome » / « Pass outcome » / « Pass result » :
  avant, colonne non lue et l'action REJETÉE (but perdu du score). Synonymes d'issue ajoutés ; objet de 2e niveau lu par sa SEULE clé de nom
  (`json_events._player_second_level`, l'id reste listé non lu ; objet sans nom : non lu comme avant). Deux issues différentes sur une ligne : rejetée
  (mécanisme existant). `tests/test_action_object_outcome_p1_1162.py` (6 tests).
- [x] **P1-1161 VICTIME DE LA FAUTE (« FOULED », « VICTIME », « FAUTE SUR ») ET « DRAWN_BY: {NUMBER} » NON LUS** (passage 459, entrées 1/2, sonde JSON)
  Exclusion « player: 7, fouled: 3 » / « drawn_by: {number: 3} » : avant, colonne non lue (exclusion provoquée perdue). Ajoutés à `DRAWN_BY_HEADERS` (+ variantes
  bonnet « _number / _no / _cap / _# », préférées au nom quand un objet JSON donne les deux) ; même règle que P1-964 (lue seulement sur exclusion / penalty
  concédé / faute, issue « obtenue » + provocatrice toujours rejetée). Nouveau : provocatrice écrite sur un tir / une passe = colonne listée non lue (avant :
  ignorée sans le dire). `tests/test_fouled_player_drawn_by_p1_1161.py` (12 tests).
- [x] **P1-1160 JOUEUSES RANGÉES DANS L'OBJET DE L'ACTION (JSON) + COLONNES « PASSER » / « PASS FROM »** (passage 459, entrées 1/2) JSON « shot: {shooter: 5,
  assist: 4} », « shot: {player: {number: 5}, assist: {player: {number: 4}}} », « pass: {passer: {…}, recipient: {…}} » : avant, colonnes « shot shooter »…
  listées non lues (but sans tireuse, passe décisive perdue, passe sans passeuse). `json_events._action_dict` : lu SEULEMENT si la clé de l'objet nomme le
  même type que l'action (« shot » sur un tir), chaque rôle une joueuse différente non écrite ailleurs ; « player » = joueuse de l'action, « passer » dans
  l'objet d'une passe = passeuse ; autres clés de l'objet listées comme avant ; type écrit « type: {id, name: Shot} » lu par son nom pour cette vérification. « passer: 5, recipient: 4 » au 1er niveau : lu. Colonnes « Passer », « Pass
  from », « Passed from », « Passing player » (+ number / name) : lues comme « Passeur » (P1-1150 : sur une passe, différente de la joueuse = rejetée).
  DÉCISION : `test_vague_headers_stay_unread` (P1-1140) et `test_ambiguous_headers_stay_unread` (P2-1132) ne listent plus « Passer » / « Pass from » (cas
  déplacés en tests positifs + rejet « qui a passé à qui ? » dans `tests/test_action_object_players_p1_1160.py`, 20 tests) ; « To », « Target », « Taken
  by », « Goal by » restent non lues.
- [x] **P1-1150 COLONNE « PASSEUR » / « ASSIST » SUR UNE LIGNE « PASSE » LUE COMME RECEVEUSE** (passage 458, entrées 1/2) Colonne joueur2 nommée passeuse
  (« Passeur », « Passeuse », « Assist », « Assisted by », « Assist # », « Passe décisive »…) : sur une passe de la joueuse 5, « 4 » devenait la RECEVEUSE
  (« 5 passe à 4 » = sens de la passe inventé, réseau de passes faux) ; « Passeur 5 » = « 5 passe à 5 » ; « Passeur 5 + Receveur 4 » rejetée « contradictoire ».
  `app_bridge._passer_on_pass` : sur une ligne « passe », même joueuse = rien à ajouter ; joueuse vide = c'est la passeuse ; autre joueuse = ligne rejetée
  avec la raison (« qui a passé à qui ? nommer « Receveuse » la colonne de la receveuse ») — jamais tranché. Bonnet et nom comparés (« 5 Durand » = « Durand »
  = « #5 » ; bonnet seul contre nom seul : rejeté). Colonnes neutres (« joueur2 », « Joueur 2 », « Player2 ») et receveuses inchangées. JSON « players:
  [{role: passer}, {role: receiver}] » : à côté d'une receveuse, « passer / passeuse » = joueuse de la passe (avant : passe sans passeuse).
  `tests/test_passer_column_on_pass_p1_1150.py` (34 tests).
- [x] **P1-1151 RECEVEUSE « RECEIVER: {NAME, NUMBER} » IDENTIFIÉE PAR SON NOM, BONNET NON LU** (passage 458, trouvé par sonde JSON) Le nom prenait la colonne
  receveuse et « receiver number » était listée non lue (receveuse « Durand » ≠ « 4 » ailleurs : deux joueuses dans le réseau de passes). `_header_map` : le
  bonnet de la receveuse passe avant son nom ; le nom est gardé comme nom (`j2_name_raw`), jamais recopié sur un tir. Idem « pass_recipient », « recipient »,
  colonnes CSV « Receiver » + « Receiver # ». `tests/test_receiver_cap_and_name_p1_1151.py`.
- [x] **P1-1152 JOUEUSE RANGÉE UN NIVEAU PLUS BAS DANS UN JSON NON LUE** (passage 458) « assist: {player: {number: 8}} », « pass: {recipient: {number: 4}} »,
  « goalkeeper: {player: {number: 1}} » : avant, « … [objet] » listé non lu (passe décisive / receveuse perdues). `json_events._player_second_level` : lu
  seulement si la colonne formée désigne une joueuse et que les valeurs sont simples ; colonne déjà écrite jamais remplacée ; « shot: {shooter: …} »,
  « location: {pos: …} » restent listés non lus. Test P2-757 `test_second_level_object_is_listed_never_silently_lost` mis à jour (l'objet est maintenant LU ;
  un objet plus profond reste listé non lu — garantie renforcée). `tests/test_json_player_second_level_p1_1152.py`.
- [x] **P1-1140 « RECEIVER # » / « RECEIVER NUMBER » LU COMME PASSEUSE DÉCISIVE ; « Pass to » / « Passe à » / « Destinataire » NON LUS** (passage 457,
  entrées 1/2) Trouvé par sonde : sur une ligne de TIR, le bonnet de la receveuse (« Receiver # », JSON « receiver: {number: 9} ») devenait la passeuse
  décisive (P1-1121 le rangeait avec « assist number ») = passe décisive inventée ; « Receiver » seule n'était lue que sur les passes (P2-228).
  `_canon_header` : bonnet d'un rôle receveuse -> `receiver_number` (dans `RECEIVER_HEADERS`). Lus aussi comme receveuse, sur les lignes « passe »
  seulement : « Pass to », « Passed to », « Passe à », « Passe vers », « Destinataire », « Receiving player », « Recipient player », « Receiver name »,
  « Receptor », « Ricevitore » (avant : colonne non lue, réseau de passes vide). Restent non lus (trop vagues) : « To », « Target », « Pass from »,
  « Passer ». Sonde XML Sportscode (groupe « Receiver # ») conforme. `tests/test_receiver_headers_p1_1140.py` (22 tests, 16 échouent sur main d'avant).
- [x] **P1-1130 JSON « PLAYERS: [{ROLE: SHOOTER, NUMBER: 5}, {ROLE: ASSIST, NUMBER: 4}] » NON LU** (passage 456, entrées 1/2) Liste d'objets joueuse
  étiquetés par rôle (« role / type / kind / function… », forme « player: {number} » ou « player: 5 » comprise) : avant, colonne « players [2 objets] » non lue
  = but sans tireuse, passe décisive et gardienne perdues (un seul objet : « players role / number » non lues). `json_events._role_list` : chaque objet
  devient une clé par rôle (puis P1-1121 lit « shooter number »). Jamais choisi : deux objets du même rôle, rôle = colonne statistique (« team »), objet
  sans rôle ; rôle déjà écrit dans l'action = colonne listée non lue (« players shooter number ») ; rôle inconnu (« fouled ») listé non lu. « position »
  exclue des clés de rôle (poste, pas rôle). `tests/test_json_role_player_list_p1_1130.py` (6 échouent sur main d'avant), dont même match plat / en liste.
- [x] **P1-1131 PASSEUSE ÉCRITE SEULEMENT PAR SON NOM PERDUE** (passage 456, trouvé par P1-1130) Colonnes « assist number » + « assist » : ligne sans bonnet
  mais avec le nom = passe décisive perdue sans le dire (joueuse et gardienne retombaient déjà sur leur nom, P2-464). Corrigé dans `merge` (app_bridge,
  avant P2-237) ; « - », « yes », numéro, équipe jamais passeuse. `tests/test_assist_name_without_cap_p1_1131.py`.
- [x] **P2-1132** (passage 456) En-têtes « Scored by », « Goalscorer », « Scorer name », « Saved by », « Assister » lus (avant : non lus). « Taken by »,
  « Pass from », « Goal by » laissés non lus (sens ambigu : coup franc ? action de passe ? équipe ?). `tests/test_scored_by_saved_by_headers_p2_1132.py`.
- [x] **P1-1133 JSON « PLAYERS: {SHOOTER: 5, ASSIST: 4} » NON LU** (passage 456) Objet qui range les joueuses par rôle, sous une clé « players /
  participants / involved / roles… » : avant, colonnes « players shooter » non lues. `json_events._role_dict` : lu seulement si chaque clé est un rôle de
  joueuse différent non déjà écrit ; sinon comme avant. « details: {shooter: 5} » (clé qui ne range pas des joueuses) inchangé.
  `tests/test_json_role_player_dict_p1_1133.py`.

- [x] **P1-1121 BONNET ÉCRIT « <RÔLE> NUMBER » NON LU (« SHOOTER: {NUMBER: 5} »)** (passage 455, entrées 1/2) JSON « shooter: {number: 5} » (colonne
  « shooter number »), CSV « Shooter number », « Scorer # », « Shooter cap », « Buteuse bonnet », « Player2 number », « Goalie jersey » : non lus = buts
  sans tireuse, passes décisives perdues (seules « player number », « assist number » et « … numero » étaient lues). `_canon_header` : suffixe de bonnet
  retiré SEULEMENT si le reste désigne une joueuse (joueuse / joueur2 / gardienne), ramené à la colonne de bonnet du rôle (prime sur le nom, P1-54 :
  « shooter: {name, number} » = bonnet). « Event number », « Team number », « Action # » jamais lus comme type / équipe.
  `tests/test_role_number_headers_p1_1121.py` (10 échouent sur main d'avant).
- [x] **P1-1120 COLONNES « JOUEUR 1 / JOUEUR 2 », « PLAYER 1 / PLAYER 2 » NON LUES** (passage 455, entrées 1/2 ; trouvé par un essai différentiel
  CSV / XML timeline / JSON) « Joueur 1 » / « Player 1 » non lue = TOUTES les actions sans joueuse ; « Joueur 2 », « Joueuse 2 », « Player 2 », « Player2 »
  non lue = passes décisives, receveuses et exclusions provoquées perdues (colonne seulement listée « non lue »). La 2e colonne est la colonne documentée
  `joueur2` (sens selon le type, ignorée sur les autres) : synonymes ajoutés (`HEADER_SYNONYMS`). « Second player », « Fouled by », « GK » laissés non lus
  (sens ambigu). `tests/test_numbered_player_columns_p1_1120.py` (6 échouent sur main d'avant) : 5 en-têtes + même match en CSV / XML Sportscode / JSON
  (générateurs P1-1040 passes et P1-1050 gardiennes) = mêmes statistiques. Sondes hors dépôt sans défaut : générateurs P1-1020 / 1040 / 1050 / 1060 en XML et
  JSON, vocabulaire anglais (Shot / Goal / Steal / Sub in…), périodes « OT1 » ; P1-1020 / 1040 / 1050 en .xlsx (texte, nombres, heures) ; 30 libellés de
  période (« 1st Quarter », « 1er QT », « 2nd half » refusé à raison) ; XML par équipe nommés « Granville.xml » / « Nice.xml ».

- [x] **P2-1072 « AJOUTER » UN QUART À UN CODAGE ENREGISTRÉ ≠ IMPORTER LES QUARTS ENSEMBLE** (passages 450–451, entrée 2) Quarts importés un par un (mode
  « Ajouter ») : un quart sans contre-attaque ni supériorité écrite, ajouté après (ou avant) un quart qui en code, rendait ses tirs « situation non codée » ;
  importés ensemble : « jeu placé » (P1-963). Corrigé par la piste du passage 450 : table nouvelle `MatchStatSheetForms` (create_all, révision du codage où
  elle a été écrite ; caduque dès que le codage change ailleurs) avec `{forme (+ #équipe) : situations écrites ?, complete}`. `merge_csv_files(prior_forms=,
  forms_out=)` → `_mark_uncoded_situations` : forme déjà codée = quart codé ; codage existant fait seulement de feuilles de formes désormais codées = ses tirs
  rouverts (et un « non codée » posé par l'import précédent est retiré). Sans forme enregistrée, ou fichier complet d'un autre staff : P1-345 inchangé.
  Sonde : 120 matchs × ordres au hasard (quarts, équipe × quart) + 80 en mi-temps : 0 écart. `tests/test_add_quarter_keeps_sheet_form_p2_1072.py` (route comprise).
- [x] **P1-1090 FEUILLES PAR JOUEUSE D'UN QUART (OU D'UNE MI-TEMPS) AJOUTÉES UNE PAR UNE : JAMAIS ADDITIONNÉES** (passage 452, entrée 2 ; piste de P1-1083)
  « Q1.csv » importé, puis « Ajouter » « Q2.csv », « Q3.csv », « Q4.csv » (ou « MT2.csv » après « MT1.csv ») : avant, chaque feuille ajoutée était réunie à la
  feuille enregistrée, refusée « valeurs différentes » : les totaux restaient ceux du 1er quart. Table nouvelle `MatchBoxPeriodSheets` (create_all) : les
  feuilles d'une période (FICHIER nommé par sa seule période, sans équipe : `_lone_period_key`) sont gardées telles quelles avec l'empreinte de la feuille
  enregistrée (caduques dès qu'une autre feuille est importée) ; dès que toutes les périodes sont là : `box_score.sum_periods` / `sum_halves` (même somme que
  l'import ensemble). Tant qu'une période manque, RIEN n'est additionné : point à vérifier à l'import et phrase ajoutée au bandeau du rapport
  (`_box_period_note` : « feuille par joueuse d'une partie du match seulement — reçue(s) … manque(nt) … »). Même quart ajouté deux fois : réuni comme avant
  (jamais compté deux fois). Sonde : 40 matchs × ordre au hasard (quarts / mi-temps, joueuses absentes d'un quart) : feuille identique à l'import ensemble.
  `tests/test_period_player_sheets_added_one_by_one_p1_1090.py` (2 sur 3 échouent sur main d'avant). Message P1-1083 mis à jour (assertions inchangées).
- [x] **P1-1091 TABLEAUX D'ÉQUIPES D'UN QUART AJOUTÉS UN PAR UN : REFUSÉS ; « MT1.csv » SEUL LU COMME LE MATCH SANS UN MOT** (passage 452, entrée 2)
  Même défaut pour les tableaux de totaux par équipe (score, tirs, exclusions…) : Q2 ajouté à Q1 = 400 « scores différents ». Table nouvelle
  `MatchTeamPeriodSheets` (tableaux lus + texte, empreinte du tableau enregistré) ; Q1–Q4 : `team_sheet.sum_periods` ; MT1 + MT2 : même jointure que l'import
  ensemble (`bundle.join_halves`). Tant qu'une période manque : tableau enregistré inchangé + note « tableaux d'équipes d'une partie du match seulement »
  dans ses points à vérifier. « MT1.csv » seul : note « tableau d'une seule mi-temps, d'après son nom ? » (comme un quart seul). Sonde : 40 matchs, ordre au
  hasard, indicateurs absents de certains quarts : tableau et « non lus » identiques à l'import ensemble. `tests/test_team_period_sheets_added_one_by_one_p1_1091.py`.
- [x] **P2-1093 INTERCEPTION SANS LA PERTE ADVERSE (CODAGE MÉLANGÉ) NON SIGNALÉE** (passage 452, entrées 1/2) Reste « interceptions sans perte adverse codée » :
  la définition (une interception = une perte adverse ?) n'est PAS tranchée ni appliquée (rien n'est ajouté aux pertes). Contrôle de cohérence n° 7
  (`consistency.checks`) : quand une équipe code certaines interceptions AVEC la perte adverse au même instant (même période, ±2 s) et d'autres SANS, les
  secondes sont signalées (« perte oubliée ? Pertes de balle de X peut-être sous-comptées »). Jamais si l'équipe ne les code jamais ensemble.
  `tests/test_steal_without_turnover_p2_1093.py`. 844 tests (interceptions + cohérence) verts.
- [x] **P1-1100 FEUILLE PAR JOUEUSE D'UN QUART IMPORTÉE AVEC LES ACTIONS, AUTRES QUARTS AJOUTÉS ENSUITE : JAMAIS ADDITIONNÉS** (passage 453, entrée 2)
  « actions.csv » + « Q1.csv » (feuille par joueuse) importés ensemble, puis « Ajouter » « Q2.csv »… : le chemin « actions + feuille » ne gardait pas la feuille
  d'une période (`lone_keys` exigeait `not sources`, `_save_box_period_sheets` absent après `_save_box_score`) : chaque quart ajouté était refusé « valeurs
  différentes » alors que le point à vérifier P1-1083 promettait la somme. Corrigé (deux lignes) ; même somme qu'import sans actions.
  `tests/test_period_player_sheets_with_actions_p1_1100.py` (échoue sur main d'avant).
- [x] **P1-1101 TABLEAUX D'ÉQUIPES « Q1.csv » IMPORTÉS AVEC DES ACTIONS : MATCH ENTIER SANS UN MOT, FAUX ÉCART, QUARTS AJOUTÉS REFUSÉS** (passage 453, entrée 2)
  Chemin « tableau d'équipes à côté des actions » (P2-794) : « actions.csv » + « Q1.csv » (tableau Statistique / équipes) enregistrait le quart comme le match
  entier sans note, le comparait à TOUT le codage (« buts de la feuille 2 – 1, codés 9 – 7 : écart ») ; « Q2.csv » ajouté ensuite (codage existant) était refusé
  « scores différents » et lui aussi comparé au match ; Q1…Q4 importés ensemble avec les actions : refusés. Corrigé dans le chemin `side_sheets` avec la règle
  P1-1091 (`_lone_period_key`, `MatchTeamPeriodSheets`) : gardés, additionnés quand toutes les périodes sont là (même tableau que l'import sans actions), note
  « tableau d'un seul quart » / « partie du match seulement » sinon ; un QUART est comparé aux seuls buts codés de son quart (`sheet_periods`).
  (LIMITE levée par P1-1102 : une mi-temps est comparée à ses deux quarts.)
  `tests/test_team_period_sheets_with_actions_p1_1101.py` (3 tests, tous échouent sur main d'avant). 1 113 tests feuilles / tableaux / périodes verts.
- [x] **P1-1102 TABLEAU D'ÉQUIPES D'UNE MI-TEMPS À CÔTÉ DES ACTIONS COMPARÉ AU MATCH ENTIER** (passage 453, entrée 2) « MT1.csv » (tableau d'équipes)
  ajouté à un codage : « buts de la feuille 5 – 3, codés 9 – 7 : écart » (faux). `app_bridge.team_sheet_conflicts` accepte maintenant une période OU un tuple
  de quarts (MT1 = P1–P2, MT2 = P3–P4 ; message « MT1 (P1–P2) ») ; « MT2.csv » ajouté ensuite additionné comme sans actions. Une vraie erreur reste dite.
  `tests/test_team_half_sheets_with_actions_p1_1102.py` (2 tests, échouent sur main d'avant).
- [x] **P1-1103 FEUILLE D'UNE PARTIE DU MATCH : MAUVAIS NOM DANS LA NOTE ET COMPARÉE À TOUT LE CODAGE** (passage 453, entrée 2) (a) Périodes ajoutées une par une
  dans le désordre (« Q3.csv » puis « Q1.csv ») : la note disait « totaux affichés : ceux de Q1.csv » (plus petite période) alors que la feuille enregistrée est la
  1re importée (Q3) ; même erreur pour les tableaux d'équipes (P1-1091 / P1-1101). La période affichée est maintenant gardée (`"shown"` dans
  `MatchBoxPeriodSheets` / `MatchTeamPeriodSheets`, `_shown_period`, ancien état : plus petite période comme avant). (b) Feuille par joueuse d'un quart à côté d'un
  codage : comparée à TOUT le match (« 1 but sur la feuille, 2 dans le codage ») + « la feuille couvre le match entier », contraire à la note : comparée maintenant aux
  seules actions codées de sa période (mi-temps : ses deux quarts), dit sous la note. `tests/test_partial_period_sheet_shown_and_compared_p1_1103.py` (3 tests,
  échouent sur main d'avant). 1 392 tests feuilles / tableaux / périodes verts.
- [x] **P1-1104 TABLEAU D'ÉQUIPES D'UNE PARTIE DU MATCH COMPARÉ À TOUT LE CODAGE (RAPPORT + EXPORT)** (passage 453, entrée 2) Même défaut que P1-1103 (b)
  pour la section « Tableau de totaux par équipe importé » et le README de l'export : Q1 ajouté à un codage, Q2 ajouté, Q3 / Q4 absents = « score du tableau
  2 – 1, buts codés 9 – 7 » et tirs comparés au match. `_team_sheet_scope` : tant qu'une période manque, comparé aux seules actions codées de la période
  affichée (mi-temps : ses deux quarts), dit « tableau comparé aux seules actions codées en P1 ». `tests/test_partial_team_table_compared_to_its_quarter_p1_1104.py`.
- [x] **P2-1105 FEUILLES PAR JOUEUSE DE QUELQUES PÉRIODES IMPORTÉES ENSEMBLE (« Q1 » + « Q2 ») : ERREURS ET MESSAGE FAUX** (passage 453, entrée 2) Avant :
  réunies ligne à ligne (les lignes du 2e quart « ignorées, valeurs différentes » en erreurs) + « période(s) non lue(s), déclarer la période » alors que les
  périodes étaient lues et gardées (P1-1090). Maintenant (aucune feuille enregistrée) : feuille du 1er quart affichée, aucune erreur, note « gardées pour P1, P2 ;
  manque(nt) P3, P4 » ; Q3 + Q4 ajoutés ensuite = somme exacte. `tests/test_some_period_sheets_together_p2_1105.py` (échoue sur main d'avant).
- [x] **P2-1110 TABLEAUX D'ÉQUIPES DE QUELQUES QUARTS : « DÉCLARER LA PÉRIODE » ALORS QU'ELLE EST LUE** (passage 454, entrée 2) « Q1.csv » + « Q2.csv » + « Q3.csv »
  (tableaux d'équipes aux scores différents), avec ou sans actions : refus / note « scores différents … déclarer la période de chaque fichier », alors que la
  période de chaque fichier était lue dans son nom et que la déclarer ne suffisait pas (P4 manquante). Refus inchangé (P2-1106, décision humaine), mais la raison
  dit maintenant « Périodes lues dans les noms des fichiers : P1, P2, P3 ; manque(nt) : P4 » et comment compléter (`_lone_periods_hint`, 3 endroits : sans
  actions, à côté des actions, somme = score codé). `tests/test_some_team_period_tables_said_p2_1110.py` (2 sur 3 échouent sur main d'avant).
  Sonde gardée hors dépôt : 110 matchs, actions + feuilles par joueuse Q1–Q4 importées en groupes au hasard (1er groupe = création du match, suivants
  « Ajouter ») : feuille, codage et bandeau identiques à l'import ensemble (0 écart). (Joueuse absente d'un quart = colonnes non additionnées : voulu, P2-519.)
- [x] **P2-1111 FEUILLE(S) D'UNE PÉRIODE « AJOUTÉE(S) » À UNE FEUILLE DU MATCH ENTIER : MÉLANGÉES, MESSAGE FAUX** (passage 454, entrée 2 ; trouvé par la sonde
  P2-1110) Match créé avec une feuille par joueuse du match entier, puis « Ajouter » « Q2.csv » (ou Q1 + Q2 + Q3, ou « MT1.csv ») : réunies ligne à ligne
  (valeurs du quart « ignorées » en erreurs ; une joueuse absente de la feuille du match ajoutée avec les totaux d'UN quart comme ceux du match) et message
  « période(s) non lue(s), déclarer la période » ou « ajouter les autres une par une : elles seront additionnées » (faux : aucune période gardée). Maintenant :
  rien n'est mélangé, la feuille enregistrée reste inchangée, point à vérifier « période(s) … lue(s) dans leur nom ; Non ajoutée(s) : une feuille du match
  ENTIER est déjà enregistrée… importer ensemble toutes les feuilles en « Remplacer » ». `tests/test_period_sheets_added_to_full_sheet_p2_1111.py`.
- [x] **P2-1112 TABLEAU D'ÉQUIPES D'UN QUART « AJOUTÉ » À UN TABLEAU DU MATCH ENTIER : REFUS SANS EXPLICATION** (passage 454, entrée 2) Tableau du match
  enregistré, puis « Ajouter » « Q2.csv » (avec ou sans actions) : refus / note « scores différents … déclarer la période » sans dire que la période était lue
  ni que le tableau du match restait inchangé. Refus inchangé ; la raison dit « Périodes lues… P2 ; manque(nt) P1, P3, P4. Un tableau du match ENTIER est déjà
  enregistré : des tableaux de période ne s'additionnent pas à lui (il reste inchangé) » + comment faire (« Remplacer » puis « Ajouter »).
  `tests/test_quarter_table_added_to_full_table_p2_1112.py`. Sonde : 80 matchs, actions + tableaux d'équipes Q1–Q4 (indicateurs au hasard) ajoutés un par
  un dans un ordre au hasard : tableau identique à l'import ensemble, aucun faux écart (0 défaut).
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
- [x] **P1-923** « Quart ; Granville ; Cherbourg » puis une ligne par quart : refusé. Score cumulé ou par quart : décidé par le total ou par un score qui baisse,
  sinon non lu. Ligne « TAB » : jamais dans le score.
- [x] **P1-924** Bonnet écrit sur la seule ligne du 1er quart (cases fusionnées enregistrées en CSV) : feuille refusée. Lu si le quart avance.
- [x] **P1-925 UN FICHIER (OU UNE FEUILLE) PAR JOUEUSE** « 5 Ana.csv » : totaux refusés, journal importé avec tous les buts « sans joueuse ».
  `analytics/player_file.py` : bonnet lu seulement en tête du nom et suivi d'un nom, ou annoncé (« n°5 »). `tests/test_player_files_p1_925.py`.
- [x] **P1-928 à P1-931** Liste de buts (« Buteuse » sans colonne action) ; « Q1 7:30 » dans une seule case ; journal sans temps à côté d'une feuille de totaux ; grille à
  croix et colonne par équipe sans temps ; colonne « Nombre » (« But ; 3 »). `tests/test_simple_lists_p1_928.py`.
- [x] **P1-933** Totaux par joueuse et par MI-TEMPS : seule la 1re était gardée. Somme des deux (case vide dans l'une : statistique vide). `box_score._sum_halves`.
- [x] **P1-934** Feuille de totaux de plusieurs matchs (« Adversaire » : Cherbourg, Lille) : seul le 1er était gardé. Refusée avec la raison.
- [x] **P2-936 NOTES DE TÉLÉPHONE** « Q1 7:30 Granville 5 But », « 5 Ana : 3 buts, 5 tirs » : fichier refusé. `analytics/free_text.py` (appelé par `flatten_unread`, .txt / .csv / .tsv) :
  journal ou totaux ; une ligne de journal non comprise est refusée et listée à son numéro ; un total dont une ligne n'est pas comprise : rien n'est lu.
  Messages WhatsApp recopiés, « (passe de 7) », tableau aligné avec des espaces : lus ; « Score final 4-2 » au milieu de totaux : listé, non lu.
  RESTE : « 5 Ana : 3/5 », « 1-0 Granville 5 » (but sans le mot), « Buts : Ana 3, Léa 2 ».
- [x] **P2-937 TOTAUX D'ÉQUIPES PAR MI-TEMPS** : somme des deux, score par quart dit inconnu ; « 3-2 puis 5-4 » sans total (cumulé ou non ?) : non lu. `team_periods._halves_as_quarters`.
- [x] **P1-939 TEMPS ÉCOULÉ DEPUIS LE DÉBUT DU MATCH** (« 17:00 » = 3e quart) : toutes les actions après le 1er quart refusées. Ramené à chaque quart si toutes les lignes
  concordent avec leur quart ; sans colonne quart, seulement si le temps ne baisse jamais et atteint le 4e quart, et c'est dit. `journal_layout.match_elapsed`.
- [x] **P1-940 / P1-941 « MINUTE » ENTIÈRE, OU TEMPS VIDÉO SEUL (export Sportscode / Nacsport compris)** : fichier refusé, buts compris. Actions COMPTÉES comme un journal sans temps
  (P0-926), jamais datées, avec la marche à suivre ; si le tableau a été lu dans la vidéo, elles restent datées comme avant. `untimed_journal.read(loose=…)`.
- [x] **P1-943** « Coach Paul ; 0 ; 0 » dans une feuille de totaux : comptée comme une joueuse. Ignorée si elle ne porte aucune statistique.
- [x] **P1-947** Deux fichiers sans temps notant les mêmes actions : comptées deux fois sans un mot. Dit (rien n'est retiré).
- [x] **P2-948** Feuilles par joueuse de DEUX matchs (fichiers ou onglets) : seule la 1re était gardée, l'autre listée ligne à ligne. Refusées avec la raison dès 4 joueuses
  contradictoires et la moitié des lignes ; une simple faute de saisie, ou des noms de quart (P2-516), restent listés comme avant.
- [x] **P2-949** Journal avec « Mi-temps » au lieu du quart : le refus dit maintenant pourquoi et quoi faire (la mi-temps ne donne pas le quart).
- [x] **P2-950** Score courant en deux colonnes (« Score A ; Score B ») : contrôlé contre les buts codés (un but manquant est signalé). `journal_layout.score_pair`.
- [x] **P2-951** Colonne « Couleur » (« Blanc / Bleu ») sans colonne équipe : lue comme l'équipe, avec la couleur de bonnet déclarée.
- [x] **P1-955** Onglet ou fichier d'UNE joueuse avec « Q1 ; Q2 ; Q3 ; Q4 ; Total » : refusé. Lu ; total différent de la somme des quatre quarts : non lu. `player_file.as_box`.
- [x] **P1-959** Un onglet ou un fichier par action (« Buts », « Exclusions ») SANS temps : refusé alors que le même avec chrono était lu. `untimed_journal._clocked`.
- [x] **P1-960** Deux journaux côte à côte, un par équipe : refusés. `journal_layout.side_by_side` (les deux titres doivent nommer les deux équipes).
- [x] **P1-961** Deux tableaux sans titre l'un sous l'autre et une seule équipe déclarée : toutes les joueuses à cette équipe, sans un mot. Dit.
- [x] **P2-962** « Buts Q1 »… additionnées dans « Buts » n'étaient pas moins listées « colonnes non lues ». Corrigé.
- [x] **P1-964** Colonne « Provoquée par » / « Drawn by » (adversaire qui a obtenu l'exclusion, le penalty, la faute) : non lue. Comptée en exclusion ou penalty obtenu.
- [x] **P1-919** Un fichier par équipe et par quart (« Granville Q1.csv », « Q2_Cherbourg.csv ») : refusé. Lu si le nom ne contient QUE le nom exact d'une équipe, une période, une date et
  des mots neutres. « match_q2 » et « Granville 2 » restent refusés (P2-51).
- [x] **P1-920** Un fichier par action (« buts.csv », « exclusions.csv ») sans colonne action : lu. « tirs.csv » non (issue inconnue).
- [x] **P1-907** Tableau croisé actions × joueuses (« Granville ; 5 - Ana ; 7 - Zoé »), et tirs détaillés par résultat sans colonne « Tirs » (somme dite, seulement si buts,
  arrêtés ET manqués y sont). « ; 1 ; 2 ; 3 ; 4 » reste refusé : bonnets ou périodes ?
- [x] **P1-908** Cases tenues à la main : bâtons « III » / « ||| » (« ||| » était effacé SANS le dire), « 3 (dont 1 pen.) », « 3 buts ». « 3 (1) », « IV », « x » restent refusés.
- [x] **P1-909** « Tirs (buts/total) », « 3/6 (50 %) », sigles à points. « P.D. » était compté comme penalties obtenus (le défaut de P1-896, avec des points). Colonnes « Zone + »,
  « Penalty » seules : toujours non lues, mais le rapport dit comment les écrire. P1-906 à P1-909 : `tests/test_totals_by_period_p0_906.py`.
- [x] **P1-912** Grille à une colonne par action (croix ou bonnet dans la case). Deux croix = ligne refusée, sauf « Tir » + « But ».
- [x] **P1-913** « But (passe 7) » : BUT rejeté. « 5 (7) » ou « 7->5 » dans la case bonnet : joueuse « 5 (7) » inventée ; but gardé, joueuse non attribuée, dit en note. Au passage : les
  numéros de ligne des refus étaient décalés dès qu'un CSV avait une ligne vide. P0-910 à P1-913 : `tests/test_journal_layouts_p0_910.py`.
- [x] **P1-915** Abréviations de l'application elle-même non relues (« Excl. com. », « Pen. concédés », « Buts c-a. ») ; « 6c5 tirs » ; « Buts par quart-temps » en titre ; arrêts « 8/15 ».
- [x] **P1-916** « Équipe », « Banc », « Coach » dans la case bonnet d'une action : plus une joueuse.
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
- [x] **P1-966** Tir écrit AVANT un temps mort au même instant : compté « suivi d'un tir ». Corrigé (ordre des lignes).
- [x] **P2-967** Plaque tournante à égalité : les 2 ou 3 joueuses sont nommées.
- [x] **P2-968** Tri des tableaux du rapport : « – » passait en tête du tri croissant, les totaux d'équipe se mêlaient aux joueuses, « 12:45 » trié comme 12, second tableau trié sur la mauvaise
  colonne. `tests/test_sortable_tables_p2_968.py` (Chromium).
- [x] **P2-970** Classeur à un seul onglet « 5 Ana » : la joueuse de l'onglet est lue. **P2-971** « Statistique ; Ana ; Léa ; Zoé » (une colonne par prénom) lu (`player_file.names_in_columns`).
- [x] **P2-972** Feuille de totaux seule : la section Score disait « buts non mesurés, importer la feuille des buts » sous un en-tête « 4 – 2 ». Score final repris ; une seule équipe : dit ce qui manque.
- [x] **P1-973** En-têtes « Q1 Buts », « Buts 1er quart », « Q1 B ; Q1 T », quarts sur une ligne au-dessus, « Buts MT1 », « Buts/Tirs Q1 », « Arrêts/Tirs », « Passes réussies/tentées », « dont pen. » :
  refusés ou non lus (`quarter_columns.tidy`). **P1-974** « J1 ; J2 ; J3 ; Total » : total de saison pris pour le match ; refusé avec la raison.
- [x] **P1-975** Compte rendu « Granville 4 - 2 Cherbourg / Buteuses Granville : Ana (3), Léa » lu (`free_text._scorers`) ; « Ana 3 » sans le mot « buteuse » ni résultat concordant : non lu.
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


### 2026-12-22 ~08:40–09:15 UTC (passage 453)
- Audit : CI de main en cours au départ (1142ab9). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 : décisions humaines.
- Angle : priorités du passage 452 — feuilles d'une période importées AVEC des actions (chemin `sources` / `side_sheets`), puis comparaisons au codage d'une feuille
  d'une partie du match.
- **P1-1100** (feuille par joueuse d'un quart importée avec les actions : quarts suivants additionnés), **P1-1101** (tableaux d'équipes « Q1.csv » avec actions :
  gardés, additionnés, comparés à leur quart), **P1-1102** (tableau d'une mi-temps comparé à ses deux quarts), **P1-1103** (note : nom de la feuille vraiment
  affichée ; feuille par joueuse partielle comparée aux actions de sa période), **P1-1104** (même chose pour le tableau d'équipes, rapport + export),
  **P2-1105** (quelques feuilles par joueuse ensemble : sans fausses erreurs). **P2-1106** essayé puis retiré (contredit 4 tests voulus).
- Tests : 6 fichiers ajoutés (13 tests), aucun test existant modifié. Suite complète locale (P1-1100) : 6 588 passés, 4 échecs d'environnement connus
  (rapidocr) ; ciblés feuilles / tableaux / périodes / export (1 100 à 2 050 tests) verts à chaque item. CI GitHub : une branche `agent/<item>` par item, chaînées,
  poussées sur main par avance rapide seulement si vertes (voir l'historique de main : ce qui n'y est pas n'était pas vert à la fin du passage).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; message du chemin « tableaux d'équipes à côté des actions » pour Q1–Q3
  (dit « déclarer la période » alors qu'elle est lue) ; essai différentiel feuilles d'une période + actions dans un ordre au hasard (sonde à garder en test).

### 2026-12-22 ~09:40–10:30 UTC (passage 454)
- Audit : CI de main verte (5b65e80 ; 1bbcef7 poussé vert par le passage 453). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 /
  P2-1106 : décisions humaines.
- Angle : priorités du passage 453 — message des tableaux d'équipes de quelques quarts, puis sondes « feuilles d'une période + actions dans un ordre au hasard ».
- **P2-1110** (refus des tableaux Q1–Q3 : périodes lues et manquantes dites), **P2-1111** (feuille(s) par joueuse d'une période ajoutée(s) à une feuille du match
  entier : plus mélangées, dit), **P2-1112** (tableau d'un quart ajouté à un tableau du match entier : raison du refus complète).
- Sondes (hors dépôt) : 110 matchs actions + feuilles par joueuse Q1–Q4 en groupes au hasard ; 80 matchs actions + tableaux d'équipes Q1–Q4 un par un au hasard :
  0 écart avec l'import ensemble.
- Tests : 3 fichiers ajoutés (8 tests), aucun test existant modifié. Suite complète locale : 6 598 passés, 24 ignorés (rapidocr désélectionné). CI GitHub VERTE sur
  `agent/p2-1110` (e77f893) et `agent/p2-1112` (36c47c6), poussés sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; le multi-fichiers « feuilles » est saturé par les sondes : changer d'angle
  (rapport d'une vidéo importée en plusieurs parties, vérifié dans Chromium ; ou entrée 1 : fichier d'actions d'un autre logiciel / format exotique).

### 2026-12-22 ~10:40–11:45 UTC (passage 455)
- Audit : CI de main en cours au départ (e77f893, précédentes vertes). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 /
  P2-1106 : décisions humaines.
- Angle : priorités du passage 454 — entrée 1, fichiers d'actions d'autres logiciels : essai différentiel « même match en CSV / XML timeline (Sportscode) /
  JSON / .xlsx » avec les générateurs gardés en test (P1-1020 supériorités, P1-1040 passes, P1-1050 gardiennes, P1-1060 contres / sprints / prolongations).
- **P1-1120** (« Joueur 1 / Joueur 2 », « Player 1 / Player 2 », « Joueuse 2 », « Player2 » lues), **P1-1121** (« Shooter number », « Scorer # »,
  JSON « shooter: {number: 5} », « player2: {number: 4} » lus ; seulement pour les rôles de joueuse).
- Sondes sans défaut : XML / JSON en vocabulaire français et anglais, .xlsx (texte, nombres, heures), 30 libellés de période, XML par équipe nommés par équipe.
  (Une heure Excel « 0:06:00 » au format h:mm:ss est lue 6 min : voulu, P1-111 ne ramène que les cases affichées h:mm.)
- Tests : 2 fichiers ajoutés (23 tests), aucun test existant modifié. Suite complète locale : 6 605 puis 6 621 passés, 24 ignorés (rapidocr désélectionné).
  CI GitHub VERTE sur `agent/p1-1120` (42fd869), poussé sur main par avance rapide ; `agent/p1-1121` VERTE aussi, poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; même essai différentiel avec des colonnes RÉORDONNÉES / en-têtes
  traduits (espagnol, italien, hongrois…) et des JSON imbriqués (« players: [{role: shooter, number}] ») ; « Second player » / « GK » laissés non lus (sens
  à trancher).

### 2026-12-22 ~11:40–12:35 UTC (passage 456)
- Audit : CI de main en cours au départ (d177de3, précédentes vertes, puis verte). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 /
  P1-1092 / P2-1106 : décisions humaines.
- Angle : priorités du passage 455 — JSON imbriqués (joueuses rangées par rôle) et en-têtes de rôle. (Les en-têtes traduits espagnol / italien / allemand /
  hongrois sont déjà couverts : P2-137 / P2-327 / P2-428.)
- **P1-1130** (« players: [{role: shooter, number: 5}, …] » lu), **P1-1131** (passeuse écrite seulement par son nom à côté d'une colonne bonnet : lue),
  **P2-1132** (« Scored by », « Goalscorer », « Scorer name », « Saved by », « Assister »), **P1-1133** (« players: {shooter: 5, assist: 4} » lu).
- Sondes sans défaut : XML Sportscode avec groupes « Scored by / Assister / Saved by / Shooter #5 » ; « qualifiers: [{type: assist, value: 4}] » lu par P1-1130.
- Tests : 4 fichiers ajoutés (20 tests), aucun test existant modifié. Ciblés JSON / en-têtes / passeuses (513) verts. Suite complète locale lente (~35 min,
  arrêtée à 90 % sans échec : plus lente que dans les passages précédents). CI GitHub VERTE sur `agent/p1-1130` (07550e0 puis e4971e6), poussés sur main par
  avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; « Taken by » / « Pass from » / « Second player » / « GK » (sens à trancher
  selon le type de l'action ?) ; changer d'angle : rapport d'une vidéo importée en plusieurs parties, vérifié dans Chromium.

### 2026-12-22 ~12:40–13:25 UTC (passage 457)
- Audit : CI de main en cours au départ (e4971e6, verte ensuite). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 /
  P1-1092 / P2-1106 : décisions humaines.
- Angle : priorité du passage 456 — vidéo importée en DEUX parties (Q1.mp4 + Q2.mp4, puis part1/part2) + fichier d'actions, parcours réel dans Chromium
  (formulaire → import → rapport résultat → rapport statistique → page de codage). Rien de faux trouvé : colonne « Temps » ambiguë signalée dans le
  formulaire et refus clair après création (match gardé, lien d'import) ; correspondance parties / fichiers affichée ; candidats vidéo « à vérifier » situés
  dans leur fichier ; temps en tête / égalité, arrêts, exclusions suivies d'un but cohérents. Événements d'un fichier « temps écoulé » laissés SANS instant
  vidéo : voulu (le chrono s'arrête à chaque coup de sifflet, un recalage début de période + temps écoulé serait inventé).
- **P1-1140** (« Receiver # » lu comme passe décisive sur les tirs ; « Pass to » / « Passe à » / « Destinataire »… lus sur les passes).
- Tests : 1 fichier ajouté (22 tests), aucun test existant modifié. Ciblés en-têtes / JSON / passes / XML (914) verts. CI GitHub VERTE sur `agent/p1-1140`
  (7a1dc90, ~20 min : la CI est maintenant bien plus lente que 2–3 min), poussé sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; colonnes « Passer » / « Pass from » / « Passeur » selon le type de ligne
  (sur une passe = passeuse, sur un tir = passe décisive ; aujourd'hui « Passeur » sur une ligne « passe » devient la RECEVEUSE — à trancher, sonde
  à écrire) ; JSON « players: [{role: passer}, {role: receiver}] » (passeuse perdue, receveuse lue).

### 2026-12-22 ~13:40–14:40 UTC (passage 458)
- Audit : CI de main verte (7a1dc90). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle : priorité du passage 457 — colonne « Passeur » sur une ligne « passe » (lue comme receveuse), puis sondes JSON receveuse / passeuse.
- **P1-1150** (colonne passeuse sur une passe : jamais la receveuse ; différente de la joueuse = ligne rejetée « qui a passé à qui ? » ; JSON « players:
  [{role: passer}, {role: receiver}] » lu), **P1-1151** (« receiver: {name, number} » : bonnet lu, nom gardé), **P1-1152** (joueuse un niveau plus bas :
  « assist: {player: {number} } », « pass: {recipient: {…}} »).
- Tests : 3 fichiers ajoutés (~50 tests) ; 1 test existant mis à jour (P2-757, objet de 2e niveau maintenant lu, cas plus profond ajouté). Ciblés en-têtes /
  JSON / passes / imports (3 367) verts localement. CI GitHub VERTE sur `agent/p1-1150` (a0d758f : P1-1150 + P1-1151), poussé sur main par avance rapide ;
  P1-1152 : CI VERTE aussi (93a416a), poussé sur main. Note : `pytest -n` (xdist) inutilisable ici (collecte non déterministe, 2 CPU).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; « shot: {shooter: {…}} » / « pass: {passer: …} » (objet d'action contenant
  les joueuses : lire le rôle intérieur ?) ; « Pass from » / « Passer » en colonne CSV (maintenant lisibles sans risque comme passeuse grâce à P1-1150 ?
  décision : test P1-1140 `test_vague_headers_stay_unread` à revoir) ; changer d'angle vers le rapport (Chromium) si les sondes d'import ne trouvent plus rien.

### 2026-12-22 ~14:40–15:40 UTC (passage 459)
- Audit : CI de main verte (a0d758f / 93a416a). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle : priorités du passage 458 — joueuses rangées dans l'objet de l'action (JSON), colonnes « Passer » / « Pass from » ; puis sondes d'issues
  (passe, tir, sprint, penalty, exclusion) et d'objets d'action (« save », « penalty », « block »).
- **P1-1160** (« shot: {shooter, assist} », « pass: {passer, recipient} », « type: {name: Shot} » ; « Passer » / « Pass from » lus comme « Passeur »),
  **P1-1161** (« Fouled » / « Victime » / « Faute sur » / « drawn_by: {number} » = provocatrice ; provocatrice hors faute listée non lue),
  **P1-1162** (« shot: {outcome: {name: Goal}} » / « Shot outcome » : tir n'est plus rejeté), **P1-1163** (« save: {goalkeeper} »),
  **P2-1164** (passe « Unsuccessful / Fail / Out / Blocked » = ratée), **P1-1165** (tir « Complete » n'est plus un but inventé), **P2-1166** (sprint « Win / Loss »).
- Tests : 7 fichiers ajoutés (~65 tests) ; 2 tests existants mis à jour par DÉCISION (P1-1140 / P2-1132 : « Passer » / « Pass from » retirés des listes
  « non lues », couverts par des tests positifs + rejet « qui a passé à qui ? »). Ciblés en-têtes / JSON / issues / passes (~2 400) verts localement.
  CI GitHub VERTE sur `agent/p1-1160` pour chaque étape (f794119, 8a868a4, c711b68, 5a86827, 1d8f1cd, 327a699), poussées sur main par avance rapide.
  Suite complète locale lancée en parallèle : >90 % sans échec à la fin du passage.
- Sondes sans défaut : penalty « Drawn / Earned » et exclusion « Drawn » retournés vers l'équipe fautive ; « Penalty shot » / « 5m » = tir situation
  penalty ; « Goalkeeper save » = arrêt de l'adversaire ; « Assist » en ligne séparée rattachée au but du même instant.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; « penalty: {taker} » (tireuse si issue de tir, sinon non lu ?) ;
  « Center foul » (type inconnu, NFHS ?) ; changer d'angle vers le rapport (Chromium) : les sondes d'import trouvent de moins en moins.


### 2026-12-22 ~15:40–16:35 UTC (passage 460)
- Audit : CI de main verte (8a868a4 ; 1139eff [skip ci]). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle : rapport statistique d'un match COMPLET importé (4 périodes, ~80 actions, puis le même match en 2 fichiers de mi-temps avec équipes en
  majuscules et colonnes permutées) lu en entier (TestClient + Chromium 390 px) : chiffres cohérents entre comparatif, périodes, joueuses, gardiennes,
  exclusions, CSV ; tirs rejetés signalés partout avec la réussite corrigée ; doublon entre fichiers signalé. Seul défaut d'affichage : équipe « A » /
  « B ». Puis sondes de vocabulaire (issues de tir, types, situations, tireuse de penalty).
- **P3-1170** (libellés « Coder à la main » et recouvrements entre fichiers : nom de l'équipe au lieu de A / B), **P2-1171** (« Penalty taker » /
  « penalty: {taker} »), **P2-1172** (« Hit the bar », « Off the post »…), **P2-1173** (« Netted », « Parried », « Shot blocked », « Missed high »…),
  **P2-1174** (« 5m foul », « Mutual exclusion », « Enters / Leaves »), **P2-1175** (situations « EM », « JP », « Half / Front court »…).
- Tests : 6 fichiers ajoutés (~61 tests), aucun test existant modifié (2 de mes synonymes retirés pour respecter des décisions testées : « Saved -
  Corner » P2-365, « Set play » P2-447). Ciblés vocabulaire / imports (~2 400) verts ; suite complète locale : 6 824 passés, 4 échecs
  environnementaux attendus (rapidocr). CI GitHub VERTE sur `agent/p2-1173` (5fcfc37, contient P3-1170 → P2-1173), poussé sur main par avance
  rapide ; P2-1174 + P2-1175 : CI VERTE sur `agent/p2-1175` (0daa506), poussés sur main. Astuce : les branches empilées permettent d'annuler les CI intermédiaires (`runs/{id}/cancel` marche).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; les sondes de vocabulaire trouvent encore des mots (≈ 1 lacune / 10
  mots essayés) mais de plus en plus rares ; essayer un autre angle : export (`/export.zip`, CSV Excel FR) relu contre le rapport, ou rapport d'un match
  avec prolongations + tirs au but importé en plusieurs fichiers.

### 2026-12-22 ~16:51–17:40 UTC (passage 461)
- Audit : CI de main verte (0daa506). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorité du passage 460) : match avec prolongations + séance de tirs au but importé en 3 fichiers (2 mi-temps + séance ; puis réglementaire
  + prolongations + séance), rapport statistique, tableurs, export .zip relus contre la page.
- **P1-1176** (« vainqueur : Lyon » sur une séance non conclue → « en tête, vainqueur non acquis »), **P2-1177** (séance dans le tableur des équipes),
  **P2-1178** (séance écrite dans la colonne situation / période « T.A.B. »), **P2-1179** (tableur par période dans le menu Exporter),
  **P2-1180** (rapport du dossier : « Prol. 1 », « Tirs au but » au lieu de « P5 », « PTAB 00:00 »).
- Tests : 5 fichiers ajoutés (~33 tests), aucun test existant modifié. Ciblés (séance / export / chronologie / imports, ~3 300) verts localement.
  CI GitHub VERTE sur `agent/p1-1176` (6d95f49 : P1-1176 + P2-1177) et sur `agent/p2-1180` (0e10461 : P2-1178 → P2-1180), poussées sur main par
  avance rapide (CI ~20 min par exécution : empiler les items et annuler les exécutions intermédiaires).
- Sondes sans défaut : périodes « OT1 », « Prol. 2 », « 1st OT », « Q5 », « Extra time 1 »… lues ; « Sudden death » / « Golden goal » / « EX1 »
  refusés (ambigus) ; prolongations dans le rapport (périodes, meilleure période, temps morts, supériorité) cohérentes avec les tableurs.
- Backlog archivé (221 Ko → 93 Ko) : 123 items terminés avant le passage 452 et 29 journaux (424–452) déplacés dans l'archive.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; colonne « periode » du tableur par période (5 = Prol. 1 :
  ajouter un libellé sans casser la relecture P2-490 ?) ; page « Coder le match » avec une séance de tirs au but (saisie, ordre, vainqueur) ;
  rapport vidéo (`analysis_result_clean_v2`) d'un match avec prolongations relu dans Chromium.


### 2026-12-22 ~17:40–18:20 UTC (passage 462)
- Audit : CI de main verte (0daa506 ; 0e10461 vert sur sa branche). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 461) : prolongations + séance de tirs au but partout — tableur par période, page « Coder le match », recherche des
  « P{n} » bruts (Python, templates, JS), puis match prolongations + séance relu dans Chromium (statistiques, codage, analyse, page du match, export .zip).
- **P2-1181** (« libelle_periode » dans le tableur par période + README export), **P2-1182** (2e prolongation codable, « Prol. 1 / 2 » sur la page de
  codage), **P2-1183** (« P5 » du temps lu au tableau et des listes de périodes), **P2-1184** (chronologie codée de la page d'analyse),
  **P2-1185** (périodes observées des mesures automatiques), **P2-1186** (« Coder à la main : Prol. 5 » d'un tir au but rejeté → « Tirs au but »,
  défaut introduit par P2-1182 et corrigé dans le passage), **P2-1187** (bandeau « actions codées » comptait la séance).
- Tests : 6 fichiers ajoutés (~14 tests) ; `test_coding_clock_edit_p2_484` : regex attendue étendue à [1-6] (comportement voulu). Suite complète
  locale : 6 876 passés, 4 échecs environnementaux attendus (rapidocr). CI GitHub VERTE sur `agent/p2-1187` (tous les items), poussé sur main.
- Vérifié sans défaut (Chromium 390 px) : temps en tête / sans marquer / égalités sur 48:00 (4×8 + 2×8) recalculés à la main ; supériorités « au moins » ;
  séance non acquise ; comparatif ; export .zip sans « P5 » / « Prol. 5 » / « PTAB ».
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; tableau de bord / historique (`main._coded_counts`) comptent encore la
  séance dans « actions codées » (lire `csv_text` ? garder le bouton Statistiques d'un match « séance seule ») ; « Meilleure période » compare une
  prolongation (3–5 min) à une période de 8 min : préciser ? ; nouvel angle : import multi-fichiers vidéo + stats (parties) relu dans Chromium.

### 2026-12-22 ~18:40–19:35 UTC (passage 463)
- Audit : CI de main verte (77e9b3a). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- **P2-1188** (listes de matchs : séance de tirs au but comptée à part, « 2 actions codées + 3 tirs au but »), **P2-1189** (« Meilleure période »
  limitée aux périodes réglementaires quand une prolongation est codée).
- Tests : 2 fichiers ajoutés (7 tests), aucun test existant modifié. Suite complète locale : 6 883 passés (rapidocr désélectionnés, environnementaux).
  CI GitHub VERTE sur `agent/p2-1189` (contient P2-1188), poussé sur main par avance rapide.
- Vérifié sans défaut : joueuse présente seulement dans la séance de tirs au but (détail de la séance, hors statistiques du match) ; fiche joueuse /
  cumul d'équipe lisent `players_csv` (séance exclue).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; nouvel angle : import multi-fichiers vidéo + stats (parties) relu
  dans Chromium ; page « Mon équipe » (`/my-team`) sans test de rendu des actions codées.

### 2026-12-22 ~19:40–20:15 UTC (passage 464)
- Audit : CI de main verte (6d95f49 ; 7114d1b [skip ci]). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorité du passage 463) : match en 2 fichiers vidéo + 2 fichiers de stats et match YouTube en 3 liens, relus de bout en bout (TestClient :
  page du match, analyse, statistiques, rapport exporté, .zip, listes ; 55 liens de pages suivis sans erreur ni « None »). Statistiques recalculées à la
  main (temps en tête / sans marquer, arrêts %, tirs cadrés, tableurs équipes / joueuses / périodes) : justes.
- **P2-1190** (rapport exporté d'une vidéo importée : plus de « Le lien seul »), **P2-1191** (résumé « Analyse vidéo automatique » d'une vidéo
  importée), **P2-1192** (rapport exporté : toutes les parties YouTube), **P2-1193** (.zip : `youtube_parts.csv`), **P3-1194** (date française dans
  l'en-tête du rapport statistique), **P3-1195** (« Vos matchs » : nombre de liens / fichiers vidéo).
- Tests : 6 fichiers ajoutés (10 tests), aucun test existant modifié. Suite complète locale : 6 887 passés (rapidocr désélectionnés, environnementaux).
  CI GitHub VERTE sur `agent/p3-1195` (tous les items), poussé sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; relire dans Chromium la page d'analyse d'un match YouTube en plusieurs
  liens après capture de la partie 1 (durée relevée → partie 2 calée) ; « Mon équipe » / tableau de bord : nombre de parties vidéo comme « Vos matchs » ?


### 2026-12-22 ~20:40–21:25 UTC (passage 465)
- Audit : CI de main verte (6d95f49 ; 74141b7 [skip ci]). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
  « Verify live Render » rouge sur main : connu (P1-530).
- Angle : match créé depuis un seul TABLEAU DE TOTAUX PAR ÉQUIPE (entrée 1, fichier de stats), relu de bout en bout (statistiques, analyse, page du
  match, rapport exporté, listes) ; puis listes secondaires (historique, « Mon équipe ») contre « Vos matchs ».
- **P3-1196** (historique / « Mon équipe » : « tableau d'équipes »), **P3-1197** (idem : score d'une seule équipe codée marqué), **P2-1198** (ligne /
  colonne non reconnue du tableau d'équipes dite « indicateur non reconnu, ignoré », aussi dans le README du .zip), **P2-1199** (comparatif + points
  clés tirés du tableau seul), **P2-1200** (score par période dans « Dynamique par période »), **P2-1201** (rapport exporté : tableau d'équipes et
  score final).
- Tests : 4 fichiers ajoutés (12 tests) ; `test_silent_team_mark_p3_81` étendu à 2 pages (plus strict). Suite complète locale : 6 902 passés,
  24 ignorés (rapidocr désélectionnés, environnementaux). CI GitHub VERTE sur `agent/p2-1199` puis `agent/p2-1201` (tous les items), poussé sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; tableau d'équipes seul : « Couverture des 12 familles » dit « Buts et
  score : non mesuré » alors que le score est importé (préciser « score importé, chronologie non mesurée » ?) ; tableaux par période (`team_periods.read`) :
  lignes / colonnes non reconnues perdues en silence comme avant P2-1198 ? ; relire la page d'analyse d'un match YouTube en plusieurs liens après capture
  de la partie 1.


### 2026-12-22 ~21:40–22:20 UTC (passage 466)
- Audit : CI de main verte (6d95f49 ; 30bb439 [skip ci]). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 465) : match à TABLEAU D'ÉQUIPES seul (total, par mi-temps) puis à FEUILLE PAR JOUEUSE seule, rapport statistique relu
  section par section (TestClient). Vérifié sans changement : tableaux PAR QUART (`team_periods.read`) signalent déjà les lignes non reconnues.
- **P2-1202** (couverture des 12 familles : familles du tableau « Partiel »), **P2-1203** (score par mi-temps gardé et affiché), **P2-1204** (indicateurs
  du tableau rappelés en tête des sections tirs / supériorité / possessions / passes / défense), **P2-1205** (idem feuille par joueuse + renvoi
  « Statistiques individuelles »), **P2-1206** (lignes « 1re mi-temps » / « MT2 » lues, somme contrôlée ; tableur réimportable).
- Tests : 3 fichiers ajoutés (12 tests), aucun test existant modifié. Tests ciblés locaux verts (≈ 800) ; suite complète locale interrompue (trop lente en
  parallèle) → CI GitHub VERTE sur `agent/p2-1205` et `agent/p2-1206` (tous les items), poussé sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; points clés d'une feuille par joueuse seule : « Arrêts % » absent si
  `buts_encaisses` manque (calculable par buts adverses comme le tableau d'équipes, P2-1199 ?) ; page d'analyse (`analysis_result_clean_v2`) d'un match à
  feuille seule : mêmes rappels ? ; relire la page d'analyse d'un match YouTube en plusieurs liens après capture de la partie 1.


### 2026-12-22 ~22:40–23:25 UTC (passage 467)
- Audit : CI de main verte (6d95f49 ; c342b9c [skip ci]). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 466) : match à FEUILLE PAR JOUEUSE seule, puis feuille par joueuse + TABLEAU D'ÉQUIPES importés ensemble (un but sans
  joueuse), relus partout (statistiques, page d'analyse, rapport exporté, .zip, tableurs) ; match YouTube en 3 liens après durée de la partie 1 relevée
  (« début à 20:34 » pour la partie 2, partie 3 « non calé ») : sans défaut.
- **P2-1207** (% d'arrêts dans les points clés d'une feuille seule ; sur buts adverses si buts encaissés absents, buts sans joueuse du tableau comptés),
  **P2-1208** (rapport exporté : totaux par équipe et lignes des joueuses), **P2-1209** (score 7 – 3 complété par le tableau attribué au tableau, plus à la
  « somme des buts des joueuses »), **P2-1210** (comparatif de la feuille renvoie au tableau d'équipes), **P2-1211** (Arrêts % dans le comparatif du
  tableau), **P2-1212** (lignes « … % » d'un tableau réimporté dites recalculées), **P2-1213** (indicateurs du seul tableau rappelés dans les sections).
- Tests : 7 fichiers ajoutés (16 tests), aucun test existant modifié. Ciblés (feuilles, tableaux, rapport exporté, statistiques ; ≈ 1 900) verts
  localement. CI GitHub VERTE sur `agent/p2-1209` (P2-1207, P2-1208) et `agent/p2-1213` (tous les items), poussées sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; feuille + tableau : points clés / réussite au tir d'après le tableau
  quand il compte plus de tirs que la feuille ? ; (vérifié : colonnes « … % » d'une feuille par joueuse listées « colonnes non lues », P2-108) ; nouvel angle : import de 2 feuilles par joueuse (une par équipe) + tableau d'équipes, puis « Ajouter » un codage.

### 2026-12-22 ~23:40 – 12-23 ~00:30 UTC (passage 468)
- Audit : CI de main verte (2e951e4 ; b89b4e0 [skip ci]). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 467) : feuille par joueuse en 2 fichiers (« caen.csv », « sete.csv », équipe lue au nom du fichier : OK) + tableau d'équipes
  aux tirs DIFFÉRENTS, puis « Ajouter au codage » d'un codage arrêté à la mi-temps (tir « rate » rejeté) ; statistiques, page d'analyse, rapport exporté.
- **P1-1214** (écarts feuille / tableau d'équipes dits « à vérifier » : points clés, comparatif, contrôles de cohérence, section tableau, rapport exporté,
  page d'analyse), **P1-1215** (couverture : périodes non codées dites au-dessus du tableau), **P2-1216** (écarts de tirs face à un codage de buts seuls :
  raison dite), **P2-1217** (score final importé dans l'en-tête d'un codage partiel, statistiques + page d'analyse). **P2-1218** ouvert (essai annulé).
- Tests : 4 fichiers ajoutés (15 tests) ; `test_analytics_box_score` : liste exacte complétée (renforcé). Ciblés (feuilles, tableaux, couverture,
  bandeaux ; ≈ 1 400) verts localement ; suite complète locale : 6 939 passés, 24 ignorés (rapidocr désélectionnés). CI GitHub VERTE sur
  `agent/p1-1214`, `agent/p2-1217` et `agent/p2-1217b` (tous les items), poussées sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P2-1218 ; 2 feuilles par joueuse nommées « feuille1.csv » /
  « feuille2.csv » (sans colonne équipe) : refusées, le choix « équipe de ces fichiers » vaut pour tous les fichiers (choix par fichier ?) ; rapport
  exporté d'un codage partiel + feuille : score final importé rappelé ?

### 2026-12-23 ~00:40–01:45 UTC (passage 469)
- Audit : CI de main en cours au départ (ff66ef8, précédente verte, puis verte). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 468) : P2-1218, rapport exporté d'un codage partiel + feuille, 2 feuilles par joueuse sans colonne équipe (« feuille1.csv »,
  « feuille2.csv »).
- **P2-1218** (réserve après « meilleure période » d'un codage arrêté avant la fin ; libellés existants gardés), **P2-1219** (rapport exporté : score
  final importé rappelé dans l'avertissement des périodes non codées), **P2-1220** (équipe déclarée fichier par fichier : `equipes_fichiers`, vérifié
  dans Chromium).
- Tests : 3 fichiers ajoutés (10 tests), aucun test existant modifié. Suite complète locale : 6 954 passés, 24 ignorés (rapidocr désélectionnés). CI
  GitHub VERTE sur `agent/p2-1218` et `agent/p2-1220` (tous les items), poussées sur main par avance rapide. (CI ≈ 20 min par exécution ce passage.)
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; classeur Excel à 2 onglets « Feuil1 » / « Feuil2 » (une équipe chacun,
  sans colonne équipe) : la pré-lecture ne nomme que le classeur, pas de choix par onglet (`team_for` accepte déjà « Feuil1 ») ; import rapide du codage
  (`#imp`, `match_coding.html`) : n'envoie ni périodes ni équipes par fichier.

### 2026-12-23 ~01:40–02:30 UTC (passage 470)
- Audit : CI de main verte (32a5edd). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 469) : classeur Excel / LibreOffice à 2 onglets sans colonne équipe (feuilles par joueuse et journal d'actions) ; import
  rapide du codage.
- **P2-1221** (choix d'équipe onglet par onglet, vérifié dans Chromium), **P3-1222** (vérifié : `#imp` passe déjà au formulaire complet).
  Vérifié sans défaut : onglets nommés comme les équipes (« Caen », « Sète ») acceptés sans question.
- Tests : 1 fichier ajouté (4 tests), aucun test existant modifié. Suite complète locale : 6 957 passés, 24 ignorés (rapidocr désélectionnés).
  CI GitHub VERTE sur `agent/p2-1221` (2e essai ; 1er rouge : openpyxl absent en CI, tests corrigés), poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; classeur à onglets d'équipe ET de période (« Nous Q1 »…) sans
  colonne équipe : questions combinées ? ; relire le parcours YouTube multi-liens dans Chromium (bandeaux, progression).

### 2026-12-23 ~02:40–04:00 UTC (passage 471)
- Audit : CI de main verte (32a5edd). Aucun item marqué EN COURS au départ (main = 4329bb9). P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle : priorités du passage 469 (classeur à 2 onglets sans colonne équipe ; import rapide `#imp`). **Travail en double** : P2-1221 implémenté,
  vérifié dans Chromium et suite complète locale verte (6 958 passés), mais le passage 470, encore en cours, l'a poussé pendant ce temps → rebase en
  conflit, version du 470 gardée, la mienne abandonnée (branche locale seulement). Règle ajoutée en tête du backlog (marquage EN COURS poussé avant le code).
- Vérifié sans défaut sur la version du 470 : archive « match.zip » contenant un classeur à 2 onglets sans colonne équipe → pré-lecture « classeur.xlsx ›
  Feuil1 », « … › Feuil2 », choix par onglet, import 303, statistiques 6 – 4.
- **P2-1223** (onglets / fichiers « Nous Q1 » … « Eux Q4 », « A Q1 » … « B Q4 » lus comme « Caen Q1 » ; tout autre mot toujours refusé).
- Tests : 1 fichier ajouté (3 tests), aucun test existant modifié. Suite complète locale : 6 961 passés, 24 ignorés (rapidocr désélectionnés). CI GitHub
  VERTE sur `agent/p2-1223`, poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; journaux d'actions en onglets « Nous Q1 »… (non testé, même lecture
  attendue) ; parcours YouTube multi-liens relu dans Chromium (bandeaux, progression).

### 2026-12-23 ~03:40–04:40 UTC (passage 472)
- Audit : CI de main en cours au départ (9be2fc4, précédente verte). Aucun item marqué EN COURS ; P2-1224 marqué et poussé avant le code (règle du 471).
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 471) : journaux d'actions en onglets « Nous Q1 »… (vérifié sans défaut) ; parcours YouTube multi-liens relu (TestClient).
- **P2-1224** (boutons de capture d'un match multi-liens vers la partie ; capture classique signalée sur la page de capture et dans le rapport ; refus
  de partie en HTML lisible).
- Constat (non changé, voulu P1-1070) : journal découpé par équipe dont une équipe ne code AUCUNE situation → ses tirs « situation non codée »
  (signalé), alors que le même journal en un seul fichier les met en « jeu placé ».
- Tests : 2 fichiers ajoutés (10 tests), aucun test existant modifié. Suite complète locale : 1 seul échec (`test_unsaved_coding_notice_p2_525`, détail JSON attendu), corrigé. CI GitHub VERTE sur `agent/p2-1224` (2e essai), poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; relire dans Chromium l'enchaînement des parties après une capture
  (bandeau `#nextPartCapture`, progression). Rapport exporté : réserve P2-1224 reprise (mêmes limites du snapshot).


### 2026-12-23 ~04:40–05:30 UTC (passage 473)
- Audit : CI de main verte (9be2fc4 ; be75223 [skip ci]). Aucun item marqué EN COURS ; P2-1225 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 472) : enchaînement des parties YouTube après une capture. `#nextPartCapture` et redirection de fin de capture vers
  `result#youtubeParts` relus sans défaut ; défaut trouvé sur le bouton principal.
- **P2-1225** (bouton `#captureTabLink` / « Reprendre sur ordinateur » : plus de « Capturer la partie 1 » quand la suivante n'est pas calée ou que
  tout est capturé → renvoi vers la liste des parties).
- Tests : 1 fichier ajouté (2 tests), aucun test existant modifié. Suite complète locale : 6 976 passés, 24 ignorés (rapidocr désélectionnés). CI GitHub
  VERTE sur `agent/p2-1225`, poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; partie capturée mais analyse vide/échouée comptée « capturée » par
  `next_capture_step` (proposer de la recapturer ?) ; vérifier le rendu Chromium de la liste des parties (mobile).

### 2026-12-23 ~05:40–06:45 UTC (passage 474)
- Audit : CI de main verte (109698d ; 145923e [skip ci]). Aucun item marqué EN COURS ; P2-1226 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 473) : partie YouTube capturée dont l'analyse est vide.
- **P2-1226** (partie dont la session de capture est terminée sans aucune analyse → reproposée « Recapturer la partie N » ; capture vide plus récente
  ne masque plus, sur la page, la capture analysée que le rapport agrégé utilisait déjà). Session sans marqueur : inchangé (jamais dit « sans mesure »
  sans preuve) — le test P2-1225 (lignes sans session) reste valable tel quel.
- Tests : 1 fichier ajouté (2 tests), aucun test existant modifié. Suite complète locale : 6 978 passés, 24 ignorés (rapidocr désélectionnés,
  18 min en séquentiel : la lancer en arrière-plan avec `nohup` dès le début, `timeout` de l'outil = 10 min). CI GitHub VERTE sur `agent/p2-1226`,
  poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; rendu Chromium (mobile) de la liste des parties YouTube ; rapport
  portable d'un match multi-liens : n'indique pas quelles parties ont été capturées/analysées (seulement les liens) — à ajouter.

### 2026-12-23 ~06:40–07:35 UTC (passage 475)
- Audit : CI de main verte (55de9be). Aucun item marqué EN COURS ; P2-1227 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 474) : rapport portable d'un match multi-liens YouTube ; rendu mobile de la liste des parties.
- **P2-1227** (rapport téléchargé / .zip : statut de capture de chaque partie + parties réellement couvertes par les moments automatiques).
- Vérifié sans défaut : liste des parties `#youtubeParts` dans Chromium (iPhone 13) : aucun débordement horizontal (390 px). Rappel : la valeur
  « téléphone » du formulaire est `input_device=phone` (`mobile` → 400 « Mode d’appareil invalide », voulu).
- Tests : 1 fichier ajouté (1 test), aucun test existant modifié. Suite complète locale : aucun échec jusqu'à 87 % (lente, ~30 min avec le serveur
  Chromium en parallèle). CI GitHub VERTE sur `agent/p2-1227` (~25 min), poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; page résultat sur téléphone : liens « Capturer cette partie » mènent
  au partage d'onglet (ordinateur seulement) — vérifier que la page de capture sur téléphone l'explique ; rapport portable : candidats par partie non listés.

### 2026-12-23 ~07:40–08:30 UTC (passage 476)
- Audit : CI de main verte (55de9be ; 0855283 [skip ci]). Aucun item marqué EN COURS ; P2-1228 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 475) : page de capture ouverte sur téléphone ; candidats par partie dans le rapport portable.
- **P2-1228** (page de capture sans partage d'onglet : copier le lien pour l'ordinateur, lien vers l'import du fichier du match qui ouvre le volet
  `#attachVideoDetails`). **P2-1229** (rapport portable : « partie YouTube N » sur chaque candidat agrégé).
- Tests : 2 fichiers ajoutés (3 tests dont 1 Chromium), aucun test existant modifié. Suite complète locale : 6 981 passés, 24 ignorés (rapidocr
  désélectionnés, 19 min en arrière-plan). CI GitHub VERTE sur `agent/p2-1228`, poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; page résultat ouverte sur téléphone pour un match YouTube : le
  bouton principal `#captureTabLink` reste « partage d'onglet » — envisager de mettre en avant l'import du fichier quand `input_device=phone`.

### 2026-12-23 ~08:40–09:40 UTC (passage 477)
- Audit : CI de main verte (875487e ; 7f977c8 [skip ci]). Aucun item marqué EN COURS ; P2-1230 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 476) : page résultat d'un match YouTube ouverte sur téléphone.
- **P2-1230** (navigateur sans partage d'onglet : note `#phoneCaptureNote`, volet d'import ouvert et principal, boutons/liens de capture marqués
  « (sur ordinateur) » ; détection côté navigateur, comme la page de capture P2-1228 — `input_device` n'est pas conservé sur le match).
- Tests : 1 fichier ajouté (3 tests dont 2 Chromium), aucun test existant modifié. Suite complète locale : 6 985 passés, 24 ignorés (rapidocr
  désélectionnés, 22 min en arrière-plan). CI GitHub VERTE sur `agent/p2-1230` (4de58c8), poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; tableau de bord / liste des matchs sur téléphone : un match YouTube
  « lien enregistré » (statut `source_link_saved`) devrait dire « importer le fichier ou capturer sur ordinateur » — à vérifier.

### 2026-12-23 ~09:40–10:40 UTC (passage 478)
- Audit : CI de main verte (875487e ; 4de58c8 vert sur sa branche). Aucun item marqué EN COURS ; P2-1231 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 477) : statut d'un match « lien enregistré » dans la liste des matchs / le tableau de bord.
- **P2-1231** (« Lien enregistré · vidéo non analysée »).
- Vérifié sans défaut : `/matches/{id}` d'un match `source_link_saved` n'est pas redirigé vers le rapport (statut hors `analysis_flow`), donc le bouton
  « Ouvrir le match et annoter » de `#mobileLinkSaved` fonctionne.
- Tests : 1 fichier ajouté (1 test), aucun test existant modifié. Suite complète locale : 6 986 passés, 24 ignorés (rapidocr désélectionnés, 23 min). CI GitHub lancée sur `agent/p2-1231`.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; liens « Page du match » des pages annexes (vision, tactique…) redirigés
  vers le rapport par `premium-product.js` quand le statut est dans `analysis_flow` (url_reference_ready, analysis_ready…) — vérifier si voulu.

### 2026-12-23 ~10:40–11:40 UTC (passage 479)
- Audit : CI de main verte (875487e ; 6a38d03 vert sur sa branche). Aucun item marqué EN COURS ; P2-1232 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 478) : liens « Page du match » des pages annexes redirigés vers le rapport (`premium-product.js`) → voulu ; en
  vérifiant, trouvé le lien « Ajouter / gérer la vidéo » mort.
- **P2-1232** (« Ajouter / gérer la vidéo » et « Aucune vidéo pour ce match » → formulaire d'import de la page résultat).
- Tests : 1 fichier ajouté (2 tests), aucun test existant modifié. Suite complète locale : 6 988 passés, 24 ignorés (rapidocr désélectionnés, 24 min).
  CI GitHub VERTE sur `agent/p2-1232`, poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; page du match d'un lien non YouTube : ajouter le lien d'import ;
  formulaire « Ajouter un événement vérifié » de la page du match : après envoi, redirection `/matches/{id}` → rapport si statut `analysis_flow`
  (l'événement est enregistré mais la page quittée) — vérifier si un retour sur la page du match (`?workspace=1`) serait plus logique.

### 2026-12-23 ~11:40–12:30 UTC (passage 480)
- Audit : CI de main verte (2604289). Aucun item marqué EN COURS ; P2-1233 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 479) : page du match d'un lien non YouTube ; retour après « Ajouter un événement vérifié ».
- **P2-1233** (lien d'import sur la page du match d'un lien non YouTube). **P2-1234** (ajout d'événement → chronologie de la page du match, plus le rapport).
- Tests : 1 fichier ajouté + 1 test ajouté (2 tests), aucun test existant modifié. Suite complète locale : 6 990 passés, 24 ignorés (rapidocr désélectionnés, 17 min). CI GitHub VERTE sur `agent/p2-1233`, poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; page du match d'un match YouTube (lecteur intégré) : aucun lien
  vers l'import du fichier ni vers la capture — à vérifier ; autres formulaires des pages annexes qui redirigent vers `/matches/{id}` (grep `href="/matches/{{match.id}}"` dans les `action=`).

### 2026-12-23 ~12:40–13:45 UTC (passage 481)
- Audit : CI de main verte (d8aae90). Aucun item marqué EN COURS ; P2-1235 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 480) : page du match d'un match YouTube (lecteur intégré) ; formulaires de la page du match qui redirigent vers `/matches/{id}`.
- **P2-1235** (capture / import proposés sous le lecteur YouTube). **P2-1236** (création d'extrait → section des extraits, plus le rapport).
  **P2-1237** [~] (test Tracking 3D instable, hypothèse des masques écartée, correctif annulé).
- Tests : 1 fichier ajouté (2 tests) + 1 test ajouté, aucun test existant modifié. Suite complète locale : 6 993 passés, 24 ignorés (rapidocr désélectionnés, 35 min).
  CI GitHub de `agent/p2-1235` : 1er essai rouge sur P2-1237 seul (sans lien avec le changement), relancée.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P2-1237 (déterminisme du Tracking 3D multi-fils) ; autres pages
  annexes (vision, tactique, autonomie) : formulaires et retours après envoi.


### 2026-12-23 ~13:40–14:35 UTC (passage 482)
- Audit : CI de main verte (d8aae90 ; e71db4a [skip ci]). Aucun item marqué EN COURS ; P2-1237 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Angle (priorités du passage 481) : déterminisme du Tracking 3D multi-fils.
- **P2-1237** [x] (cause réelle : masques dépendant de l'historique de chaque fil — 102 répartitions sur 300 donnaient des masques différents pour les
  images 11 / 31 de la vidéo du test ; la conclusion « hypothèse écartée » du passage 481 était fausse). Correctif : décision des masques dans le fil
  principal (`mask_planner` / `use_masks_of`). Effet utilisateur : un même match analysé deux fois (ou sur un serveur avec un autre nombre de cœurs)
  donne exactement les mêmes trajectoires.
- Vérifié sans défaut : formulaires des pages annexes (vision, suivi, intelligence) : chacun revient à sa propre page (pas de redirection JS vers le rapport,
  `premium-product.js` ne redirige que `/matches/{id}` nu).
- Tests : 1 fichier ajouté (3 tests), aucun test existant modifié. Suite complète locale : 6 996 passés, 24 ignorés (rapidocr désélectionnés, 19 min).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; autres états de Tracking 3D partagés entre fils à relire (OCR :
  `read_number` en parallèle) ; parcours YouTube/fichier relu dans Chromium sur téléphone de bout en bout.
