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
- **Passage 686 : `openpyxl` N'EST PAS installé en CI** (présent localement via une dépendance de pip) : un test qui l'importe casse la collecte de toute la suite. Classeurs de test : `tests.test_workbook_team_sheet_with_actions_p2_799._xlsx([(onglet, lignes)])` ; ou `pytest.importorskip('openpyxl')` (les tests xlsx existants sont alors sautés en CI). Ne pas désinstaller openpyxl localement (`pip uninstall` laisse un module cassé : 45 échecs locaux `openpyxl has no attribute Workbook`, constaté passage 686).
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

> **Archivage (passages 433, 461, 483, 504, 520, 548, 569, 590, 609, 637 et 688)** : passage 688 : items P0 faits au-delà des 25 plus récents et journaux avant le passage 680 ; items P0 faits des passages 595–625 et journaux avant le passage 629 (passage 637) ; items P0 faits des passages 579–595 et journaux avant le passage 602 (passage 609) ; les items terminés jusqu’à P2-1439 (passage 548) et les plus anciens items P0 faits (passage 569), les journaux avant le passage 582, les items P0 faits des passages 565–578 (passage 590), P2-1213 / P1-975 (journaux jusqu'au passage 511) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

> **Passage 692 EN COURS 2027-01-01T07:42Z** (numéros 2520–2529 ; thème : dossier ZIP d'une capture YouTube en plusieurs parties).
- [x] **P1-2525 RAPPORT COACH (`/matches/{id}/report`, `report.json`) D'UN MATCH YOUTUBE EN 2 LIENS CAPTURÉS : « 1 BUT CANDIDAT » (IL Y EN A 2), INSTANT 0:41 DE LA VIDÉO DE LA PARTIE 2 DONNÉ COMME INSTANT DU MATCH — SEULE LA DERNIÈRE CAPTURE ÉTAIT LUE** (sonde 692, la sonde enregistre désormais aussi ces deux pages) **FAIT (passage 692)** : `services/reporting.report_auto_inputs` (candidats du rapport agrégé : toutes les parties, chronologie du match, doublon d'un passage revu retiré ; buts candidats et lectures du score recomptés) appelé par `main.report_page` / `report_json` ; `partie`, `instant_partie_s` dans le JSON, « partie 2 du lien · 00:41 dans sa vidéo » sur la page. P1-2521 aligné : galerie / manifeste filtrés par les candidats de l'agrégat (`_aggregate_candidate_keys` : plus de carte en double quand le lien 2 remontre le lien 1, vérifié `--lien-doublon`). Tests ajoutés à `tests/test_sequences_link_parts_p1_2521.py` (5 au total).
- [x] **P3-2524 ÉCARTS DE LA COLONNE SCORE : « BUTS CODÉS 2-0 (ÉQUIPE A EN PREMIER) » — LETTRE INTERNE AU LIEU DU NOM** (lacune 690) **FAIT (passage 692)** : `match_stats_routes._score_order_named` (« (Rouen en premier) », « Nice non codée ») sur les `score_checks` de l'import (bandeau, rappel, README, JSON). Test `test_ordre_des_equipes_de_la_colonne_score_nomme_p3_2524` (dans `tests/test_import_checks_carried_on_add_p2_2523.py`).
- [x] **P2-2523 « AJOUTER » UN 2ᵉ FICHIER D'ACTIONS (OU UNE FEUILLE DE TOTAUX SEULE) : POINTS À VÉRIFIER DU 1ᵉʳ FICHIER (BONNET 4 NOMMÉ « ALICE » PUIS « ZOE », RECOUVREMENTS), INSTANTS VIDÉO RETIRÉS ET COLONNES NON LUES PLUS RAPPELÉS — LEURS LIGNES RESTENT DANS LE CODAGE** (lacune 690 : journal d'import = dernier import seulement) **FAIT (passage 692)** : `match_stats_routes._carry_previous_checks` (appelé par `_carry_previous_rejections`, mêmes conditions : « Ajouter » ou feuille seule sur un codage inchangé depuis cet import) → repris, préfixés « import précédent (date) : » ; écarts de la colonne score repris seulement si l'import n'ajoute aucune action (sinon périmés). « Remplacer » : rien repris. Test `tests/test_import_checks_carried_on_add_p2_2523.py` (2 ; le 1ᵉʳ échoue sans le correctif).
- [x] **P3-2522 DOSSIER ZIP D'UN MATCH YOUTUBE EN PLUSIEURS LIENS : `auto_candidates.csv` « SECOND 131,73 » MAIS RÉSUMÉ « ENTRE 38,5 S ET 41,7 S » (VIDÉO DE LA PARTIE 2) SANS EXPLICATION** (sonde 692) **FAIT (passage 692)** : paragraphe « MATCH YOUTUBE EN N LIENS » de 00_README → instants des CSV = chronologie du match ; colonne `partie` / `partie_youtube` = lien ; fenêtres des résumés = instants de la vidéo de la partie. Test : assertion ajoutée à `tests/test_portable_report_youtube_parts_p2_1192.py`.
- [x] **P1-2521 LIEN YOUTUBE EN 2 PARTIES CAPTURÉES : GALERIE « EXTRAITS VIDÉO ET SÉQUENCES DÉTAILLÉES » ET `04_sequences/sequence_manifest.csv` NE LISAIENT QUE LA DERNIÈRE CAPTURE — BUT CANDIDAT DE LA PARTIE 1 ABSENT, CELUI DE LA PARTIE 2 (41,7 S DE SA VIDÉO) PLACÉ À 0:41 DU MATCH AVEC UN LIEN « REPLAY SOURCE » VERS LA VIDÉO DE LA PARTIE 1** (sonde 692) **FAIT (passage 692)** : `services/deep_analysis_sequences.part_analyses` (dernière analyse de chaque partie, comme le rapport agrégé) + `_in_part` (candidats, pics visuels, fenêtres actives recalés ; `youtube_part`, `local_second`) ; carte « Partie 2 du lien · 00:41 dans sa vidéo » (`data-youtube-part`) ; manifeste : colonnes `partie_youtube`, `instant_partie_s` (seulement dans ce cas) + phrase du README de 04_sequences ; extraits de capture (`capture_sequence_media._capture_part_targets`) : seules les cibles de la partie capturée, découpées aux instants de sa vidéo, enregistrées à l'instant du match. Vidéo importée / lien unique : inchangé. Test `tests/test_sequences_link_parts_p1_2521.py` (3).
- [x] **P2-2520 LIEN YOUTUBE EN 2 PARTIES CAPTURÉES : « À 179,9 S DE LA VIDÉO » (IL N'Y A PAS UNE VIDÉO DE 179,9 S : CHRONOLOGIE DU MATCH) ET « SAUT DE LA VIDÉO » POUR LE PASSAGE D'UN LIEN AU SUIVANT — DIAGNOSTIC (PAGE RÉSULTAT, RAPPORT EXPORTÉ, 00_README), DERNIER SCORE RELU (README, PAGE STATISTIQUES, PREUVES DU TABLEAU)** (sonde 692 : `sonde_youtube_capture.py --parties 2`, qui écrit désormais aussi le dossier ZIP) **FAIT (passage 692)** : `services/analysis_diagnostics.link_part_offsets` / `place_fr` (agrégat de parties : `summary.capture_parts`) → « Vidéo arrêtée … à 179,9 s de la chronologie du match, soit 89,9 s de la vidéo 2, la dernière du match) : Q3, Q4 non filmées (dans aucun lien du match) », « (passage de la vidéo 1 à la vidéo 2) » (`_jump_txt`), `latest_score_place` repris par `_video_analysis_readme`, `_score_board_only_html` et `analysis_scoreboard_evidence.html` (`#latestScorePlace`). Vidéo importée / lien unique : inchangé. Suite (sonde `--lien-doublon`) : dernière lecture dans une vidéo qui n'est pas la dernière (lien 2 = même vidéo) → ni « la dernière du match » ni « dans aucun lien du match ». Test `tests/test_link_parts_chronology_wording_p2_2520.py` (5).

