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

> **Archivage (passages 433, 461, 483, 504, 520, 548, 569 et 590)** : les items terminés jusqu’à P2-1439 (passage 548) et les plus anciens items P0 faits (passage 569), les journaux avant le passage 582, les items P0 faits des passages 565–578 (passage 590), P2-1213 / P1-975 (journaux jusqu'au passage 511) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [x] **SONDE PASSAGE 595 (faite)** : `sonde_un_fichier_pause.py --tm-vide 60 --tm-exclusion` (nouvelle option : exclusion de Granville #7 à Q2 7:45, temps mort de Lille codé à Q2 7:40 PENDANT l'exclusion, bandeau vidé 60 s, but de Lille à Q2 7:30 = 15 s de jeu / 75 s de vidéo après l'exclusion) : juste (« Exclusions adverses suivies d'un but dans les 18 s : Lille 1/1 », temps en tête 1:50 / 0:00 / égalité 1:10 sur 3:00, temps mort non compté comme jeu). Puis `--sans-chrono` (timeline sans étiquette Clock, cas courant d'un export Sportscode) `--dater` (bouton « Dater les actions du journal au tableau ») : toutes les actions datées au tableau, mêmes résultats (± 1 s). Défaut avec `--tm-decalage 30` (temps mort codé au milieu du temps mort, bandeau vidé) : **P2-1576**.
- [x] **P2-1576 ACTION CODÉE PENDANT UN TEMPS MORT OÙ LE BANDEAU EST MASQUÉ : REFUSÉE « AUCUNE LECTURE DU TABLEAU À MOINS DE 8 S AVANT ET APRÈS 160 S »** alors que le tableau lit P2 7:40 juste avant et P2 7:39 juste après le trou de 60 s (chrono arrêté ; un temps mort se code souvent au milieu ; les diffusions retirent souvent le bandeau pendant un temps mort) **FAIT** : `analytics/scoreboard_clock._stopped_through` (même période, même chrono à 1 s près avant et après, trou ≤ `STOPPED_GAP_S` = 180 s, chaque lecture confirmée par sa voisine extérieure compatible à ≤ 15 s) → `clock_at` date au chrono lu avant le trou (± 1 s). Chrono qui a couru, lecture non confirmée, voisine incompatible, trou > 180 s, changement de période : refus inchangé. Sonde relancée : « P2 07:40 Lille – Temps mort période/chrono lus au tableau (vidéo) ▶ 2:40 », aucun rejet. Test `tests/test_stopped_clock_hidden_board_p2_1576.py` (3, 1 échoue sans le correctif).
- [x] **P2-1577 JOURNAL À TEMPS VIDÉO GARDÉ (P1-1467), ANALYSE TERMINÉE SANS AUCUNE LECTURE DU TABLEAU (VIDÉO SANS INCRUSTATION) : « … TANT QUE L'ANALYSE N'A PAS LU LE TABLEAU. REVENEZ ICI QUAND ELLE EST TERMINÉE : UN BOUTON DATERA CHAQUE ACTION »** (sonde 595 `--sans-bandeau --sans-chrono` : bouton qui n'apparaîtra jamais, l'utilisatrice attend) **FAIT** : `match_stats_routes._last_video_workflow_status` (dernier job `video_workflow`, « » si en cours) → `_video_journal_notice` : `complete` → « l'analyse de la vidéo est terminée sans lire le tableau de score (… vidéo sans incrustation du tableau ?). Ses actions restent comptées sans date : elles ne peuvent pas être datées automatiquement. … ajouter au fichier le chrono … et la période de chaque action puis le réimporter, ou coder le match » ; `failed` → « … s'est arrêtée sans lire le tableau : la relancer ; une fois le tableau lu, un bouton … » ; en cours / jamais lancée : texte inchangé. Test `tests/test_video_journal_no_board_p2_1577.py` (2, échouent sans le correctif).
- [x] **SONDE PASSAGE 594 (faite)** : `sonde_un_fichier_pause.py --tm-vide N` (nouvelle option : temps mort à Q2 7:40, bandeau ENTIER vidé N s, chrono arrêté ; buts de Q2 décalés d'autant). `--pause 20 --tm-vide 30` puis `--pause 20 --pause-board blank --tm-vide 220` (bandeau absent sur ~55 % de la vidéo) : rien de faux (chrono lu, temps en tête 2:00 / 0:00 / égalité 1:00 sur 3:00 recalculés à la main : justes ; le temps mort n'est pas compté comme jeu). Item traité : **P3-1574**.
- [x] **SONDE PASSAGE 593 (faite)** : `sonde_un_fichier_pause.py --pause 0 --q1-coupe 60 --feuilles ecart` (nouvelles options : un seul fichier, Q1 filmé de 1:30 à 0:30, fin de Q1 non filmée, puis directement Q2 8:00 chrono plein ; feuilles par joueuse Q1–Q4, Granville 2 buts en Q1). P3-1569 validé de bout en bout : « Fin de P1 : feuille de P1 Granville 2 – 0 Lille, tableau lu au début de P2 (fin de P1 non filmée ; …) Granville 1–0 Lille — feuille ou lecture du tableau à vérifier ». Morceau non filmé P1 0:32 → fin de P1 dit, temps en tête juste (2:00 / 0:00 / égalité 1:00 sur 3:00). Défaut : **P3-1572**.
- [x] **P3-1575 DÉBUT DE PÉRIODE NON FILMÉ (DURÉE RÉGLÉE) / JONCTION DE MOINS DE 20 S : NON DIT** (même cause que P3-1574 : Q1 lue jusqu'à 0:00, puis Q2 lue 7:45 deux secondes plus tard, périodes réglées à 8:00) **FAIT** : `period_end_gaps` : marge `PERIOD_END_GAP_TOLERANCE_S` (5 s) pour tous ses morceaux (fin, début, jonction : lectures toujours corroborées par une voisine qui décompte ; durée non réglée : jamais de début affirmé, inchangé). Test ajouté dans `tests/test_period_end_gap_under_tolerance_p3_1574.py`.
- [x] **P1-1573 BANDEAU VIDÉ PENDANT UNE PAUSE SUR > 20 % DES 40 IMAGES ÉCHANTILLONNÉES : AUCUN CHRONO LU DE TOUTE LA VIDÉO** (sonde du passage 593 : `--pause 20 --pause-board blank --q1-coupe 60` ; la zone « haut large » 0–72 % coupait « Q1 1:30 » en « Q1 1:3 » → `clock_seconds` None partout ; rapport : « sur 16:00 de périodes codées », temps en tête 8:30 au lieu de 2:00, ni début de P1 non filmé ni contrôle fin de P1) **FAIT** : `services/vision_baseline._frames_with_overlay` : avant le recadrage d'une zone, les images qui ne gardent pas 60 % des contours présents sur au moins la moitié des images (bandeau vidé, le seul cadre ne suffit pas) sont écartées, si au moins la moitié (et 3) restent ; bandeau toujours affiché : rien ne change. Sonde relancée : chrono lu (« Q2 6:30 »), temps en tête 2:00 / 0:00 / 1:00 sur 3:00, contrôle « Fin de P1 … tableau lu au début de P2 » présent. Test `tests/test_overlay_hidden_during_pause_p1_1573.py` (4, dont un qui montre la coupure sans le filtre).
- [x] **P3-1574 FIN DE PÉRIODE NON FILMÉE DE MOINS DE 20 S (TOLÉRANCE `UNFILMED_GAP_TOLERANCE_S`) : « SUR 3:00 DE JEU FILMÉ »** (sonde 593, `--pause 20 --pause-board blank --q1-coupe 60` : dernière lecture Q1 0:30, première Q2 7:58, 22 s de vidéo plus tard → au moins 8 s de Q1 non filmées, sans compter la pause entre périodes ; non dit, temps en tête compté « filmé »). Piste : tenir compte d'une pause minimale entre périodes pour AFFIRMER un saut (sans compter la pause comme du jeu), ou dire « au moins N s possiblement non filmées » sous la tolérance. P3 (écart < tolérance voulue contre les erreurs d'OCR). **FAIT** : `services/autonomous_engine.period_end_gaps` : fin de période SEULE (lecture de fin corroborée par une précédente qui décompte, période suivante lue deux fois) → tolérance `PERIOD_END_GAP_TOLERANCE_S` = 5 s (erreur de lecture du chrono) au lieu de 20 s ; trou à l'intérieur d'une période et début de période (durée réglée) : 20 s inchangés. Sonde 593 relancée : « 1 morceau de jeu absent de la vidéo aux changements de période (au moins 8 s de jeu au chrono) », page Statistiques « sur 3:00 de jeu, dont 0:30 non filmées où le score lu au tableau n'a pas changé (P1 0:30 → fin de P1) ». Même preuve pour un but vu de part et d'autre de la fin de période : `_period_end_corroborated` + `_across_period_jump_note(corroborated=)` → « fin de Q1 absente de la vidéo ; le but a pu y être marqué, hors de la vidéo » au lieu de « but probable à la sirène » (assez de vidéo pour finir la période, ou chrono de Qp qui ne décompte pas : texte inchangé). Test `tests/test_period_end_gap_under_tolerance_p3_1574.py` (5, 2 échouent sans le correctif).
- [x] **P3-1572 CHRONOS « P2 07:58 » / « P1 00:00 » DANS LES CONTRÔLES DU TABLEAU DE SCORE, « P2 6:30 » PARTOUT AILLEURS** **FAIT** : `analytics/scoreboard_clock._mmss` → m:ss (comme `analytics/report._mmss`). Assertions de 9 fichiers de tests mises au nouveau format (même texte, aussi strictes : `test_analytics_scoreboard_clock`, `test_match_stats`, `test_coded_goal_vs_board_p2_1385`, `_edges_p2_1494`, `test_untimed_goals_vs_board_p2_1506`, `test_clock_check_which_is_wrong_p2_1520`, `test_period_sheets_vs_board_p2_1565`, `test_period_end_read_at_next_start_p3_1569`).
- [x] **SONDE PASSAGE 592 (faite)** : lacunes du passage 591 traitées (**P3-1568**, **P3-1569**) ; `sonde_deux_fichiers.py --tableaux ecart` relancée : liste « À vérifier » du tableau d'équipes lisible, rien de faux vu (temps en tête 4:00 / 1:00 sur 5:00, plus longue période sans marquer 4:10 / 4:10 recalculés à la main : justes).
- [x] **SONDE PASSAGE 592 bis (faite)** : `sonde_deux_fichiers.py --tableaux mt-ecart` (nouvelle variante : un seul tableau d'équipes écrit par MI-TEMPS, « Granville MT1;Granville MT2;Lille MT1;Lille MT2 », Granville 3 buts en MT1 dont 2 codés). Justes : score par mi-temps dit, « score par quart inconnu », écart de MT1 dit. Défauts : **P3-1570**, **P3-1571**.
- [x] **P3-1570 NOTE D'IMPORT CONTRADICTOIRE : « TABLEAU DE TOTAUX PAR ÉQUIPE ENREGISTRÉ TEL QUEL » PUIS, POUR LE MÊME FICHIER, « FEUILLE DE TOTAUX PAR ÉQUIPE (NON IMPORTÉE, … ) »** **FAIT** : `analytics/app_bridge` (contrôle de score d'une feuille de totaux avec actions) → « (pas ajoutée aux actions : les totaux du rapport sont recalculés à partir des actions) ». Assertions de `test_workbook_team_sheet_with_actions_p2_799` / `test_team_sheets_by_period_with_actions_p2_798` mises au nouveau texte (aussi strictes). Test ajouté dans `tests/test_team_sheet_notes_join_p3_1568.py` (échoue sans le correctif).
- [x] **P3-1571 TABLEAU D'ÉQUIPES / FEUILLES PAR MI-TEMPS : « MT1 : … (TABLEAU DE LA PÉRIODE COMPARÉ AUX BUTS CODÉS DE CETTE PÉRIODE) ; MT2 SANS ACTION CODÉE : AUCUN BUT À SON TABLEAU DE PÉRIODE »** **FAIT** : `analytics/box_score.period_goal_checks` : « mi-temps » au lieu de « période » quand `halves`. Assertion de `test_period_player_sheets_goals_by_period_p2_1562` (cas MT, P3-1563) mise au nouveau texte (aussi stricte). Test ajouté dans `tests/test_team_sheet_notes_join_p3_1568.py`.
- [x] **P3-1568 LISTE « À VÉRIFIER » DE LA SECTION « TABLEAU DE TOTAUX PAR ÉQUIPE IMPORTÉ » : « …PÉRIODE). ; P3… »** (lacune du passage 591 : phrases terminées par un point jointes par « ; ») **FAIT** : `match_stats_routes._join_notes` (point final de chaque note retiré, sauf « ... », un seul point à la fin si une note en avait un) utilisé par `_team_sheet_section`. Test `tests/test_team_sheet_notes_join_p3_1568.py` (2, échouent sans le correctif).
- [x] **P3-1569 FIN DE PÉRIODE NON FILMÉE : LE CONTRÔLE FEUILLES / TABLEAU D'ÉQUIPES PAR PÉRIODE ↔ TABLEAU DE SCORE (P2-1565 / P2-1566) NE VOYAIT PAS LE SCORE LU AU DÉBUT DE LA PÉRIODE SUIVANTE** (lacune du passage 591) **FAIT** : `analytics/scoreboard_clock._period_end_scores` : sans lecture de fin de Pn, les deux premières lectures fiables de P(n+1) au même score, la première avec le chrono encore plein (≥ chrono le plus haut lu − 10 s, période lue d'au moins 5 min), postérieures à la dernière lecture de Pn → score de fin de Pn (aucun jeu pendant la pause) ; message « tableau lu au début de P2 (fin de P1 non filmée ; P2 08:00, 500 s de vidéo) ». Lecture de fin de période filmée : prioritaire ; P(n+1) prise en cours, lecture isolée ou instable : rien. Test `tests/test_period_end_read_at_next_start_p3_1569.py` (2).
- [x] **SONDE PASSAGE 591 (faite)** : lacune du passage 590 (`sonde_deux_fichiers.py --feuilles ecart`) → **P2-1565** ; nouvelle option `--tableaux juste|ecart` (tableaux de totaux par équipe P1–P4 déclarés, Granville 2 buts en P1 alors que le tableau de score lit 1–0) → **P2-1566**, **P2-1567**. `juste` / `q12` : rien de faux, rien de plus dit.
- [x] **P2-1565 FEUILLES PAR JOUEUSE DE PÉRIODE ADDITIONNÉES CONTREDITES PAR LE TABLEAU LU EN FIN DE PÉRIODE : NON DIT** (lacune du passage 590 : `sonde_deux_fichiers.py --feuilles ecart`, feuille de P1 « Granville 2 buts » alors que le tableau lisait 1–0 à P1 0:00 ; le codage, lui, concordait avec le tableau, donc seul « P1 : Granville 2 buts sur la feuille de P1, 1 codé » était dit) **FAIT** : `analytics/scoreboard_clock._period_end_scores` (dernière lecture fiable de chaque période à ≤ 10 s de la fin ET lecture précédente de la même période au même score ; replay / pause / passage filmé deux fois / confiance < 0,65 ignorés) + `period_sheets_vs_board(period_goals, observations, a_side, names, halves)` : score des feuilles CUMULÉ depuis P1 (arrêt à la 1re feuille sans buts lisibles) comparé au tableau : « Fin de P1 : feuille de P1 Granville 2 – 0 Lille, tableau lu à la fin de P1 (P1 00:00, 89,9 s de vidéo) Granville 1–0 Lille — feuille ou lecture du tableau à vérifier (rien n'est corrigé). » ; côtés non lus : nombres comparés sans ordre (« 1–0 (gauche–droite du bandeau, équipes non lues) ») ; même écart qu'à la fin précédente : « même écart … (aucun écart nouveau dans cette période) » ; mi-temps : MT1 → fin de P2, MT1 + MT2 → fin de P4. Branché dans `match_stats_routes._box_score_html` via `_period_sheets_board_checks` (`_score_observations` : vidéo actuelle seulement, côté par `coded_team_side`). Fin de période non filmée / lecture isolée : rien. Vérifié de bout en bout par la sonde (`ecart` : dit ; `juste` / `q12` : rien). Test `tests/test_period_sheets_vs_board_p2_1565.py` (4, échouent sans le correctif).
- [x] **P2-1566 MÊME CONTRÔLE POUR LE SCORE PAR PÉRIODE (OU PAR MI-TEMPS) D'UN TABLEAU DE TOTAUX PAR ÉQUIPE IMPORTÉ** **FAIT** : `period_sheets_vs_board(…, source='tableau')` (« Fin de P2 : tableau d'équipes, score cumulé de P1 à P2 Rouen 2 – 0 Nice, tableau de score lu à la fin de P2 (…) 1–0 (gauche–droite du bandeau, équipes non lues) — tableau d'équipes ou lecture du tableau de score à vérifier ») ; `sheet['periodes']`, sinon `sheet['mi_temps']`, passé à `_team_sheet_section(board_notes=)` (liste « À vérifier » de la section « Tableau de totaux par équipe importé »). Tableau d'une partie du match (périodes manquantes depuis P1) : rien. Test ajouté dans `tests/test_period_sheets_vs_board_p2_1565.py`.
- [x] **P2-1567 TABLEAU D'ÉQUIPES PAR PÉRIODE : ÉCART DE BUTS AVEC LE CODAGE DIT PAR PÉRIODE SEULEMENT DANS LA NOTE DE L'IMPORT, PUIS AU TOTAL DANS LE RAPPORT** (sonde 591 `sonde_deux_fichiers.py --tableaux ecart` : la section « Tableau de totaux par équipe importé » disait seulement « score du tableau 3 – 1, buts codés 2 – 1 », même défaut que P2-1562 pour les feuilles par joueuse) **FAIT** : `box_score.period_goal_checks(…, doc='tableau')` (« P1 : Granville 2 buts au tableau d'équipes de P1, 1 codé (tableau de la période comparé aux buts codés de cette période). », « P3, P4 sans action codée : aucun but à leurs tableaux de période… ») appliqué dans `_team_sheet_section` à `sheet['periodes']` (sinon `mi_temps`) quand le codage a des tirs. Texte des feuilles par joueuse inchangé. Sonde : nouvelle option `--tableaux juste|ecart` (tableaux equipes_q1…q4.csv, périodes déclarées). Test ajouté dans `tests/test_period_sheets_vs_board_p2_1565.py`.
- [x] **SONDE PASSAGE 590 (faite)** : `tools/sonde_deux_fichiers.py --feuilles juste|ecart|q12` (nouvelle option : après création, feuilles par joueuse Q1.csv … Q4.csv importées en « Ajouter » ; `ecart` = Granville #4 avec 2 buts sur la feuille de P1, 1 codé et 1 seul lu au tableau) sur la vidéo en deux fichiers (Q1.mp4 + Q2.mp4, début de P2 non filmé). Justes : score partiel dit, « Score final 3 – 1 (feuille par joueuse importée) », contrôle du tableau (codage 2–1 = tableau), `q12` (feuille d'une partie du match dite). Défaut : **P2-1562**.
- [x] **P2-1562 FEUILLES PAR JOUEUSE DE PÉRIODE ADDITIONNÉES : ÉCART DE BUTS DIT SEULEMENT AU TOTAL, PUIS « PÉRIODES 3, 4 SANS ÉVÉNEMENT CODÉ : … UNE PARTIE DE CES ÉCARTS PEUT VENIR DU CODAGE INCOMPLET » ALORS QUE LES FEUILLES DE P3 / P4 NE COMPTENT AUCUN BUT ET QUE L'ÉCART EST EN P1** (sonde 590 : buts par période perdus à la somme) **FAIT** : `analytics/box_score.period_goal_totals(declared, aliases, names, file_team)` (buts par équipe de chaque feuille de période, None si une case « buts » manque, {} si une feuille ne se lit pas) calculé à la somme (`match_stats_routes` : quatre feuilles importées ensemble, seules feuilles du fichier, ou ajoutées une par une P1-1090 / P1-1100 ; quarts seulement, pas les mi-temps) et gardé dans `MatchBoxPeriodSheets` (`{"kind": "Q", "summed": true, "goals"}`, même empreinte de feuille ; ignoré par `_box_period_sheets`, donc P1-1090 inchangé) ; `_box_period_goals` + `box_score.period_goal_checks(goals, events, names)` dans `_box_score_html` : « P1 : Granville 2 buts sur la feuille de P1, 1 codé (feuille de la période comparée aux buts codés de cette période). », « P3 : Lille 1 but sur la feuille de P3, non codé(s) (aucune action codée dans cette période). », et à côté d'un écart « P3, P4 sans action codée : aucun but sur leurs feuilles de période (les écarts de buts ne viennent pas de ces périodes). ». Aucun tir codé, feuille entière, feuille d'une partie du match : rien. Test `tests/test_period_player_sheets_goals_by_period_p2_1562.py` (2, la page échoue sans le correctif).
- [x] **P3-1563 MÊME COMPARAISON POUR LES FEUILLES PAR JOUEUSE DE MI-TEMPS** (« MT1.csv » + « MT2.csv » ensemble, ou une par une) **FAIT** : `period_goal_checks(…, halves=True)` (MT1 = buts codés P1–P2, MT2 = P3–P4 ; « MT2 : Granville 1 but sur la feuille de MT2 ; Lille 1 but …, non codé(s) ») ; `kind` « MT » gardé avec les buts. Test ajouté dans le même fichier.
- [x] **SONDE PASSAGE 590 bis (faite)** : `sonde_deux_fichiers.py --sup-trou` (exclusion de Lille #9 à Q1 0:10, filmée ; but de Granville #4 à Q2 7:55 pendant le début de Q2 non filmé ; colonne situation vide). Défaut : **P1-1564**. Juste : morceau non filmé avec but dit, temps en tête sur le jeu filmé.
- [x] **P1-1564 EXCLUSION EN FIN DE PÉRIODE, PÉRIODE SUIVANTE CODÉE : « GRANVILLE CONVERTIT 0/1 SUPÉRIORITÉS (0 %, DONT 1 ÉCOURTÉE PAR LA FIN DE PÉRIODE) », « EXCLUSIONS ADVERSES SUIVIES D'UN BUT DANS LES 18 S : 0/1 (DONT 1 EN FIN DE PÉRIODE, FENÊTRE INCOMPLÈTE) », TABLEAU DES EXCLUSIONS « NON (FIN DE PÉRIODE) »** alors que l'exclusion continue à la période suivante (World Aquatics, art. 2.3.8.1 ; doc de projet « règles officielles ») et que le but de Q2 7:55 tombe 15 s de jeu après (P1-892 ne valait que si le codage disait « superiorite ») **FAIT** : `analytics/advanced.next_period_coded` / `in_exclusion_window` ; `events.after_exclusions` (but du début de la période suivante dans la fenêtre compté ; fenêtre « incomplète » seulement sans période suivante codée), `compute` : `sup_goals_unknown` voit aussi ce but (→ « buts en supériorité non mesurés », tuile « –/1 », avis `#butsSurnombreNonCodes`, jamais « 0 % »), `mu_late` / `md_late` (« écourtée ») seulement sans période suivante codée, `fautes_graves` (« oui », champ `suite_codee`) ; `report` : légendes et phrases (« … sans période suivante codée … », « surnombre écourté par la fin du match, ou poursuivi dans une période non codée »). Occasions (P1-892) inchangées. **Tests existants modifiés (justifié par la règle, aussi stricts)** : `test_analytics_after_exclusions` (cas P1 0:10 → P2 7:55 déplacé à P2 7:30 / P3 → prolongation ; cas « fenêtre incomplète » et tableau en P4), `test_key_points_late_man_up_p2_1504` (exclusion « écourtée » en P4), `test_exclusion_over_period_break_p1_892` (« suivie d'un but » = fait chronologique à travers la pause, occasions inchangées). Tests ajoutés : `test_exclusion_continues_after_the_break_p1_1564`, `test_exclusion_poursuivie_apres_la_pause_non_ecourtee_p1_1564` (échouent sans le correctif).
- [x] **SONDE PASSAGE 589 (faite)** : vidéo importée en deux fichiers (manifeste `.parts.json`), timelines `Partie1.csv` / `Partie2.csv` qui se recouvrent avec l'exclusion Lille #9 du passage commun codée dans les deux (P1 1:45, fichier 1 à 4:40, fichier 2 à 0:05) puis but de Granville 10 s plus tard dans la partie 2, + tableaux de totaux par équipe déclarés P1–P4 (`/matches/{id}/codage/import`, TestClient). Rien de faux : exclusion comptée une fois et dit, « Exclusions adverses suivies d'un but dans les 18 s : Granville 1/1 », comparatif / arrêts / % cohérents, écart d'exclusions avec le tableau dit quand il existe. Défaut : **P3-1561**.
- [x] **P3-1561 CONTRÔLES DU TABLEAU DE TOTAUX PAR ÉQUIPE ÉCRITS AVEC LE CODE INTERNE DES ÉQUIPES** (« À vérifier : équipe A : Buts en supériorité 2 > Exclusions commises de l'équipe B 1 » dans la section « Tableau de totaux par équipe importé » et le README du dossier .zip ; note d'import « buts du tableau A 3 – 0 B, buts codés en P1 A 2 – 0 B : écart pour l'équipe A », alors que tout le rapport nomme Granville / Lille) **FAIT** : `analytics/team_sheet.named_notes(notes, {'A','B'})` (« équipe X » / « l'équipe X » → nom) appliqué dans `match_stats_routes._team_sheet_section` et la note `tableau_equipes_importe.csv` du .zip ; `match_stats_routes._sheet_score_names` (via `_overlap_team_names`) pour les notes d'import « … de totaux par équipe … » (score « A n – m B » et « écart pour l'équipe A [et B] »). Autres messages inchangés. Test `tests/test_team_sheet_notes_team_names_p3_1561.py` (3, échouent sans le correctif) ; assertions de `test_team_sheets_by_period_with_actions_p2_798` et `test_workbook_team_sheet_with_actions_p2_799` (P2-801) mises au nouveau format (aussi strictes).
- [x] **SONDE PASSAGE 588 (faite)** : fichier importé analysé (lecture du tableau 1–1 enregistrée), match ni codé ni feuille ; rapport `/analysis/report.html`, dossier `/analysis/export.zip` (tous les fichiers), `/statistiques.csv` (TestClient). Rapport HTML et `07_statistiques/rapport_statistique.html` : score lu dit (à vérifier), CSV vides (non mesuré). Défauts : **P2-1559**, **P3-1560**.
- [x] **P2-1559 MATCH SANS AUCUN ÉVÉNEMENT VÉRIFIÉ : `02_kpis/scoring_patterns.json` DU DOSSIER .ZIP DISAIT « goals: 0, shots: 0 » POUR LES DEUX ÉQUIPES** (zéro là où rien n'est mesuré, alors que le tableau lisait 1–1 ; carte « Buts observés 0 » du gabarit `_analysis_scoring_patterns.html`) **FAIT** : `services/team_scoring_patterns.build_team_scoring_patterns` : sans `verified_events(match.events)` → `goals` / `shots` / `data_quality.goals|shots|identified_scorers` = null, `measured: false`, note « Aucun événement vérifié dans ce match : buts et tirs non mesurés (vide, jamais zéro)… » ; gabarit : « – » au lieu de None. Avec au moins un événement vérifié : inchangé (un côté sans événement reste à 0, ambigu mais voulu : preuve d'un codage existant). Test `tests/test_scoring_patterns_unmeasured_p2_1559.py` (2, échouent sans le correctif).
- [x] **P3-1560 `07_statistiques/README.txt` DISAIT « LE RAPPORT NE REPOSE SUR AUCUNE DONNÉE » SANS MENTIONNER LE SCORE LU AU TABLEAU DIT EN TÊTE DE `rapport_statistique.html` (P2-1558)** **FAIT** : `match_stats_routes.append_statistics_to_zip` : si le rapport contient `#scoreBoardOnly` → ligne « Score lu au tableau par l’analyse vidéo : dit en tête de rapport_statistique.html, à vérifier (observation, pas un codage : buts et score restent non mesurés dans les CSV). » Test ajouté (échoue sans le correctif).
- [x] **SONDE PASSAGE 587 (faite)** : lien YouTube capturé (partie 1), fichier ajouté, analyse du fichier qui enregistre la lecture du tableau puis tombe en panne (extraits) ; pages résultat, Statistiques, progression (TestClient). Page résultat : rien de faux (lectures du fichier seules, détail de la panne). Défaut : **P2-1558**.
- [x] **P2-1558 VIDÉO ANALYSÉE (LECTURE DU TABLEAU ENREGISTRÉE), MATCH NI CODÉ NI FEUILLE IMPORTÉE : LA PAGE STATISTIQUES DISAIT SEULEMENT « BUTS ET SCORE NON MESURÉS », SANS LE DERNIER SCORE LU AU TABLEAU** (montré sur la page résultat : « Dernier score relu : 1–1 à 1910,3 s ») **FAIT** : `match_stats_routes._scoreboard_check_html` → `_scoreboard_only_html(ocr, names, diag)` quand aucun contrôle n'est possible ET ni codage, ni feuille de totaux par joueuse, ni tableau d'équipes : `#scoreBoardOnly` « Score lu au tableau par l’analyse vidéo (à vérifier) : dernier score relu Granville 1–1 Lille (équipes d’après les noms lus sur le bandeau) à 1910,3 s de la vidéo — pas nécessairement le score final. [La vidéo s’arrête avant la fin du match.] Ce n’est pas un codage : buts, tireuses et déroulé du score restent non mesurés ci-dessous… » (côtés non prouvés : « 1–1 (gauche–droite du bandeau, équipes à confirmer) »). Statistiques toujours « – » (aucun score fabriqué). Capture du lien mise de côté par un fichier ajouté (P1-1549) : rien (diagnostic sans lectures). Test `tests/test_stats_page_scoreboard_only_p2_1558.py` (2, échouent sans le correctif).
- [x] **SONDE PASSAGE 586 (faite)** : analyse du fichier réussie, puis RELANCÉE (`POST /analysis/start`) et en échec avant tout enregistrement ; pages résultat, Statistiques, progression (TestClient). Défaut : **P2-1556**. Statistiques et progression : rien de faux.
- [x] **P2-1556 ANALYSE RELANCÉE EN ÉCHEC AVANT D'ENREGISTRER : LES LECTURES DE L'ANALYSE PRÉCÉDENTE S'AFFICHAIENT SOUS « L’ANALYSE AUTOMATIQUE S’EST ARRÊTÉE AVANT LA FIN : LE TRAITEMENT S’EST INTERROMPU… » COMME SI ELLES VENAIENT DE LA RELANCE** (lacune du passage 585) **FAIT** : `video_action_routes._previous_file_analysis_at(db, match)` (dernière `AutonomousAnalysis` dont `summary.source_video` = fichier actuel, P1-65 ; autre version de la vidéo ou capture du lien : rien) relevée AVANT le traitement → `_failure_message(…, previous_at=)` : « Le traitement s’est interrompu. Rien de la nouvelle analyse n’a été enregistré : les lectures du tableau et candidats affichés ci-dessous sont ceux de l’analyse précédente de ce même fichier (enregistrée le 27/12/2026 à 21:40 UTC), inchangés (à vérifier). Pour réessayer, relance l’analyse. » (vidéo illisible : phrase ajoutée au message P1-344). Première analyse, panne des extraits après lecture (P3-1554) : inchangés. Test `tests/test_relaunch_failed_previous_results_p2_1556.py` (3, 2 échouent sans le correctif).
- [x] **P3-1557 ANALYSE RELANCÉE EN ÉCHEC, ANALYSE PRÉCÉDENTE AVEC CANDIDATS : LE RÉSUMÉ « ANALYSE VIDÉO AUTOMATIQUE » NE DISAIT QUE « LECTURE DU TABLEAU, CANDIDATS IA, EXTRAITS — À VÉRIFIER »** (sonde 586) **FAIT** : `templates/analysis_result_clean_v2.html` : avec `has_auto` et match `analysis_failed` → « · dernière analyse de la vidéo importée en échec (détail ci-dessous) » (`#videoAnalysisLastRunFailedHint`). Sans échec : inchangé. Test ajouté dans `tests/test_relaunch_failed_previous_results_p2_1556.py`.
- [x] **SONDE PASSAGE 585 (faite)** : analyse d'un fichier importé qui échoue AVANT tout enregistrement, ou APRÈS l'enregistrement de la lecture du tableau (extraits vidéo en panne), et analyse réussie sans changement de score ; page résultat (TestClient). Défauts : **P3-1554**, **P2-1555**.
- [x] **P3-1554 ANALYSE DU FICHIER EN ÉCHEC : « CONSULTE LES RÉSULTATS ENREGISTRÉS » SUIVI DE « AUCUNE LECTURE … N’A ÉTÉ ENREGISTRÉ » ; PANNE DES EXTRAITS APRÈS LA LECTURE DU TABLEAU : « ÉCHEC … (DÉTAIL CI-DESSOUS) » SANS AUCUN DÉTAIL** (lacune du passage 584) **FAIT** : `video_action_routes._failure_message(exc, stats_saved=)` : rien d'enregistré → « Le traitement s’est interrompu. Pour réessayer, relance l’analyse. » (vidéo illisible P1-344 inchangé) ; `run_complete_analysis` terminé puis panne (extraits) → « … pendant la préparation des extraits vidéo : la lecture du tableau de score était déjà enregistrée (résultats ci-dessous, à vérifier) ; seuls les extraits vidéo manquent… » ; `templates/analysis_scoreboard_evidence.html` : `#analysisFailedAfterStats` « L’analyse automatique s’est arrêtée avant la fin : … » au-dessus des résultats partiels (job en échec ET match `analysis_failed`). Test `tests/test_failure_message_saved_results_p3_1554.py` (4, 3 échouent sans le correctif).
- [x] **P2-1555 ANALYSE DU FICHIER TERMINÉE AVEC DES LECTURES DU TABLEAU MAIS SANS CHANGEMENT DE SCORE CANDIDAT : RÉSUMÉ « VIDÉO IMPORTÉE : AUCUNE DONNÉE AUTOMATIQUE ENREGISTRÉE (LANCER OU RELANCER L’ANALYSE) » JUSTE AU-DESSUS DE « 96 LECTURES DU SCORE », BLOC REPLIÉ** (sonde 585 ; `has_auto` ne voyait que Vision, candidats, événements, séquences ; même cause que la lacune vue au passage 583) **FAIT** : `templates/analysis_result_clean_v2.html` : `has_reads` (= `snapshot.diagnostics.observations`, déjà vide pour une capture mise de côté par P1-1549) → résumé « lecture du tableau de score enregistrée, aucun changement de score candidat — à vérifier » (`#videoAnalysisReadsOnlyHint`) et bloc ouvert ; analyse en échec : indice d'échec inchangé ; rien d'enregistré : « lancer ou relancer » inchangé. Test `tests/test_summary_reads_without_candidates_p2_1555.py` (3, 1 échoue sans le correctif).
- [x] **SONDE PASSAGE 584 (faite)** : lien YouTube capturé (partie 1 = Q1–Q2) puis fichier ajouté (`/video/attach`) dont l'analyse ÉCHOUE (vrai job en échec, `run_complete_analysis` qui lève) : pages résultat, Statistiques, progression (TestClient). Puis pur Python : exclusion / penalty / temps mort du passage commun de deux parties qui se recouvrent, codés dans les deux timelines avec un chrono décalé d'1 s. Défauts : **P1-1551**, **P1-1552**. Page Statistiques (sans codage) et progression : rien de faux.
- [x] **P1-1551 FICHIER AJOUTÉ À UN MATCH CAPTURÉ PAR LIEN, ANALYSE DU FICHIER ÉCHOUÉE : « ÉCHEC … (DÉTAIL CI-DESSOUS) » MAIS DESSOUS « ANALYSE SANS MESURES SPORTIVES … LA FIN DU TRAITEMENT NE SIGNIFIE PAS … », SANS LE MESSAGE DE L'ÉCHEC** (l'analyse de la capture, mise de côté par P1-1549, gardait `automatic.available` : le bloc P1-327 / P1-344 n'était jamais choisi) **FAIT** : `templates/analysis_scoreboard_evidence.html` : `never_ran` ignore l'analyse automatique marquée `link_capture_superseded` et la Vision `stale_source` de la capture → « L’analyse automatique a échoué » + message du job (+ « … n’a été enregistré pour le fichier vidéo importé ») ; job absent / terminé sans résultat : « Analyse automatique pas encore faite … sur le fichier vidéo importé ». Capture seule, fichier analysé : inchangés. Test `tests/test_link_capture_failed_file_analysis_p1_1551.py` (2, échouent sans le correctif).
- [x] **P1-1552 PARTIES QUI SE RECOUVRENT : EXCLUSION (OU PENALTY CONCÉDÉ, TEMPS MORT) DU PASSAGE COMMUN CODÉE DANS LES DEUX TIMELINES AVEC UN CHRONO DÉCALÉ D'1–2 S : COMPTÉE DEUX FOIS** (P1-1543 ne valait que pour les buts ; seul avis « action comptée deux fois ; à vérifier, rien n'est retiré » : une supériorité numérique de trop) **FAIT** : `analytics/app_bridge._near_twin_kind` (but hors tirs au but ; exclusion / penalty concédé d'une joueuse NOMMÉE ; temps mort d'une équipe : jamais refaits par la même joueuse / équipe en 2 s) utilisé par `_refilmed_near_goal` (mêmes conditions que P1-1543 : tout identique sauf chrono et instant, ≤ 2 s, parties consécutives, bords de 120 s, une seule candidate) ; note « … (P1 01:45, exclusion B #9) … exclusion comptée une seule fois, au chrono de Partie1.csv — à vérifier ». Faute, tir, exclusion sans joueuse, écart > 2 s, loin des bords : inchangés. Avis `#fichiersRecouvrement` de la page Statistiques mis à jour (ce qui est compté une fois / deux fois). Test `tests/test_overlapping_parts_exclusion_twice_p1_1552.py` (3).
- [x] **P3-1553 BUT CODÉ PENDANT LA 2ᵉ FOIS FILMÉE D'UN PASSAGE REVU, SIGNALÉ « TABLEAU SANS CHANGEMENT » (OU « ÉQUIPE DU BUT À VÉRIFIER ») : LE MESSAGE DONNAIT L'INSTANT RAMENÉ À LA 1re FOIS FILMÉE** (lacune du passage 582 : le codeur ne retrouve pas cet instant) **FAIT** : `analytics/scoreboard_clock._coded_at` (`coded_goals_vs_board`, contrôle d'équipe du but) : « à 220 s de vidéo (passage filmé deux fois : même moment que 180 s, 1re fois filmée) » ; hors passage revu : inchangé. Test `tests/test_refilmed_instant_in_message_p3_1553.py` (échoue sans le correctif).
- [x] **SONDE PASSAGE 583 (faite)** : lien YouTube capturé (partie 1 = Q1–Q2, but de Granville) puis fichier vidéo du match ENTIER ajouté (`/video/attach`) ; page résultat avant / pendant / après l'analyse du fichier (TestClient). Après l'analyse : rien des captures (fichier couvrant toutes les périodes : pas de note P2-1545, juste). Défaut : **P1-1549**.
- [x] **P1-1549 FICHIER AJOUTÉ À UN MATCH CAPTURÉ PAR LIEN, ANALYSE DU FICHIER PAS ENCORE ENREGISTRÉE (EN COURS, ÉCHOUÉE OU JAMAIS LANCÉE) : LES LECTURES DE LA CAPTURE S'AFFICHAIENT COMME ANALYSE DU FICHIER** (« Vidéo arrêtée avant la fin du match … à 950,3 s de la vidéo », « but n° 1 entre 230,3 s et 240,3 s · revoir » sur le fichier importé, lectures pouvant contrôler un codage relevé sur le fichier ; lacune « P3 transitoire » du passage 581, en fait P1 si l'analyse du fichier échoue) **FAIT** : `services/analysis_product._link_capture_superseded` (vidéo = fichier importé ET dernière analyse automatique / Vision rattachée à une `MatchCapturePart`) → agrégat des captures non utilisé, `_quarantine_link_capture` : lectures, périodes ET candidats mis de côté dans `previous_video` (`stale_source` = note, donc page Statistiques, chronologie, contrôles du codage n'en utilisent rien), Vision marquée `stale_source` avec sa propre limite (pas la note « ajout de parties » de P1-67). Note `services/analysis_diagnostics.link_capture_superseded_note` : « Analyse du fichier vidéo importé pas encore enregistrée : les lectures du tableau connues jusqu’ici viennent de la capture du lien YouTube (partie 1 du lien : Q1, Q2 lues au tableau, dernier score lu 1–0 en Q2). Le fichier importé remplace le lien… Lancer / relancer l’analyse… ». Capture seule (sans fichier) et fichier analysé : inchangés. Test `tests/test_link_capture_superseded_by_file_p1_1549.py` (2, dont 1 de bout en bout qui échoue sans le correctif).
- [x] **P1-1550 CAPTURE « CLASSIQUE » DU LIEN (SANS PARTIE) PUIS FICHIER AJOUTÉ : MÊME DÉFAUT QUE P1-1549** (lacune vue passage 583 : rien ne relie cette capture au lien) **FAIT** : `services/analysis_product._classic_link_capture` : analyse automatique d'un moteur de capture d'onglet (`engine_version` « live-frame… », seulement utilisé par la capture navigateur) enregistrée SANS nom de fichier (`summary.source_video`, inscrit à chaque insertion par P1-65 dès qu'un fichier est rattaché) = faite sur le lien → mise de côté comme P1-1549 (Vision live-frame antérieure aussi), note « … viennent de la capture du lien vidéo (capture de l’onglet) (Q1, Q2 lues…) ». Analyse enregistrée après le rattachement (nom inscrit) : jamais touchée. Test ajouté dans `tests/test_link_capture_superseded_by_file_p1_1549.py` (échoue sans le correctif).
- [x] **SONDE PASSAGE 582 (faite)** : trois liens YouTube capturés partie par partie, deux recouvrements (vidéo 2 reprend 30 s / 20 s avant la fin de la 1, vidéo 3 35 s / 25 s avant la fin de la 2 ; lectures toutes les 4 s / 13 s), buts dans les passages communs, codage importé (pur Python puis TestClient page Statistiques). Justes : deux recouvrements mesurés et dits, lectures revues marquées. Défaut : **P1-1546**.
- [x] **P1-1546 BUT CODÉ À L'INSTANT OÙ IL SE REVOIT (DÉBUT DE LA PARTIE / DU LIEN SUIVANT QUI REPREND AVANT LA FIN DU PRÉCÉDENT) : « BUT LU AU TABLEAU … SANS BUT CODÉ — BUT OUBLIÉ AU CODAGE »** (sonde 582 : les lectures du passage revu sont ignorées depuis P1-1534 / P1-1544, mais l'instant codé y restait : le but de la 1re fois filmée n'avait plus de but codé à moins de 20 s) **FAIT** : `services/analysis_diagnostics.mark_refilmed_observations` garde la fenêtre sur chaque lecture marquée (`refilmed_window` = [début, fin] de la 2ᵉ fois filmée) ; `analytics/scoreboard_clock._refilmed_windows` / `_unrefilmed` : dans `_event_instant`, un instant vidéo codé dans une fenêtre est ramené au même moment de la 1re fois filmée (− durée du recouvrement) pour tous les contrôles du codage (buts lus sans but codé, buts codés sans changement du tableau, coupure du déroulé, buts décalés). Vaut pour les fichiers importés (P1-1534) comme pour les liens YouTube (P1-1544). Lectures non marquées (ancienne analyse) : inchangé ; but vraiment oublié : toujours signalé. Test `tests/test_refilmed_goal_coded_in_replay_p1_1546.py` (4 dont 1 de bout en bout ; 3 échouent sans le correctif).
- [x] **P2-1547 PAGE STATISTIQUES MUETTE SUR LA CAPTURE DU LIEN YOUTUBE REMPLACÉE PAR LE FICHIER IMPORTÉ** (lacune vue passage 581 : la page résultat le disait depuis P2-1545, la page Statistiques non ; actions codées de Q1–Q2 comptées sans dire qu'aucune vidéo du rapport ne les filme) **FAIT** : `match_stats_routes` meta `captures_youtube_hors_fichier` = diagnostic `youtube_captures_not_in_file` (`_video_diag`, aucun calcul en plus) → `analytics/cli.generate_report` `S['captures_youtube_hors_fichier']` (+ `periodes_codees`) → `report` avis `#capturesYoutubeHorsFichier` « Capture du lien YouTube non reprise (partie 1 du lien : P1, P2 lues au tableau, dernier score lu 1–0 en P2) : le fichier vidéo importé remplace le lien et ne filme pas ces périodes (P1, P2). Les actions codées en P1 sont comptées ici, mais ne peuvent être vérifiées ni par la vidéo ni par le tableau de score… » (sans action codée dans ces périodes : « elles manquent aux statistiques »). Test `tests/test_youtube_capture_then_file_stats_page_p2_1547.py` (3 dont 1 de bout en bout, sans passer par la page résultat).
- [x] **P3-1548 AVIS DE RECOUVREMENT : « MÊME CHRONO DU TABLEAU LU DANS LES DEUX » POUR DEUX RECOUVREMENTS DONT UN MESURÉ PAR LE CHRONO QUI RECULE** (sonde 582, trois liens) **FAIT** : `analytics/report` : méthodes mélangées → « même chrono du tableau lu dans les deux, ou chrono qui recule à la jonction ». Test ajouté dans `tests/test_youtube_capture_then_file_stats_page_p2_1547.py`.
- [x] **SONDE PASSAGE 581 (faite)** : match en deux liens YouTube, partie 1 capturée (Q1–Q2, but de Granville, 1–0), puis fichier vidéo des Q3–Q4 ajouté par « Ajouter la vidéo du match » (`/video/attach`) et analysé (lectures simulées), codage importé ; TestClient page résultat + page Statistiques. Défaut : **P2-1545**. Page Statistiques : rien de faux (but de Q1 sans instant vidéo, contrôle du but de Q3 juste).
- [x] **P2-1545 LIEN YOUTUBE CAPTURÉ (Q1–Q2) PUIS FICHIER VIDÉO DES Q3–Q4 AJOUTÉ : LE RAPPORT DISAIT « PÉRIODES Q1, Q2 ABSENTES DE LA VIDÉO » ET « BUT N° 1 MARQUÉ AVANT LE DÉBUT DE LA VIDÉO, NON FILMÉ » SANS UN MOT DE LA CAPTURE QUI LES AVAIT LUES** (passage 581) **FAIT** : le fichier importé remplace le lien (`attach_match_video`, `match_youtube_parts` vide dès qu'il y a un fichier) ; l'agrégat des captures (`_youtube_parts_aggregate`) n'est plus utilisé dès que l'analyse du fichier est la plus récente. `services/analysis_diagnostics.youtube_captures_not_in_file(captures, observations_fichier)` (pur) : périodes lues (≥ 3 lectures stables, hors passage revu) sur la dernière capture de chaque partie mais absentes des lectures du fichier → « Capture du lien YouTube non reprise dans ce rapport (partie 1 du lien : Q1, Q2 lues au tableau, dernier score lu 1–0 en Q2) : le fichier vidéo importé remplace le lien et ne filme pas ces périodes (Q1, Q2). Rien n’en est compté ici (chronologies différentes, jamais fusionnées) ; pour l’analyser, ajouter la vidéo de ces périodes au fichier (« Ajouter des parties à la vidéo », au début) ou la coder ». Ajouté au message du diagnostic (`services/analysis_product._note_youtube_captures_not_in_file`, clé `youtube_captures_not_in_file`) seulement pour un fichier importé déjà analysé (lectures stables), analyse non périmée, sans agrégat. Rien si le fichier couvre toutes les périodes, ou pas encore analysé. Test `tests/test_youtube_capture_then_file_p2_1545.py` (3, dont 1 de bout en bout). Non fait (volontaire) : fusionner les lectures de la capture avec celles du fichier (deux chronologies différentes, risque de faux).
- [x] **SONDE PASSAGE 580 (faite)** : deux liens YouTube capturés partie par partie dont le second reprend 40 s (lectures toutes les 4 s) ou 20 s (lectures toutes les 13 s) avant la fin du premier, but de Granville dans le passage commun, codage importé (pur Python `aggregate_captures` + `board_goals_messages`, puis TestClient page Statistiques). Défaut : **P1-1544**.
- [x] **SONDE PASSAGE 579 (faite)** : `tools/sonde_deux_fichiers.py --chevauchement --chevauchement-variante chrono|joueur|seul2` (but du passage commun codé dans Partie2.xml à 1:44 au lieu de 1:45 / avec la buteuse #7 au lieu de #4 / seulement dans Partie2.xml). `chrono` : **défaut P1-1543**. `joueur` : 2–1 gardé, mais dit à l'import (« même instant que … détails différents — à vérifier »), contrôles de cohérence (« 2 buts codés au même instant — doublon probable ») et contrôle du score (« écart à vérifier ») : laissé ainsi (quelle buteuse garder ? ambigu, test P1-1541 voulu). P2-1542 traité par le passage 578.
- [x] **P1-1543 PARTIES VIDÉO QUI SE RECOUVRENT, BUT DU PASSAGE COMMUN CODÉ DANS LES DEUX TIMELINES AVEC UN CHRONO QUI DIFFÈRE D'1–2 S : COMPTÉ DEUX FOIS (2–1 AU LIEU DE 1–1)** (P1-1541 exigeait des valeurs identiques ; P2-1472 disait seulement « 1 but de trop, rien n'est retiré ») **FAIT** : `analytics/app_bridge._refilmed_near_goal` (appelé après `_refilmed_twin` dans `_merge_rows`) : buts seulement (hors tirs au but), toutes les valeurs identiques sauf chrono et instant vidéo, écart de chrono 1–2 s (`REFILMED_NEAR_CLOCK_S`), instants dans deux parties CONSÉCUTIVES, celui de la partie précédente dans ses 120 dernières secondes et l'autre dans les 120 premières de la suivante (`REFILMED_EDGE_S`), une seule candidate → ligne retirée par `_drop_refilmed_twins`, note « … avec un chrono un peu différent (01:45 dans Partie1.xml, 01:44 ici) : passage filmé deux fois (parties qui se recouvrent), but compté une seule fois, au chrono de Partie1.xml — à vérifier ». Vérifié de bout en bout : 1–1, contrôle du score concordant, temps en tête G 0:45 / égalité 6:55. Écart 5 s, autre joueuse, loin des bords, même partie, vidéo d'un seul tenant : inchangé. **Test P2-1472 mis à jour** (même scénario : le but n'est plus « 1 but de trop » mais compté une fois, avec la même cause « passage filmé deux fois ») — décision justifiée : deux buts d'une même joueuse à 2 s de jeu n'existent pas. Test `tests/test_overlapping_parts_clock_differs_p1_1543.py` (3).
- [x] **P1-1544 DEUX LIENS YOUTUBE QUI SE RECOUVRENT (VIDÉO 2 REPRISE 40 S AVANT LA FIN DE LA VIDÉO 1), BUT DU PASSAGE COMMUN CODÉ : « BUT LU AU TABLEAU (0–0 → 1–0) … SANS BUT CODÉ — BUT OUBLIÉ AU CODAGE »** (sonde 580, pur Python puis TestClient : le recouvrement était mesuré et dit dans les limites (P1-1043), mais les lectures du passage revu — score redescendu puis remonté — n'étaient pas marquées comme relecture : P1-1534 / P2-1542 ne valaient que pour les fichiers importés ; lectures espacées de 13 s : recouvrement de 20 s non mesuré du tout ; page Statistiques muette) **FAIT** : `services/youtube_parts.aggregate_captures` : repli `analysis_diagnostics._junction_clock_reversal` (span = décalage de la vidéo précédente) quand `measured_overlap` ne trouve pas 3 chronos communs ; nouvelle clé `automatic["overlap_windows"]` (`parts`, `seconds`, `junction_second` = début de la vidéo suivante, `method`, `kind`="youtube" ; `overlaps` inchangé) ; `mark_refilmed_observations` appliqué aux observations agrégées ; phrase des limites « (chrono du tableau qui recule à la jonction, dans la même période) » + « Les lectures du tableau du passage revu (début de la vidéo 2) ne servent pas aux contrôles du codage. » ; `services/analysis_product.analysis_snapshot` → `diagnostics["youtube_overlaps"]` ; `match_stats_routes` meta `fichiers_recouvrement` = `uploaded_overlaps` sinon `youtube_overlaps` ; `analytics/report` : avis `#fichiersRecouvrement` « Vidéos YouTube qui se recouvrent (…) : la vidéo 2 reprend environ 0:40 avant la fin de la vidéo 1… ». Vidéos qui se suivent : rien. Test `tests/test_youtube_parts_overlap_p1_1544.py` (5 dont un de bout en bout : 2 liens, 2 captures `MatchCapturePart` + `AutonomousAnalysis`, codage importé, page Statistiques ; 4 échouent sans le correctif). NB : numéro 1543 pris en parallèle par le passage 579 (branche `agent/p1-1543`).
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

### 2026-12-28 ~05:40–06:45 UTC (passage 594)
- Audit : CI de main en cours sur 5a287c7 au départ (verte avant). Passage 593 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13, 2 cœurs : suite complète ~35 min).
- Sonde : `sonde_un_fichier_pause.py --tm-vide N` (bandeau entier vidé pendant un temps mort en milieu de Q2, jusqu'à ~55 % de la vidéo sans bandeau) : rien de faux. Items : **P3-1574** [x] (fin de période non filmée sous 20 s, et but vu de part et d'autre de cette fin), **P3-1575** [x] (début de période / jonction sous 20 s, durée réglée).
- Tests : 1 fichier ajouté (`test_period_end_gap_under_tolerance_p3_1574.py`, 5) ; aucun test existant modifié. Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) sur la 1re partie du correctif : 7 776 passés, 30 ignorés, 0 échec (17 min) ; 2ᵉ partie (`_across_period_jump_note`) : 862 tests ciblés (moteur, non filmé, sirène) verts, puis CI de la branche `agent/p3-1574` (suite complète) verte avant l'avance rapide de main.
- Lacunes vues, non traitées : aucune nouvelle.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. P3-1575 : tests ciblés + CI de la branche `agent/p3-1575`. Sonde possible : temps mort avec bandeau vidé PENDANT une exclusion (temps d'exclusion compté ?).

### 2026-12-28 ~04:40–05:25 UTC (passage 593)
- Audit : CI de main verte (8de635c). Passage 592 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK.
- Sonde : `sonde_un_fichier_pause.py` + nouvelles options `--q1-coupe N` (fin de Q1 non filmée) et `--feuilles juste|ecart`. P3-1569 validé de bout en bout. Items : **P3-1572** [x] (chronos « 07:58 » → « 7:58 » dans les contrôles du tableau), **P1-1573** [x] (bandeau vidé pendant une pause : aucun chrono lu de toute la vidéo).
- Tests : 1 fichier ajouté (`test_overlay_hidden_during_pause_p1_1573.py`, 4) ; 9 fichiers de tests mis au format m:ss (même texte, aussi stricts). Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 787 passés, 33 ignorés, 0 échec (22 min).
- Lacunes vues, non traitées : **P3-1574** (fin de période non filmée sous la tolérance de 20 s comptée « filmée »).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : bandeau vidé pendant un ralenti / temps mort en cours de période (`--pause-board blank` en milieu de Q2) et bandeau absent plus de la moitié des 40 premières images (filtre non appliqué : vérifier ce qui est lu).

### 2026-12-28 ~03:40–04:15 UTC (passage 592)
- Audit : CI de main verte (3f9d519). Passage 591 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK.
- Items : **P3-1568** [x] (jointure « ). ; »), **P3-1569** [x] (fin de période non filmée lue au début de la période suivante), sonde `--tableaux ecart` puis nouvelle variante `--tableaux mt-ecart` → **P3-1570** [x] (note d'import « enregistré tel quel » / « non importée »), **P3-1571** [x] (« mi-temps » au lieu de « période »).
- Tests : 2 fichiers ajoutés (`test_team_sheet_notes_join_p3_1568.py` 4 tests, `test_period_end_read_at_next_start_p3_1569.py` 2) ; 3 tests existants mis au nouveau texte (aussi stricts, voir P3-1570 / P3-1571). Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 769 passés, 30 ignorés, 0 échec (22 min).
- Lacunes vues, non traitées : rapport du dossier « période d'au moins 5:53 : chrono lu à Q2 5:53 » alors que Q2 5:56 est lu juste avant (lecture « 1 - O » à 93,1 s écartée ? P3, sans effet sur les comptes) ; outil : `sleep` > 100 s dans le shell renvoie parfois un résultat périmé — attendre par `sleep 60`/`sleep 85`.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : vidéo d'un seul fichier dont la fin de P1 n'est pas filmée mais le début de P2 l'est (chrono plein), avec feuilles par période (valide P3-1569 de bout en bout).

### 2026-12-28 ~02:40–03:20 UTC (passage 591)
- Audit : CI de main en cours sur 8776001 au départ (passage 590 vert localement). Aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK.
- Items : **P2-1565** [x] (feuilles de période vs tableau lu en fin de période), **P2-1566** [x] (idem pour le score par période d'un tableau d'équipes), **P2-1567** [x] (tableau d'équipes par période vs buts codés de chaque période dans la section du rapport).
- Tests : 1 fichier ajouté (`test_period_sheets_vs_board_p2_1565.py`, 6 tests) ; aucun test existant modifié. Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 777 passés, 0 échec (22 min).
- Lacunes vues, non traitées : la liste « À vérifier » de la section « Tableau de totaux par équipe importé » joint des phrases terminées par un point avec « ; » (« …période). ; P3… », P3 cosmétique) ; le contrôle fin de période ne voit pas le score lu au DÉBUT de la période suivante quand la fin n'est pas filmée (piste : lecture stable du début de P(n+1) = fin de Pn, P3).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : `--tableaux ecart` avec tableau d'équipes par mi-temps, ou feuilles par période + vidéo d'un seul fichier (`sonde_un_fichier_pause.py`).

### 2026-12-28 ~01:40–02:40 UTC (passage 590)
- Audit : CI de main verte (ba4627b). Passage 589 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13, 2 cœurs).
- Sonde : vidéo en deux fichiers + feuilles par joueuse Q1–Q4 (cohérentes / écart en P1 / Q1–Q2 seules). Items : **P2-1562** [x], **P3-1563** [x]. Archivage du backlog (147 Ko → 81 Ko : items P0 faits des passages 565–578, journaux avant le 582).
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 754 passés, 0 échec (~18 min) ; puis sous-ensemble feuilles / périodes / import après P3-1563 : 1 929 passés.
- Puis sonde `--sup-trou` : **P1-1564** [x] (exclusion qui continue après la pause). Suite complète relancée après P1-1564 : 7757 passed, 0 échec (~18 min).
- Lacunes vues, non traitées : feuille de P1 (Granville 2 buts) contredite par le tableau lu à la fin de P1 (1–0) : non dit (le codage, lui, concorde avec le tableau ; P3, demande les lectures par fin de période et le côté du bandeau).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde préparée : `sonde_deux_fichiers.py --sup-trou` (exclusion à Q1 0:10 filmée, but en supériorité à Q2 7:55 dans le début de Q2 non filmé).

### 2026-12-28 ~00:40–01:30 UTC (passage 589)
- Audit : CI de main verte (0f60d0c). Passage 588 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13, 2 cœurs).
- Sonde : vidéo en deux fichiers qui se recouvrent, exclusion du passage commun codée deux fois, but en supériorité dans la partie 2, tableaux d'équipes déclarés par période. Item : **P3-1561** [x].
- Tests : 1 fichier ajouté (3 tests) ; 2 assertions mises au nouveau format (P2-798, P2-801 : noms au lieu de « A » / « B », aussi strictes). Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 771 passés, 0 échec (~22 min, P2-801 corrigé puis fin de suite relancée).
- Lacunes vues, non traitées : quand le tableau d'équipes compte une exclusion de plus que le codage ET qu'une exclusion du passage filmé deux fois a été comptée une fois, l'écart « Exclusions commises : Lille 2 dans le tableau, 1 codé » ne renvoie pas à cette fusion (P3, explication seulement).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : deux parties séparées par un trou (non filmé) pendant une exclusion ; feuille par joueuse par période + vidéo en deux parties.

### 2026-12-27 ~23:40 – 2026-12-28 ~00:30 UTC (passage 588)
- Audit : CI de main verte (19a2c8e). Passage 587 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13, 2 cœurs).
- Sonde : export (rapport HTML, dossier .zip complet, CSV) d'un match non codé dont la vidéo importée a été analysée (tableau lu 1–1). Items : **P2-1559** [x], **P3-1560** [x].
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 749 passés, 0 échec (~20 min). Sonde complémentaire : export .zip d’un match capturé par lien YouTube seul : rien de faux (score lu dit dans les deux README, buts null).
- Lacunes vues, non traitées : `02_kpis/team_kpis.csv` écrit `events,0` (juste : 0 événement vérifié) ; `scoring_patterns.json` garde `goals: 0` pour un côté sans événement quand l'autre en a (ambigu, voulu).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : feuille de stats par période + vidéo en deux parties qui se recouvrent avec une exclusion à cheval sur la jonction ; export .zip d'un match capturé par lien YouTube seul (score lu, extraits absents dits ?).

### 2026-12-27 ~22:40–23:30 UTC (passage 587)
- Audit : CI de main en cours sur 89d3a1b au départ (verte avant). Passage 586 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13, 2 cœurs).
- Sonde : lien YouTube capturé puis fichier ajouté, analyse du fichier enregistrant la lecture du tableau puis en panne (extraits). Item : **P2-1558** [x].
- Tests : 1 fichier ajouté (2 tests) ; aucun test existant modifié. Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 746 passés, 0 échec (~24 min).
- Lacunes vues, non traitées : « Périodes détectées — aucune période suffisamment détectée » quand `periods_json` est vide alors que les lectures portent Q1–Q4 (seulement avec un faux moteur de test : le vrai moteur remplit les périodes ; à confirmer sur une vraie vidéo).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : feuille de stats par période + vidéo en deux parties qui se recouvrent avec une exclusion à cheval sur la jonction ; export HTML / ZIP d'un match non codé avec lectures du tableau (score lu dit ?).

### 2026-12-27 ~21:40–22:45 UTC (passage 586)
- Audit : CI de main en cours sur 3461a25 au départ (verte avant). Passage 585 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13, 2 cœurs : suite complète ~26 min).
- Sonde : analyse du fichier réussie puis relancée et en échec avant tout enregistrement (TestClient). Items : **P2-1556** [x], **P3-1557** [x].
- Tests : 1 fichier ajouté (4 tests) ; aucun test existant modifié. 1re suite complète : 2 échecs (`test_agent_import_pipeline::test_running_upload_stays_active_beyond_job_age_window`, `test_url_reference_mode_v12_2::…dense_evidence…` : match factice `SimpleNamespace` sans `video_source`) → helper rendu non bloquant (`getattr` + `try`) ; 2ᵉ suite complète : 0 échec (rapidocr / measurement_recovery / ocr_lazy désélectionnés).
- Lacunes vues, non traitées : après une panne des extraits seule, l'indice « échec de l’analyse de la vidéo importée » du résumé reste (voulu par le test P2-1555 ; le détail dessous le précise).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : feuille de stats par période + vidéo en deux parties qui se recouvrent avec une exclusion à cheval sur la jonction ; lien YouTube capturé puis fichier ajouté analysé partiellement (panne des extraits).

### 2026-12-27 ~20:40–21:40 UTC (passage 585)
- Audit : CI de main en cours sur 6b87da5 au départ (verte avant). Passage 584 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13, 2 cœurs).
- Sonde : analyse du fichier importé en échec avant / après l'enregistrement de la lecture du tableau, et réussie sans changement de score (TestClient, `run_complete_analysis` et extraits remplacés). Items : **P3-1554** [x], **P2-1555** [x].
- Tests : 2 fichiers ajoutés (4 + 3 tests) ; aucun test existant modifié. Suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 737 passés, 0 échec (P3-1554, ~24 min) ; 2ᵉ suite (P2-1555) : 7 740 passés, 0 échec.
- Lacunes vues, non traitées : après une panne des extraits, l'indice « échec de l’analyse de la vidéo importée » reste dans le résumé alors que la lecture du tableau est complète (le détail dessous le précise désormais) ; une analyse relancée qui échoue avant d'enregistrer laisse affichées les lectures de l'analyse précédente avec le message « Pour réessayer, relance l’analyse » (juste, mais sans dire que ces lectures viennent de l'analyse précédente).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : analyse relancée qui échoue après une première analyse réussie (lectures anciennes affichées comme actuelles ?) ; feuille de stats par période + vidéo en deux parties qui se recouvrent avec une exclusion à cheval sur la jonction.

### 2026-12-27 ~19:40–20:40 UTC (passage 584)
- Audit : CI de main verte (fd02b47 ; b6706ca en cours au départ). Passage 583 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13, 2 cœurs : suite complète lente).
- Sonde : lien YouTube capturé puis fichier ajouté dont l'analyse échoue (vrai job en échec) ; pur Python : exclusion / penalty / temps mort du passage commun de deux parties qui se recouvrent. Items : **P1-1551** [x], **P1-1552** [x], **P3-1553** [x] (lacune du passage 582).
- Tests : 3 fichiers ajoutés (2 + 3 + 1 tests) ; aucun test existant modifié. Suite complète locale (P1-1551 + P1-1552, rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 0 échec (~35 min sur 2 cœurs) ; P3-1553 : tests ciblés (112) puis 2ᵉ suite complète, 0 échec.
- Lacunes vues, non traitées : le message d'échec générique « Le traitement s’est interrompu. Consulte les résultats enregistrés et relance l’analyse. » invite à consulter des résultats qui n'existent pas pour le fichier (P3) ; une exclusion du passage commun codée sans numéro de joueuse dans les deux timelines reste comptée deux fois (dit « à vérifier », voulu : preuve plus faible).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : feuille de stats par période + vidéo en deux parties qui se recouvrent avec une exclusion à cheval sur la jonction (supériorité numérique mesurée deux fois ?) ; lien YouTube capturé puis fichier ajouté analysé partiellement (job interrompu après quelques lectures).

### 2026-12-27 ~18:40–19:30 UTC (passage 583)
- Audit : CI de main en cours sur 0dece15 au départ (verte avant). Passage 582 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13).
- Sonde : lien YouTube capturé puis fichier du match entier ajouté (avant / pendant / après l'analyse du fichier). Items : **P1-1549** [x], **P1-1550** [x].
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Suite complète locale 7 726 passés, 0 échec (P1-1549 ; rapidocr / measurement_recovery / ocr_lazy désélectionnés, ~18 min) ; 2ᵉ suite (P1-1550) 7 727 passés, 0 échec.
- Lacunes vues, non traitées : la ligne « Analyse vidéo automatique : vidéo importée : aucune donnée automatique enregistrée » reste affichée quand l'analyse du fichier n'a ni statut ni moteur (cas de sonde : ligne insérée à la main, sans doute sans objet en vrai).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : fichier ajouté puis analyse du fichier ÉCHOUÉE (vrai job en échec, message de la page) ; recouvrement entre une partie importée et la suivante avec exclusion / temps mort codés dans le passage revu.

### 2026-12-27 ~17:40–18:30 UTC (passage 582)
- Audit : CI de main verte (ee917be). Passage 581 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code. Environnement : pip OK (Python 3.13).
- Sonde : trois liens YouTube qui se recouvrent deux fois (pur Python + TestClient), puis `sonde_deux_fichiers.py --chevauchement --chevauchement-variante seul2` (but du passage commun codé seulement dans Partie2.xml, donc à l'instant revu) : page Statistiques juste après P1-1546 (contrôle du score concordant 1–1, temps en tête G 0:45 / égalité 6:55, aucun « but oublié »). Items : **P1-1546** [x], **P2-1547** [x], **P3-1548** [x].
- Tests : 2 fichiers ajoutés (4 + 4 tests) ; aucun test existant modifié. Suite complète locale 7 734 passés, 0 échec (P1-1546, rapidocr désélectionné, ~21 min) ; 2ᵉ suite complète (P2-1547 / P3-1548) 7 738 passés, 0 échec.
- Lacunes vues, non traitées : un but codé à l'instant revu et signalé pour une autre raison (« tableau sans changement ») afficherait l'instant ramené à la 1re fois filmée dans le message (cas non rencontré).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : lien YouTube + fichier vidéo des mêmes périodes analysés tous deux (le fichier remplace : vérifier que rien des captures ne s'affiche encore) ; recouvrement entre une partie importée et la suivante avec exclusion / temps mort codés dans le passage revu.
