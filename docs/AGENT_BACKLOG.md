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

> **Archivage (passages 433, 461, 483, 504, 520 et 548)** : les items terminés jusqu’à P2-1439 (passage 548), les journaux avant le passage 540, P2-1213 / P1-975 (journaux jusqu'au passage 511) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [ ] **SONDE passage 549 EN COURS 2026-12-26 08:45 UTC** : morceau absent avec but au milieu (temps en tête à travers le trou) puis séance de tirs au but.
- [x] **P2-1473 ANALYSE DES ACTIONS D'UNE VIDÉO ASSEMBLÉE : SÉQUENCES DE 60 S À CHEVAL SUR LA JONCTION DE DEUX FICHIERS** (passage 548) `services/video_action_runner.segment_plan` découpait la vidéo assemblée (Q1a.mp4 + Q1b.mp4) en séquences fixes de 60 s : une séquence 570–630 s montrait au moteur une coupure en plein extrait (deux caméras / deux instants) et `bounded_possessions` (même séquence) pouvait mesurer une possession à travers deux fichiers. **FAIT** : `file_cuts(source)` (offsets du manifeste `services.video_parts`) + `split_at_cuts(plan, cuts)` : séquences coupées à chaque jonction (morceau ≥ 0,5 s), contexte ± 2 s borné à son propre fichier, index renumérotés ; seulement vitesse 1 / un volet (fichier importé, pas de capture) ; jonctions ajoutées à l'empreinte du passage seulement s'il y en a (empreintes d'un fichier unique inchangées). Test `tests/test_action_segments_file_cuts_p2_1473.py` (3).
- [x] **P2-1472 MÊME ACTION DANS LES JOURNAUX DE DEUX FICHIERS VIDÉO QUI SE RECOUVRENT : « SANS DOUTE RELEVÉE PAR DEUX PERSONNES » (CAUSE FAUSSE)** (passage 548, sonde `merge_csv_files` : Q1a.csv but P1 0:42 à 558 s + Q1b.csv même but P1 0:40 à 0 s du fichier 2 (= 600 s, P2-1394)) **FAIT** : `analytics/app_bridge._flag_near_duplicates` + `_refilmed_gap` : même instant de jeu (≤ 5 s) mais instants vidéo éloignés de plus que l'écart de chrono + 10 s → « même instant de jeu codé à des instants vidéo éloignés de 42 s : sans doute le même passage filmé deux fois (fichiers vidéo qui se recouvrent…) » ; deux codeurs de la même vidéo (instants vidéo proches) ou sans `video_s` : cause inchangée. Rien n'est retiré. Phrase du diagnostic P2-1470 mise à jour (doublons d'actions candidates désormais exclus, P2-1471). Test `tests/test_refilmed_near_duplicates_p2_1472.py` (2, le 1er échoue sans le correctif).
- [x] **P2-1471 ACTIONS CANDIDATES EN DOUBLE DANS LE RECOUVREMENT DE DEUX FICHIERS IMPORTÉS** (passage 548, suite de P2-1470) **FAIT** : `services/video_action_report.mark_overlap_repeats(report, overlaps)` (totaux recalculés par `_fill_totals`, extrait de `action_report`) : action du passage revu `[jonction, jonction + recouvrement)` avec une jumelle dans la fin du fichier précédent (même famille, même équipe, bonnet égal ou illisible d'un côté, ± 3 s après recalage, appariement 1–1) → `counted` False, `overlap_twin_key`, `overlap_note` « Doublon probable … seule cette première vue est comptée » ; sans jumelle : gardée et comptée, « passage filmé deux fois … à vérifier ». Analyse périmée ou sans recouvrement mesuré : rien. Branché par `services/analysis_product._mark_overlap_actions` (diagnostic `uploaded_overlaps`) ; `templates/analysis_video_actions.html` (phrase par action + « dont N doublons probables ») ; `services/unified_timeline` dit la vraie raison d'une action non comptée (doublon / issues contradictoires / confiance faible ; avant : toujours « confiance faible »). Test `tests/test_overlap_action_duplicates_p2_1471.py` (3).
- [x] **P2-1470 FICHIERS VIDÉO IMPORTÉS QUI SE RECOUVRENT (Q1b.mp4 reprend 40–90 s avant la fin de Q1a.mp4) : RECOUVREMENT JAMAIS DIT** (passage 547, sonde `infer_candidates` + `analysis_diagnostics` sur les lectures d'une vidéo assemblée, recouvrement de 40 s puis 90 s, but dans le passage revu : 4 buts sur 4 comptés une fois (justes ; à 90 s sans chrono, le but est placé à sa 2e vue, instant réel du fichier 2), mais aucune phrase ; `youtube_parts.measured_overlap` (P1-1043) n'était appelé que pour les liens YouTube) **FAIT** : `services/analysis_diagnostics.uploaded_parts_overlaps` (lectures découpées par fichier du manifeste, ralentis exclus, `measured_overlap` à chaque jonction : ≥ 3 écarts concordants, sinon rien) + `overlaps_note` ; `services/analysis_product._note_uploaded_overlaps` (fichier importé seulement, analyse non périmée) ajoute `uploaded_overlaps` et la phrase au diagnostic (page « Preuves du tableau ») : « Fichiers vidéo qui se recouvrent : le fichier 2 (Q1b.mp4) reprend environ 40 s avant la fin du fichier 1 (Q1a.mp4) … actions candidates de ce passage peuvent apparaître en double (à vérifier), durées analysées comptées deux fois ». Rien n'est retiré ni décalé. Sans chrono lu : rien n'est dit (non mesurable). `tests/test_uploaded_parts_overlap_p2_1470.py` (3 tests).
- [x] **P2-1469 VIDÉO COMMENCÉE EN COURS DE PÉRIODE (1re lecture Q1 5:30) : DÉBUT DE PÉRIODE NON FILMÉ JAMAIS DIT ; TEMPS EN TÊTE COMPTÉ DEPUIS 8:00** (passage 546, observations de la sonde P2-1468 décalées de −150 s) `services/analysis_diagnostics.video_start_in_period(observations, period_s)` : durée de période RÉGLÉE seulement (comme P2-1261 ; 8 min retenu seulement si `period_length_evidenced`, P2-1262), deux premières lectures retenues de la même Qp (1–4), chronos cohérents qui décomptent, jeu absent ≥ `period_s − chrono − instant vidéo` > 20 s → message « Vidéo commencée en cours de Q1 (première lecture du tableau : Q1 5:30 à 0,0 s …) : début de Q1 non filmé, au moins 150 s de jeu » + clé `video_start_in_period`. Page Statistiques : `meta['debut_video']` (sauf si `video_start_score` : score déjà marqué avant la vidéo, déroulé codé faux de toute façon) → `analytics/cli.filmed_start` (1re période codée, aucune action > 10 s avant) → `score_flow(filmed_start=…)` + avis `#debutVideo`. Tests ajoutés dans `tests/test_filmed_end_score_flow_p2_1468.py`. CI `agent/p2-1469` VERTE.
- [x] **P2-1468 VIDÉO ARRÊTÉE EN COURS DE PÉRIODE (Q1 5:30) : TEMPS EN TÊTE / PLUS LONGUE PÉRIODE SANS MARQUER COMPTÉS JUSQU'À LA FIN DE LA PÉRIODE** (passage 546, sonde Chromium : vidéo 150 s à bandeau + timeline Sportscode XML sans chrono envoyées ensemble, vraie analyse, bouton « Dater les actions » → 5 actions datées justes, score 1–1 concordant ; MAIS « égalité 7:00 (sur 8:00 de périodes codées) », « Granville 7:21 sans marquer », et la page Statistiques ne disait pas la fin de Q1 non filmée) `match_stats_routes._video_diag` → `meta['fin_video']` (diagnostic `video_end_unfilmed`) → `analytics/cli.filmed_end` (période = dernière période codée, aucune action > 10 s après, chrono > 0) → `events.score_flow(filmed_end=…)` : temps en tête / disette jusqu'à la fin filmée, « buts dans la dernière minute … non mesurés (fin de période non filmée) », « égalité 1:30 (sur 2:30 de jeu filmé : vidéo arrêtée à P1 5:30, suite non filmée) », avis `#finVideo` sous le score. Test `tests/test_filmed_end_score_flow_p2_1468.py`. CI `agent/p2-1468` VERTE.
- [x] **P2-1461 VIDÉO COMMENCÉE EN COURS DE MATCH + CODAGE DES SEULS MOMENTS FILMÉS : « ÉCART À VÉRIFIER » ALORS QUE LE CODAGE CORRESPOND EXACTEMENT AUX BUTS VUS** (passage 543, même sonde que P2-1460 + journal Q3 importé : 2 buts codés, tableau 4–3 dès la première image puis 5–4 ; « Écart à vérifier : … au-dessus pour chaque équipe ; périodes 1, 2, 4 sans événement codé : le codage incomplet peut l'expliquer ») `services/analysis_diagnostics.video_start_score` (1re lecture retenue ≤ 5 s, score ≠ 0–0, aucun côté au-dessus du dernier score relu ; clé `video_start_score` des diagnostics) ; `analytics/app_bridge.score_check(start_score=…)` → `_goals_seen_in_video` : codage = dernier score relu − score de départ (dans l'ordre si les côtés sont prouvés par les noms, sinon paire non ordonnée) → « concordant » : « Le score codé (1–1) correspond aux buts marqués pendant la vidéo : le tableau affichait déjà 4–3 à sa première lecture (0,0 s : vidéo commencée en cours de match), puis 5–4 à 60 s, soit +1 / +1 (…) ; les 7 buts marqués avant le début de la vidéo ne sont pas dans le codage : score du match au dernier relevé du tableau, 5–4. » Jamais pour une feuille de totaux. Appelants : `match_stats_routes._scoreboard_check_html`, `analysis_result_clean_v2._stats_summary` (page Statistiques, page résultat, report.html, rapport statistique du ZIP vérifiés). Test `tests/test_coded_goals_seen_in_video_p2_1461.py` (3 tests). CI `agent/p2-1461` VERTE.
- [x] **P2-1460 BUTS DÉJÀ AU SCORE À LA 1RE LECTURE (0,0 s) DITS « À CHERCHER SUR LA VIDÉO » AVEC UN LIEN « REVOIR »** (passage 543, sonde fichier vidéo 60 s commençant en Q3 5:00 à 4–3, bandeau clair texte foncé sous H.264 CRF 30, mire colorée + horodatage en haut à gauche : 2 buts justes, Q1/Q2 absentes dites, mais « 7 buts … À chercher sur la vidéo : CN MARSEILLE : buts n° 1 à 4, déjà au score à la première lecture du tableau (0,0 s) · revoir » : marqués avant le début de la vidéo, introuvables) `services/analysis_diagnostics.goals_reconciliation` : plage sans lecture antérieure, première lecture ≤ 5 s (`BEFORE_VIDEO_S`, hors lectures écartées P1-1457) → `before_video` ; < 0,5 s : « … (0,0 s) : marqués avant le début de la vidéo, non filmés », sinon « … (3,0 s) : marqués avant le début de la vidéo ou dans ses 3,0 s premières » ; clé `unfilmed`. `templates/analysis_scoreboard_evidence.html` : « Dont 7 marqués avant le début de la vidéo (déjà au score à sa première image) : introuvables sur la vidéo. », pas de lien « revoir » pour eux, « À chercher sur la vidéo : » seulement s'il en reste. Tests `tests/test_goals_before_video_start_p2_1460.py` (3 tests, échouent sans le correctif) ; `tests/test_goals_across_video_parts_p1_865.py` : dict attendu complété de `"unfilmed": 0` (clé ajoutée, rien d'affaibli). CI `agent/p2-1460` VERTE.
- [x] **P1-1462 FICHIER D'ÉVÉNEMENTS DATÉS PAR LA SEULE VIDÉO (Sportscode / Nacsport / CSV `video_s`) SUR UN FICHIER VIDÉO DE MATCH ENTIER : LA PLUPART DES LIGNES REJETÉES** (passage 543, constaté ; FAIT passage 544 pour l'IMPORT ; page de codage : voir P2-1463) Sonde : vidéo importée de 12 min (Q1 entier + pause + début Q2, bandeau net), journal de 14 lignes `video_s` sans chrono importé sur le match → **8 lignes sur 14 rejetées** « période/chrono non lus au tableau — aucune lecture du tableau à moins de 8 s avant ET après … » (dont le but de 471,5 s). Cause : l'analyse d'un fichier ne fait que 96 lectures régulières (`complete_analysis_runner`, `ocr_samples=96`) + affinage autour des buts → 52 lectures « période + chrono » utilisables sur 12 min (une toutes les ~12 s ; sur un match de 60–90 min : une toutes les ~40–55 s) ; de plus Tesseract note 0,39–0,44 des lectures pourtant exactes (« GRANVILLE 1-1LILLE Q1 0:16 ») → sous `MIN_CONFIDENCE` 0,45. Même cause pour P2-1459 (page de codage : période / chrono rarement lus). Piste : à l'import (et à l'ouverture de la page de codage), relire le tableau à la demande sur la vidéo téléversée aux instants manquants (lecture de 2 images à s − 3 et s + 3 avec `scoreboard_ocr.read_frame_observation` et les zones du bandeau de la 1re passe, comme `scoreboard_refine.refine_video_observations`), en tâche de fond si plus de ~20 instants, lectures ajoutées aux observations du match puis lignes réessayées ; ne jamais extrapoler. Critère : sur la sonde, 14 / 14 lignes importées avec la bonne période et un chrono à ± 2 s. **FAIT (passage 544)** : `services/scoreboard_on_demand.py` (`BoardReader`, `board_reader_for`, `corroborated`) ; crochet `analytics/app_bridge.py::BOARD_READER` (ContextVar) appelé par `_board_clock` quand `clock_at` dit « aucune lecture du tableau » ; posé par `match_stats_routes.coding_import` (`_board_reader`) seulement pour une vidéo TÉLÉVERSÉE analysée, non périmée, sans accéléré (`source_time_scale` 1, décalage 0) et avec les zones du bandeau de la 1re passe (`VisionAnalysis.scoreboard_candidates_json`). 2 images relues (s − 3, s + 3), lectures ajoutées aux lectures de l'import puis `clock_at` (mêmes règles, rien d'extrapolé). Deux relectures faibles (≥ 0,30) admises seulement si elles se confirment (même période, chrono arrêté ou au rythme de la vidéo) ; une seule jamais. Au plus 40 instants par import (au-delà : remarque « tableau relu sur la vidéo pour 40 instants au plus… », lignes restées rejetées). Sonde (vidéo 1 100 s Q1 + pause + Q2, DejaVu gras, CRF 30, analyse réelle 43 s, 99 lectures) : journal de 14 lignes `video_s` → sans relecture 9 / 14, avec 14 / 14 justes (période + chrono à ± 2 s), import 2,3 s. Test : `tests/test_board_on_demand_p1_1462.py` (7, dont 1 OCR réel).
- [x] **P2-1463 PAGE « CODER LE MATCH » : PÉRIODE / CHRONO RAREMENT LUS SUR UN FICHIER ENTIER (même cause que P1-1462)** (passage 544) Les lectures envoyées à la page (`_board_for_coding`) sont celles de l'analyse (une toutes les 12–55 s) : la plupart des instants restent « pas de lecture du tableau » (P2-1459 les signale « figés »). Piste : route GET `/api/matches/{id}/codage/tableau?s=` qui relit 2 images avec `BoardReader` (1 instant par requête, propriétaire seulement) ; dans `match_coding.html`, à la pause / après un saut (`seeked`) sans `boardAt`, une requête (une seule à la fois, instants déjà demandés gardés), lectures insérées triées dans `BOARD` puis affichage recalculé. Critère : sonde P1-1462, vidéo en pause à 471,5 s → « Période 1 / 0:09 » lu au tableau. **FAIT (passage 544)** : route `GET /api/matches/{id}/codage/tableau?s=` (`match_stats_routes.coding_board_at`, propriétaire seulement, `_board_reader` → `BoardReader`, 1 instant par requête) ; `match_coding.html` : `askBoard` sur `pause` / `seeked` de la vidéo du match (jamais YouTube ni fichier local choisi : `boardRemote=false`), une requête à la fois, instants déjà demandés gardés, lectures insérées triées dans `BOARD` puis `v.ontimeupdate()`. Chromium (uvicorn réel, base de la sonde P1-1462) : pause à 150 / 210 / 340 / 760 s (sans lecture encadrante) → « 1 / 5:30 », « 1 / 4:30 », « 1 / 2:20 », « 2 / 5:20 », tous exacts. Test : `tests/test_coding_board_on_demand_p2_1463.py` (3).
- [x] **P1-1464 RELECTURE À LA DEMANDE : PAIRE DE LECTURES FAIBLES À ERREUR SYSTÉMATIQUE (même chiffre mal lu sur les deux images) ADMISE** (passage 544, trouvé en relisant P1-1462 avant poussée) Deux relectures à 0,30–0,45 « se confirmant » (même période, chrono compatible) peuvent porter la MÊME erreur (« 7:43 » / « 7:37 » lus « 1:43 » / « 1:37 ») : la paire se confirme elle-même. **FAIT** : `scoreboard_on_demand._fits_neighbours` — paire faible admise seulement si compatible (`scoreboard_clock._possible`) avec la lecture fiable précédente ET la suivante de la même période (à toute distance) ; sans aucune lecture fiable de cette période : refusée. Le lecteur reçoit les lectures connues (`reader(s, readings)` depuis `_board_clock` ; route de la page de codage : `usable_readings` du match). Lectures ≥ 0,45 inchangées. Sonde P1-1462 refaite : 14 / 14 justes. Tests : `test_board_on_demand_p1_1462.py` (+1, cas faibles avec voisines).
- [x] **P2-1465 TIMELINE D'UN MATCH ENTIER (150–300 lignes `video_s`) : RELECTURE À LA DEMANDE BORNÉE À 40 INSTANTS** (passage 544) **FAIT** : `BoardReader` borné à 240 instants ET 45 s de relecture par import (`MAX_SECONDS`, temps mesuré `time.monotonic`) ; chaque relecture ajoute des lectures qui encadrent aussi les lignes suivantes (s + 3 couvre jusqu'à s + 11). Sonde (vidéo 1 100 s, timeline de 136 lignes une toutes les 7 s hors pause) : sans relecture 52 / 136, avec 135 / 136 en 21,6 s (la ligne restante et 1 fausse : après 18:00 de vidéo, chrono NÉGATIF « -1:49 » de la vidéo synthétique, artefact de la sonde). Test : `test_relecture_bornee_en_duree`.
- [x] **P2-1466 RAPPORT SANS CODAGE (événements vérifiés de l'appli) : PÉRIODE / CHRONO « APPROXIMÉS » POUR LES ÉVÉNEMENTS LOIN DES LECTURES DU TABLEAU** (passage 544, constaté par lecture du code) `match_stats_routes._stats_source` → `app_events_to_rows(readings=…)` : même rareté des lectures que P1-1462. Piste : garder les relectures à la demande (`BoardReader`) dans un fichier par vidéo (`UPLOAD_DIR/.board_reads/match_<id>.json`, clé = nom + taille du fichier vidéo, invalidé si la vidéo change), les fusionner dans `_scoreboard_readings`, et relire les instants des événements vérifiés lors de leur validation (jamais à l'affichage du rapport). Critère : rapport sans codage d'une vidéo de 12 min, événements vérifiés loin des lectures → « période et chrono lus au tableau » pour chacun. **FAIT (passage 545)** : `services/scoreboard_on_demand.ReadStore` (`UPLOAD_DIR/.board_reads/match_<id>.json`, clé nom + taille du fichier vidéo : vidéo remplacée = fichier ignoré) ; `BoardReader(store=…)` écrit chaque relecture admise par `corroborated` et reprend d'abord les relectures gardées à ± 11 s (aucune nouvelle relecture si elles suffisent à `clock_at`) ; `stored_readings` / `_reader_inputs` (mêmes conditions que le lecteur). `match_stats_routes._board_readings` (lectures de l'analyse + gardées) utilisé par `_stats_source` (rapport sans codage), `_board_for_coding` et la route `/codage/tableau` ; `read_board_at(db, match, secondes)` appelé par `main.add_event` (action saisie = validée) sur vidéo téléversée : 2 images relues à l'instant s'il n'a aucune lecture proche. Jamais à l'affichage. Limite : actions saisies AVANT ce changement non relues (une nouvelle saisie ou un import les complète). Test : `tests/test_stored_board_reads_p2_1466.py` (3).
- [x] **P1-1467 VIDÉO + JOURNAL À TEMPS VIDÉO SEUL (CSV `video_s`, timeline) ENVOYÉS ENSEMBLE À LA CRÉATION : ACTIONS JAMAIS DATÉES, FICHIER PERDU** (passage 545, sonde TestClient) Avant : l'analyse n'ayant pas encore lu le tableau, le journal était lu « sans temps » (P0-926 / P1-941 : feuille par joueuse + tableau d'équipes tirés des actions) et la page disait « lancer l'analyse … puis réimporter ce fichier » : à retrouver et réimporter à la main ; sinon chronologie, supériorités, séquences absentes pour toujours. **FAIT** : `services/pending_video_journal.py` (fichiers ENVOYÉS + réglages gardés dans `UPLOAD_DIR/.stats_pending/match_<id>.json`) ; `match_stats_routes._keep_video_journal` appelé aux deux sorties « sans actions » de `_coding_import` (garde si note « temps vidéo seul » et vidéo téléversée ; efface sur tout import qui remplace, et après tout import d'actions) ; `_video_journal_notice` sur la page Statistiques (avant lecture : « gardé, revenez quand l'analyse est terminée » ; après : bouton) ; route `POST /matches/{id}/codage/journal-video` (propriétaire, 409 tant que le tableau n'est pas lu) : retire la feuille / le tableau TIRÉS du journal s'ils n'ont pas changé (empreinte / nom), puis même `coding_import` (mode remplacer, mêmes réglages) → période et chrono lus au tableau (+ relecture à la demande P1-1462). Test : `tests/test_pending_video_journal_p1_1467.py` (2). Avis et bouton aussi sur la page résultat de l'analyse (étape 2 « Statistiques », `analysis_result_clean_v2._video_journal_notice`).
- [x] **P2-1459 CODAGE AVEC VIDÉO : PÉRIODE ET CHRONO D'UNE ANCIENNE LECTURE DU TABLEAU GARDÉS EN SILENCE QUAND LE TABLEAU N'EST PLUS LU** (passage 543, sonde Chromium : 2 fichiers Q1.mp4 + Q2.mp4 analysés, page « Coder le match » : à 30,5 s (début de Q2.mp4, 1re lecture Q2 à 32 s) « Période 1 / 7:30 » restait affiché et une action codée là prenait Q1 7:30 ; même chose dans tout trou de lectures > 8 s — or un fichier de 12 min n'a que 52 lectures « période + chrono » (96 lectures régulières + affinage autour des buts : 40 trous > 8 s), donc la plupart des instants d'un vrai match. Le contrôle tableau / codage (P1-64) ne vérifie que les instants encadrés de lectures) `templates/match_coding.html` : `boardFill` mémorise la dernière valeur lue au tableau ; tant que les champs n'ont pas été retapés et que le tableau n'est pas lu à l'instant vidéo, « Restant » / « Période » sont encadrés (classe `stale`), #syncinfo dit « ⚠ pas de lecture du tableau à cet instant : période 1 et chrono 7:30 affichés sont ceux de la dernière lecture (0:29 de vidéo), pas de cet instant », et l'action codée ajoute « ⚠ tableau non lu à cet instant : … repris de la dernière lecture … à corriger en cliquant le chrono dans le journal ». Rien n'est extrapolé. Test Chromium `tests/test_coding_stale_board_p2_1459.py` (échoue sans le correctif). Poussé sur main avant la fin de sa CI (erreur de manipulation : commit fait sur main) ; suite locale 215 fichiers codage verte, CI `agent/p2-1459` VERTE ensuite.
- [x] **P2-1458 VIDÉO FILMÉE DANS UNE SEULE PÉRIODE AUTRE QUE Q1 (bandeau « 2ND 8:00 » dès le début, aucun changement de période) : Q1 ABSENTE DE LA VIDÉO JAMAIS DITE** (passage 542, sonde fichier vidéo 90 s à bandeau clair « GRA a - b LIL  2ND m:ss » sous H.264 CRF 30 : 3 buts justes, mais seuls « fin de Q2 et Q3, Q4 non filmées » étaient dits ; `missing_periods` ne voyait les périodes d'avant le début de la vidéo que par un changement de période lu) `services/analysis_diagnostics.video_start_unfilmed` (appelé dans `analysis_diagnostics` quand aucun `period_change_candidate`) : deux premières lectures en jeu retenues (`without_period_spikes` + `_stable_score`) de la même période Qp (2 à 4) → « Période Q1 absente de la vidéo : aucune action de cette période n'est comptée » (Q1, Q2 si la vidéo commence en Q3). Test `tests/test_video_start_unfilmed_p2_1458.py` ; `tests/test_unfilmed_gaps_report_p2_569.py::test_diagnostics_without_gap_unchanged` (vidéo Q2 seule) : `"absent" not in message` remplacé par `"morceau" not in message` + « Période Q1 absente de la vidéo » attendu (l'ancienne assertion interdisait une phrase désormais juste ; l'absence de morceau absent reste vérifiée).
- [x] **P1-1457 SCORE LU IMPOSSIBLE À CE MOMENT DU MATCH (« GRANVILLE 0 - 6 LILLE  Q1 7:57 » : 0 pointé lu 6 ; 6 buts en 3 s de jeu) GARDÉ : BUT ADVERSE DIT « DÉJÀ AU SCORE À LA 1RE LECTURE »** (passage 542, sonde de bout en bout : capture navigateur d'un lien YouTube, webm 60 s à bandeau DejaVu Sans Mono (zéro pointé), Tesseract → « 0 - 6 » ×9 puis « 1 - 1 » : 6 → 1 accepté sans un mot, but de Lille dit « déjà au score à la première lecture (2,5 s) ». Le démenti `_drop_disproved_highs` demande 60 s de lectures plus basses : un extrait court n'y arrive jamais) `services/autonomous_engine.impossible_early_scores` (appelé par `_stable_score`) : lecture Q1 dont un côté dépasse 1 + (temps de jeu écoulé) / 10 s, temps écoulé = le PLUS GRAND de (8:00 − chrono lu) et (1re lecture Q1 + temps vidéo écoulé depuis) ; seulement si « Q1 » ET le chrono sont lus dans le texte de CETTE lecture (`_q1_clock_in_text` : jamais une période déduite d'un nom de fichier ou par défaut), avant toute lecture d'une période plus avancée, hors ralenti / pause / fin. `services/analysis_diagnostics.py` : lectures écartées du « dernier score relu », message « N lectures du tableau écartées (score impossible à ce moment du match : « 0 - 6 » en Q1 7:57 à 2,5 s, jusqu'à 38,4 s) : chiffre probablement mal lu (0 barré ou pointé lu 6 ou 8 ?) », `goals_reconciliation` dit « première lecture RETENUE … lectures précédentes écartées ». Limite connue : le but de Granville (côté gauche bien lu) n'a plus de fenêtre (la lecture est écartée entière, jamais corrigée). Quarts de 7 min : seuil calculé sur 8 min (plus permissif). Test `tests/test_impossible_early_score_p1_1457.py` (5 tests).
- [x] **P3-1456 CODAGE SANS VIDÉO : PÉRIODE SUIVANTE CHOISIE AVEC LE CHRONO À 0:00 → ACTIONS CODÉES À « 0:00 » TANT QUE LE CHRONO N'ÉTAIT PAS RETAPÉ** (passage 541, sonde Chromium) `templates/match_coding.html` : au changement de période, « Restant » à 0:00 repart de la durée réglée (prolongation : sa durée si réglée) avec un message ; chrono entamé (correction de période) inchangé ; message de fin de période (« ▶ Chrono » à 0:00) mis à jour. `tests/test_coding_cap_selection_p2_1451.py::test_periode_suivante…` (Chromium, échoue sans le correctif).
- [x] **P2-1455 VIDÉO ARRÊTÉE AVANT LA FIN DU MATCH (dernier chrono lu Q2 7:31) : FIN DE Q2, Q3 ET Q4 NON FILMÉES JAMAIS SIGNALÉES** (passage 541, même sonde, une fois le chrono lu grâce à P1-1454 : seul le trou de fin de Q1 était dit ; « pas nécessairement le score final » sans la raison) `services/analysis_diagnostics.py::video_end_unfilmed` : deux dernières lectures en jeu retenues de la même période Q1–Q4, aucune lecture « final » ; en Q4 seulement si le chrono décompte encore au-delà de 20 s ; prolongations exclues. Message ajouté en tête du rapport (« Vidéo arrêtée avant la fin du match (dernière lecture du tableau : Q2 7:31, à 59,8 s de la vidéo) : fin de Q2 et Q3, Q4 non filmées ; aucune action de ces moments n'est vue, le score final n'est pas lu. ») et clé `video_end_unfilmed` des diagnostics. `tests/test_video_end_unfilmed_p2_1455.py` (3 tests). Écarté : début de Q1 non filmé (7:30 au premier chrono) — signalé seulement pour Q2–Q4 avec une durée de période réglée (P2-1261), voulu.
- [x] **P1-1454 BANDEAU CENTRÉ PLUS LARGE QUE LA ZONE « HAUT CENTRE » (≈ 62 % DE L'IMAGE) : COUPÉ DES DEUX CÔTÉS, SECONDES DU CHRONO JAMAIS LUES** (passage 541, même sonde : lectures « ANVILLE1-OLILLE Q1 7: », chrono jamais lu, confiance 61–84 % ; les zones « haut gauche » / « haut droite » lisaient des morceaux du même bandeau) `services/vision_baseline.py::_wider_zone` : une zone qui coupe l'incrustation, sans zone non coupée qui la contienne ni zone plus haute (P2-1285) qui la règle, est élargie à toute la largeur, gardée seulement si l'incrustation n'y est plus coupée. Sonde relancée : « GRANVILLE 1-0LILLE Q1 7:18 », chrono lu à chaque image, confiance 67–90 %, trou de fin de Q1 (7:01 → Q2) désormais signalé ; 2 fichiers Q1.mp4 + Q2.mp4 envoyés dans le désordre : mêmes lectures, ordre naturel. `tests/test_wide_centered_band_p1_1454.py` (échoue sans le correctif).
- [x] **P2-1453 « DERNIER SCORE RELU » IGNORAIT UNE LECTURE SÛRE (≥ 65 %) PRÉCÉDÉE DE LECTURES MOINS SÛRES DU MÊME SCORE** (passage 541, sonde de bout en bout : vidéo unique 60 s à bandeau « GRANVILLE a - b LILLE  Qn m:ss », Q1 → Q2, buts à 12 s et 45 s, analyse réelle → « Dernier score relu : 1–0 à 44,8 s » + « 1–1 relu 2 fois, jusqu'à 51,2 s, non retenu » alors que 1–1 était relu à 61 %, 63 % puis 77 % (59,8 s, citée nulle part) et que le but candidat 1–0 → 1–1 était listé) `services/analysis_diagnostics.py` : une lecture ≥ 65 % est retenue si une lecture EN JEU du même score (toute confiance) la précède ; une lecture sûre isolée, ou « confirmée » seulement par un ralenti, reste non retenue. Vérifié sur la sonde : « 1–1 à 59,8 s », « 2 sur 2 buts ». `tests/test_latest_score_sure_after_weak_p2_1453.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P2-1452 PASSE EN ATTENTE DE SA RECEVEUSE PUIS AUTRE ACTION : PASSE FINIE PLUS TARD AVEC UNE RECEVEUSE FAUSSE, RANGÉE APRÈS L'ACTION** (passage 541, sonde Chromium : passe réussie de A #4, tir de #4 sans toucher la receveuse, puis faute de B #3 → passe « A #4 → #3 » (joueuse adverse) enregistrée APRÈS le tir) `templates/match_coding.html::flushPass` : toute autre action (ou un changement d'équipe) enregistre d'abord la passe en attente, SANS receveuse (rien n'est deviné), à sa place dans le journal, avec un avertissement dans le message (« ⚠ passe de #4 enregistrée sans receveuse »). Une passe sans receveuse compte comme passe réussie, hors réseau (vérifié avec `generate_report`). `tests/test_coding_cap_selection_p2_1451.py::test_passe_en_attente…` (Chromium, échoue sans le correctif).
- [x] **P2-1451 PAGE « CODER LE MATCH » : BONNET TOUCHÉ DÉSÉLECTIONNÉ (BASCULE), BONNET DE L'AUTRE ÉQUIPE GARDÉ AU CHANGEMENT D'ÉQUIPE, TEMPS MORT AVEC BONNET** (passage 541, sonde Chromium : codage au clic de 8 actions → enregistrement → page Statistiques recalculée à la main = juste, SAUF : 2e tir de #7 après « 7 » retouché → but enregistré sans buteuse (« #? » dans la liste des buts) ; tir de B sans bonnet choisi après une action de A #7 → « B #7 » ; temps mort « #9 ») `templates/match_coding.html` : un numéro touché est toujours sélectionné (bouton « sans n° » `#capNone` pour vider), `setTeam` vide le bonnet quand l'équipe change, temps mort enregistré sans bonnet. `tests/test_coding_cap_selection_p2_1451.py` (Chromium, échoue sans le correctif).
- [x] **P2-1450 EXPORT ZIP D'UNE VIDÉO ASSEMBLÉE (Q1.mp4 + Q2.mp4) : `04_sequences/sequence_manifest.csv` ET `scoring_sequences.csv` SANS `fichier_partie` / `instant_fichier_s`** (passage 540, sonde de bout en bout : 2 vidéos 30 s à bandeau « GRANVILLE a - 0 LILLE  Qn 7:ss » + journal `partie`/`video_s`, analyse réelle, export ZIP ; les autres CSV — événements, candidats, actions, preuves — situaient déjà chaque instant dans son fichier d'origine, P2-527) `services/deep_analysis_sequences.append_sequence_manifest` et `services/team_scoring_patterns.append_scoring_patterns_to_zip` : paramètre optionnel `file_parts` (≥ 2 fichiers, sinon colonnes inchangées), lignes passées par `analysis_product._with_file_part` ; `analysis_product_routes.export_complete_analysis` le fournit (`analysis_result_clean_v2._video_parts`) ; README du dossier mis à jour (« … de preuves et de séquences »). Vérifié sur la sonde : « 2 · Q2.mp4, 1.48 » pour le changement de période à 31,48 s. `tests/test_sequence_csv_file_parts_p2_1450.py` (2 tests, échouent sans le correctif).
- [x] **P1-1449 RÉFÉRENCE PUBLIQUE (feuille FFN) ASSOCIÉE AU MATCH SUR LES SEULS NOMS D'ÉQUIPES : MAUVAIS MATCH AFFICHÉ** (passage 539, sonde de bout en bout : match « Lille – Nice » sans date, codé 1 – 1, avec lien YouTube → le rapport (`/analysis/report.html`, « Toutes les statistiques du match ») affichait « Statistiques de la feuille publique associée » = Lille 20 – 11 Nice (FFN 2025-2026) alors que la bibliothèque contient l'aller ET le retour ; idem Granville – Montgeron / Laval / Arras… (aller-retour de N1F) ; clés brutes anglaises « team a », « score a ») `services/analysis_product.py::_public_reference` : saison de la date du match exigée (si renseignée), feuille datée (`team_stats_json._aquametric.match_date`, feuilles Granville) = même jour exigé, et UNE seule candidate au meilleur score, sinon aucune (ambigu → rien plutôt qu'un autre match). Ligne « Rapprochement » ajoutée (vérifier date / score). `services/measurement_report.py::LABELS` : libellés français des clés / valeurs de la feuille (« Équipe A (domicile) », « Source officielle », « Fédération (officiel) »…). `tests/test_public_reference_match_p1_1449.py` (6 tests, 3 échouent sans le correctif). Reste : résumés / remarques de la bibliothèque rédigés en anglais (contenu des données, non traduit).
- [x] **P2-1448 PASSE / TEMPS MORT DE L'ÉQUIPE QUI VIENT DE PERDRE LE SPRINT : SILENCIEUX** (passage 538, sonde `checks` : sprint gagné par Nice à P1 08:00 + passe de Lille à 07:59 → rien ; temps mort de Lille à 07:58 → rien ; le tir avait déjà le contrôle 4a bis) `analytics/consistency.py` : le sprint gagné (issue vide ou « gagne ») par l'adversaire compte comme une perte de ballon dans les contrôles 10 nonies (passe ≤ 1 s, « 1re : sprint gagné #5 de Nice … ») et 10 sexies (temps mort 1 à 3 s, « … pour l'équipe qui vient de perdre le sprint (le ballon est à l'adversaire) … »). Passe / temps mort de la gagnante, même instant, 2 s (passe) / 4 s (temps mort), perte codée entre les deux : rien. `tests/test_after_lost_sprint_p2_1448.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P2-1447 TIR / PASSE / TEMPS MORT D'UNE ÉQUIPE JUSTE APRÈS SON PROPRE TIR HORS CADRE : SILENCIEUX** (passage 538, sonde `checks` : tir hors cadre de Nice à 05:00 + tir / passe de Nice à 04:59 → rien ; temps mort de Nice à 04:58 → rien) `analytics/consistency.py` contrôle 10 decies : tir ou passe de T 0 < écart ≤ 1 s après un tir « hors cadre » de T (hors tirs au but), même période, sans autre ligne codée entre les deux (seules les lignes de T au même instant que le tir — fin de possession, tir doublé — n'excusent pas) → « N tirs / passes codés 1 s après un tir hors cadre de la même équipe … après un tir hors cadre, le ballon revient à l'adversaire (renvoi) : équipe d'une ligne inversée, issue du tir ou chrono à vérifier » (règle du document de projet : renvoi = dernière touche de l'attaquante ; corner = déviation de la gardienne, codée arrêt / contre). Contrôle 10 sexies (temps mort 1 à 3 s après une perte) étendu au tir hors cadre de l'équipe du temps mort. Même instant, 2 s, poteau, arrêt (rebond / corner), ligne adverse entre les deux, autre période : rien. `tests/test_action_after_own_miss_p2_1447.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P2-1446 PASSE D'UNE ÉQUIPE 1 S APRÈS QU'ELLE A PERDU LE BALLON : SILENCIEUX** (passage 537, sonde : perte de Nice à 05:00 + passe de Nice à 04:59 → rien ; idem interception / relance réussie / passe réussie de Lille) `analytics/consistency.py` contrôle 10 nonies : passe de T 0 < écart ≤ 1 s après une perte de T, une interception, une relance réussie ou une passe réussie de l'adversaire, même période, sans autre ligne codée entre les deux (les lignes de perte / récupération au même instant que la perte et les passes réussies / possessions de l'équipe qui a le ballon n'excusent pas) → « N passes codées 1 s après que l'équipe qui passe a perdu le ballon … le ballon était à l'adversaire : équipe d'une ligne inversée ou chrono à vérifier ». Passes déjà signalées par 10 octies : pas répétées. Même instant, 2 s, ballon repris (interception), relance / passe adverse ratée, passe de l'équipe qui récupère, autre période : rien. `tests/test_pass_after_own_loss_p2_1446.py` (2 tests).
- [x] **P2-1445 TIR / PASSE D'UNE ÉQUIPE 1 S APRÈS SA PROPRE FAUTE (ordinaire, exclusion, penalty concédé) : SILENCIEUX** (passage 537, sonde : faute de Nice #5 à 05:00 + tir de Nice à 04:59 → rien ; idem exclusion, penalty, passe) `analytics/consistency.py` contrôle 10 octies : tir (hors tirs au but) ou passe de T 0 < écart ≤ 1 s après une faute / exclusion / penalty concédé de T, même période, sans autre ligne codée entre les deux (seules les autres fautes de T au même instant n'excusent pas ; une faute adverse au même instant — double faute — excuse) → « N tirs / passes codés 1 s après une faute de la même équipe … après sa faute, le ballon est à l'adversaire (coup franc ou penalty) : équipe d'une ligne inversée ou chrono à vérifier ». Tirs déjà signalés par 10 quinquies / septies : pas répétés. Même instant, 2 s, perte adverse entre les deux, double exclusion, tir de l'équipe qui subit la faute, autre période : rien. `tests/test_action_after_own_foul_p2_1445.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P2-1444 TEMPS MORT DEMANDÉ PAR UNE ÉQUIPE 1 À 3 S APRÈS SA PROPRE FAUTE (ordinaire, exclusion, penalty) : SILENCIEUX** (passage 536, sonde : faute de Nice #5 à 05:00 + temps mort de Nice à 04:58 → rien) contrôle 10 sexies (P2-1442) étendu aux fautes COMMISES par l'équipe du temps mort (`faute`, `exclusion`, `penalty_concede`, issue non « obtenue ») : après une faute, le ballon revient à l'adversaire → « … pour l'équipe qui vient de commettre une faute (le ballon revient à l'adversaire) … ». Double exclusion (faute adverse au même instant), faute « obtenue », même instant, perte adverse entre les deux : rien. Test ajouté dans `tests/test_timeout_after_own_loss_p2_1442.py` (4e test).
- [x] **P2-1443 TIR D'UNE ÉQUIPE 1 S APRÈS UNE PASSE RÉUSSIE ADVERSE : SILENCIEUX** (passage 536, sonde : passe réussie Nice #5 → #7 à 05:00 + tir de Lille à 04:59 → rien) `analytics/consistency.py` contrôle 10 septies : tir de T 0 < écart ≤ 1 s après une passe RÉUSSIE de l'adversaire, même période, sans autre ligne codée entre les deux (perte, interception, faute, tir… même au même instant que la passe ; seules d'autres passes réussies / possessions de l'équipe qui passe n'excusent pas) → « N tirs codés 1 s après une passe réussie de l'adversaire … la receveuse adverse avait le ballon : équipe d'une ligne inversée ou chrono à vérifier ». Tirs déjà signalés par 10 quinquies : pas répétés. Passe ratée, même instant, 2 s, autre période : rien. `tests/test_shot_after_opponent_pass_p2_1443.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P2-1442 TEMPS MORT DEMANDÉ PAR UNE ÉQUIPE 1 À 3 S APRÈS QU'ELLE A PERDU LE BALLON : SILENCIEUX** (passage 536, sonde `checks` : perte de Nice à 05:00 + temps mort de Nice à 04:59 → rien ; 4j-bis ne regarde que les possessions codées) `analytics/consistency.py` contrôle 10 sexies : temps mort de T 0 < écart ≤ 3 s après une perte de T, une interception ou une relance réussie adverse, même période, sans AUCUNE autre ligne codée entre les deux (faute adverse, but, reprise… ; les lignes de perte / interception au même instant que la perte ne comptent pas) → « N temps morts codés pour l'équipe qui vient de perdre le ballon … seule l'équipe en possession (ou l'une ou l'autre après un but) peut demander un temps mort : équipe du temps mort ou chrono à vérifier ». Temps morts déjà signalés par 4j-bis (liste `timeout_wrong`) : pas répétés. Même instant (ordre inconnu, P1-178), 4 s, relance ratée, autre période : rien. `tests/test_timeout_after_own_loss_p2_1442.py` (3 tests, le 1er échoue sans le correctif).
- [x] **P2-1440 MÊME ACTION CODÉE DEUX FOIS À L'IDENTIQUE DANS UN MÊME FICHIER : SILENCIEUX** (passage 536, sonde : 2 lignes « perte #5 de Nice à P1 05:00 » identiques → rien, pertes comptées 2 fois ; les doublons ENTRE fichiers sont ignorés à l'import, ceux d'un même fichier gardés) `analytics/consistency.py` contrôle 4 quater : perte, interception, faute, contre, passe, duel, relance, possession, temps mort avec mêmes période, chrono, équipe, bonnet, type, issue, situation et 2e joueuse → « N actions codées en double à l'identique au même instant (1re : perte de balle #5 de Nice à P1 05:00[, 3 fois]) — doublon probable (deux clics, ligne copiée) : comptée plusieurs fois … garder une seule ligne, à vérifier ». Tirs (4 / 4 bis), exclusions / penalties (1c), sprints (4e), entrées / sorties (4h) ont leurs contrôles. Rien si les instants ne sont pas saisis (≥ 80 % au même instant, 4'). Rien retiré. `tests/test_identical_duplicate_actions_p2_1440.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P2-1441 TIR D'UNE ÉQUIPE 1 S APRÈS UNE RELANCE RÉUSSIE ADVERSE : SILENCIEUX** (passage 536, sonde : relance réussie de la gardienne de Lille à 05:00 + tir de Nice à 04:59 → rien) contrôle 10 quinquies (P2-1439) étendu aux relances RÉUSSIES de l'adversaire (message « relance réussie de la gardienne #1 de Lille »). Relance ratée (ballon disputé), même instant, 2 s, perte adverse entre les deux, relance de l'équipe qui tire : rien. `tests/test_shot_after_opponent_relance_p2_1441.py` (2 tests).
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


### 2026-12-25 ~23:40–00:20 UTC (passage 540)
- Audit : CI de main verte (09d41c9). Passage 539 terminé ; aucun item EN COURS ; P2-1450 marqué et poussé avant le code. Environnement : pip OK (Python 3.13), 2 processeurs.
- Sondes de bout en bout (TestClient, suite des conseils 538 / 539) : (1) match codé de 15 lignes (supériorité, penalty, contre-attaque, temps mort) importé via /stats/import/new → 5 tableurs, page Statistiques, rapport, ZIP, page match, liste des matchs, tableau de bord recalculés à la main = TOUT juste (dont temps en tête, plus longue période sans marquer, gardiennes, fautes personnelles) ; (2) match codé avec possessions / passes / interception / relance / duel / sprint / contre → durées moyennes de possession, moment du tir, réseau de passes, issues de possession = justes ; (3) 2 vidéos 30 s (ffmpeg drawtext) + journal `partie` via POST /matches, analyse réelle (OCR) → buts candidats aux bons instants, contrôle tableau / codage juste, rapport et ZIP cohérents ; ordre naturel des noms de fichiers vidéo (Q10, « 2e mi-temps », GoPro GX01/GX02, chiffres romains, « première / deuxième ») = juste. 1 défaut → P2-1450.
- Items : **P2-1450** [x] séquences de l'export ZIP situées dans leur fichier d'origine (vidéo assemblée).
- Tests : 1 fichier ajouté (2 tests), aucun test existant modifié. Local : 59 fichiers (export ZIP / séquences / motifs de but) = 312 passés. CI GitHub `agent/p2-1450` VERTE avant poussée sur main.
- Écarté exprès : `feuille_equipes.csv` vide (en-tête seul) quand aucune feuille de totaux n'est importée (lien affiché seulement si la feuille existe : sans effet pour l'utilisatrice) ; lecture OCR brute « /:44 » affichée telle quelle dans la liste des lectures (le chrono illisible n'est pas utilisé).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes de bout en bout encore à faire : vidéo unique longue avec bandeau à changement de période, capture YouTube (navigateur) avec stats, page « Coder le match » dans Chromium.

### 2026-12-26 ~00:40–01:50 UTC (passage 541)
- Audit : CI de main en cours sur e30d2e7 au départ (verte ensuite). Passage 540 terminé ; aucun item EN COURS ; chaque item marqué et poussé avant le code (horodatages des marques approximatifs). Environnement : pip OK (Python 3.13), 2 processeurs ; CI GitHub ~30 min par branche quand 4–5 tournent en parallèle.
- Sondes de bout en bout (suite des conseils 538–540) : (1) page « Coder le match » dans Chromium (codage au clic de 8 actions, enregistrement, page Statistiques recalculée à la main = juste : score par période, supériorité 1/1, arrêts %, temps en tête 31:30, plus longue période sans marquer 29:22 / 23:00) → 3 défauts d'ergonomie qui faussaient des données ; (2) vidéo unique 60 s, bandeau centré large « GRANVILLE a - b LILLE  Qn m:ss », Q1 → Q2, analyse réelle → 3 défauts ; (3) mêmes images en 2 fichiers Q2.mp4 + Q1.mp4 envoyés dans le désordre : ordre naturel, instants situés dans leur fichier, mêmes lectures = juste.
- Items : **P2-1451** [x] bonnet touché désélectionné / gardé au changement d'équipe ; **P2-1452** [x] passe en attente de receveuse puis autre action ; **P2-1453** [x] lecture sûre précédée de lectures moins sûres non retenue ; **P1-1454** [x] bandeau centré large coupé des deux côtés ; **P2-1455** [x] vidéo arrêtée avant la fin du match ; **P3-1456** [x] chrono remis à la durée réglée au changement de période.
- Tests : 5 fichiers ajoutés / complétés (10 tests, dont 3 Chromium), aucun test existant modifié. Local : 106 fichiers codage = 593 passés ; 180 fichiers score / OCR / diagnostics / pipeline = 1 333 passés + 4 échecs environnementaux attendus (rapidocr) ; 87 fichiers vision / OCR = 1 116 passés + 4 attendus. CI GitHub des 6 branches `agent/…` VERTES avant poussée sur main ; P2-1455 rebasée sur P2-1453 (même fichier) et 1 196 tests relancés localement.
- Écarté exprès : bouton de correction de la receveuse d'une passe dans le journal (à faire si demandé ; aujourd'hui : supprimer et recoder) ; début de Q1 non filmé (P2-1261 : Q2–Q4 seulement) ; zones « bas » à score 0 relues après élargissement (coût OCR seulement).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes encore à faire : bandeau en bas centré large, bandeau à deux lignes centré, capture YouTube avec stats, page « Coder le match » avec vidéo importée (synchronisation, lecture du tableau, parties).

### 2026-12-26 ~01:40–02:40 UTC (passage 542)
- Audit : CI de main en cours (9bb141b, passage 541) ; P3-1456 EN COURS (01:24, passage 541) : item différent pris, P1-1457 marqué et poussé avant le code. Environnement : pip OK (Python 3.13), 2 processeurs ; `rapidocr-onnxruntime` installable seulement en 1.2.3 (incompatible : `KeyError model_path`) → Tesseract utilisé localement. **Capture navigateur** : le débit de lecture (`playback_rate`, x2 par défaut) se donne à la CRÉATION de session (`/browser-capture/session`), pas à `/finish` (sinon les instants de la capture sont doublés).
- Sondes de bout en bout (TestClient, conseillées au passage 541) : (1) capture navigateur d'un lien YouTube (webm 60 s, bandeau, 2 buts) + journal importé depuis la page de codage → rapport, statistiques, contrôle tableau / codage, fin de vidéo = justes avec une police ordinaire ; zéro pointé → défaut P1-1457. (2) Lien YouTube en 2 parties, capture partie 1 puis partie 2 (`youtube_part`), journal `partie` / `video_s` relatif → instants recalés (partie 2 à 60 s), score 1–1, morceaux absents et fin de vidéo justes. (5) Fichier vidéo à bandeau clair « 2ND » sous H.264 CRF 30 : 3 buts justes, Q1 absente non dite → P2-1458. (3) Fichier vidéo à bandeau en bas sur deux lignes (noms empilés, chrono à droite) : 18 lectures, 2 buts aux bons instants. (4) Bandeau avec chrono de possession jaune à droite : non lu comme score, 2 buts justes.
- Items : **P1-1457** [x] score lu impossible en Q1 écarté et signalé ; **P2-1458** [x] vidéo filmée dans une seule période autre que Q1 : périodes précédentes dites absentes.
- Tests : 2 fichiers ajoutés (7 tests) ; 1 assertion existante précisée (P2-1458, voir l'item). Local : 213 fichiers (score / tableau / diagnostics / buts) = 1 867 passés + 4 échecs environnementaux attendus (rapidocr) ; avec P2-1458 : 268 fichiers = 2 216 passés + 4 attendus, 183 fichiers « absent » = 1 339 passés. CI GitHub `agent/p1-1457` et `agent/p2-1458` (contient P1-1457) VERTES avant poussée sur main.
- Écarté exprès : corriger le côté bien lu d'une lecture écartée (jamais de valeur inventée) ; règle étendue aux périodes 2–4 (majorant trop large pour servir) ; durée de période déduite du 1er chrono rond (dangereux si la vidéo commence en cours de Q1).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes encore à faire : bandeau clair (texte foncé sur fond blanc) sous H.264, page « Coder le match » avec vidéo importée (Chromium), séance de tirs au but filmée.

### 2026-12-26 ~02:40–03:40 UTC (passage 543)
- Audit : CI de main en cours sur 4a5f24f au départ (verte ensuite). Passage 542 terminé ; aucun item EN COURS ; chaque item marqué et poussé avant le code. Environnement : pip OK (Python 3.13), 2 processeurs ; CI GitHub ~20–35 min par branche.
- Sondes de bout en bout (conseillées au passage 542) : (1) page « Coder le match » dans Chromium avec 2 fichiers Q1.mp4 + Q2.mp4 analysés (uvicorn réel) : lecture période / chrono au tableau, fichier d'origine, buts codés, page Statistiques recalculée à la main (temps en tête 8:02, égalité 7:58, plus longue période sans marquer 15:47 / 8:15) = juste → 1 défaut (P2-1459) ; (2) fichier vidéo commençant en Q3 5:00 à 4–3, bandeau clair texte foncé sous H.264 CRF 30, mire + horodatage parasites : 2 buts justes, Q1/Q2 absentes dites → 2 défauts (P2-1460, P2-1461) ; (3) fichier de 12 min (Q1 entier + pause 0:00 + début Q2), 4 buts : analyse en ~2 min, 4 / 4 fenêtres justes, fin de vidéo juste ; journal `video_s` seul importé : 8 / 14 lignes rejetées → P1-1462 (constaté) ; (4) 2 fichiers de formats différents (720p H.264 + 1080p VP9/Opus) : assemblés, lectures et buts justes ; (5) 14 formes de liens YouTube : identifiant extrait partout (liste de lecture, chaîne, Vimeo acceptés pour la capture d'onglet, voulu).
- Items : **P2-1459** [x] chrono / période figés d'une ancienne lecture du tableau signalés sur la page de codage ; **P2-1460** [x] buts marqués avant le début de la vidéo dits non filmés (plus de « revoir » vers 0 s) ; **P2-1461** [x] codage des seuls moments filmés comparé aux buts vus.
- Tests : 3 fichiers ajoutés (7 tests, dont 1 Chromium) ; 1 dict attendu complété d'une clé (P2-1460). Local : 215 fichiers codage = 1 120 passés ; 219 fichiers diagnostics / rapport = 1 790 passés + 4 échecs environnementaux attendus (rapidocr) ; 182 fichiers score / statistiques = 955 passés + 3 attendus. CI `agent/p2-1459`, `agent/p2-1460`, `agent/p2-1461` VERTES (P2-1459 poussée sur main avant la fin de sa CI, par erreur de branche ; verte ensuite).
- Nouvelles lacunes : **P1-1462** (lectures « période + chrono » trop espacées sur un fichier entier : import `video_s` seul en grande partie rejeté, page de codage rarement synchronisée ; confiance Tesseract < 0,45 sur des lectures exactes).
- Écarté exprès : extrapoler le chrono entre deux lectures éloignées (le chrono s'arrête à chaque coup de sifflet) ; colonne « Score » de la liste des buts recalée sur le tableau quand le début du match n'est pas codé (à faire seulement si le score de départ est prouvé, cf. P2-1461) ; identifiant YouTube de 10 caractères accepté (le lecteur dit l'erreur).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % (P1-1462) · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : **P1-1462** (relecture du tableau à la demande aux instants des événements importés / codés) ; P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644.

### 2026-12-26 ~03:40–04:40 UTC (passage 544)
- Audit : CI de main en cours sur 9e5e22c au départ (verte ensuite). Passage 543 terminé (journal poussé) ; aucun item EN COURS ; P1-1462 marqué et poussé avant le code.
  Environnement : pip OK (Python 3.13, `pip install --break-system-packages -r source/requirements.txt pytest`), Tesseract + ffmpeg (drawtext) présents.
- Items : **P1-1462** [x] tableau relu à la demande sur la vidéo téléversée aux instants des lignes `video_s` sans lecture (sonde 14 lignes : 9 → 14 justes) ;
  **P2-1463** [x] même relecture sur la page « Coder le match » à la pause / après un saut (Chromium : 4 instants sans lecture → période + chrono exacts) ;
  **P1-1464** [x] paire de relectures faibles confrontée aux lectures fiables voisines (erreur systématique d'un chiffre écartée) ;
  **P2-1465** [x] relecture bornée en durée (45 s) : timeline de match entier 136 lignes → 52 sans / 135 avec, en 21,6 s.
- Tests : 2 fichiers ajoutés (`test_board_on_demand_p1_1462.py` 9 tests dont 1 OCR réel, `test_coding_board_on_demand_p2_1463.py` 3) ; aucun test existant modifié.
  Local : 331 fichiers import / codage / tableau = 1 721 passés, 22 ignorés. CI GitHub verte sur `agent/p1-1462` (poussé sur main), puis sur `agent/p2-1465`
  (P2-1463 + P1-1464 + P2-1465 empilés) avant poussée sur main. Suite complète locale trop lente sur 2 cœurs pendant une autre exécution (~1 %/min) : s'appuyer sur la CI.
- Sonde supplémentaire : bandeau en bas CENTRÉ large (1280×720, « GRANVILLE  2 - 1  LILLE   Q2 7:00 », CRF 30) : 26 / 26 lectures utilisables, 2 buts justes
  à 60,4 / 151,1 s, buts d'avant la vidéo dits non filmés. RAS. Constat : une lecture toutes les ~12 s même sur 4 min de vidéo → la relecture à la demande sert aussi aux vidéos courtes.
- Écarté exprès : relecture à la demande pour un lien YouTube (pixels non conservés) ou une capture lue en accéléré (`source_time_scale` ≠ 1) ; extrapoler le chrono ;
  relire pendant l'affichage du rapport (OCR à chaque ouverture : trop lent sans cache).
- Nouvelles lacunes : **P2-1466** rapport SANS codage (événements vérifiés de l'appli) : période / chrono « approximés » pour les événements loin des lectures —
  piste : relectures à la demande gardées dans un fichier par vidéo (`UPLOAD_DIR/.board_reads/`) et fusionnées dans `_scoreboard_readings`.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P2-1466 ; reste P1-1411 / P1-644. Sondes encore à faire : séance de tirs au but filmée,
  capture YouTube avec stats, timeline Sportscode XML réelle sur un fichier vidéo entier (même relecture, chemin `timeline_to_csv`).

### 2026-12-26 ~04:40–05:20 UTC (passage 545)
- Audit : CI de main verte (1111cad). Passage 544 terminé ; aucun item EN COURS ; P2-1466 marqué et poussé avant le code. Environnement : pip OK (Python 3.13), 2 processeurs ; CI GitHub ~25 min par branche.
- Sonde (TestClient) : nouvelle analyse avec vidéo + journal `video_s` seul (CSV puis timeline Sportscode XML) dans le même envoi → actions comptées sans date
  (feuille par joueuse tirée du journal) et fichier à réimporter à la main après l'analyse → **P1-1467**.
- Items : **P2-1466** [x] relectures du tableau à la demande gardées par vidéo (`.board_reads/`) ; action saisie loin des lectures relue à sa validation → rapport sans codage
  daté au tableau ; **P1-1467** [x] journal à temps vidéo seul envoyé avec la vidéo gardé (`.stats_pending/`), daté en un clic (page Statistiques + page résultat) une fois le tableau lu.
- Tests : 2 fichiers ajoutés (`test_stored_board_reads_p2_1466.py` 3, `test_pending_video_journal_p1_1467.py` 2) ; aucun test existant modifié. Local : 222 fichiers import = 1 096 passés ;
  79 fichiers page résultat = 386 passés ; 23 fichiers événements / tableau = 193 passés. CI GitHub `agent/p2-1466` et `agent/p1-1467` (contient P2-1466) VERTES avant poussée sur main.
- Écarté exprès : import AUTOMATIQUE du journal à la fin de l'analyse (tâche de fond sans requête ni session : l'import et ses refus doivent être vus) — un clic, avis sur
  les deux pages ; relire les actions saisies avant P2-1466 (pas de déclencheur sans relecture à l'affichage).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes encore à faire : séance de tirs au but filmée,
  capture YouTube avec stats, bouton « Dater les actions » dans Chromium après une vraie analyse (vidéo à bandeau + timeline XML).

### 2026-12-26 ~05:40–06:25 UTC (passage 546)
- Audit : CI de main verte (5d302a7). Passage 545 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13), 2 processeurs, Tesseract + ffmpeg ; CI GitHub ~20 min par branche.
- Sonde (uvicorn + Chromium) : nouvelle analyse vidéo 150 s à bandeau (Q1 8:00 → 5:30, buts à 40 s et 100 s) + timeline Sportscode XML sans chrono dans le même envoi, vraie analyse,
  bouton « Dater les actions du journal au tableau » (P1-1467) : 5 actions datées justes (P1 7:21 / 7:00 / 6:21 …), score 1–1 « concordant ». Défaut trouvé → P2-1468 ; même défaut au début → P2-1469.
- Items : **P2-1468** [x] fin de vidéo en cours de période bornant temps en tête / disette / dernière minute + avis ; **P2-1469** [x] début de période non filmé dit (durée réglée) + même borne au début.
- Tests : 1 fichier ajouté (`test_filmed_end_score_flow_p2_1468.py`, 5 tests) ; aucun test existant modifié. Local : 1 550 tests (statistiques / rapport / diagnostics) passés, 3 échecs environnementaux connus (rapidocr).
  CI GitHub `agent/p2-1468` puis `agent/p2-1469` VERTES avant poussée sur main.
- Écarté exprès : morceaux absents À L'INTÉRIEUR des périodes (P2-569 / P2-1260) dans le temps en tête — si le score est le même avant et après le trou, temps en tête et disette restent exacts ;
  sinon des buts non filmés sont déjà signalés (P1-866). Début de vidéo à 8 min non confirmée (P2-1262) : rien n'est dit (comme P2-1261).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes encore à faire : séance de tirs au but filmée, capture YouTube avec stats,
  morceau absent avec but au milieu (temps en tête à travers le trou).

### 2026-12-26 ~06:40–07:30 UTC (passage 547)
- Audit : CI de main verte (0758e30). Passage 546 terminé ; aucun item EN COURS ; P2-1470 marqué et poussé avant le code. Environnement : pip OK (Python 3.13), 2 processeurs ; CI GitHub ~20 min par branche.
- Sonde (pure Python) : vidéo assemblée de 2 fichiers qui se recouvrent (40 s / 90 s, but dans le passage revu, avec et sans chrono) → buts justes, recouvrement non dit → **P2-1470**.
- Item : **P2-1470** [x] recouvrement des fichiers importés mesuré par le chrono et dit au diagnostic.
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Local : 40 fichiers diagnostic / parties / page résultat = 151 passés ; suite complète locale 7 558 passés, 4 échecs environnementaux connus (rapidocr).
  CI GitHub `agent/p2-1470` VERTE avant poussée sur main.
- Décision notée (question du passage 526) : « 5m penalty missed » / « Shot missed » anglais = hors cadre gardé (les feuilles World Aquatics séparent missed / saved / blocked) ; « Penalty raté » français reste ambigu (raté = arrêté ou à côté) et demande l'issue.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes encore à faire : séance de tirs au but filmée, capture YouTube avec stats, morceau absent avec but au milieu, actions candidates (`video_action_runner`) en double dans un recouvrement de fichiers.

### 2026-12-26 ~07:40–08:30 UTC (passage 548)
- Audit : CI de main verte (84bc2d3). Passage 547 terminé ; aucun item EN COURS ; P2-1471 marqué et poussé avant le code. Backlog > 150 Ko : archivé (items ≤ P2-1439 et journaux avant 540 → archive ; 213 → 96 Ko). Environnement : pip OK (Python 3.13), 2 processeurs.
- Sondes (pure Python) : recouvrement de fichiers importés côté actions candidates → **P2-1471** ; journaux par fichier vidéo qui se recouvrent → **P2-1472** ; séquences d'actions à cheval sur une jonction de fichiers → **P2-1473**.
- Items : **P2-1471** [x] doublons probables d'actions candidates exclus des totaux (gardés visibles) ; **P2-1472** [x] cause « passage filmé deux fois » au lieu de « deux personnes » ; **P2-1473** [x] séquences coupées aux jonctions.
- Tests : 3 fichiers ajoutés (8 tests) ; aucun test existant modifié. Local : fichiers ciblés (actions vidéo, chronologie, page résultat, recouvrement, doublons inter-fichiers) verts ; suite complète locale : 7 561 passés, 4 échecs environnementaux connus (rapidocr). CI GitHub `agent/p2-1471` et `agent/p2-1473` (contient les trois) VERTES avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes encore à faire : séance de tirs au but filmée, capture YouTube avec stats, morceau absent avec but au milieu, sonde Chromium de deux fichiers vidéo qui se recouvrent (page « Preuves du tableau » + actions).