- [x] **P2-2510 DOSSIER ZIP D'UNE VIDÉO IMPORTÉE SEULE ET ANALYSÉE (TABLEAU LU, 3 BUTS CANDIDATS, VIDÉO COMMENCÉE EN COURS DE Q1 ET ARRÊTÉE EN Q2) : 00_README.TXT MUET SUR LA COUVERTURE ET LE SCORE RELU — 02_KPIS VIDES SE LISAIENT COMME UN MATCH SANS ACTION** (sonde 691 : vidéo synthétique avec bandeau, sans fichier de stats ; le rapport le dit) **FAIT (passage 691)** : `services/analysis_product._video_analysis_readme` → section « ANALYSE VIDÉO AUTOMATIQUE — RÉSULTATS PARTIELS » (message de couverture des diagnostics, lectures du score, changements de score candidats, événements confirmés, dernier score relu avec les côtés du bandeau, « pas nécessairement le score final », KPI vides = non mesurés). Test : `tests/test_export_readme_video_state_p2_2510.py`.
- [x] **P3-2513 DOSSIER ZIP D'UNE VIDÉO ANALYSÉE SANS AUCUNE LECTURE DU TABLEAU (FILMÉE DES TRIBUNES, SANS BANDEAU) : 00_README MUET** (sonde 691 `make_single(..., no_board=True)`) **FAIT (passage 691)** : `_video_analysis_readme` → « ANALYSE VIDÉO SANS MESURES SPORTIVES … Aucune lecture exploitable du score n'a été enregistrée. 0 lecture du score … KPI vides = non mesurés, pas zéro » (vérifié sur la vraie sonde). Test `test_analysis_without_any_reading_said`.
- [x] **P2-2512 DOSSIER ZIP D'UN MATCH À LIEN YOUTUBE JAMAIS CAPTURÉ : 00_README SANS RÉSERVE SUR LES FICHIERS 02–05 VIDES** (sonde 691) **FAIT (passage 691)** : `_video_analysis_readme` → « LIEN VIDÉO NON ANALYSÉ : aucune capture d'onglet n'a été analysée … non mesuré, pas « aucune action » … capturer le lien sur ordinateur, ou importer le fichier vidéo ». Match sans vidéo ni lien : inchangé (P3-86). Test `test_link_never_captured_said`.
- [x] **P2-2511 DOSSIER ZIP D'UNE VIDÉO IMPORTÉE DONT L'ANALYSE A ÉCHOUÉ, EST EN COURS OU N'A JAMAIS TOURNÉ : 00_README MUET (FICHIERS 02–05 VIDES = « AUCUNE ACTION » ?)** (sonde 691) **FAIT (passage 691)** : même fonction → « ANALYSE VIDÉO AUTOMATIQUE EN ÉCHEC : <message> — … », « EN COURS au moment de l'export (réexporter …) », « PAS ENCORE FAITE sur le fichier importé » + « non mesuré, pas « aucune action » ». Lien seul : inchangé (déjà dit). Tests dans le même fichier (6 au total).
- [x] **P2-2507 « INSTANTS VIDÉO RETIRÉS » D'UN IMPORT (INSTANT AU-DELÀ DE LA FIN DE LA VIDÉO / DE 24 H : LIEN VIDÉO RETIRÉ, ÉVÉNEMENT GARDÉ) : DITS SEULEMENT SUR LA PAGE D'IMPORT** (sonde 690) **FAIT (passage 690)** : `video_checks` ajoutés aux points de `_last_import_file_checks` (P1-2504) → rappelés dans `importChecksRecall` et le README. Test : `test_instants_video_retires_rappeles_p2_2507`. Toutes les listes du bandeau d'import sont désormais rappelées (sauf `archiveNotes`, informatif).
- [x] **P2-2506 « COLONNES NON LUES » D'UN IMPORT (« A.CSV : « VITESSE_MAX » », AUCUNE STATISTIQUE N'EN EST TIRÉE) : DITES SEULEMENT SUR LA PAGE D'IMPORT** (sonde 690) **FAIT (passage 690)** : `_last_import_ignored_columns` (codage de cet import OU feuille inchangée, empreinte `box_sha` gardée aussi pour ce cas) → bloc `ignoredColumnsRecall` (page, rapport exporté) et ligne « Colonnes non lues au dernier import … » du README. Test : `tests/test_ignored_columns_recall_p2_2506.py` (2). `videoBeyondEnd` : P2-2507.
- [x] **P1-2505 FEUILLES DE TOTAUX OÙ LES MÊMES JOUEUSES PEUVENT ÊTRE COMPTÉES DEUX FOIS (NOM SEUL DANS F1.CSV, BONNET SEUL DANS F2.CSV) ET AUTRES NOTES DE LECTURE DE LA FEUILLE (`box_warnings`) : DITES SEULEMENT SUR LA PAGE D'IMPORT** (sonde 690, suite de P1-2503) **FAIT (passage 690)** : empreinte `box_sha` gardée aussi quand il n'y a que des `box_warnings` ; `_last_import_box_warnings` (feuille inchangée ; dates de fichier P1-2485 exclues, déjà dites) → bloc `boxWarningsRecall` (page, rapport exporté) et ligne « feuille_totaux.csv — notes de lecture et points à vérifier de l'import … » du README. Test : `tests/test_box_warnings_recall_p1_2505.py` (2). Reste à sonder : `videoBeyondEnd`, `ignoredColumns`.
- [x] **P1-2504 « POINTS À VÉRIFIER DANS LES FICHIERS » (BONNET 4 NOMMÉ « ALICE » PUIS « ZOE », INSTANT VIDÉO = DÉBUT DE CLIP…) ET RECOUVREMENTS ENTRE FICHIERS (DEUX LIGNES GARDÉES ET COMPTÉES) : DITS SEULEMENT SUR LA PAGE D'IMPORT, PUIS PERDUS** (sonde 690, suite de P1-2502) **FAIT (passage 690)** : `_last_import_file_checks` (mêmes conditions que P1-2502 : codage de cet import) → bloc `importChecksRecall` (page Statistiques hors bandeau d'import, rapport exporté) et lignes « evenements_codes.csv — points à vérifier dans les fichiers importés … » / « … recouvrements entre fichiers … » du README (via `_score_column_readme_note`, désormais plusieurs lignes). Test : `test_points_a_verifier_des_fichiers_rappeles_p1_2504` dans `tests/test_score_column_recall_p1_2502.py`. Reste : `boxNameCapChecks` (box_warnings : noms sans bonnet / bonnets sans nom, notes de lecture), `videoBeyondEnd`, `ignoredColumns` — bandeau d'import seulement, à sonder.
- [x] **P1-2503 FEUILLE DE TOTAUX DONT LA LIGNE « TOTAL » (5 BUTS) DIFFÈRE DE LA SOMME DES LIGNES LUES (3) : DIT UNE SEULE FOIS SUR LA PAGE D'IMPORT, PUIS 3 BUTS SANS RÉSERVE (PAGE ROUVERTE, RAPPORT EXPORTÉ, README)** (sonde 690, suite de P1-2502) **FAIT (passage 690)** : `_remember_import` ajoute l'empreinte `box_sha` de la feuille enregistrée quand il y a des `box_checks` ; `_last_import_box_checks` les rappelle tant que la feuille est la même → bloc `boxTotalRecall` (page Statistiques, rapport exporté) et ligne « feuille_totaux.csv — ligne Total du fichier importé différente … » du README. Test : `tests/test_box_total_recall_p1_2503.py` (2). Reste à sonder : `boxNameCapChecks` (box_warnings), `importChecks`, `videoBeyondEnd`, `ignoredColumns` (bandeau d'import seulement).
- [x] **P1-2502 COLONNE « SCORE » D'UN FICHIER D'ACTIONS QUI CONTREDIT LES BUTS CODÉS (« 3-0 » ÉCRIT, 2-0 CODÉ) : DIT UNE SEULE FOIS, SUR LA PAGE D'IMPORT (P1-53), PUIS PERDU — PAGE STATISTIQUES ROUVERTE, RAPPORT EXPORTÉ ET README MUETS** (sonde 690) **FAIT (passage 690)** : `match_stats_routes._last_import_score_checks` relit `score_checks` du journal du dernier import tant que la révision du codage est celle de cet import ; `_score_column_recall_html` (bloc `scoreColumnRecall`, page Statistiques hors bandeau d'import + `build_stats_report_export`) et `_score_column_readme_note` (ligne evenements_codes.csv du README). Codage réimporté ou modifié : plus rien (écarts périmés). Test : `tests/test_score_column_recall_p1_2502.py` (2). Lacune : `boxTotalChecks` traité par P1-2503 ; `teamSheetChecks` persiste (verifier du tableau, README P3-1561).
- [x] **P2-2501 DOSSIER ZIP D'UN CODAGE + TABLEAU D'ÉQUIPES DONT LE SCORE (3 – 1) DIFFÈRE DES BUTS CODÉS (2 – 1) : LE README NE CITAIT QUE « TIRS : ROUEN 3 DANS LE TABLEAU, 2 CODÉS » (LE RAPPORT DIT « SCORE DU TABLEAU 3 – 1, BUTS CODÉS 2 – 1 : BUT MANQUANT, EN TROP OU MAL ATTRIBUÉ ? » ET LES ÉCARTS PAR PÉRIODE, P2-1567)** (sonde 690) **FAIT (passage 690)** : `match_stats_routes._report_team_sheet_checks` relit le « À vérifier » de la section `tableauEquipes` du rapport (incohérences internes P3-1561, score ≠ buts codés, périodes P2-1567, tableau de score lu P2-1566, feuille par joueuse P1-1214) et le met dans la ligne tableau_equipes_importe.csv du README à la place des seules incohérences internes (repli inchangé si le rapport manque). Test : `tests/test_export_team_sheet_checks_readme_p2_2501.py` (2).
- [x] **P2-2500 DOSSIER ZIP D'UNE FEUILLE PAR JOUEUSE DONT LES CONTRÔLES INTERNES ÉCHOUENT (« NICE #5 : 45 MIN DE JEU … PLUS QUE LA DURÉE MAXIMALE », « ROUEN #4 : 4 FAUTES PERSONNELLES », « 9 ARRÊTS + 1 BUT = 10 TIRS SUBIS, PLUS QUE LES 2 TIRS DE NICE ») : README MUET, LE RAPPORT LES DIT** (sonde 690 ; lacune du passage 689) **FAIT (passage 690)** : `match_stats_routes._report_box_checks_note` relit la liste `boxMinutesCheck` de rapport_statistique.html (minutes, buts encaissés, fautes, bonnets, gardiennes, situations, contrôles croisés, feuilles de période / tableau lu P2-1565) → ligne « feuille_totaux.csv — contrôles de la feuille : N points à vérifier (dits dans rapport_statistique.html, rien n’est corrigé) : … » ; note de feuille partielle (P1-1090) et buts encaissés impossibles déjà dits (P1-2475) non répétés. Test : `tests/test_export_box_checks_readme_p2_2500.py` (3).
- [x] **P2-2493 DOSSIER ZIP D'UNE FEUILLE PAR JOUEUSE + TABLEAU D'ÉQUIPES QUI NE CONCORDENT PAS (TIRS ROUEN 20 DANS LE TABLEAU, 7 SUR LA FEUILLE) : README MUET (LA PAGE LE DIT, P1-1214)** (sonde 689) **FAIT (passage 689)** : note `feuille_totaux.csv` du README → « — ne concorde pas avec tableau_equipes_importe.csv, à vérifier (dit dans rapport_statistique.html) : Tirs : Rouen 20 dans le tableau, 7 sur la feuille par joueuse ; … (rien n'est corrigé) » (`team_sheet.box_gaps`, comme la page ; feuille d'une partie du match : pas comparée, P3-1891). Test ajouté à `tests/test_export_box_coding_gaps_readme_p2_2491.py`.
- [x] **P2-2492 DOSSIER ZIP D'UN MATCH CODÉ AVEC TABLEAU LU PAR LA VIDÉO : CONTRÔLES DU CHRONO CODÉ ET DES BUTS CODÉS (« BUT CODÉ P1 7:00 … LE TABLEAU LU AFFICHE 0–0 SANS CHANGEMENT … À VÉRIFIER », P1-64 / P2-1385) EN TÊTE DU RAPPORT, ABSENTS DU README** (sonde 689) **FAIT (passage 689)** : `match_stats_routes._report_board_checks_notes` (relit `clockBoardCheck` / `goalBoardCheck` de rapport_statistique.html) → « Buts codés comparés au score lu au tableau par l’analyse vidéo : 4 points à vérifier (dits en tête de rapport_statistique.html, rien n’est corrigé) : … » (5 au plus, coupé à la fin d'un mot). Test `tests/test_export_board_checks_readme_p2_2492.py`.
- [x] **P2-2491 DOSSIER ZIP D'UN CODAGE + FEUILLE DE TOTAUX PAR JOUEUSE QUI NE CONCORDENT PAS : README « FEUILLE_TOTAUX.CSV : FEUILLE DE TOTAUX IMPORTÉE (3 JOUEUSES) » SANS RÉSERVE (LA PAGE ET LE RAPPORT DISENT « ÉCARTS AVEC LE CODAGE, À VÉRIFIER : ROUEN : 4 BUTS SUR LA FEUILLE IMPORTÉE, 2 DANS LE CODAGE »)** (sonde 689) **FAIT (passage 689)** : comparaison feuille / codage extraite de `_box_score_html` dans `match_stats_routes._box_coding_comparison` (même règle P1-1103 : feuille d'une partie du match comparée aux seules actions de sa période) ; `box_coding_gaps_text` → note du README « — écarts avec le codage, à vérifier (dits dans rapport_statistique.html[ ; feuille comparée aux seules actions codées en P1]) : Rouen : 4 buts sur la feuille importée, 2 dans le codage ; … (rien n'est corrigé) » (6 écarts au plus). Test `tests/test_export_box_coding_gaps_readme_p2_2491.py` (2).
- [x] **P1-2485 FICHIER IMPORTÉ DONT LA LIGNE DE TITRE PORTE UNE AUTRE DATE QUE LE MATCH (MATCH DU 02/11/2025, « DATE : 12/10/2024 ») : PASSAIT SANS UN MOT — UN FICHIER D'UN AUTRE MATCH GLISSÉ PARMI PLUSIEURS N'ÉTAIT PAS SIGNALÉ** (passage 688) **FAIT (passage 688)** : `match_stats_routes._file_date_notes` → point à vérifier « date écrite dans « a.csv » : 12/10/2024, différente de la date du match (02/11/2025) — fichier d'un autre match, ou date de l'export ? Lignes gardées telles quelles : à vérifier » (écart > 1 jour ; rien n'est changé). Test `tests/test_file_date_differs_p1_2485.py` (2).
- [x] **P2-2484 DATE LUE DANS UN FICHIER IMPORTÉ : L'AVIS DISAIT « LA RENSEIGNER SUR LE MATCH » SANS CHEMIN POUR LE FAIRE** (passage 688) **FAIT (passage 688)** : `_file_date_link_html` → lien « Renseigner le 12/10/2024 comme date du match » (`/matches/{id}/modifier?date=…&retour=statistiques`) ; la page Modifier pré-remplit la date seulement si le match n'en a pas (« Date proposée … pas encore enregistrée »), rien n'est appliqué sans « Enregistrer » ; retour au rapport statistique (règles recalculées). Test `tests/test_file_date_apply_link_p2_2484.py` (2).
- [x] **P3-2483 DATE DU MATCH AVEC LE MOIS EN LETTRES (« DATE : SAMEDI 12 OCTOBRE 2024 », « OCTOBER 12, 2024 ») NON LUE** (passage 688) **FAIT (passage 688)** : `analytics/rules.parse_match_date` lit aussi les mois en lettres (français / anglais, abrégés, jour de la semaine, « 1er ») ; `file_match_date` : une ligne étiquetée illisible (en-tête « date,periode… ») ne clôt plus la recherche. Test `tests/test_named_month_date_p3_2483.py` (2).
- [x] **P2-2482 DOSSIER ZIP D'UN CODAGE DONT LES BUTS DIFFÈRENT DU TABLEAU DE SCORE RELU PAR LA VIDÉO (CODAGE 1–1, TABLEAU 4–1) : README DE 07_STATISTIQUES MUET** (la page et rapport_statistique.html le disent en tête) **FAIT (passage 688)** : `_report_board_gap` → note « Buts codés comparés au tableau de score relu par l’analyse vidéo (observation à vérifier) : Écart … — statistiques_*.csv comptent les buts codés tels quels (rien n’est corrigé) » (doublon probable ajouté s'il est dit ; rien si concordant). Test `tests/test_zip_readme_board_gap_p2_2482.py` (2).
- [x] **P3-2481 DATE D'UNE FEUILLE DE TOTAUX OU D'UN TABLEAU D'ÉQUIPES IMPORTÉS SEULS NON LUE (CHEMINS D'IMPORT À PART)** (lacune 687) **FAIT (passage 688)** : `_file_date_notes` appelé aussi dans ces deux chemins (notes de la feuille / points à vérifier du tableau, JSON compris). Test `tests/test_box_team_only_file_date_p3_2481.py` (2).
- [x] **P3-2480 DATE D'UNE LIGNE DE TITRE DE CLASSEUR STOCKÉE EN NOMBRE EXCEL (CASE AU FORMAT DATE, « 45577 ») NON LUE ; « DATE : » ET LA DATE DANS DEUX CASES (« DATE :,12/10/2024 ») NON PLUS** (lacune 687) **FAIT (passage 688)** : `analytics/xlsx_import.xlsx_title_date` (case « Date » / « Date du match » des 10 premières lignes, valeur dans la case suivante : nombre au format date intégré 14–17, 22 ou personnalisé j/a, système 1904 compris ; nombre sans format date jamais lu) ; `_LABELLED_DATE` accepte deux séparateurs. Test `tests/test_xlsx_title_date_serial_p3_2480.py` (3).
- [x] **P2-2490 (DOUBLON DE P2-2482, annulé)** : écart score codé / tableau de score relu dit dans le README — fait en parallèle par le passage 688 (P2-2482, `_report_board_gap`) ; ma version retirée au rebase, rien de plus.
- [x] **P1-2475 DOSSIER ZIP D'UNE FEUILLE PAR JOUEUSE INCOHÉRENTE (GARDIENNES DE GRANVILLE : 3 BUTS ENCAISSÉS, LILLE EN MARQUE 1) : README DE 07_STATISTIQUES « FEUILLE_TOTAUX.CSV : FEUILLE DE TOTAUX IMPORTÉE (4 JOUEUSES) » SANS RÉSERVE** (sonde 687 ; la page, le rapport et le tableur le disent, P1-2421 / P1-2413) **FAIT (passage 687)** : note `feuille_totaux.csv` → « — à vérifier : les gardiennes de Granville encaissent 3 buts sur la feuille, Lille n'en marque que 1 (…) — score de la feuille pas sûr (rien n'est corrigé) » (`_box_score_conceded_doubt`). Test ajouté à `tests/test_box_score_conceded_doubt_p1_2421.py`.
- [x] **P2-2474 DOSSIER ZIP D'UN CODAGE COURT D'UNE SEULE ÉQUIPE : `statistiques_equipes.csv` « BUTS 4,0 », « TIRS 12,0 » SANS RÉSERVE DANS LE README (LA PAGE ET LE RAPPORT DISENT « SON 0 N'EST PAS UN SCORE MESURÉ », P2-2444)** (sonde 687) **FAIT (passage 687)** : notes du README de 07_statistiques → « Nice : aucune action codée dans ce codage (extrait d'une seule équipe ?) — ses 0 (buts, tirs…) dans statistiques_equipes.csv / statistiques_periodes.csv ne sont pas des valeurs mesurées ; … (les arrêts face aux tirs adverses codés restent mesurés) ». Les 0 restent (P1-245 voulu). Test ajouté à `tests/test_export_partial_coding_readme_p2_2473.py`.
- [x] **P2-2473 DOSSIER ZIP D'UN CODAGE PARTIEL (P3, P4 SANS AUCUNE ACTION) : `statistiques_equipes.csv` « BUTS 2,1 » SE LISAIT COMME LE SCORE DU MATCH — LE README DE 07_STATISTIQUES NE DISAIT NI « PARTIEL » NI LE SCORE FINAL DU TABLEAU D'ÉQUIPES IMPORTÉ (3 – 1)** (sonde 687 : actions P1–P2 + tableau « 1re mi-temps ; 3 ; 1 ») **FAIT (passage 687)** : `match_stats_routes` (export, notes du README) → « Codage partiel : périodes 3, 4 sans aucune action codée — statistiques_*.csv ne comptent que les périodes codées (buts codés Rouen 2 – 1 Nice), pas le match entier (rien n'est complété) ; score final d'après les fichiers de totaux importés : 3 – 1 (…) » (même texte que l'en-tête, `_imported_final_score`). Aucun chiffre changé. Test `tests/test_export_partial_coding_readme_p2_2473.py` (2).
- [x] **P3-2472 POINTS D'IMPORT TROP LONGS COUPÉS AU CARACTÈRE, EN PLEIN MOT (PISTE DE P2-2456)** **FAIT (passage 687)** : `match_stats_routes._clip` (fin du dernier mot entier, « … », jamais plus long que la limite) pour toutes les listes de l'avis d'import gardé en session (rejets 260, points à vérifier 900, contrôles de score 220, instants vidéo 260, colonnes ignorées 400, contrôles / avertissements de feuille 400 / 500 — chemin feuille seule compris). Test `tests/test_import_notice_clip_p3_2472.py` (2).
- [x] **P3-2471 DATE DU MATCH ÉCRITE DANS LE FICHIER (LIGNE DE TITRE « DATE : 12/10/2024 », CLÉ « DATE » D'UN JSON OU DE SON OBJET « MATCH ») NON LUE : MATCH SANS DATE → RÈGLES ACTUELLES SUPPOSÉES SANS UN MOT POUR UN MATCH D'AVANT JUILLET 2025** (lacune 686) **FAIT (passage 687)** : `analytics/rules.file_match_date` (ligne étiquetée « Date », « Date du match », « Match date » dans les 10 premières lignes ; JSON ; classeurs binaires non lus) ; `match_stats_routes._file_date_notes` → point à vérifier de l'import « date écrite dans « a.csv » : 12/10/2024, antérieure à juillet 2025 — non appliquée (peut être celle de l'export) : si c'est la date du match, la renseigner sur le match (règles d'avant juillet 2025 : exclusion 20 s, possession 30 s ; …) ». Jamais appliquée seule ; rien si le match a une date ou si la date est récente (règles identiques). Classeur Excel : ligne de titre de la 1re feuille lue aussi (cellules texte ; une date stockée en nombre Excel n'est pas lue). Limite : import d'une feuille de totaux seule (chemin à part). Test `tests/test_file_match_date_note_p3_2471.py` (4).
- [x] **P3-2470 TEMPS MORT CODÉ AVEC UN BONNET (« 1,06:40,A,9,TEMPS_MORT ») AFFICHÉ « ROUEN 9 » DANS LA CHRONOLOGIE CODÉE ET LA CHRONOLOGIE UNIFIÉE (PAGE RÉSULTAT, RAPPORT EXPORTÉ), COMME SI LA JOUEUSE N°9 L'AVAIT DEMANDÉ** (lacune 686 ; un temps mort est demandé par l'entraîneur·e ; aucune statistique individuelle touchée, vérifié) **FAIT (passage 687)** : `analytics/app_bridge.coding_summary` (lignes `timeline`) → `joueur` / `nom` vides pour un temps mort, issue « action d'équipe (n° 9 codé, non attribué) » (le numéro codé reste dit). Test `tests/test_timeout_team_action_p3_2470.py` (2 ; échouent sans le correctif).
- [x] **P3-2463 POINTS CLÉS D'UNE FEUILLE DE TOTAUX : « MEILLEURE BUTEUSE LILLE : #9 EVA DUPONT (4 BUTS SUR 4) » SE LISAIT COMME 4/4 AU TIR (ELLE EN A PRIS 7) — « SUR 4 » = LES 4 BUTS DE L'ÉQUIPE** (sonde 686) **FAIT (passage 686)** : `analytics/box_score.key_points` → « (4 buts sur les 4 de l'équipe) », « (2 buts chacune sur les 4 de l'équipe) ». `tests/test_coverage_box_sheet_p1_348.py` : 4 chaînes attendues mises à la nouvelle formulation (aussi exactes).
- [x] **P2-2462 LIGNE « TOTAL » EN BAS D'UN EXPORT (REJETÉE « LIGNE DE TOTAUX : NON LUE ») PROPOSÉE COMME ACTION À RECODER : LIEN « CODER À LA MAIN : PTOTAL »** (sonde 686 : CSV à lignes de titre + ligne Total) **FAIT (passage 686)** : `match_stats_routes.NOT_AN_ACTION_MARKERS` (« ligne de totaux : non lue », « en-tête répété ligne ») : ces refus ne sont plus mis dans `recode` ; toujours dits dans la liste des lignes rejetées. Test `tests/test_recode_not_total_rows_p2_2462.py` (échoue sans le correctif). Lacune notée : date écrite dans une ligne de titre (« Date : 12/10/2026 ») non lue (règles « actuelles supposées ») — non traité (une date de titre peut être celle de l'export).
- [x] **P2-2461 CLASSEUR À ONGLETS « DOMICILE » / « VISITEURS » (OU FICHIERS « HOME.CSV » / « AWAY.CSV », « BLANCS » / « BLEUS ») SANS COLONNE ÉQUIPE, SANS RÉGLAGE « NOTRE ÉQUIPE » : REFUS « CHOISIR L'ÉQUIPE DE CES FICHIERS, OU LE NOMMER COMME L'ÉQUIPE » — RIEN NE DISAIT QUE CE NOM SUFFIT AVEC LE RÉGLAGE, QUESTION « NOTRE ÉQUIPE » NON POSÉE** (sonde 686 ; « Nous » / « Adversaire » déjà lus, P1-900) **FAIT (passage 686)** : `analytics/app_bridge._venue_name_hint` ajouté aux refus « equipe » absente (feuille ignorée d'un classeur, fichier seul) : « — feuille nommée « Domicile » : indiquer si votre équipe jouait à domicile ou à l'extérieur (champ « Notre équipe ») pour lire l'équipe dans ce nom — jamais deviné » (bonnets : « la couleur de bonnet ») ; le marqueur `VENUE_QUESTION_MARKERS` fait poser la question `domicile` par `import_questions`. Avec le réglage : inchangé (déjà lu). Test `tests/test_venue_sheet_names_p2_2461.py` (3 ; 2 échouent sans le correctif).
- [x] **P2-2460 RAPPORT STATISTIQUE COMPLET NON TÉLÉCHARGEABLE SEUL : « TÉLÉCHARGER LE RAPPORT (HTML) » (RAPPORT DE PREUVES) NE REPREND QUE LE RÉSUMÉ DU CODAGE — UN MATCH ANALYSÉ DEPUIS UN FICHIER DE STATS N'AVAIT AUCUN TABLEAU PAR PÉRIODE / JOUEUSE / LISTE DES BUTS À TÉLÉCHARGER HORS DU ZIP** (sonde 686 : un CSV d'événements importé par `POST /matches`) **FAIT (passage 686)** : `match_stats_routes.stats_report_download` (`GET /matches/{id}/statistiques/rapport.html`, pièce jointe, propriétaire seul) = `build_stats_report_export` (même contenu que `07_statistiques/rapport_statistique.html` du ZIP, lignes rejetées comprises) ; liens « Rapport statistique (HTML) » (menu Exporter de la page Statistiques) et « Rapport statistique complet (HTML) » (page résultat, si codage ou feuille) ; rapport portable : `#fullStatsPointer` (où trouver le détail, sans lien interne). Test `tests/test_stats_report_download_p2_2460.py` (4 ; 2 échouent sans le correctif).
- [x] **P2-2456 POINT À VÉRIFIER DE L'AVIS D'IMPORT COUPÉ À 400 CARACTÈRES EN PLEIN MOT (« … MT1 (P1–P2) : FEUILLE GRANVILLE 2 – 1 LI »)** (sonde 685, aggravé par le détail par mi-temps de P2-2453) **FAIT (passage 685)** : `match_stats_routes` (avis d'import : `conflicts`) → 900 caractères au lieu de 400 (20 points au plus, inchangé). Test `test_long_team_sheet_note_not_cut_in_import_notice_p2_2456` (échoue sans le correctif). Piste si besoin : couper à la fin d'une phrase plutôt qu'au caractère.
- [x] **P2-2455 TABLEAU D'ÉQUIPES SOUS LA FORME « 1RE MI-TEMPS ; 3 ; 1 » (P2-1206) IMPORTÉ AVEC LES ACTIONS : MI-TEMPS NON CONTRÔLÉES (LIMITE DE P2-2453)** **FAIT (passage 685)** : import (`app_bridge`, tableaux joints aux actions) → `mi_temps` repris de `team_sheet.read_team_sheet` quand `team_goal_sheet` n'en donne pas. Test `test_import_half_rows_form_checked_per_half_p2_2455` (dans `test_team_sheet_uncoded_period_p2_2450.py`).
- [x] **P2-2454 TABLEAU D'ÉQUIPES D'UNE MI-TEMPS DÉCLARÉE (« MT1.CSV ») DONT UN SEUL QUART EST CODÉ, AU-DESSUS DU CODAGE : « ÉCART (BUT MANQUANT, EN TROP OU MAL ATTRIBUÉ ?) »** (suite de P2-2450) **FAIT (passage 685)** : `team_sheet_conflicts` (branche déclarée) → « (P2 sans aucune action codée : ses buts ne sont pas dans le codage, l'écart peut en venir) » si le tableau compte plus que le codage ; sous le codage : inchangé. Test ajouté à `test_team_sheet_uncoded_period_p2_2450.py`.
- [x] **P2-2453 TABLEAU D'ÉQUIPES PAR MI-TEMPS (« GRANVILLE MT1 ; GRANVILLE MT2 … ») : MI-TEMPS JAMAIS COMPARÉES AU CODAGE — AVEC P2-2452, UN ÉCART DANS LA 1RE MI-TEMPS ENTIÈREMENT CODÉE AURAIT ÉTÉ DIT « PEUT VENIR DES PÉRIODES NON CODÉES »** (sonde 685 : `sonde_un_fichier_pause.py --sans-bandeau --xlsx classeur --feuilles ecart --tableaux mt-ecart --duree 8`) **FAIT (passage 685)** : `analytics/app_bridge.team_goal_sheet` garde `mi_temps` (lu par `team_periods.read`, si pas de score par période) ; `team_sheet_conflicts` compare chaque mi-temps aux buts codés de ses deux quarts : « par période — MT1 (P1–P2) : feuille Granville 3 – 1 Lille, codé Granville 2 – 1 Lille » (mi-temps non codée : « aucune action codée (mi-temps non codée, pas un écart) » ; un quart non codé : « (P2 sans action codée) ») ; écart dans une mi-temps entièrement codée → « but manquant, en trop ou mal attribué ? ». Limite levée par P2-2455. Tests : 2 ajoutés à `test_team_sheet_uncoded_period_p2_2450.py` ; `test_notes_and_match_time_p1_938::test_team_totals_by_half` attend aussi `mi_temps` (plus strict).
- [x] **P2-2452 TABLEAU D'ÉQUIPES NON DÉCLARÉ (MI-TEMPS / MATCH) AU-DESSUS D'UN CODAGE PARTIEL (P1 SEULE CODÉE) : « ÉCART POUR GRANVILLE (BUT MANQUANT, EN TROP OU MAL ATTRIBUÉ ?) » COMME UNE ERREUR DU CODAGE** (sonde 685 : `sonde_youtube_capture.py --duree-lien --recapture courte-avant --xml --xml-decalage 5 --xlsx fichiers --feuilles mt-ecart --tableaux mt-ecart --debut 20`) **FAIT (passage 685)** : `analytics/app_bridge.team_sheet_conflicts` → si des périodes réglementaires n'ont aucune action codée, que la feuille compte plus que le codage pour chaque équipe en écart et qu'aucune période codée n'est en écart : « (périodes P2, P3, P4 sans aucune action codée : leurs buts ne sont pas dans le codage, l'écart peut en venir) ». Feuille sous le codage ou codage complet : inchangé. Tests ajoutés à `tests/test_team_sheet_uncoded_period_p2_2450.py` (3 ; le premier échoue sans le correctif).
- [x] **P3-2451 SCORE FINAL PRIS DANS LES DEUX FICHIERS (« 3 – 2 (TABLEAU D'ÉQUIPES IMPORTÉ ET FEUILLE PAR JOUEUSE ; … LE TABLEAU D'ÉQUIPES IMPORTÉ SEUL DIT 3 – 1) ») : CE QUE DIT LA FEUILLE PAR JOUEUSE SEULE (2 – 2) N'ÉTAIT PAS DIT — AUCUN DES DEUX FICHIERS NE DIT 3 – 2** (sonde 685 : `sonde_un_fichier_pause.py --q3-codage --q1-coupe 40 --xlsx classeur-equipes --feuilles q3 --tableaux ecart --duree 8`) **FAIT (passage 685)** : `match_stats_routes._final_score_team_sheet_doubt` (branche `from_sheet`) → « …, la feuille par joueuse seule 2 – 2 » (en-têtes Statistiques, page résultat, rapport exporté, page sans codage). Tests `test_header_both_sources_order_p3_2080`, `test_imported_final_score_board_doubt_p3_1770`, `test_result_header_smaller_team_sheet_p3_1821` : chaînes attendues complétées (plus strictes, échouent sans le correctif).
- [x] **P2-2450 TABLEAU D'ÉQUIPES D'UNE PÉRIODE DÉCLARÉE SANS AUCUNE ACTION CODÉE (CODAGE ARRÊTÉ EN P1, SUITE NON FILMÉE) : « BUTS CODÉS EN P2 0 – 0 : ÉCART POUR GRANVILLE ET LILLE (BUT MANQUANT, EN TROP OU MAL ATTRIBUÉ ?) »** (sonde 685 : `sonde_deux_fichiers.py --duree 8:00 --chevauchement --chevauchement-variante joueur --xlsx classeur-equipes --sans-colonne-equipe --feuilles ecart --tableaux ecart --bandeau-bas` ; les feuilles par joueuse disaient déjà « non expliqué par les périodes non codées ») **FAIT (passage 685)** : `analytics/app_bridge.team_sheet_conflicts` → période déclarée sans action codée : « aucune action codée en P2 : période non codée, buts du tableau non contrôlés (pas un écart du codage) » ; détail par période d'un tableau non déclaré : « aucune action codée (période non codée, pas un écart) ». Sonde corrigée (tableaux en `classeur-equipes` : classeur simple, sans déclaration de fichiers `.csv` absents). Test `tests/test_team_sheet_uncoded_period_p2_2450.py` (4 ; 3 échouent sans le correctif).
- [x] **P2-2444 CODAGE COURT D'UNE SEULE ÉQUIPE : RAPPORT STATISTIQUE, PAGE RÉSULTAT ET RAPPORT EXPORTÉ « LYON 1 – 0 BREST » SANS DIRE QUE BREST N'A AUCUNE ACTION CODÉE** (sonde 684 ; extrait < 20 actions : les chiffres de Brest restent 0 par choix, P1-245, mais ils ne sont pas mesurés — listes / bandeau : « score non mesuré ») **FAIT (passage 684)** : `analytics/events.py` → `S['equipes_sans_action']` (hors `equipes_non_codees`) ; `analytics/report.py` → `#equipeSansAction` sous le score ; `analysis_result_clean_v2.html` / `analysis_report_portable.html` → `#silentTeams` (équipes `silent_teams` hors `uncoded_teams`, si des tirs sont codés). Aucun chiffre changé. Test ajouté à `tests/test_silent_team_notice_p2_2443.py` (échoue sans le correctif).
- [x] **P2-2443 CODAGE D'UNE SEULE ÉQUIPE : BANDEAU « SCORE CODÉ 1 – 0 » ET « 0 / 0 » POUR L'ÉQUIPE SANS ACTION ; `report.json` SCORE À 0 (0 SUPPOSÉ)** (sonde 684 ; les listes disaient « score non mesuré », P1-318) **FAIT (passage 684)** : `_coded_stats_notice.html` → `data-silent-team` « (Brest : aucune action codée, score non mesuré) » et cellule « non mesuré (aucune action codée) » ; `coded_stats_json` → score et `shots_by_team` de cette équipe à `null`, `equipes_sans_action` (noms). Test `tests/test_silent_team_notice_p2_2443.py` (échoue sans le correctif).
- [x] **P2-2442 CODAGE PARTIEL : BANDEAU « STATISTIQUES CODÉES OU IMPORTÉES » (RAPPORT COACH, TACTIQUE, PAGE DU MATCH, INTELLIGENCE, SÉANCE VIDÉO, ESPACE D'ANALYSE) « SCORE CODÉ 1 – 0 » SANS RÉSERVE ; `report.json` MUET ; BIBLIOTHÈQUE DE MATCHS SANS « PARTIEL » NI « À VÉRIFIER »** (sonde 684) **FAIT (passage 684)** : `_coded_stats_notice.html` → `data-partial` « (partiel : périodes 2, 3, 4 sans aucune action codée — score et statistiques de ce qui est codé seulement) » ; `coded_stats_notice` (JSON du rapport) → `periodes_non_codees` (clé ajoutée seulement si non vide) ; `premium_analysis_library.html` → `data-score-doubt` / `data-partial`. Test `tests/test_partial_coded_notice_p2_2442.py` (3 ; 2 échouent sans le correctif).
- [x] **P2-2441 CODAGE PARTIEL (PÉRIODES SANS ACTION) : SCORE DONNÉ COMME UN RÉSULTAT DANS « VOS MATCHS », L'HISTORIQUE, « REPRENDRE UNE ANALYSE » ET « MON ÉQUIPE »** (sonde 684 ; seule la fiche équipe disait « partiel : périodes 2, 3, 4 non codées », P2-267) **FAIT (passage 684)** : `matches.html`, `analysis_history.html`, `dashboard.html`, `my_team.html` → `data-partial` (même texte que `team_detail.html`, champ `missing_periods` de `main._coded_scores`). Test `tests/test_partial_score_lists_p2_2441.py` (échoue sans le correctif) ; `test_history_coded_matches_p2_262` : chaîne attendue complétée de la mention (son codage n'a aucune action en P3 / P4 ; assertion plus stricte, rien d'affaibli).
- [x] **P2-2440 SCORE D'UNE FEUILLE INCOHÉRENTE SANS « À VÉRIFIER » DANS LE TABLEAU DES MATCHS DE LA FICHE ÉQUIPE, « MON ÉQUIPE » ET « REPRENDRE UNE ANALYSE » (TABLEAU DE BORD)** (sonde 684 ; « Vos matchs » et l'historique le disaient, P2-2423) **FAIT (passage 684)** : `team_detail.html`, `my_team.html`, `dashboard.html` → `data-score-doubt` « à vérifier » (même balisage que `matches.html`, champ `doubt` de `main._coded_scores`). Test `tests/test_score_doubt_lists_p2_2440.py` (échoue sans le correctif).
- [x] **P2-2430 CUMUL DE L'ÉQUIPE (`/teams/{id}`) : MATCH À FEUILLE PAR JOUEUSE INCOHÉRENTE (GARDIENNES DE GRANVILLE 5 ARRÊTS + 3 BUTS ENCAISSÉS, LILLE 1 BUT SUR 6 TIRS) SOMMÉ SANS RÉSERVE (BUTS, ARRÊTS)** (lacune 682) **FAIT (passage 683)** : `services/team_season_stats._box_doubtful_keys` — score de la feuille pas sûr (`_box_score_conceded_doubt`) → buts et réussite au tir de ce match hors total ; contrôle des gardiennes de l'équipe (`box_score.conceded_checks`) → arrêts hors total ; autres colonnes comptées ; `box_doubt` + `data-season-box-doubt` (« 1 match à feuille de totaux incohérente … hors total ; ses autres colonnes comptées »). Test `tests/test_season_box_doubt_p2_2430.py` (échoue sans le correctif).
- [x] **P2-2431 BILAN V / N / D DE LA FICHE ÉQUIPE : SCORE « À VÉRIFIER » (P2-2423) COMPTÉ COMME UNE VICTOIRE 2 – 1** **FAIT (passage 683)** : `main._team_record` → `doubt` (hors bilan), `data-record-doubt` « 1 match au score à vérifier (feuille de totaux incohérente) hors bilan ». `test_team_matches_record_p2_266` : dict attendu complété de `"doubt": 0` (clé ajoutée, rien d'affaibli).
- [x] **P2-2432 FICHE JOUEUSE : LIGNE D'UN MATCH À FEUILLE INCOHÉRENTE SANS RÉSERVE** **FAIT (passage 683)** : `services/player_coded_stats._sheet_doubt` (contrôles qui touchent l'équipe de la joueuse + doute sur le score) → `data-sheet-doubt` « Feuille de totaux incohérente, valeurs telles qu'importées, à vérifier : … ». Choix : la ligne reste comptée dans le total de la joueuse (sa ligne n'est pas prouvée fausse : la feuille l'est « quelque part ») — à revoir si l'utilisatrice préfère l'exclure.

- [~] **P3-2393 FEUILLES PAR JOUEUSE DE PÉRIODE PARTIELLES DÉCLARÉES (`periodes_fichiers` « Q1.csv=1 », « Q2.csv=2 ») REFUSÉES EN 400 (« P3, P4 manquante(s) »), ALORS QUE LES MÊMES FICHIERS SANS DÉCLARATION (PÉRIODE LUE DANS LE NOM) SONT GARDÉES EN ATTENTE (P1-1090 / P2-1105)** : harmoniser (garder en attente aussi quand la période est déclarée, mêmes avis), `match_stats_routes` (~l. 4250, `sum_periods` de `analytics/box_score.py`). Critère : même import, avec et sans déclaration → même résultat. **BLOQUÉ — DÉCISION HUMAINE (passage 680)** : implémenté (déclaration tenant lieu de période lue dans le nom → feuilles gardées en attente), mais `tests/test_box_score_periods_p2_516.py::test_declared_period_player_sheets_imported` exige explicitement le refus 400 « manquante » pour « p1.csv=1 », « p2.csv=2 » (choix P2-516 : rien n'est additionné, refus). Le test n'a pas été modifié ; correctif annulé. À trancher : garder le refus (et dire dans l'avis que sans déclaration les feuilles « Q1/Q2 » sont gardées en attente) ou adopter l'attente et mettre à jour ce test.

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
- [x] **P3-2192 DÉBUT DE P1 NON FILMÉ BORNÉ PAR UN PLANCHER LU (Q2 5:00) : EN-TÊTE DE LA PAGE STATISTIQUES « DÉBUT DE P1 NON FILMÉ (AU MOINS 3:28 DE JEU) » SANS « 6:30 SI LES PÉRIODES DURENT 8:00 (DURÉE DE 8:00 NON CONFIRMÉE) » QUAND LE RÉGLAGE PAR DÉFAUT EXISTE** (sonde 659 `sonde_deux_fichiers.py --duree 8:00 --q2-fige 20 --q2-start 300 --feuilles juste --tableaux ecart`) : rien de faux (borne basse juste, temps en tête mesuré depuis le début de la vidéo, dit). Piste : `analysis_diagnostics.video_start_in_period` (branche `period_floor`) + `analytics/report.py::_start_missing_txt` : ajouter la quantité sous l'hypothèse 8:00. Critère : test unitaire de l'en-tête. **FAIT (passage 659)** : `analysis_diagnostics` (branche `period_floor` de `video_start_in_period`, hors capture au curseur) : `missing_if_default_s` (8:00 − chrono − instant de la lecture) et `defaut_non_confirme` ; `report._start_missing_txt` : « début de P1 non filmé (au moins 3:24 de jeu, 6:28 si les périodes durent 8:00 : durée de période de 8:00 non confirmée) » (ou « non réglée »). Durée réglée : inchangé. Test `tests/test_floor_start_assumed_amount_p3_2192.py` (2).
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

### 2027-01-01 ~06:40–07:40 UTC (passage 691)
- Audit : CI de main verte ; passage 690 encore actif (commits à 06:14, marqué depuis 05:42) : numéros distincts (2510–2519) et thème distinct (parcours vidéo, pas les rappels d'import), marquage poussé avant le code ; rebase final sur son P2-2507 + journal (conflit de backlog seulement). Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Sonde 691 (parcours vidéo SANS fichier de stats) : vidéo seule avec bandeau (couverture partielle, 3 buts candidats), deux parties vidéo, vidéo sans bandeau, lien YouTube en 2 parties jamais capturé ; pages résultat / rapport / Statistiques / tableurs justes et prudents ; seul le sommaire 00_README.txt du dossier ZIP était muet.
- Items : **P2-2510** [x] (ZIP : couverture vidéo, lectures, candidats, dernier score relu) ; **P2-2511** [x] (ZIP : analyse en échec / en cours / pas faite) ; **P2-2512** [x] (ZIP : lien jamais capturé) ; **P3-2513** [x] (ZIP : analyse sans lecture du tableau).
- Tests : `tests/test_export_readme_video_state_p2_2510.py` (8 ; tous échouent sans le correctif, la section n'existant pas) ; ciblés verts (549 exports / snapshot ; 21 après rebase) ; CI GitHub `agent/p691`, `agent/p691b` (~25 min par exécution désormais, pas 2–3).
- Lacunes (non traitées) : README de 07_statistiques d'un match vidéo seul : score relu dit, couverture partielle non (dite dans 00_README désormais) ; tableurs de codage d'un match non codé = en-têtes seuls (voulu).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; sonder le dossier ZIP d'une capture YouTube en plusieurs parties (youtube_parts.csv, candidats entre parties).

### 2027-01-01 ~05:40–06:45 UTC (passage 690)
- Audit : CI de main verte (2268427) ; passage 689 terminé (journal poussé) ; passage 690 marqué et poussé avant le code (numéros 2500–2509). Remote remis sur `aquametric-Waterpolo` ; pip OK (réinstallé).
- Sondes 690 : (1) README du ZIP pour une feuille dont les contrôles internes échouent et pour un tableau d'équipes dont le score ≠ buts codés ; (2) ce que deviennent les listes du bandeau d'import (colonne score, ligne Total, points à vérifier, recouvrements, notes de la feuille, colonnes non lues, instants vidéo retirés) une fois la page rouverte : **toutes perdues** (dites une seule fois, session) — rapport exporté et README muets aussi.
- Items : **P2-2500** [x] (contrôles de la feuille dans le README) ; **P2-2501** [x] (score tableau d'équipes ≠ buts codés dans le README) ; **P1-2502** [x] (colonne score) ; **P1-2503** [x] (ligne Total) ; **P1-2504** [x] (points à vérifier + recouvrements) ; **P1-2505** [x] (notes / points de la feuille) ; **P2-2506** [x] (colonnes non lues) ; **P2-2507** [x] (instants vidéo retirés). Rappels liés au codage de l'import (révision) ou à la feuille enregistrée (empreinte `box_sha` ajoutée au journal d'import) : jamais affichés une fois le fichier remplacé ou le codage modifié.
- Tests : 7 nouveaux fichiers / 15 tests ; lots ciblés locaux verts (README/exports 249 ; tableaux 1 958 ; feuilles 2 323 ; import 569) ; CI GitHub `agent/p690` … `agent/p690h` (une branche par item, têtes poussées sur main une fois vertes). CI ~24 min par exécution : regrouper les items par branche au besoin.
- Lacunes (non traitées) : `archiveNotes` (notes de l'archive .zip) seulement sur la page d'import (informatif) ; journal d'import d'un match = DERNIER import seulement : un « Ajouter » efface les rappels de l'import précédent (hors lignes rejetées, P2-734) ; libellé « (équipe A en premier) » des écarts de colonne score non traduit en nom d'équipe.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; rappels « Ajouter » cumulés (lacune ci-dessus).

### 2027-01-01 ~04:40–06:00 UTC (passage 689)
- Audit : CI de main verte (dc759ca) ; passage 688 marqué EN COURS à 03:40 (dernier commit 03:47, > 50 min au départ) : numéros distincts pris (2490–2499), passage 689 marqué et poussé avant le code. **Le 688 tournait encore** (poussées à ~05:30) et a fait P2-2482 = même correctif que mon P2-2490 → ma version retirée au rebase (doublon noté), sa version gardée. Leçon : un passage « EN COURS » sans journal peut tourner jusqu'à ~1 h 50 ; ne pas reprendre un thème qu'il vient d'ouvrir (ici : README du ZIP). Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Sonde 689 : README de 07_statistiques du dossier ZIP relu pour un codage + tableau de score lu par la vidéo (2 captures), un codage + feuille par joueuse discordante, une feuille par joueuse + tableau d'équipes discordants.
- Items : **P2-2490** [x] (doublon de P2-2482, annulé) ; **P2-2491** [x] (écarts feuille / codage dits dans le README) ; **P2-2492** [x] (contrôles du chrono et des buts codés avec le tableau lu dits dans le README) ; **P2-2493** [x] (feuille par joueuse / tableau d'équipes discordants dits dans le README).
- Tests : 2 nouveaux fichiers (3 + 1 tests) ; ciblés verts (1 267 feuilles / README ; 334 exports / tableaux d'équipes) ; lot élargi local (box_score, exports, README, tableaux, dates) : 3 133 passés, 3 échecs environnementaux attendus (rapidocr) ; CI GitHub `agent/p689` (verte), `agent/p689c` (tête rebasée) avant la poussée.
- Lacunes (non traitées) : README du ZIP — contrôle des feuilles de période avec le tableau lu (P2-1565) et contrôles de la feuille (minutes, fautes, gardiennes) non repris ; à vérifier s'ils manquent.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; README du ZIP : autres contrôles de la feuille importée.

### 2027-01-01 ~03:40–04:50 UTC (passage 688)
- Audit : CI de main verte (0e8ac2a) ; aucun item EN COURS ; passage 688 marqué et poussé avant le code (numéros 2480–2489). Remote remis sur `aquametric-Waterpolo` ; pip OK. **Backlog archivé** (273 Ko → ~80 Ko) : items P0 faits au-delà des 25 plus récents et journaux avant le passage 680 → `AGENT_BACKLOG_ARCHIVE.md` (« Archivé au passage 688 »).
- Items : **P3-2480** [x] (date en nombre Excel d'une ligne de titre) ; **P3-2481** [x] (date d'une feuille de totaux / d'un tableau d'équipes importés seuls) ; **P2-2482** [x] (ZIP : écart codage / tableau de score relu dit) ; **P3-2483** [x] (mois en lettres) ; **P2-2484** [x] (lien « Renseigner le … comme date du match », page Modifier pré-remplie, à valider) ; **P1-2485** [x] (fichier d'une autre date que le match signalé).
- Tests : 6 nouveaux fichiers (3 + 2 + 2 + 2 + 2 + 2 tests) ; dans chaque fichier, au moins un test échoue sans son correctif (vérifié en rejouant le code d'avant ; les autres sont des non-régressions) ; ciblés verts (580 feuilles / tableaux / dates ; 285 exports ZIP ; 308 dates / règles ; 168 Modifier / avis d'import) ; suite complète locale : 8 355 passés, 33 sautés (rapidocr désélectionnés). 1re CI `agent/p688` rouge : fichiers source oubliés au commit (`git add` d'un chemin inexistant n'avait rien ajouté) → commit complété, CI verte, P3-2480/2481 poussés sur main. P2-2482 à P1-2485 + ce journal : poussés sur main seulement après une CI `agent/p688b` verte (si ce journal manque sur main, ils n'y sont pas). Le passage 689 a démarré (04:40) pendant l'attente de cette CI : ses numéros (2490–2499) sont distincts ; rebase sur son marquage sans conflit de code.
- Lacunes (non traitées) : date « October 12, 2024 » dans un CSV à virgules (la virgule coupe la case : non lue, jamais devinée) ; date d'un JSON numérique ou imbriquée plus profond que `match`.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; sondes des parcours vidéo (fichier, plusieurs parties, YouTube) hors fichiers de stats.

### 2027-01-01 ~02:40–03:35 UTC (passage 687)
- Audit : CI de main verte (a172147 ; têtes suivantes `[skip ci]`) ; aucun item EN COURS ; passage 687 marqué et poussé avant le code (numéros 2470–2479). Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Lacunes 686 traitées, puis sonde 687 : dossier ZIP (README de 07_statistiques) relu pour un codage partiel + tableau d'équipes par mi-temps, un codage court d'une seule équipe, une feuille par joueuse incohérente ; JSON à objet « match » (noms, date) et noms d'équipes différents (refus clair, juste).
- Items : **P3-2470** [x] (temps mort : plus attribué au bonnet codé) ; **P3-2471** [x] (date écrite dans le fichier — titre CSV, JSON, 1re feuille Excel — dite si le match n'a pas de date et qu'elle change les règles) ; **P3-2472** [x] (avis d'import coupé à la fin d'un mot) ; **P2-2473** [x] (ZIP : codage partiel dit, score final importé rappelé) ; **P2-2474** [x] (ZIP : 0 d'une équipe sans action dits non mesurés) ; **P1-2475** [x] (ZIP : feuille incohérente « à vérifier »).
- Tests : 4 nouveaux fichiers / tests ajoutés (2 + 4 + 2 + 3 + 1), les nouveaux échouent sans leur correctif ; ciblés verts (729 chronologie / temps morts ; 122 exports 07_statistiques ; 15 tableaux d'équipes / recodage) ; suite complète locale : 8 343 passés, 4 échecs environnementaux attendus (rapidocr) ; CI GitHub `agent/p687` (verte, poussée sur main), `agent/p687b`, `agent/p687c` avant chaque poussée.
- Lacunes (non traitées) : date stockée en nombre Excel (cellule date) non lue ; date d'une feuille de totaux importée seule (chemin à part) non lue.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; relire le dossier ZIP (README, CSV) pour les autres cas à réserve (score lu au tableau, tirs rejetés, parties vidéo).

### 2027-01-01 ~01:40–02:30 UTC (passage 686)
- Audit : CI de main verte (a172147) ; passage 685 marqué EN COURS depuis 00:45 mais encore actif (commits à 01:11, puis P2-2456 + journal pendant ce passage) : numéros distincts pris (2460–2469), passage 686 marqué et poussé avant le code ; rebase sur son travail sans conflit de code. Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Sonde 686 (parcours « un / plusieurs fichiers de stats » hors sondes existantes) : CSV d'événements anglais (« Shot - Goal »…), deux CSV par mi-temps avec noms et accents différents, classeur à onglets par équipe (noms, « Nous / Adversaire », « Domicile / Visiteurs »), JSON imbriqué, doublons « 7:40 » / « 07:40 » entre fichiers, lignes de titre + ligne « Total », feuille de totaux seule, fichier de 320 actions (pages < 0,4 s). Statistiques relues à la main : justes.
- Items : **P2-2460** [x] (rapport statistique complet téléchargeable seul) ; **P2-2461** [x] (onglets / fichiers « Domicile », « Home », « Blancs » → renvoi au réglage « Notre équipe », question posée) ; **P2-2462** [x] (ligne « Total » jamais proposée « Coder à la main ») ; **P3-2463** [x] (« meilleure buteuse … (4 buts sur les 4 de l'équipe) »).
- Tests : 3 nouveaux fichiers (4 + 3 + 1 tests ; chacun échoue sans son correctif, vérifié) ; `test_coverage_box_sheet_p1_348` : 4 chaînes à la nouvelle formulation ; ciblés verts (151 exports / portable / résultat ; 1 215 analytics + questions d'import ; 408 équipe / domicile ; 55 recodage ; 101 points clés) ; 1re CI `agent/p686` rouge : `openpyxl` absent en CI (test réécrit avec le classeur minimal, note d'environnement ajoutée) ; CI GitHub `agent/p686` sur la tête rebasée avant la poussée sur main.
- Lacunes (non traitées) : date écrite dans une ligne de titre ou dans l'objet `match` d'un JSON non lue (règles « actuelles supposées ») ; temps mort codé avec un bonnet affiché « Lille 9 » dans la chronologie (action d'équipe).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; sonde des parcours vidéo + fichiers de stats (formats non encore sondés).

### 2027-01-01 ~00:45–01:45 UTC (passage 685)
- Audit : CI de main verte (b223562) ; aucun item EN COURS ; passage 685 marqué et poussé avant le code (numéros 2450–2459). Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Sonde 685 : tableaux d'équipes (par période, par mi-temps, en classeur Excel) avec codage partiel, sur les 3 entrées (`sonde_deux_fichiers.py --chevauchement --chevauchement-variante joueur --xlsx classeur-equipes …`, `sonde_youtube_capture.py --parties 2 --lille-saut --xml --xlsx classeur-equipes …` et `--duree-lien --recapture courte-avant --xlsx fichiers --tableaux mt-ecart`, `sonde_un_fichier_pause.py --q3-codage --q1-coupe 40 …` et `--sans-bandeau --xlsx classeur --tableaux mt-ecart`, `sonde_deux_fichiers.py --doublon xml2 --chrono-droite --xlsx fichiers …`, `--sup-trou --feuilles q12 --tableaux mt-ecart`). Sondes corrigées : `--xlsx classeur-equipes --tableaux` envoyait des déclarations de fichiers `.csv` absents (400) et découpait le tableau d'équipes en onglets « Buts Q1 ».
- Items : **P2-2450** [x] (tableau d'une période non codée : plus « écart ») ; **P3-2451** [x] (score pris dans les deux fichiers : feuille par joueuse seule dite) ; **P2-2452** [x] (tableau au-dessus d'un codage partiel : l'écart peut venir des périodes non codées) ; **P2-2453** [x] (tableau par mi-temps : chaque mi-temps contrôlée) ; **P2-2454** [x] (mi-temps déclarée à moitié codée) ; **P2-2455** [x] (forme « 1re mi-temps ; … » contrôlée) ; **P2-2456** [x] (points à vérifier plus coupés à 400 caractères).
- Tests : `tests/test_team_sheet_uncoded_period_p2_2450.py` (12 tests, chacun des correctifs vérifié en échec sans lui) ; 4 fichiers existants avec chaînes attendues complétées (plus strictes) ; ciblés verts (1 829 tableaux / feuilles / mi-temps / box_score ; 1 015 avis d'import ; 1 436 en-têtes de score) ; CI GitHub par branche `agent/p685`, `agent/p685b`, `agent/p685c`, `agent/p685d` avant chaque poussée sur main ; le passage 686 a démarré (marque poussée à 01:40) avant la poussée de P2-2456 et de ce journal : rebase sans conflit de code.
- Lacunes : aucune nouvelle hors de ces items ; la coupe à 900 caractères reste une coupe au caractère (P2-2456, piste notée).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; relire les mêmes tableaux d'équipes dans le rapport exporté / `feuille_equipes.csv` (contrôles par mi-temps) ; P1-1411 / P1-644.

### 2026-12-31 ~23:40 – 2027-01-01 ~00:40 UTC (passage 684)
- Audit : CI de main verte (361c830 ; a53709f en cours au départ) ; aucun item EN COURS ; passage 684 marqué et poussé avant le code (numéros 2440–2449). Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Sonde 684 : mêmes matchs (feuille incohérente, codage partiel, codage d'une seule équipe) lus sur toutes les listes et toutes les pages GET d'un match → réserves présentes sur certaines surfaces seulement.
- Items : **P2-2440** [x] (score « à vérifier » : fiche équipe, Mon équipe, tableau de bord) ; **P2-2441** [x] (« partiel : périodes … non codées » : Vos matchs, historique, tableau de bord, Mon équipe) ; **P2-2442** [x] (codage partiel : bandeau des statistiques codées, `report.json`, bibliothèque) ; **P2-2443** [x] (équipe sans action : bandeau, `report.json` sans 0 supposé) ; **P2-2444** [x] (équipe sans action d'un extrait court : rapport statistique, page résultat, rapport exporté).
- Tests : 4 nouveaux fichiers (2 + 2 + 3 + 3 tests), chacun échoue sans son correctif (vérifié) ; `test_history_coded_matches_p2_262` : chaîne attendue complétée de la mention partielle (plus stricte) ; ciblés verts (158 équipe / tableau de bord ; 116 listes ; 199 + 303 bandeau / JSON / bibliothèque ; 1 180 analytics ; 680 rapports — seuls les 3 échecs environnementaux rapidocr) ; CI GitHub `agent/p684` (b223562 verte, poussé sur main en cours de passage).
- Lacunes : `/api/premium/matches/{id}/brief` relu pour ces cas : tout à `null`, rien de faux ; le rapport statistique garde les 0 d'une équipe sans action dans ses tableaux (extrait court, P1-245 voulu) — seule la réserve sous le score est ajoutée.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; relire `/api/matches/{id}/performance` pour les mêmes réserves ; P1-1411 / P1-644.

### 2026-12-31 ~22:40–23:20 UTC (passage 683)
- Audit : CI de main verte (b722359) ; aucun item EN COURS ; passage 683 marqué et poussé avant le code (numéros 2430–2439). Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Items : **P2-2430** [x] (cumul d'équipe : buts / arrêts d'une feuille incohérente hors total, dit) ; **P2-2431** [x] (bilan V / N / D : score à vérifier hors bilan) ; **P2-2432** [x] (fiche joueuse : ligne « à vérifier ») ; **P3-2433** [x] (API performance : `measured`) ; **P2-2434** [x] (cumul par joueuse de l'effectif : « (dont 1 à feuille incohérente, à vérifier) »).
- Tests : 2 nouveaux fichiers (4 + 2 tests) ; test P2-2430 échoue sans le correctif (vérifié) ; ciblés verts (247 équipe / cumuls / bilan ; 364 joueuses / effectif ; 107 performance) ; CI GitHub `agent/p683`.
- Lacunes : P3-2393 / P1-1092 / P2-1106 toujours en attente de décision humaine.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; nouvelle sonde des pages équipe / joueuse avec feuilles incohérentes multiples ; P1-1411 / P1-644.

### 2026-12-31 ~21:40–22:30 UTC (passage 682)
- Audit : CI de main verte (ffc5417 en cours au départ, verte) ; aucun item EN COURS ; passage 682 marqué et poussé avant le code (numéros 2420–2429). Remote remis sur `aquametric-Waterpolo` ; pip OK (réinstallé). Note : la suite complète locale (1 561 fichiers) prend bien plus de 3 min — vérification complète par la CI `agent/p682`, tests ciblés en local.
- Items : **sonde 682** (toutes les pages GET + export ZIP d'un match à feuille incohérente) ; **P1-2421** [x] (score de la feuille « à vérifier » : en-tête et « Évolution du score » Statistiques, page résultat, rapport exporté, bandeau page du match / rapport coach) ; **P3-2422** [x] (piste du contrôle buts encaissés selon le sens de l'écart) ; **P3-2420** [x] (JSON d'import avec les noms) ; **P2-2423** [x] (listes de matchs « à vérifier ») ; **P2-2424** [x] (comparatif : arrêts % à vérifier) ; **P2-2425** [x] (`report.json` `score_a_verifier`) ; **P3-2426** [x] (laboratoire de performance : « feuille de totaux importée »).
- Tests : 2 nouveaux fichiers (`test_box_score_conceded_doubt_p1_2421.py` 9 tests, `test_elite_box_only_label_p3_2426.py`) + 1 test ajouté ; chaque test de correctif échoue sans lui (vérifié pour P3-2420, P1-2421) ; ciblés verts (818 feuilles / box_score / rapports / partiels ; 212 résultats / exports / notices / cumuls ; 199 listes / historique ; 207 comparatifs ; 73 laboratoire) ; CI GitHub `agent/p682` (b722359 verte, poussé sur main en cours de passage ; tête vérifiée avant la poussée finale).
- Lacunes : `/api/matches/{id}/performance` `statboard` à 0 pour 0 événement vérifié (API ; l'interface dit déjà « non mesuré ») ; cumul de l'équipe / fiche joueuse : un match à feuille incohérente reste compté (score 2 – 1) sans réserve — à décider (P2, piste : `team_season_stats._box_only_matches` comme `partial_out`).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 / P3-2393 (humain) ; cumul de saison d'un match à feuille incohérente ; reste P1-1411 / P1-644.

### 2026-12-31 ~20:40–21:30 UTC (passage 681)
- Audit : CI de main verte (8b464ef) ; aucun item EN COURS ; passage 681 marqué et poussé avant le code (numéros 2410–2419). Remote remis sur `aquametric-Waterpolo` ; pip OK (réinstallé).
- Items : **sonde 681** ; **P2-2410** [x] (buts de chaque feuille de période reçue dans la page résultat et le rapport exporté) ; **P1-2411** [x] (réserves arrêts / buts encaissés incohérents dans le rapport exporté) ; **P3-2412** [x] (« Non lu » du tableau de mi-temps) ; **P1-2413** [x] (lignes « à vérifier » dans `feuille_equipes.csv`) ; **P3-2414** [x] (contrôles du tableau d'équipes avec les noms) ; **P2-2415** [x] (contrôles croisés d'équipe dans rapport et tableur) ; **P3-2416** [x] (en-tête de l'avis d'import).
- Tests : 4 nouveaux fichiers + 1 test ajouté (tous les nouveaux tests de correctif échouent sans lui) ; ciblés verts (~976 rapports / résultats / partiels ; 1 061 imports ; 782 exports ; 627 mi-temps ; 544 tableaux d'équipes ; seuls les 3 échecs environnementaux rapidocr attendus) ; CI GitHub `agent/p681` (9f2d6ba verte, poussé sur main en cours de passage ; tête vérifiée avant la poussée finale).
- Lacunes : `tableau_equipes.csv` sans ligne « à vérifier » (voulu : relu à l'identique au réimport, P2-509) ; réponse JSON d'import (`points_a_verifier_tableau`) encore écrite « équipe A / B » (API, non affichée).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 / P3-2393 (humain) ; autres surfaces partagées (README de l'export ZIP, rapport coach) à comparer avec les réserves de la page Statistiques ; reste P1-1411 / P1-644.

### 2026-12-31 ~19:40–20:30 UTC (passage 680)
- Audit : CI de main verte (8b464ef, en cours au départ puis verte) ; aucun item EN COURS ; passage 680 marqué et poussé avant le code (numéros 2400–2409). Remote remis sur `aquametric-Waterpolo` ; pip OK (réinstallé).
- Items : **sonde 680** (consommateurs de la feuille par joueuse partielle : tableur, export ZIP, comparatif) ; **P1-2400** [x] (% d'arrêts « arrêts / (arrêts + buts adverses) » plus mêlé aux buts du match entier ; portée dite dans `feuille_equipes.csv`, `feuille_totaux_equipes.csv` et le README de l'export) ; **P3-2393** [~] implémenté puis annulé : contredit `test_box_score_periods_p2_516.py::test_declared_period_player_sheets_imported` (refus 400 voulu par P2-516) → décision humaine. Sondes sans défaut : `sonde_youtube_capture.py --feuilles q12 --tableaux mt-ecart --duree 8` ; `sonde_un_fichier_pause.py --feuilles q12 --tableaux ecart --q3-codage --tm-vide 12 --tm-exclusion --duree 8`.
- Tests : `tests/test_partial_sheet_exports_p1_2400.py` (2, échouent sans le correctif) ; ciblés verts (1 790 feuilles / exports / box_score / partiels + 378 périodes / attente ; seuls les 3 échecs environnementaux rapidocr attendus) ; CI GitHub `agent/p680` avant la poussée sur main.
- Lacunes : libellé « Non lu : totaux du match = somme des deux mi-temps ; score par quart inconnu » (tableau d'équipes de mi-temps, page Statistiques / README / rapport portable) mêle une note de méthode à ce qui n'est pas lu (P3, non noté comme item : ergonomie).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 / P3-2393 (humain) ; autres scénarios de sonde (classeurs avec colonnes arrêts / buts encaissés partiels, rapport portable d'un match à feuille partielle) ; reste P1-1411 / P1-644.
