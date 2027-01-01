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

> **Archivage (passages 433, 461, 483, 504, 520, 548, 569, 590, 609, 637, 688 et 707)** : passage 707 : items P0 faits au-delà des 25 plus récents et journaux avant le passage 700 ; passage 688 : items P0 faits au-delà des 25 plus récents et journaux avant le passage 680 ; items P0 faits des passages 595–625 et journaux avant le passage 629 (passage 637) ; items P0 faits des passages 579–595 et journaux avant le passage 602 (passage 609) ; les items terminés jusqu’à P2-1439 (passage 548) et les plus anciens items P0 faits (passage 569), les journaux avant le passage 582, les items P0 faits des passages 565–578 (passage 590), P2-1213 / P1-975 (journaux jusqu'au passage 511) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [ ] **PASSAGE 708 EN COURS 2027-01-01 23:42 UTC** (numéros 2680–2689 réservés ; sondes puis correctifs ; le 707 semblait encore actif : items distincts).
- [x] **P3-2675 CONTRÔLE PAR PÉRIODE : « P3 : LILLE 0 BUT AU TABLEAU D'ÉQUIPES DE P3, 1 CODÉ (LE TABLEAU DE SCORE LU PAR LA VIDÉO MONTRE UN DE CES BUTS CODÉS EN P3 …) » POUR UN SEUL BUT CODÉ** (sonde 707 `sonde_deux_fichiers.py --trois --dater-fin --q2-fige 15 --feuilles mt-juste --tableaux ecart --xlsx classeur-equipes --duree 7:00`) **FAIT (passage 707)** : `analytics/box_score._coded_goals_on_board` → « montre ce but codé en P3 (…) » quand l'équipe n'a qu'un but codé dans la période ; « un de ces buts codés » gardé sinon. `tests/test_period_gap_board_shows_goal_p3_2301.py` : attente mise à la nouvelle formulation (même contrôle) + 1 test (plusieurs buts codés : inchangé).
- [x] **P2-2674 CONTRÔLE DE LA FEUILLE PAR JOUEUSE AVEC LE TABLEAU DE SCORE LU (PAGE STATISTIQUES) : « BUTS DE LA FEUILLE DE MT1 : 3–1, ALORS QUE LE TABLEAU AFFICHAIT 2–1 … À VÉRIFIER (BUT MARQUÉ À LA FIN DE P2 APRÈS LA DERNIÈRE LECTURE, FEUILLE OU LECTURE DU TABLEAU) » SANS DIRE QUE LE TABLEAU D'ÉQUIPES IMPORTÉ (P1 1–0 + P2 1–1) COMPTE EXACTEMENT LE SCORE LU JUSQU'À LA FIN DE P2** (sonde 707 `sonde_deux_fichiers.py --duree 7:00 --lille-goal-unfilmed --code-lille 6:40 --sans-chrono --feuilles mt-ecart --tableaux juste --xlsx classeur --sans-colonne-equipe`) **FAIT (passage 707)** : `analytics/app_bridge._sheet_periods_at_video_end` (enveloppe de `_sheet_periods_core`) lit `sheet_period_goals['other']` (joint par `match_stats_routes._with_other_goals` : tableau d'équipes quand la feuille est contrôlée, feuille complète seulement) → « Le tableau d'équipes de P1 à P2 compte 2–1, comme le tableau de score lu : la feuille est plutôt à vérifier. » — seulement si l'autre fichier couvre la même fin de période et que les côtés du bandeau sont prouvés (ou score symétrique). `tests/test_stats_box_check_team_sheet_score_p3_1800.py` : l'attente sur l'argument passé ignore la nouvelle clé « other » et vérifie en plus son contenu (même contrôle). Test `tests/test_sheet_vs_board_other_file_p2_2674.py` (2).
- [x] **P2-2673 MÊME BUT REJETÉ DEUX FOIS DANS UN IMPORT (« CODAGE EXISTANT, LIGNE 3 » ET « MATCH.XML, LIGNE 3 » DU FICHIER RÉIMPORTÉ) : « DONT 3 BUTS (GRANVILLE 1, LILLE 2) », DEUX LIENS « CODER À LA MAIN : P2 7:20 LILLE #9 TIR BUT » POUR UN SEUL BUT DE LILLE** (sonde 707 `sonde_un_fichier_pause.py --pause 60 --pause-board blank --q3-codage --reimport-after-parts --feuilles q12 --tableaux mt-juste --xlsx fichiers --duree 7`) **FAIT (passage 707)** : `analytics/app_bridge.same_rejected_action` (mêmes période, chrono, équipe, bonnet, type, issue, situation venant d'une AUTRE source — fichier ou codage existant) appliqué à `rejected_shots` et aux lignes à recoder (`match_stats_routes`, import) → « Dont 2 buts (Granville 1, Lille 1) », un lien par action ; le contrôle par période (P2-2670) nomme alors le but rejeté. Deux lignes identiques d'un même fichier : comptées (doublon du fichier). Nombre de lignes rejetées (3) inchangé. Test `tests/test_same_rejected_action_p2_2673.py` (2). Reste : dire « 1 action rejetée dans deux sources, comptée une fois » à côté de « 3 lignes rejetées ».
- [x] **P2-2672 CONTRÔLE PAR PÉRIODE DES FEUILLES / DU TABLEAU D'ÉQUIPES : « P1 : GRANVILLE 1 BUT SUR LA FEUILLE DE P1, 2 CODÉS » SANS RAPPELER QUE CES 2 BUTS SONT CODÉS AU MÊME INSTANT (DOUBLON PROBABLE, DEUX FICHIERS QUI SE RECOUVRENT)** (sonde 707 `sonde_deux_fichiers.py --doublon xml2 --chevauchement --chevauchement-variante joueur --feuilles juste --tableaux ecart --duree 8:00` ; dit seulement dans les contrôles de cohérence et le contrôle du score, P3-2064) **FAIT (passage 707)** : `analytics/box_score._duplicate_goals_in_period` → « — dont 2 buts codés au même instant (P1 1:45) : doublon probable, qui explique cet écart » (sans « qui explique » si l'écart est plus grand). Rien n'est retiré. Test `tests/test_period_check_duplicate_goal_p2_2672.py` (2).
- [x] **P2-2671 VIDÉO ARRÊTÉE À LA FIN DE LA DERNIÈRE PÉRIODE CODÉE (DERNIER CHRONO LU « P1 0:00 ») : EN-TÊTE DE LA PAGE STATISTIQUES MUET SUR « P2, P3, P4 NON FILMÉES » (LA PAGE RÉSULTAT LE DIT), ET CONTRÔLE DU TABLEAU D'ÉQUIPES / DE LA FEUILLE DE MT1 (P1–P2) « 2 BUTS, 1 CODÉ » SANS DIRE QUE P2 N'EST PAS FILMÉE** (sonde 707 `sonde_youtube_capture.py --debut 30 --lille-saut --xml --xml-decalage 2 --feuilles mt-ecart --tableaux mt-ecart --sans-colonne-equipe --duree 7` ; P2-1468 / P3-1831 ne traitaient qu'un arrêt en cours de période) **FAIT (passage 707)** : `analytics/cli.filmed_end_at_period_end` → `S['fin_video_fin_periode']` ; `report` `#finVideoFinPeriode` « Vidéo arrêtée à la fin de P1 (dernière lecture du tableau : P1 0:00) : P2, P3, P4 non filmées ; score et statistiques des seuls moments filmés (…) » (« du dernier lien du match » pour plusieurs liens ; captures du lien en attente : « Captures arrêtées à la fin de P1 … : P2, P3, P4 pas encore mesurées (partie 2 du lien pas encore capturée) ») ; `box_score._coded_period_end_unfilmed` (mi-temps seulement) → « ; P2 non filmée (vidéo arrêtée à la fin de P1) : des buts de P2 peuvent manquer au codage » (pas si l'équipe est déjà lue à son total, ni captures en attente). Test `tests/test_video_end_at_period_end_p2_2671.py` (4).
- [x] **P2-2670 CONTRÔLE PAR PÉRIODE DU TABLEAU D'ÉQUIPES ET DES FEUILLES PAR JOUEUSE : « P2 : LILLE 1 BUT AU TABLEAU D'ÉQUIPES DE P2, 0 CODÉ » SANS DIRE QUE LE BUT DE LILLE CODÉ « P2 7:20 », REJETÉ À L'IMPORT (CHRONO INVALIDE, PÉRIODES DE 7:00), EXPLIQUE L'ÉCART** (sonde 707 `sonde_un_fichier_pause.py --pause 45 --sans-bandeau --tm-decalage 3 --q3-codage --feuilles q3 --tableaux ecart --xlsx classeur-equipes --duree 7` ; l'en-tête le disait) **FAIT (passage 707)** : `analytics/box_score._rejected_goals_in_period` ← `period_goal_checks(…, rejected=)` alimenté par `match_stats_routes._rejected_goal_rows` (tableau d'équipes `_team_sheet_section`, feuilles `_box_score_html`) → « — le but de Lille codé P2 7:20, rejeté au dernier import (chrono invalide (période de 7:00) ; non compté), explique cet écart (corriger la cause du rejet, ou le recoder) » ; « en explique 1 sur 2 » si l'écart est plus grand ; plus de buts rejetés que l'écart, autre période / équipe : inchangé. Mi-temps gérées ; période sans aucune action codée (son seul but rejeté) : même avis. Test `tests/test_period_check_rejected_goal_p2_2670.py` (4).

- [x] **P3-2663 POINTS À VÉRIFIER DES FICHIERS IMPORTÉS (PAGE STATISTIQUES) : « MATCH.XML : INSTANT VIDÉO = DÉBUT DE CHAQUE CLIP … » ÉCRIT DEUX FOIS MOT POUR MOT** (sonde 706 `sonde_un_fichier_pause.py --pause 20 --reimport-after-parts --q3-codage --q3-oubli --tm-exclusion --sans-colonne-equipe --xlsx classeur --feuilles q3 --tableaux mt-juste --duree 7` : même XML importé puis réimporté, puis feuilles et tableaux ajoutés) **FAIT (passage 706)** : `match_stats_routes._unique_checks` (même avis, préfixe « import précédent (date) : » mis à part, gardé une fois, le plus récent d'abord) appliqué à `_carry_previous_checks` (video_checks, ignored_columns) et à `_last_import_file_checks` (points, recouvrements). Compteurs (`conflict_count`) inchangés. Test `tests/test_unique_carried_checks_p3_2663.py` (3).
- [x] **P3-2662 DÉROULÉ DU SCORE (PAGE STATISTIQUES) : « DÉBUT DE P2 PEUT-ÊTRE NON FILMÉ (… : 0:30 DE JEU SI LES PÉRIODES DURENT 8:00) » ALORS QUE L'EN-TÊTE DIT « AU MOINS 0:30 …, 2:00 SI CE FICHIER MONTRE UNE PÉRIODE D'AVANT » (FICHIER SANS LECTURE, P1-2312)** (sonde 706) **FAIT (passage 706)** : `analytics/report._unread_alt` → « au moins 0:30 de jeu si les périodes durent 8:00, 2:00 si le fichier 1 montre une période d'avant » (variante `q1` : « ne montre pas de jeu de P2 »). Sans fichier non lu ou début sûrement absent : inchangé. Test dans `tests/test_unread_file_coded_period_p2_2661.py`.
- [x] **P2-2661 DEUX FICHIERS, LE 1ER SANS BANDEAU OÙ P1 EST CODÉE (TIMELINE), PREMIÈRE LECTURE EN P2 5:47 : PAGE STATISTIQUES MUETTE SUR LE DÉBUT ET « TEMPS DE JEU EN TÊTE … (SUR 11:30 DE JEU FILMÉ …) » — P1 NON CONTRÔLÉE PAR LE TABLEAU, DÉBUT DE P2 PEUT-ÊTRE ABSENT** (sonde 706 `sonde_deux_fichiers.py --q1-sans-bandeau --bandeau-bas --feuilles mt-juste --tableaux mt-ecart --xlsx fichiers --duree 8:00` ; aussi `--trois --q1-sans-bandeau`) **FAIT (passage 706)** : `analytics/cli.generate_report` garde `debut_video_suppose` aussi quand sa période suit la première période codée ET que des fichiers d'avant n'ont aucune lecture (`unread_files`) → en-tête `#debutVideoSuppose` de P1-2312 (« Tableau lu à partir de P2 5:47 … les actions codées dans ce fichier ne sont pas contrôlées par le tableau … ») et déroulé « sur 11:30 de jeu : début de P2 peut-être non filmé … ». La page résultat le disait déjà. Test `tests/test_unread_file_coded_period_p2_2661.py` (échoue sans le correctif).
- [x] **P3-2660 PAGE RÉSULTAT, BLOC « STATISTIQUES COMPLÈTES DU MATCH » : « (P1 0:00 PUIS P2 5:56 …) » PUIS, JUSTE APRÈS, « (DÉBUT DE Q2 → Q2 5:56 …) »** (sonde 706 `sonde_deux_fichiers.py --sup-trou --entetes-autres --feuilles q12 --tableaux ecart --xlsx classeur-equipes --dater-fin --duree 7:00`) **FAIT (passage 706)** : `analysis_result_clean_v2` applique `match_stats_routes._p_periods` (P3-2613) au message de `#scoreCheck` (bloc qui dit « périodes P1, P2 ») ; texte entre « » intact ; section « Analyse vidéo automatique » (libellés Q du diagnostic) inchangée. Test `tests/test_result_score_check_p_periods_p3_2660.py`.
- [x] **P3-2653 PREUVES DU TABLEAU (PAGE RÉSULTAT, RAPPORT EXPORTÉ) D'UN MATCH YOUTUBE EN PLUSIEURS LIENS : LISTE TITRÉE « MORCEAUX DU MATCH ABSENTS DE LA VIDÉO » SOUS UN DIAGNOSTIC QUI DIT « ABSENT DES VIDÉOS DU MATCH » (P2-2543)** (sonde 705 `sonde_youtube_capture.py --parties 2 --lille-saut --sans-colonne-equipe --xlsx fichiers --feuilles mt-juste --tableaux juste --xml --duree 7`) **FAIT (passage 705)** : `analysis_scoreboard_evidence.html` → « … absents des vidéos du match » quand `snapshot.youtube_capture_parts.parts` a plus d'une partie. Test `tests/test_unfilmed_gaps_heading_links_p3_2653.py` (2).
- [x] **P3-2652 CONTRÔLE DU SCORE AVEC LE TABLEAU (PAGE STATISTIQUES, PAGE RÉSULTAT, RAPPORTS) : « (P2 4:30 → FIN DE P2 …, SCORE LU 2–1 AVANT, 3–1 APRÈS; DÉBUT DE P2 … → P2 5:58, SCORE LU 1–0 AVANT, 1–1 APRÈS) » — MORCEAUX HORS DE L'ORDRE DU MATCH, « ; » COLLÉ** (sonde 705 `sonde_deux_fichiers.py --trois --lille-goal-unfilmed --feuilles mt-ecart --tableaux juste --sans-colonne-equipe --xlsx classeur --duree 8:00`) **FAIT (passage 705)** : `analytics/app_bridge.unfilmed_goal_pieces` trie les morceaux par période puis chrono (début de période d'abord) ; `_unfilmed_goals_check` sépare par « ; ». Test `tests/test_unfilmed_pieces_order_p3_2652.py` (2).
- [x] **P3-2651 INTERPRÉTEUR (`/matches/{id}/autonomy`) D'UN MATCH YOUTUBE EN 2 LIENS : CHAQUE LIMITE COMMUNE AUX CAPTURES RÉPÉTÉE « PARTIE 1 : … » PUIS « PARTIE 2 : … » (7 FOIS DEUX)** (sonde 705) **FAIT (passage 705)** : `main.autonomy_page` → `_automatic_limits(agg, {}, keep_overlap=True)` (regroupement de la page résultat, P3-2230 : sans préfixe si toutes les parties l'ont, sinon « Parties 1, 3 : … » ; recouvrement mesuré gardé). Test `test_limites_identiques_regroupees_p3_2651`.
- [x] **P2-2650 INTERPRÉTEUR, RAPPORT COACH ET `report.json` D'UN MATCH YOUTUBE EN 2 LIENS : « PÉRIODES OBSERVÉES 1 » AU-DESSUS DE « Q1 00:00 → 01:29 · Q2 01:30 → 02:59 », « ACTIONS CANDIDATES 1 » POUR 3 CANDIDATS LISTÉS, `duration_minutes` 1.5 POUR 3:00 DE VIDÉOS — COMPTEURS DE LA DERNIÈRE CAPTURE** (sonde 705 `sonde_youtube_capture.py --parties 2 --recapture courte-avant --recapture-partie 2 --feuilles q12 --tableaux mt-ecart --sans-colonne-equipe --xlsx classeur --xml --duree 8` ; P1-2525 ne recomptait que buts candidats et lectures) **FAIT (passage 705)** : `services/reporting._aggregate_summary_counts` (appelé par `report_auto_inputs`) : périodes distinctes et candidats de l'agrégat ; durées, échantillons, coups de sifflet et lectures écartées additionnés sur les parties capturées (une partie sans la mesure : clé retirée, jamais de somme incomplète) ; `source_time_offset_seconds` retiré ; `source_time_scale` gardé seulement si commun. Test `tests/test_aggregate_summary_counts_p2_2650.py` (3 ; échouent sans le correctif).
- [x] **P3-2641 RAPPORT TÉLÉCHARGÉ (« TÉLÉCHARGER LE RAPPORT (HTML) », 01_REPORT/REPORT.HTML DU ZIP) : PARTIES EN DOUBLE (P1-2632 COPIE RÉENCODÉE, P1-2640 COPIE RECOUPÉE / CHEVAUCHEMENT) TUES — SEULES LA PAGE RÉSULTAT ET 00_README LES DISAIENT** **FAIT (passage 704)** : `portable_report_context` → `video_near_duplicates`, `video_overlapping_parts` ; `analysis_report_portable.html` : `#nearDuplicateParts`, `#overlappingParts` sous la table des fichiers. Tests ajoutés à `tests/test_overlapping_parts_p1_2640.py`.
- [x] **P1-2640 COPIE RECOUPÉE D'UNE PARTIE VIDÉO (« Q1 FIN.MP4 » = 2ᵉ MOITIÉ DE « Q1.MP4 », RÉENCODÉE) OU DEUX FICHIERS QUI SE CHEVAUCHENT, SANS TABLEAU DE SCORE LISIBLE : ASSEMBLÉS SANS UN MOT (DURÉES DIFFÉRENTES : REPÈRE P1-2632 AVEUGLE) ; ET PLAN LARGE RÉALISTE (PETITES JOUEUSES, CHANGEMENT < 1 NIVEAU DE GRIS) ÉCARTÉ COMME « PLAN FIGÉ »** (lacune 703) **FAIT (passage 704)** : `services/video_parts.overlapping_parts` (vignettes 32×18 de toute la vidéo assemblée à 8 images/s par ffmpeg, luminosité moyenne retirée ; chaque paire de parties ≥ 10 s : meilleur placement relatif avec ≥ 10 s communes, 16 instants ; signalé si écart ≤ 3, ≤ 40 % de l'écart médian des autres placements et ≤ 60 % du changement au fil du passage ; changement ou écart médian < 0,5 = plan figé, jamais signalé ; paires déjà signalées par P1-2632 non répétées ; vidéo > 3 h ou illisible : rien ; vignettes gardées en uint8 ; ~2 min de décodage pour 32 min de 1080p sur 2 cœurs, en tâche de fond à l’assemblage) → `overlapping_parts` du manifeste (`start` dans chaque partie, `seconds`) ; `overlap_sentence` : page résultat `#overlappingParts` et 00_README du ZIP « À vérifier : parties 1 (« Q1.mp4 ») et 2 (« Q1 fin.mp4 ») : images presque identiques sur 0:20 — de 0:20 de la partie 1 et de 0:00 de la partie 2 — … Rien n'est retiré automatiquement ». Mesuré (plan large synthétique) : copie réduite 640×360 CRF 38 0,34 de l'écart médian / 0,50 du changement ; autre partie 0,95 / 1,04 ; chevauchement de 15 s trouvé (45,0 s → 15,0 s). Jamais un refus. Test `tests/test_overlapping_parts_p1_2640.py` (4). Choix : page Statistiques non touchée (son contrôle n'existe qu'avec un tableau lu, qui repère déjà le passage filmé deux fois, P1-1534). Paire dont le recouvrement est déjà mesuré au chrono du tableau (`diagnostics.uploaded_overlaps`, P2-1470, plus précis) : avis non répété (`overlap_sentences`). Vérifié sur la sonde `sonde_deux_fichiers.py --chevauchement` : vidéos synthétiques quasi fixes (fond uni + bandeau) → jugées plan figé, rien de plus ; seul l'avis du tableau.
- [x] **P1-2632 MÊME PARTIE VIDÉO IMPORTÉE DEUX FOIS MAIS RÉENCODÉE (« Q1.MP4 » + « Q1 COPIE.MP4 ») SANS TABLEAU DE SCORE LISIBLE : ASSEMBLÉE SANS UN MOT — LA VIDÉO MONTRAIT CE PASSAGE DEUX FOIS** (sonde 703 `sonde_deux_fichiers.py --sans-xml --doublon video-reenc --feuilles mt-juste --tableaux mt-ecart --q1-sans-bandeau --duree 8:00` ; empreinte exacte P1-295 et lectures du tableau P1-1534 ne le voient pas) **FAIT (passage 703)** : `services/video_parts.near_duplicate_parts` (paires de parties de même durée ± 0,5 s ; 12 vignettes 32×18 aux mêmes instants de chaque partie dans la vidéo assemblée ; signalé si l'écart entre parties ≤ 3 niveaux de gris et ≤ 20 % du changement au fil de la partie ; plan figé (changement < 1) jamais signalé) → `near_duplicates` du manifeste (assemblage, ajout, insertion) ; page résultat `#nearDuplicateParts` « À vérifier : parties 1 (« Q1.mp4 ») et 2 (« Q1 copie.mp4 ») de même durée, aux images presque identiques … Rien n'est retiré automatiquement ». Jamais un refus. Mesuré : copie réencodée 0,06 contre 12,9 pour une autre partie (changement 13,2). Test `tests/test_near_duplicate_parts_p1_2632.py` (3). 00_README du ZIP : même avis (« À VÉRIFIER : parties 1 … »). Suite possible : page Statistiques.
- [x] **P2-2631 PLAN FIGÉ DONT L'IMAGE CHANGE D'UN COUP (BANDEAU RETIRÉ PENDANT UNE PAUSE) : LIMITE « AUCUN MOUVEMENT MESURABLE … NI AUCUN MOMENT D'ACTION N'EST PROPOSÉ » À CÔTÉ DE DEUX « ACTION NON CLASSÉE CANDIDATE — FORTE ACTIVITÉ VISUELLE DÉTECTÉE »** (sonde 703 `sonde_un_fichier_pause.py --pause-board blank --tm-exclusion --feuilles mt-ecart --tableaux ecart --xlsx classeur --sans-colonne-equipe`) **FAIT (passage 703)** : `services/vision_baseline.scan_local_video` : `still_video_candidate` → `interesting_moments` vides (même règle que les fenêtres, P1-531). Galerie (`deep_analysis_sequences`, pics par échantillon) laissée : `test_vision_peak_motion_p1_531::test_moving_samples_still_give_peaks` veut des pics pour des échantillons mobiles même étiquetés plan figé (choix gardé). Test `tests/test_still_video_jump_no_moment_p2_2631.py`.
- [x] **P3-2630 EN-TÊTE « SCORE FINAL 3 – 1 (FEUILLE PAR JOUEUSE IMPORTÉE ; À VÉRIFIER : TABLEAU D'ÉQUIPES DIFFÉRENT DU TABLEAU DE SCORE LU …) » QUAND LE TABLEAU D'ÉQUIPES DU MATCH DIT AUSSI 3 – 1 : SOURCE CONFIRMANTE TUE** (même sonde) **FAIT (passage 703)** : `match_stats_routes._imported_final_score` → « (feuille par joueuse importée et tableau d'équipes importé, même score ; … ) » (page Statistiques, page résultat, rapport exporté). Test `tests/test_final_score_team_sheet_agrees_p3_2630.py` (2).
- [x] **P3-2623 RAPPORT STATISTIQUE (DÉFINITIONS) : « PÉRIODES DE 8 MIN. » SANS RÉSERVE QUAND LA DURÉE N'EST PAS RÉGLÉE (OU 8:00 PAR DÉFAUT NON CONFIRMÉ PAR LE TABLEAU LU), ALORS QUE LE RESTE DE LA PAGE DIT « DURÉE DE PÉRIODE DE 8:00 NON CONFIRMÉE »** (sonde 702 `sonde_un_fichier_pause.py --tm-texte --sans-chrono --feuilles juste --tableaux mt-juste`) **FAIT (passage 702)** : `analytics/report.periods_note(…, assumed=)` ← `meta['duree_periode_reglee'] is False` (`match_stats_routes._period_length_set`, P2-1522 / P2-2190) → « Périodes de 8 min (durée supposée : non réglée pour ce match, ou réglage par défaut non confirmé par le tableau lu — la régler dans « Coder le match » si elle diffère). ». Sans l'information (CLI, autres appelants) ou durée réglée : inchangé. Test `tests/test_period_note_assumed_p3_2623.py` (2).
- [x] **P3-2622 DIAGNOSTIC D'UNE CAPTURE OUVERTE À UN CURSEUR COURT (PAGE RÉSULTAT, RAPPORT EXPORTÉ) : « CES 0:20 DE VIDÉO AVANT LE CURSEUR CONTIENNENT AU PLUS 0:20 DE JEU : AU MOINS 1:10, 6:10 SI LES PÉRIODES DURENT 8:00 DE CE DÉBUT DE Q1 NE SONT PAS DANS LA PARTIE 1 DU LIEN » — PHRASE MAL CONSTRUITE** (sonde 702 `sonde_youtube_capture.py --parties 2 --debut 20 --duree-lien --xml --feuilles q12 --xlsx classeur`) **FAIT (passage 702)** : `services/analysis_diagnostics` (P3-2100) → « au moins 1:10 (6:10 si les périodes durent 8:00) de ce début de Q1 », « 3:50 (si les périodes durent 8:00) de ce début de Q1 ». `tests/test_short_cursor_start_outside_link_p3_2100.py` : attente mise à la nouvelle formulation (mêmes nombres) + 1 test (durée supposée sans borne sûre).
- [x] **P3-2621 POINTS CLÉS D'UNE FEUILLE DE TOTAUX : « MEILLEURE BUTEUSE LILLE : #9 (1 BUT SUR LES 1 DE L'ÉQUIPE) »** (sonde 702 `sonde_un_fichier_pause.py --tm-texte --sans-chrono --feuilles juste --tableaux mt-juste`) **FAIT (passage 702)** : `analytics/box_score.key_points` → « (le seul but de l'équipe) » quand l'équipe n'a qu'un but ; autres cas inchangés (P3-2463). Test `tests/test_key_points_single_goal_p3_2621.py`.
- [x] **P3-2620 CONTRÔLE D'UNE FEUILLE / D'UN TABLEAU D'ÉQUIPES DE PÉRIODE QUI COMPTE MOINS DE BUTS QUE LE CODAGE : « LE TABLEAU DE SCORE LU PAR LA VIDÉO MONTRE UN DE CES BUTS CODÉS EN P1 (…) » ALORS QU'IL EN MONTRE DEUX (P1 ET P2 D'UNE MÊME MI-TEMPS)** (sonde 702 `sonde_deux_fichiers.py --dater --sup-trou --feuilles mt-juste --tableaux juste --duree 8:00`) **FAIT (passage 702)** : `analytics/box_score._coded_goals_on_board` compte tous les buts codés de la période vus au tableau → « montre 2 de ces 3 buts codés : en P1 (0–0 → 1–0 entre …), en P2 (2–1 → 3–1 entre …) » (« ces 2 buts codés » s'ils le sont tous) ; un seul : inchangé. Test `tests/test_board_shows_several_goals_p3_2620.py` (2).
- [x] **P3-2613 PAGE STATISTIQUES : CONTRÔLE AVEC LE TABLEAU « MORCEAU ABSENT DE LA VIDÉO (Q2 4:30 → FIN DE Q2 (ET DÉBUT DE Q3 …) …) », « DERNIER CHRONO LU : Q3 0:10 » AU MILIEU D'UNE PAGE QUI DIT PARTOUT « P2 »** (sonde 701 `sonde_deux_fichiers.py --trois --duree 8:00 --feuilles q12 --tableaux mt-ecart --xlsx fichiers`) **FAIT (passage 701)** : `match_stats_routes._p_periods` (Q→P hors texte entre « », comme P2-2583) appliqué au message de `#scoreBoardCheck` (page, rapport exporté). Page résultat (libellés Q du diagnostic) : inchangée. Test `tests/test_stats_score_check_p_periods_p3_2613.py` ; `test_sheet_check_video_end_p2_1615::test_de_bout_en_bout_page_statistiques` : « Q3 0:10 » → « P3 0:10 » (même exactitude). 953 tests page Statistiques verts.
- [x] **P3-2611 POINTS CLÉS « GRANVILLE OBTIENT 1 OCCASION DE SUPÉRIORITÉ ; BUTS EN SUPÉRIORITÉ NON MESURÉS » PUIS « EXCLUSIONS ADVERSES SUIVIES D'UN BUT DANS LES 18 S : GRANVILLE 1/1 » — SE LISAIT COMME UNE CONTRADICTION** (lacune 700) **FAIT (passage 701)** : `analytics/report.insights` (branche `sup_buts_inconnus`, tirs codés) → « … non mesurés (aucun tir ni possession codé « superiorite »). D'après les chronos, 1/1 exclusion adverse suivie d'un but de Granville dans les 18 s — sans preuve que le surnombre durait encore. » Ligne des exclusions suivies d'un but gardée. Test `tests/test_key_points_sup_after_exclusion_p3_2611.py` (2) ; 1 037 tests rapports verts.
- [x] **P3-2612 CONTRÔLE DU SCORE AVEC LE TABLEAU D'UN MATCH YOUTUBE EN PLUSIEURS LIENS COMMENCÉ EN COURS DE MATCH : « CORRESPOND AUX BUTS MARQUÉS PENDANT LA VIDÉO … (0,0 S : VIDÉO COMMENCÉE EN COURS DE MATCH) … LES 3 BUTS MARQUÉS AVANT LE DÉBUT DE LA VIDÉO »** (reste de P3-2586 : `app_bridge` ~l. 7593, 7985, 8047) **FAIT (passage 701)** : `analytics/app_bridge._first_link_wording` appliqué au retour de `score_check` quand le dernier score relu porte `place` à la chronologie du match (P2-2532) → « pendant les vidéos du match », « (0,0 s de la chronologie du match : vidéo 1 commencée en cours de match) », « avant le début de la vidéo 1 (premier lien du match) ». Vidéo importée / lien unique : inchangé. Test `tests/test_score_check_first_link_p3_2612.py` (2).
- [x] **P2-2610 CONTRÔLE DU SCORE AVEC LE TABLEAU : « 1 BUT DE LILLE REJETÉ … — LE RECODER (PÉRIODE, CHRONO) AVANT DE CONCLURE À UN BUT OUBLIÉ » ALORS QUE LE REJET VIENT D'UN CHRONO (« P2 7:08 ») PLUS LONG QUE LA DURÉE RÉGLÉE (7:00) ET QUE LE TABLEAU LIT « Q2 7:44 » — RECODER LE MÊME CHRONO SERAIT REFUSÉ DE MÊME** (lacune 700, sonde 701 `sonde_deux_fichiers.py --duree 7:00 --q2-start 468 --tableaux juste`) **FAIT (passage 701)** : `match_stats_routes._rejected_goals_board_longer` (tous les buts rejetés pour « chrono invalide (période de … ) » + diagnostic `period_length_contradicted`) → `analytics/app_bridge.rejected_goals_note(…, board_longer=)` : « — le tableau lu affiche P2 7:44, plus que la durée de période réglée : corriger d'abord la durée de période du match, puis réimporter le fichier — son chrono codé est sans doute juste. » (page Statistiques, page résultat, rapport exporté ; vérifié sur la sonde) ; contrôle des buts avec le tableau (P2-2604, `scoreboard_clock`) : but rejeté pour chrono trop long lu au tableau → « le tableau affiche ce chrono : la durée de période réglée est sans doute trop courte (la corriger, puis réimporter le fichier ; recoder le même chrono serait refusé de même). ». Autre cause : inchangé. Test `tests/test_rejected_goal_length_hint_p2_2610.py` (3).
- [x] **P2-2604 CONTRÔLE DES BUTS CODÉS AVEC LE TABLEAU : « BUT LU AU TABLEAU (1–0 → 1–1) ENTRE 128,4 S ET 131,6 S DE VIDÉO, SANS BUT CODÉ À MOINS DE 20 S — BUT OUBLIÉ AU CODAGE » ALORS QUE CE BUT A ÉTÉ CODÉ (« P2 7:08 ») PUIS REJETÉ À L'IMPORT (CHRONO INVALIDE, DURÉE RÉGLÉE 7:00)** (sonde 700, même commande que P2-2603) **FAIT (passage 700)** : `analytics/scoreboard_clock._rejected_goal_here` (seul but rejeté au dernier import dont période + chrono sont lus au tableau, à 5 s près, à moins de 20 s de la fenêtre) ; `board_goals_messages(…, rejected=)` alimenté par `match_stats_routes._rejected_goal_rows` (même règle que `_rejected_goals` : codage inchangé depuis l'import) → « …, sans but compté à moins de 20 s ; le but de Lille codé P2 7:08, rejeté au dernier import (chrono invalide (période de 7:00) ; non compté), est lu au tableau à ce moment : sans doute ce but — corriger la cause du rejet, ou le recoder. ». Page résultat et rapport exporté (contrôles du résumé de codage, `analysis_result_clean_v2`) : même message, substitué après coup (vérifié sur la sonde). Sans rejet / rejet ailleurs : inchangé. Test `tests/test_rejected_goal_on_board_p2_2604.py` (2).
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

### 2027-01-01 ~22:40–23:35 UTC (passage 707)
- Audit : CI de main verte (da5ed11) ; aucun item EN COURS ; passage 707 marqué et poussé avant le code (numéros 2670–2679). Remote remis sur `aquametric-Waterpolo` ; pip OK. Backlog archivé (197 Ko → 86 Ko : items P0 faits au-delà des 25 plus récents, journaux < 700 → archive).
- Sondes 707 : `sonde_deux_fichiers.py --q2-fige 20 --code-lille 6:30 --feuilles mt-ecart --tableaux mt-ecart --xlsx classeur-equipes --sans-colonne-equipe --duree 8:00` (temps en tête, disettes recalculés à la main : exacts), `--duree 7:00 --q2-start 468 --code-lille 7:10 --feuilles q12 --tableaux juste --xlsx fichiers`, `--trois --sans-xml --feuilles juste --tableaux mt-ecart`, `--doublon xml2 --chevauchement --chevauchement-variante joueur --feuilles juste --tableaux ecart` (→ P2-2672), `--duree 7:00 --lille-goal-unfilmed --code-lille 6:40 --sans-chrono --feuilles mt-ecart --tableaux juste --xlsx classeur --sans-colonne-equipe` (→ P2-2674), `--trois --dater-fin --q2-fige 15 --feuilles mt-juste --tableaux ecart --xlsx classeur-equipes --duree 7:00` (→ P3-2675 ; déroulé exact) ; `sonde_un_fichier_pause.py --pause 45 --sans-bandeau --tm-decalage 3 --q3-codage --feuilles q3 --tableaux ecart --xlsx classeur-equipes --duree 7` (→ P2-2670), `--pause 30 --q1-coupe 20 --dater --tm-exclusion …`, `--pause 20 --tm-vide 15 --tm-exclusion --reimport-after-parts --position 1 …` (rien de faux), `--pause 60 --pause-board blank --q3-codage --reimport-after-parts --feuilles q12 --tableaux mt-juste --xlsx fichiers --duree 7` (→ P2-2673) ; `sonde_youtube_capture.py --debut 30 --lille-saut --xml --xml-decalage 2 --feuilles mt-ecart --tableaux mt-ecart --sans-colonne-equipe --duree 7` (→ P2-2671), `--parties 2 --sans-but-lille --recapture courte-apres …`, `--parties 2 --lien-doublon --recapture courte-avant …`, `--parties 2 --debut 45 --vitesse 1 --lille-saut --xml …`, `--parties 2 --sans-but-lille --xml --feuilles q12 --tableaux mt-juste --xlsx fichiers --sans-colonne-equipe --duree 7` (→ suite de P2-2671).
- Items : **P2-2670** [x] (but rejeté nommé comme cause de l'écart d'une période, tableau d'équipes et feuilles) ; **P2-2671** [x] (vidéo arrêtée à la fin de la dernière période codée : périodes suivantes non filmées / pas encore capturées dites sur la page Statistiques et au contrôle de mi-temps) ; **P2-2672** [x] (doublon probable rappelé au contrôle par période) ; **P2-2673** [x] (même action rejetée par deux sources comptée une fois) ; **P2-2674** [x] (tableau d'équipes qui compte exactement le score lu : feuille plutôt à vérifier) ; **P3-2675** [x] (« ce but codé » pour un seul but).
- Tests : 5 nouveaux fichiers (`test_period_check_rejected_goal_p2_2670.py` 4, `test_video_end_at_period_end_p2_2671.py` 4, `test_period_check_duplicate_goal_p2_2672.py` 2, `test_same_rejected_action_p2_2673.py` 2, `test_sheet_vs_board_other_file_p2_2674.py` 2) + 1 test ajouté (P3-2675) ; 2 attentes mises à jour sans affaiblir (`test_stats_box_check_team_sheet_score_p3_1800` : clé « other » ignorée et vérifiée à part ; `test_period_gap_board_shows_goal_p3_2301` : « ce but codé ») ; ciblés verts (1 464 feuilles / tableaux / périodes, 872 score / exports / rapports, 708 rejets / imports, 415 captures / fin de vidéo) ; suite locale complète abandonnée (trop lente avec les sondes en parallèle : vérification par la CI) ; CI GitHub `agent/p707a` verte → main ; `agent/p707b`…`agent/p707g` : poussées sur main seulement si vertes (si ce journal est sur main, c'est fait).
- Lacunes (non traitées) : « 3 lignes rejetées … Dont 2 buts » après P2-2673 sans dire qu'une action était rejetée deux fois ; feuilles par joueuse de période en attente (Q1 + Q2 reçues) : seuls les totaux de « Q1.xlsx » affichés et comparés à P1 (choix P1-1090, voir P3-2393) ; contrôle par période : « (le tableau d'équipes de P1 en compte 2, comme le codage) » dit même quand ces 2 buts codés sont un doublon probable ; contrôle du score d'une feuille complète : l'accord d'un tableau d'équipes par période n'est dit que dans le message de fin de vidéo (P2-2674), pas dans les autres branches de `score_check`.
- Avancement estimé (dépôt) : fichier unique ~97,8 % · multi-fichiers ~99,0 % · YouTube ~98,9 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; convention unique des durées (s / m:ss).

### 2027-01-01 ~21:40–22:35 UTC (passage 706)
- Audit : CI de main verte (69d3b5f ; têtes suivantes `[skip ci]` ou en cours) ; aucun item EN COURS ; passage 706 marqué et poussé avant le code (numéros 2660–2669). Remote remis sur `aquametric-Waterpolo` ; pip OK. CI GitHub toujours ~30 min par exécution. Pousser une branche distante sur main : `git push origin refs/remotes/origin/agent/<b>:refs/heads/main` (pas de branche locale du même nom).
- Sondes 706 : `sonde_deux_fichiers.py --sup-trou --entetes-autres --feuilles q12 --tableaux ecart --xlsx classeur-equipes --dater-fin --duree 7:00` (→ P3-2660 ; temps en tête, disettes, fenêtre d'exclusion recalculés à la main : exacts), `--q1-sans-bandeau --bandeau-bas --feuilles mt-juste --tableaux mt-ecart --xlsx fichiers --duree 8:00` et `--trois --q1-sans-bandeau --feuilles q12 --tableaux ecart --duree 8:00` (→ P2-2661, P3-2662) ; `sonde_youtube_capture.py --debut 45 --vitesse 1 --avant-capture --duree-lien --xml --xml-decalage 2 --feuilles ecart --tableaux mt-juste --xlsx classeur-equipes --duree 7`, `--parties 2 --lien-doublon --xml --feuilles q12 --tableaux juste --xlsx fichiers --duree 7` (rien de faux) ; `sonde_un_fichier_pause.py --pause 60 --pause-board blank --sans-chrono --feuilles mt-ecart --tableaux ecart --xlsx classeur --duree 8` (rien de faux), `--pause 20 --reimport-after-parts --q3-codage --q3-oubli --tm-exclusion --sans-colonne-equipe --xlsx classeur --feuilles q3 --tableaux mt-juste --duree 7` (→ P3-2663).
- Items : **P3-2660** [x] (contrôle du score du bloc « Statistiques complètes » de la page résultat en « P2 ») ; **P2-2661** [x] (fichier 1 sans lecture du tableau où P1 est codée : avis du début peut-être non filmé sur la page Statistiques, plus « jeu filmé ») ; **P3-2662** [x] (déroulé : alternative du fichier non lu, comme l'en-tête) ; **P3-2663** [x] (points à vérifier repris d'imports successifs sans doublon).
- Tests : 3 nouveaux fichiers (`test_result_score_check_p_periods_p3_2660.py` 1, `test_unread_file_coded_period_p2_2661.py` 3, `test_unique_carried_checks_p3_2663.py` 3 ; échouent sans le correctif) ; ciblés verts (1 337 déroulé / début de vidéo / rapport, 1 036 points à vérifier / imports) ; suite locale complète : 8 516 verts, 4 échecs environnementaux attendus (rapidocr) ; CI GitHub `agent/p706a`, `agent/p706b` vertes → main ; `agent/p706c`, `agent/p706d` : poussées sur main seulement si vertes (si ce journal est sur main, c'est fait).
- Lacunes (non traitées) : page résultat, section « Analyse vidéo automatique » : libellés « Q2 » gardés (choix P3-2613) alors que le bloc codage est en « P2 » — cohérent par section ; 00_README : numéros de dossiers en double (07_statistiques / 07_rosters, 08_official_context / 08_suivi_video) — renommer casserait `services/stats_archive` (réimport d'un dossier exporté) et 64 tests : ne pas faire sans compatibilité ascendante ; déroulé d'un fichier non lu : P1 elle-même (jamais lue) n'est dite que dans l'en-tête, pas dans les points clés.
- Avancement estimé (dépôt) : fichier unique ~97,7 % · multi-fichiers ~99,0 % · YouTube ~98,9 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; convention unique des durées (s / m:ss).

### 2027-01-01 ~20:40–21:35 UTC (passage 705)
- Audit : CI de main verte (0933c9d ; têtes suivantes `[skip ci]` ou en cours) ; aucun item EN COURS ; passage 705 marqué et poussé avant le code (numéros 2650–2659). Remote remis sur `aquametric-Waterpolo` ; pip OK. CI GitHub plus lente ce soir (~30 min par exécution, 3 en parallèle).
- Sondes 705 : `sonde_un_fichier_pause.py --sans-bandeau --feuilles q12 --tableaux mt-ecart --xlsx fichiers --dater --duree 8` (rien de faux ; temps en tête / disettes recalculés à la main : exacts), `--reimport-after-parts --position 1 --tm-exclusion --feuilles mt-juste --tableaux ecart --duree 8` (idem), `--tm-texte --tm-vide 20 --q1-coupe 40 --feuilles ecart --tableaux mt-juste --xlsx classeur-equipes --duree 7` (rien de faux) ; `sonde_youtube_capture.py --parties 2 --recapture courte-avant --recapture-partie 2 --feuilles q12 --tableaux mt-ecart --sans-colonne-equipe --xlsx classeur --xml --duree 8` (→ P2-2650, P3-2651), `--parties 2 --lille-saut --sans-colonne-equipe --xlsx fichiers --feuilles mt-juste --tableaux juste --xml --duree 7` (→ P3-2653) ; `sonde_deux_fichiers.py --trois --lille-goal-unfilmed --feuilles mt-ecart --tableaux juste --sans-colonne-equipe --xlsx classeur --duree 8:00` (→ P3-2652).
- Items : **P2-2650** [x] (compteurs du résumé automatique — périodes observées, candidats, durées — recomptés sur toutes les parties d'un match en plusieurs liens) ; **P3-2651** [x] (limites communes des captures regroupées dans l'interpréteur) ; **P3-2652** [x] (morceaux non filmés du contrôle du score dans l'ordre du match) ; **P3-2653** [x] (« absents des vidéos du match » dans la liste des preuves du tableau).
- Tests : 3 nouveaux fichiers (`test_aggregate_summary_counts_p2_2650.py` 4, `test_unfilmed_pieces_order_p3_2652.py` 2, `test_unfilmed_gaps_heading_links_p3_2653.py` 2 ; échouent sans le correctif) ; ciblés verts (390 interpréteur / rapport coach / parties YouTube, 374 contrôles du score, 269 page résultat / rapport exporté) ; CI GitHub `agent/p705b` verte → main ; `agent/p705c` : poussé sur main seulement si verte (si ce journal est sur main, c'est fait).
- Lacunes (non traitées) : « Vidéo commencée en cours de Q1 … période d'au moins 6:50 : chrono lu à Q3 6:50 » alors que « Q3 6:57 » est lu juste avant (1re lecture après un passage de fichier, écartée ?) — borne prudente, pas fausse ; durée « 8:00 » saisie explicitement par l'API à la création traitée comme le réglage par défaut (P2-2190 ; le formulaire n'envoie jamais 8) ; 00_README : numéros de dossiers en double (07_statistiques / 07_rosters, 08_official_context / 08_suivi_video) — cosmétique.
- Avancement estimé (dépôt) : fichier unique ~97,7 % · multi-fichiers ~98,9 % · YouTube ~98,9 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; convention unique des durées (s / m:ss).

### 2027-01-01 ~19:40–20:35 UTC (passage 704)
- Audit : CI de main verte (0933c9d) ; aucun item EN COURS ; passage 704 marqué et poussé avant le code (numéros 2640–2649). Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Sondes 704 : `sonde_un_fichier_pause.py --q3-codage --q3-oubli --q1-coupe 30 --tm-decalage 4 --feuilles q3 --tableaux mt-juste --duree 8` ; `sonde_youtube_capture.py --parties 2 --sans-but-lille --xml --xml-decalage 3 --feuilles mt-ecart --tableaux ecart --duree 7` (temps en tête, disettes, morceaux absents recalculés à la main : exacts) ; `sonde_deux_fichiers.py --trois --reimport "Q2 bis.xml" --chrono-droite --bandeau-bas --feuilles juste --tableaux juste --duree 7:00 --xlsx fichiers`, `--chevauchement --feuilles juste --duree 8:00` : rien de faux trouvé.
- Items : **P1-2640** [x] (copie recoupée / fichiers qui se chevauchent, durées différentes : signalés à vérifier ; plan large réaliste non écarté comme plan figé ; avis non répété si le tableau mesure déjà le recouvrement) ; **P3-2641** [x] (parties en double dites aussi dans le rapport téléchargé).
- Tests : 1 nouveau fichier `test_overlapping_parts_p1_2640.py` (6 ; échoue sans le correctif) ; ciblés verts (474 parties / assemblage / exports ZIP / page résultat, 32 rapport portable) ; CI GitHub `agent/p704b` : poussé sur main seulement si verte (si ce journal est sur main, c'est fait).
- Lacunes (non traitées) : P1-2632 (même durée) garde son seuil absolu « changement ≥ 1 » : un plan large réaliste copié à l'identique est désormais trouvé par P1-2640 (même paire, avis « images presque identiques sur … ») — unifier les deux repères un jour ; sondes à vidéos synthétiques quasi fixes : ces repères n'y sont pas exercés (tests unitaires seulement).
- Avancement estimé (dépôt) : fichier unique ~97,7 % · multi-fichiers ~98,9 % · YouTube ~98,8 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; convention unique des durées.

### 2027-01-01 ~18:40–19:35 UTC (passage 703)
- Audit : CI de main verte (c9b7e10) ; aucun item EN COURS ; passage 703 marqué et poussé avant le code (numéros 2630–2639). Remote remis sur `aquametric-Waterpolo` ; pip OK.
- Sondes 703 : `sonde_un_fichier_pause.py --pause-board blank --tm-exclusion --feuilles mt-ecart --tableaux ecart --xlsx classeur --sans-colonne-equipe` (→ P3-2630, P2-2631) ; `sonde_youtube_capture.py --avant-capture --feuilles juste --tableaux mt-juste --xml --vitesse 1 --duree 8` (rien de faux) ; `sonde_deux_fichiers.py --sans-xml --doublon video-reenc --feuilles mt-juste --tableaux mt-ecart --q1-sans-bandeau --duree 8:00` (→ P1-2632), `--chevauchement --chevauchement-variante seul2 --feuilles q12 --tableaux juste --dater-fin --duree 8:00` (rien de faux).
- Items : **P3-2630** [x] (score final : tableau d'équipes au même score cité) ; **P2-2631** [x] (plan figé : aucun moment d'action proposé, contradiction avec la limite) ; **P1-2632** [x] (même partie vidéo importée deux fois, réencodée : signalée à vérifier — page résultat, 00_README).
- Tests : 3 nouveaux fichiers (`test_final_score_team_sheet_agrees_p3_2630.py` 2, `test_still_video_jump_no_moment_p2_2631.py` 1, `test_near_duplicate_parts_p1_2632.py` 3 ; tous échouent sans le correctif) ; ciblés verts (136 score final, 147 vision, 237 parties vidéo, 258 exports ZIP ; 3 échecs OCR natif environnementaux) ; CI GitHub `agent/p703` / `agent/p703d` : poussé sur main seulement si verte (si ce journal est sur main, c'est fait).
- Attention (leçon) : ne pas modifier le clone principal pendant que la suite complète locale y tourne (fait ici par erreur : suite locale non probante, vérification par la CI seule) — travailler dans un worktree.
- Lacunes (non traitées) : P1-2632 sur la page Statistiques (pas de tableau des parties) ; galerie des séquences d'un plan figé (pics par échantillon gardés, choix P1-531) ; parties de même contenu mais de durées différentes (copie recoupée) non repérées ; colonne « T » (décision) ; convention des durées s / m:ss.
- Avancement estimé (dépôt) : fichier unique ~97,7 % · multi-fichiers ~98,8 % · YouTube ~98,8 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; convention unique des durées.

### 2027-01-01 ~17:41–18:25 UTC (passage 702)
- Audit : CI de main verte (dab6095 ; têtes suivantes `[skip ci]`) ; passage 701 terminé (journal sur main) ; passage 702 marqué et poussé avant le code (numéros 2620–2629). Remote remis sur `aquametric-Waterpolo` ; pip OK. Lacunes 701 revues : « pour le restaurer et l'enregistrer . » = avis caché par défaut (`unsaved_coding_notice`, `</a>.`), artefact de l'extraction texte comme P3-2601 : rien à corriger ; « Sup. –/0 » : exact (noté au 701), laissé.
- Sondes 702 : `sonde_deux_fichiers.py --dater --sup-trou --feuilles mt-juste --tableaux juste --duree 8:00` (→ P3-2620, P3-2623), `--entetes-autres --q2-fige 20 --code-lille 6:30 --feuilles q12 --duree 7:00` (colonne « T » d'une feuille « Club;N°;Nom;G;T » listée « non lue » : voulu, « T » seul est ambigu — tirs ? temps ? —, P2-329) ; `sonde_youtube_capture.py --parties 2 --sans-but-lille --xml --tableaux ecart --duree 8` (rien de faux), `--parties 2 --debut 20 --duree-lien --xml --feuilles q12 --xlsx classeur` (→ P3-2622) ; `sonde_un_fichier_pause.py --tm-texte --sans-chrono --feuilles juste --tableaux mt-juste` (→ P3-2621).
- Items : **P3-2620** [x] (tous les buts codés vus au tableau, pas « un de ces buts ») ; **P3-2621** [x] (« le seul but de l'équipe ») ; **P3-2622** [x] (durée supposée entre parenthèses, capture au curseur) ; **P3-2623** [x] (Définitions : durée de période supposée dite).
- Tests : 3 nouveaux fichiers (`test_board_shows_several_goals_p3_2620.py` 2, `test_key_points_single_goal_p3_2621.py` 1, `test_period_note_assumed_p3_2623.py` 2) + 1 test ajouté / 1 attente reformulée (`test_short_cursor_start_outside_link_p3_2100.py`) ; ciblés verts (1 371 feuilles / tableau, 421 points clés, 393 diagnostics, 113 définitions) ; vérifié sur la sonde (P3-2620, P3-2623) ; suite complète locale + CI GitHub `agent/p702` / `agent/p702b` : poussé sur main seulement si verts (si ce journal est sur main, c'est fait).
- Lacunes (non traitées) : colonne « T » à côté de « G » (feuilles par joueuse) — lire « T » comme tirs seulement quand « G » = buts est lu ? à décider (risque : « T » = temps / total) ; « 20 s » vs « 0:20 » (convention des durées, toujours ouverte).
- Avancement estimé (dépôt) : fichier unique ~97,6 % · multi-fichiers ~98,7 % · YouTube ~98,8 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; convention unique des durées (s / m:ss).

### 2027-01-01 ~16:42–17:40 UTC (passage 701)
- Audit : CI de main verte (87fad08) ; aucun item EN COURS ; passage 701 marqué et poussé avant le code (numéros 2610–2619). Remote remis sur `aquametric-Waterpolo` ; pip OK. Attention : l'heure réelle se lit avec `date -u` (ne pas l'estimer d'après la progression des tests).
- Sondes 701 : `sonde_deux_fichiers.py --duree 7:00 --q2-start 468 --tableaux juste` (vérif. P2-2610), `--duree 8:00 --trois --feuilles q12 --tableaux mt-ecart --xlsx fichiers` (→ P3-2613) ; `sonde_un_fichier_pause.py --tm-exclusion --tm-vide 1 --q3-codage --feuilles mt-ecart --tableaux juste --duree 8` (vérif. P3-2611) ; `sonde_youtube_capture.py --parties 2 --recapture courte-apres --recapture-partie 2 --xml --feuilles mt-juste --tableaux juste --duree 7` (rien de faux trouvé).
- Items : **P2-2610** [x] (but rejeté pour un chrono plus long que la durée réglée contredite par le tableau : corriger la durée, pas recoder — contrôle du score et contrôle des buts) ; **P3-2611** [x] (points clés : supériorité non mesurée rapprochée des exclusions suivies d'un but) ; **P3-2612** [x] (contrôle du score d'un match YouTube en plusieurs liens commencé en cours de match : vidéo 1 (premier lien du match), reste de P3-2586) ; **P3-2613** [x] (page Statistiques : contrôle avec le tableau en « P2 », pas « Q2 »).
- Non fait (choix) : « 20 s » (page résultat) vs « 0:20 » (page Statistiques) pour un recouvrement, et « au moins 390 s » vs « au moins 6:30 » : formats fixés par ~15 tests de chaque côté, gain faible — à faire seulement dans un passage dédié (une seule convention, tests mis à jour ensemble).
- Tests : 4 nouveaux fichiers (`test_rejected_goal_length_hint_p2_2610.py` 3, `test_key_points_sup_after_exclusion_p3_2611.py` 2, `test_score_check_first_link_p3_2612.py` 2, `test_stats_score_check_p_periods_p3_2613.py` 1) ; `test_sheet_check_video_end_p2_1615` : « Q3 0:10 » → « P3 0:10 » ; ciblés verts (258 contrôles du score / rejets, 1 037 rapports, 215 score check, 953 page Statistiques) ; CI GitHub `agent/p701` verte → P2-2610 poussé sur main ; suite complète locale + CI `agent/p701b` sur le reste : poussé sur main seulement si verts (si ce journal est sur main, c'est fait).
- Lacunes (non traitées) : « Sup. » par période « –/0 » pour une période sans occasion quand les buts en supériorité sont inconnus (exact : une exclusion de fin de période peut continuer dans la suivante) ; texte « pour le restaurer et l'enregistrer . » vu dans l'extraction (élément rempli par JS, à vérifier dans Chromium).
- Avancement estimé (dépôt) : fichier unique ~97,6 % · multi-fichiers ~98,7 % · YouTube ~98,8 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; convention unique des durées (s / m:ss) entre page résultat et page Statistiques.

### 2027-01-01 ~15:40–16:35 UTC (passage 700)
- Audit : CI de main verte (c6132d6) ; aucun item EN COURS (passage 699 terminé, journal poussé) ; passage 700 marqué et poussé avant le code (numéros 2600–2609). Remote remis sur `aquametric-Waterpolo` ; pip OK. Travail en worktrees (`/tmp/.../wt`) pendant que la suite complète tourne sur le clone principal.
- Sondes 700 : `sonde_deux_fichiers.py --duree 7:00 --q2-start 468 --tableaux juste` (+ `--feuilles juste --xlsx classeur`), `--chevauchement --duree 7:00 --feuilles juste` ; `sonde_un_fichier_pause.py --q3-codage --q3-oubli --feuilles q3 --tableaux ecart --duree 8`, `--tm-exclusion --tm-vide 2 --dater --duree 8` ; `sonde_youtube_capture.py --parties 2 --lille-saut --duree 7:00 --xml`, `--parties 2 --xml --feuilles ecart --tableaux ecart --duree 7`. Temps de réponse mesurés (statistiques 0,2 s, résultat 0,15–0,33 s, ZIP 0,45 s) : rien à optimiser.
- Items : **P1-2600** [x] (minutes des joueuses non mesurées quand la durée réglée est contredite ; README du ZIP — lacune 699) ; **P3-2601** [x] (bandeaux début / fin de vidéo d'un match en plusieurs liens) ; **P3-2602** [x] (points clés : séries « jusqu'au but de Lille codé P2 0:50 ») ; **P2-2603** [x] (en-tête du score final : but rejeté qui fait tout l'écart) ; **P2-2604** [x] (« but oublié au codage » → but codé puis rejeté à l'import nommé ; page Statistiques, page résultat, rapport exporté) ; **P2-2605** [x] (contrôle du score : cause exacte connue non contredite).
- Tests : 3 nouveaux fichiers (`test_minutes_length_contradicted_p1_2600.py` 3, `test_link_parts_start_end_banner_p3_2601.py` 2, `test_rejected_goal_on_board_p2_2604.py` 2) + 3 tests ajoutés (P3-2602, P2-2603, P2-2605) ; ciblés verts (259 exports / minutes, 83 bandeaux, 90 points clés, 155 score final, 258 contrôles du score, 80 page résultat) ; suite complète LOCALE verte sur P1-2600 (8 466 passés, 33 sautés, OCR natif désélectionné) puis P1-2600 poussé sur main ; suite complète locale + CI GitHub `agent/p700b` sur le reste : poussé sur main seulement si verts (si ce journal est sur main, c'est fait).
- Lacunes (non traitées) : note P2-2290 « le recoder (période, chrono) » alors que, durée contredite, c'est la durée qu'il faut corriger (le chrono est juste) ; « 20 s » (page résultat) vs « 0:20 » (page Statistiques) pour un recouvrement de fichiers ; points clés « buts en supériorité non mesurés » à côté de « exclusions adverses suivies d'un but dans les 18 s : 1/1 » (exact mais à rapprocher).
- Avancement estimé (dépôt) : fichier unique ~97,6 % · multi-fichiers ~98,7 % · YouTube ~98,7 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décisions P3-2393 / P1-1092 / P2-1106 ; P1-1411 / P1-644 ; lacunes ci-dessus.
