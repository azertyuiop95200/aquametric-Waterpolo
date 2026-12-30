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

> **Archivage (passages 433, 461, 483, 504, 520, 548, 569, 590, 609 et 637)** : items P0 faits des passages 595–625 et journaux avant le passage 629 (passage 637) ; items P0 faits des passages 579–595 et journaux avant le passage 602 (passage 609) ; les items terminés jusqu’à P2-1439 (passage 548) et les plus anciens items P0 faits (passage 569), les journaux avant le passage 582, les items P0 faits des passages 565–578 (passage 590), P2-1213 / P1-975 (journaux jusqu'au passage 511) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [ ] **P3-2020 CHRONOLOGIE DE LA PAGE RÉSULTAT : VARIATION DE BANDEAU 1–0 → 1–1 ENTRE LA FIN DE Q1 ET Q2 6:00 DATÉE « P1 0:00 (TABLEAU) » ALORS QUE LE BUT A PU ÊTRE MARQUÉ AU DÉBUT DE Q2 NON FILMÉ** (lacune 641) EN COURS 2026-12-30 05:45 UTC (passage 642, numéros 2020–2029 réservés)
- [x] **P3-2010 « L'ÉCART APPARAÎT AVANT P2 : LE TABLEAU LU EN P2 1:30 (1–0, PREMIÈRE LECTURE DE P2) … » ALORS QUE LA FIN DE P1 EST LUE (P1 0:00, 1–0)** (lacune 640 ; juste, moins précis : la fin de P1 lue est plus tôt et aucun but ne peut la suivre dans P1) **FAIT (passage 641)** : `services/analysis_diagnostics.video_end_unfilmed` ajoute `prev_period_end` (dernière lecture de Q(p-1) au chrono 0:00, confirmée ou relue à l'identique par la lecture confirmée suivante) ; `analytics/app_bridge._start_behind_previous(…, prev_end=)` y renvoie quand elle est elle aussi en retard sur les fichiers des périodes précédentes → « … le tableau lu à la fin de P1 (P1 0:00, 1–0) compte déjà moins de buts que la feuille de P1 » (branches P3-1870 et P3-1760 ; page résultat, rapport, Statistiques). Fin précédente absente, conforme ou chrono > 0 : première lecture de la période (inchangé). Vérifié par `sonde_youtube_capture.py --parties 2 --xml --tableaux ecart --feuilles ecart --vitesse 1`. Test `tests/test_prev_period_end_cited_p3_2010.py` (3).
- [x] **SONDE PASSAGE 641 (faite)** : `sonde_youtube_capture.py --parties 2 --xml --tableaux ecart --feuilles ecart --vitesse 1` → **P3-2010** (vérifié après correctif) ; rien de faux : `sonde_deux_fichiers.py --duree 7:00 --q2-start 360 --q2-fige 20 --feuilles ecart` (écart renvoyé à la fin de P1 lue, cohérent avec le morceau absent du début de Q2) et `… --code-lille 6:30 --lille-goal-unfilmed --feuilles juste` (but codé dans le morceau absent dit partout, temps en tête 1:20 / 0:00 / 1:20 sur 2:40 vérifié à la main).
- [x] **P3-2000 « P2 : LILLE 1 BUT AU TABLEAU D'ÉQUIPES DE P2, 0 CODÉ (… ; FIN DE P2 NON FILMÉE (VIDÉO ARRÊTÉE EN P2 4:50) : DES BUTS MARQUÉS ENSUITE PEUVENT MANQUER AU CODAGE) » (ET MÊME CAUSE DANS L'EN-TÊTE « SCORE FINAL 3 – 1 … ») ALORS QUE LILLE EST DÉJÀ À 1 AU DERNIER SCORE LU (2–1)** (sonde 640 `sonde_deux_fichiers.py --duree 7:00 --q2-start 360 --q2-fige 20 --lille-goal-unfilmed --tableaux ecart --feuilles juste` ; cause impossible, le but de Lille est dans le morceau absent du début de P2, cité à part ; la section feuille, au total atteint (P2-1940), ne la disait déjà plus : deux sections incohérentes) **FAIT (passage 640)** : `analytics/box_score._end_already_reached(…, lacking=)` : côtés du bandeau prouvés par les noms lus (`video_end['a_side']`) → vrai aussi quand le score lu de CHAQUE équipe en écart (fichier > codage dans la période) atteint son cumul du fichier ; `_coded_period_end_unfilmed(…, lacking=)` ; `period_goal_checks` passe les équipes en écart ; `match_stats_routes._end_with_side` (`coded_team_side` du dernier score relu) appliqué au tableau d'équipes, aux feuilles de période et à l'en-tête (`_uncoded_gap_unfilmed_end`). Côtés non prouvés : règle du total seule (inchangé). Test `tests/test_end_unfilmed_team_reached_p3_2000.py` (3).
- [x] **P3-2001 « LE TABLEAU DE SCORE LU EN P2 6:00 (1–1, PREMIÈRE LECTURE DE P2) COMPTE DÉJÀ MOINS DE BUTS QUE LE TABLEAU D'ÉQUIPES DE P1 » ALORS QUE 1–1 ET 2–0 FONT LE MÊME TOTAL** (sonde 640, même scénario ; se lisait comme un total plus faible) **FAIT (passage 640)** : `analytics/app_bridge._start_behind_previous` : total lu ≥ cumul des fichiers précédents → « … que le tableau d'équipes de P1 (2–0) pour une équipe » (page résultat, rapport). Total plus faible : inchangé. Test `tests/test_start_behind_one_team_p3_2001.py` (2).
- [x] **SONDE PASSAGE 640 (faite)** : `sonde_deux_fichiers.py --duree 7:00 --q2-start 360 --q2-fige 20 --lille-goal-unfilmed --tableaux ecart --feuilles juste` → **P3-2000**, **P3-2001** ; rien de faux : `sonde_youtube_capture.py --parties 2 --xml --tableaux ecart --feuilles ecart --vitesse 1` (fin de P1 lue 1–0 contre la feuille de P1 2–0 : dit dans l'en-tête ; la page résultat renvoie à la première lecture de P2 plutôt qu'à la fin de P1 lue — juste, moins précis).
- [x] **P3-1990 RÉSUMÉ DE LA PAGE RÉSULTAT « 1 MORCEAU DE JEU ABSENT DE LA VIDÉO AUX CHANGEMENTS DE PÉRIODE (AU MOINS 27 S DE JEU AU CHRONO) » ALORS QUE LE CHRONO EN COMPTE 0:30** (sonde 639 `sonde_un_fichier_pause.py --q1-coupe 60 --feuilles juste --tableaux ecart` ; la quantité d'un morceau de fin / début de période est une borne : chrono − vidéo écoulée entre les deux lectures ; la page Statistiques dit « 0:30 de jeu au chrono, dont au moins 27 s non filmées », P3-1980) **FAIT (passage 639)** : `services/analysis_diagnostics.analysis_diagnostics` : morceau(x) en fin / début de période → « (au moins 27 s de jeu absentes) », comme le libellé de chaque morceau ; morceaux seulement à l'intérieur des périodes : « (environ N s de jeu au chrono) » inchangé. Test `tests/test_gap_summary_wording_p3_1990.py` (2) ; attentes de `test_period_end_gap_p2_1260` / `test_period_start_gap_p2_1261` mises à jour au nouveau libellé (renforcées : « de jeu au chrono » absent).
- [x] **P3-1991 PAGE STATISTIQUES « VIDÉO COMMENCÉE À P1 1:30 (PREMIÈRE LECTURE DU TABLEAU) : DÉBUT DE P1 NON FILMÉ » SANS QUANTITÉ, PAGE RÉSULTAT « DÉBUT DE Q1 NON FILMÉ, AU MOINS 330 S DE JEU »** (sonde 639 `sonde_deux_fichiers.py --duree 7:00 --q2-start 420 --q2-fige 20 --tableaux ecart` ; rien de faux, quantité absente d'une page) **FAIT (passage 639)** : `analytics/report._start_missing_txt` (borne basse `missing_play_s` du diagnostic `video_start_in_period`) → bandeau `#debutVideo` « … début de P1 non filmé (au moins 5:30 de jeu) ; … ». Sans quantité : inchangé. Test `tests/test_start_banner_quantity_p3_1991.py` (2).
- [x] **SONDE PASSAGE 639 (faite)** : option `--q2-fige N` ajoutée à `sonde_deux_fichiers.py` (Q2.mp4 ouvert sur un chrono arrêté N s, timeline décalée d'autant) ; `sonde_un_fichier_pause.py --q1-coupe 60 --feuilles juste --tableaux ecart` → **P3-1990** (le reste juste : écart du tableau d'équipes de P1 contredit par le tableau lu au début de P2, cité) ; rien de faux : `sonde_deux_fichiers.py --duree 7:00 --q2-start 360 --q2-fige 20 --feuilles q12` (P2-1971 vérifié : « début de P2 → P2 6:00 (1:00 de jeu au chrono, dont au moins 57 s non filmées) », temps en tête juste), `--duree 7:00 --q2-start 420 --q2-fige 20 --tableaux ecart` (aucun faux morceau absent quand Q2 s'ouvre plein et arrêté), `sonde_youtube_capture.py --parties 2 --vitesse 1 --xml --feuilles juste --tableaux mt-ecart` (voir journal).
- [x] **P3-1980 MORCEAU DE FIN DE PÉRIODE NON FILMÉ : PAGE STATISTIQUES « P1 0:30 → FIN DE P1 (0:30 DE JEU) », PAGE RÉSULTAT « AU MOINS 27 S DE JEU ABSENTES » : DEUX VALEURS POUR LE MÊME MORCEAU** (lacune 637) **FAIT (passage 638)** : `analytics/cli.filmed_gaps` garde `non_filme_min` (= `missing_play_s` du diagnostic, chrono − vidéo écoulée entre les deux lectures) quand il est inférieur d'au moins 1 s à la durée au chrono ; `analytics/report._gap_len` → « P1 0:30 → fin de P1 (0:30 de jeu au chrono, dont au moins 27 s non filmées) » (bandeau `#morceauxNonFilmes`, périodes codées en partie des points clés) ; temps en tête « dont 0:30 au chrono non vues, au moins 27 s non filmées, où le score lu au tableau n'a pas changé (…) ». Borne égale ou absente : inchangé. Vérifié de bout en bout (`sonde_un_fichier_pause.py --q1-coupe 60 --feuilles ecart --tableaux juste`). Test `tests/test_unfilmed_gap_lower_bound_p3_1980.py` (3) ; dicts exacts de `test_unfilmed_goal_score_flow_p2_1474` / `test_unfilmed_period_edge_goal_p2_1475` complétés par `non_filme_min` (renforcés).
- [x] **P2-1970 FIN DE Q1 NON FILMÉE APRÈS UN CHRONO FIGÉ (« Q1 0:30 » LU 30 S DE SUITE, PUIS Q2 8:00) : RIEN NE LE DISAIT, « TEMPS EN TÊTE … SUR 3:00 DE JEU FILMÉ » ALORS QUE 0:30 DE Q1 NE L'ÉTAIENT PAS** (sonde 637 `sonde_un_fichier_pause.py --q1-coupe 60 --feuilles ecart --tableaux juste`, après correction de la sonde : chrono de Q1 figé à la coupure) **FAIT (passage 637)** : `services/autonomous_engine.period_end_gaps` : la lecture qui décompte, exigée avant la dernière lecture de Qp, est cherchée avant la suite de lectures au même chrono (± 1 s) ; temps écoulé toujours compté depuis la dernière lecture de Qp → « fin de Q1 : dernier chrono lu 0:30 à 89,9 s, puis Q2 dès 93,1 s de la vidéo, au moins 27 s de jeu absentes » ; page Statistiques : « Morceau du match absent de la vidéo : P1 0:30 → fin de P1 (0:30 de jeu) … », temps en tête « sur 3:00 de jeu, dont 0:30 non filmées où le score lu au tableau n'a pas changé ». Chrono figé à 0:00, ou aucune lecture qui décompte : rien. Test `tests/test_period_end_gap_frozen_clock_p2_1970.py` (3).
- [x] **P2-1971 DÉBUT DE Q2 NON FILMÉ (DURÉE RÉGLÉE) QUAND LE 2ᵉ FICHIER S'OUVRE SUR UN CHRONO ARRÊTÉ (« Q2 6:00 » LU PLUSIEURS FOIS, PUIS 5:50) : NON SIGNALÉ** (symétrique de P2-1970, trouvé en lisant `period_end_gaps`) **FAIT (passage 637)** : la lecture qui décompte, exigée après la première lecture de Qp+1, est cherchée après la suite de lectures au même chrono. Chrono de Qp+1 figé sans décompte ensuite : rien. Test ajouté dans `tests/test_period_end_gap_frozen_clock_p2_1970.py` (1).
- [x] **P3-1970 TEMPS EN TÊTE « SUR 16:00 DE JEU, DONT 6:30 NON FILMÉES (DÉBUT DE P2 …) : DÉBUT DE P1 NON FILMÉ (…) » SANS CHIFFRER LE DÉBUT DE P1 MANQUANT (6:30 SI LES PÉRIODES DURENT 8:00)** (sonde 637 `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --tableaux ecart --vitesse 1` ; rien de faux, mais on pouvait croire 9:30 filmées) **FAIT (passage 637)** : `analytics/report.score_flow_html` : borne « début de P1 non filmé (première lecture du tableau à P1 1:30, durée de période non réglée : 6:30 de jeu si les périodes durent 8:00) » (quantité de `assumed_video_start`, toujours au conditionnel). Sans quantité : inchangé. Test `tests/test_assumed_start_quantity_p3_1970.py` (2).
- [x] **SONDE PASSAGE 637 (faite)** : sonde `sonde_un_fichier_pause.py --q1-coupe` corrigée (chrono de Q1 figé à la coupure ; avant, la pause montrait Q1 jusqu'à 0:00 : rien n'était coupé) ; `sonde_un_fichier_pause.py --q1-coupe 60 --feuilles ecart --tableaux juste` → **P2-1970** (et **P2-1971** en lisant le code) ; `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --tableaux ecart --vitesse 1` → **P3-1970** ; rien de faux : `sonde_deux_fichiers.py --feuilles ecart --tableaux juste --lille-goal-unfilmed`, `--chevauchement --feuilles q12 --tableaux ecart`, `--doublon video --feuilles q12` (refusé à l'import, voulu), `sonde_un_fichier_pause.py --q1-coupe 60 --pause-board blank --feuilles mt-ecart --tableaux mt-juste` (bandeau retiré pendant la pause : fin de Q1 non affirmée, prudent), `--q1-coupe 45 --q3-codage --feuilles q3`, `sonde_youtube_capture.py --debut 35 --xml --vitesse 1`. Archivage du backlog fait (179 Ko → 86 Ko).
- [x] **P3-1961 FEUILLES PAR PÉRIODE « P1 : GRANVILLE 2 BUTS SUR LA FEUILLE DE P1, 1 CODÉ » ET « P2 : GRANVILLE 1 BUT SUR LA FEUILLE DE P2, 2 CODÉS » DITES COMME DEUX ÉCARTS SANS LIEN** (sonde 636 `sonde_deux_fichiers.py --doublon xml2 --feuilles ecart --sup-trou` : même total, un but compté dans la période voisine ; le but codé P2 7:55 tombe au saut de la vidéo) **FAIT (passage 636)** : `analytics/box_score._compensating_period_gaps` (périodes — ou mi-temps — codées voisines dont les écarts fichier − codage d'une équipe sont opposés et non nuls) → `period_goal_checks` ajoute « P1 et P2 : écarts de Granville qui se compensent (1 but de plus sur la feuille en P1, 1 de moins en P2, même total) : but compté dans l'autre période sur la feuille ou au codage ? ; but de Granville codé P2 7:55, le plus proche du changement de période, à vérifier. » (tableau d'équipes : « au tableau d'équipes » ; mi-temps : MT1 / MT2). Écarts non opposés : inchangé. Test `tests/test_period_goal_gaps_compensate_p3_1961.py` (3).
- [x] **P3-1960 CAPTURE / VIDÉO COMMENCÉE À Q1 1:30, DURÉE DE PÉRIODE NON RÉGLÉE : « DÉBUT DE Q1 PEUT-ÊTRE ABSENT DE LA VIDÉO » ET « DÉBUT DE P1 PEUT-ÊTRE NON FILMÉ » ALORS QU'AUCUNE PÉRIODE NE DURE 1:30** (sonde 636 `sonde_youtube_capture.py --recapture courte-avant --xml --xml-decalage 30 --vitesse 1 --feuilles mt-juste`) **FAIT (passage 636)** : `services/analysis_diagnostics.assumed_video_start` ajoute `sure` / `sure_missing_s` quand chrono lu à l'ouverture + vidéo déjà écoulée + tolérance (20 s) ≤ `SHORTEST_PERIOD_S` (3:00) → message « Début de Q1 absent de la vidéo : première lecture du tableau Q1 1:30 à 0,0 s de la vidéo, alors qu'une période dure au moins 3:00 : au moins 1:30 de jeu non filmées, 6:30 si les périodes durent 8:00 (durée de période non réglée, supposée ; la régler dans « Coder le match » pour mesurer ce manque) » ; `report.score_flow_html` : « début de P1 non filmé (…) ». Q1 3:00 (période de 3:00 possible) : « peut-être » inchangé ; quantité jamais affirmée (`video_start_in_period` reste None). Test `tests/test_assumed_video_start_sure_p3_1960.py` (3).
- [x] **SONDE PASSAGE 636 (faite)** : `sonde_youtube_capture.py --recapture courte-avant --xml --xml-decalage 30 --vitesse 1 --feuilles mt-juste` → **P3-1960** ; `sonde_deux_fichiers.py --doublon xml2 --feuilles ecart --sup-trou` → **P3-1961** ; rien de faux : `sonde_deux_fichiers.py --lille-goal-unfilmed --tableaux mt-ecart --dater-fin` (`--dater-fin` sans journal en attente : sans objet), `--chevauchement --feuilles mt-juste --tableaux mt-ecart --dater-fin`, `sonde_un_fichier_pause.py --q1-coupe 60 --feuilles mt-ecart --tableaux mt-juste` (`--q1-coupe 60` ne coupe rien : Q1 lu jusqu'à 0:00, défaut de la sonde), `sonde_youtube_capture.py --parties 2 --sans-but-lille --feuilles mt-juste --tableaux mt-juste --vitesse 1`, `--recapture courte-apres --xml --xml-decalage -30 --tableaux mt-ecart --vitesse 1`.
- [x] **P2-1950 TIMELINE DÉCALÉE DE 30 S, 2 BUTS CODÉS : CHAQUE BUT DIT À PART (« INSTANT VIDÉO DU BUT À VÉRIFIER », « INSTANT VIDÉO OU CHRONO CODÉ À VÉRIFIER ») SANS DIRE QUE LES DEUX INSTANTS SONT DÉCALÉS DU MÊME BLOC** (sonde 635 `sonde_youtube_capture.py --recapture courte-avant --vitesse 1 --xml --xml-decalage 30 --feuilles mt-juste --tableaux ecart` ; l'écart constant P1-64 exige 3 événements) **FAIT (passage 635)** : `analytics/scoreboard_clock._all_goals_shifted` (appelé par `coding_vs_board`) : tous les événements contrôlés (≥ 2) sont des buts en écart et le chrono codé de chacun est lu sur un changement de score lu DIFFÉRENT, au même décalage d'instant vidéo (± 5 s, > 20 s) → un seul message « Les 2 buts codés contrôlés sont tous en écart avec le tableau lu par la vidéo (instants vidéo de 0 s à 30 s), et le chrono codé de chacun est lu au tableau sur un changement de score, environ 29 s plus loin dans la vidéo — instants vidéo du codage décalés d'un bloc (…) : synchronisation à vérifier (…) ». Décalages différents, même changement pour deux buts, autre action : messages par but inchangés. Page Statistiques, page résultat, report.html. Test `tests/test_all_goals_shifted_p2_1950.py` (3).
- [x] **P3-1951 MÊME BLOC, MAIS LE CHRONO CODÉ D'UN BUT N'EST PAS LU AU TABLEAU (PARTIE 2 DU LIEN RECAPTURÉE TROP COURT) : « PÉRIODE, CHRONO OU INSTANT VIDÉO À VÉRIFIER » POUR CE BUT, ALORS QUE SON ÉCART DE CHRONO (30 S) EST CELUI DU DÉCALAGE DE L'AUTRE** (sonde 635 `--parties 2 --xml --xml-decalage 30 --recapture courte-apres --recapture-partie 2 --vitesse 1 --tableaux mt-ecart`) **FAIT (passage 635)** : `_all_goals_shifted` admet un but non situé si son écart de chrono (même période) vaut le décalage des buts situés (± 5 s ; au moins un but situé) → « … : le chrono codé de l'un d'eux est lu au tableau sur un changement de score, environ 29 s plus loin dans la vidéo, et l'écart de chrono de l'autre (Lille P2 0:50, chrono codé pas lu au tableau : pas encore capturé ou non filmé) est le même — instants vidéo du codage décalés d'un bloc … ». Tests ajoutés dans `tests/test_all_goals_shifted_p2_1950.py` (2).
- [x] **P3-1950 « MT1 : GRANVILLE 3 BUTS SUR LA FEUILLE DE MT1, 2 CODÉS » SANS DIRE QUE LE TABLEAU D'ÉQUIPES DE MT1 IMPORTÉ COMPTE 2 BUTS POUR GRANVILLE, COMME LE CODAGE (ET INVERSEMENT)** (sonde 635 `sonde_un_fichier_pause.py --tm-decalage 30 --q3-codage --feuilles mt-ecart --tableaux mt-juste`, et `sonde_deux_fichiers.py --lille-goal-unfilmed --tableaux mt-ecart --feuilles mt-juste` ; rien de faux, indice manquant : l'écart vient alors plutôt du fichier contrôlé) **FAIT (passage 635)** : `analytics/box_score.period_goal_checks(…, other=)` + `_other_file_agrees` → « MT1 : Granville 3 buts sur la feuille de MT1, 2 codés (le tableau d'équipes de MT1 en compte 2, comme le codage) (feuille de la mi-temps …) » / « … au tableau d'équipes de MT1, 1 codé (la feuille par joueuse de MT1 en compte 1, comme le codage) … » ; `match_stats_routes._other_period_goals` (même découpage quarts / mi-temps seulement) et `_box_period_goals_other` (feuilles additionnées, pas une feuille partielle P3-1891). Valeur absente ou différente : rien. Test `tests/test_period_check_other_file_agrees_p3_1950.py` (4).
- [x] **P3-1952 APRÈS « DATER LES ACTIONS DU JOURNAL AU TABLEAU », LA SECTION « TABLEAU D'ÉQUIPES » DISAIT ENCORE « NON LU : TABLEAU D'ÉQUIPES TIRÉ DU JOURNAL À TEMPS VIDÉO NON DATÉ REMPLACÉ PAR LE TABLEAU IMPORTÉ (… UNE FOIS DATÉ AU TABLEAU, SES ACTIONS SERONT COMPARÉES À CE TABLEAU) »** (sonde 635 `sonde_deux_fichiers.py --chevauchement --sans-chrono --dater-fin --tableaux mt-ecart --feuilles mt-ecart` ; note périmée, P1-1579) **FAIT (passage 635)** : `match_stats_routes._team_sheet` retire cette note (`_JOURNAL_TEAM_NOTE`) quand `pending_video_journal.load` ne renvoie plus rien (journal daté) ; en cas d'erreur : gardée. Test `tests/test_journal_note_after_dating_p3_1952.py` (2).
- [x] **SONDE PASSAGE 635 (faite)** : voir P2-1950, P3-1951, P3-1950, P3-1952 ; rien d'autre de faux : `sonde_deux_fichiers.py --lille-goal-unfilmed --tableaux mt-ecart --feuilles mt-juste --dater-fin` (P2-1940 vérifié : fin de MT1 citée pour le tableau d'équipes 3–1, pas pour la feuille 2–1 ; le 404 de `--dater-fin` est normal avec des timelines à chrono), `--sup-trou --feuilles mt-ecart --tableaux mt-ecart` (exclusion de fin de Q1 suivie d'un but au début de Q2 comptée 1/1 : juste, WA art. 2.3.8.1), `sonde_un_fichier_pause.py --sans-chrono --dater --q3-codage --feuilles mt-ecart --tableaux mt-juste`.
- [x] **P2-1940 « FIN DE MT1 NON FILMÉE (VIDÉO ARRÊTÉE EN P2 4:30) : DES BUTS MARQUÉS ENSUITE PEUVENT MANQUER AU CODAGE » ALORS QUE LE DERNIER SCORE LU (2–1) ATTEINT DÉJÀ LE TOTAL DE LA FEUILLE DE MT1 (2–1)** (sonde 634 `sonde_deux_fichiers.py --doublon video-reenc --feuilles mt-juste --lille-goal-unfilmed` : cause impossible, le but de Lille non codé est dans le morceau absent du début de P2, cité à part ; en-tête « Score final … » et section feuille) **FAIT (passage 634)** : `services/analysis_diagnostics.video_end_unfilmed` ajoute `score` (dernier score lu, [gauche, droite]) ; `analytics/box_score._sheet_upto` (cumul du fichier de la 1re période à la période de l'arrêt, valeur manquante → None) + `_end_already_reached` (total lu ≥ total du fichier : vrai quel que soit l'ordre des équipes) : `_coded_period_end_unfilmed(…, upto=)` ne cite plus la fin non filmée (ni « pas encore mesurée » des captures en attente) ; appelé par `period_goal_checks` et `match_stats_routes._uncoded_gap_unfilmed_end`. Ancien diagnostic sans `score`, total lu en dessous : inchangé. Test `tests/test_end_unfilmed_already_reached_p2_1940.py` (3) ; `test_video_end_unfilmed_p2_1455` : égalité exacte du dict complétée par `score` (renforcée).
- [x] **P3-1940 « BUT LU AU TABLEAU (0–0 → 1–0) ENTRE 28,8 S ET 32 S, SANS BUT CODÉ À MOINS DE 20 S — BUT OUBLIÉ AU CODAGE, OU INSTANT VIDÉO DU BUT CODÉ À VÉRIFIER » ALORS QUE LE CHRONO CODÉ DU BUT DE GRANVILLE (CODÉ À 0 S) EST LU À CE PASSAGE** (sonde 634 `sonde_youtube_capture.py --parties 2 --xml --xml-decalage 30 --feuilles mt-ecart` ; « but oublié » en premier : fausse piste) **FAIT (passage 634)** : `analytics/scoreboard_clock._goal_whose_chrono_is_here` (SEUL but codé avec instant vidéo codé loin (> 20 s) de tout changement lu, dont le chrono codé est lu à ± 8 s de la fenêtre) → `board_goals_messages` : « … sans but codé à moins de 20 s ; le chrono codé du but de Granville (P1 1:00, codé à 0 s de vidéo) est lu au tableau à ce moment — instant vidéo de ce but codé à vérifier, sinon but oublié au codage. » Plusieurs ou aucun : inchangé. Page Statistiques et page résultat. Test `tests/test_board_goal_coded_chrono_here_p3_1940.py` (2).
- [x] **SONDE PASSAGE 634 (faite)** : `sonde_deux_fichiers.py --doublon video-reenc --feuilles mt-juste --lille-goal-unfilmed` → **P2-1940** ; `sonde_youtube_capture.py --parties 2 --xml --xml-decalage 30 --feuilles mt-ecart --vitesse 1` → **P3-1940** ; rien de faux : `sonde_youtube_capture.py --parties 2 --xml --xml-decalage 30 --tableaux ecart --feuilles juste`, `--parties 2 --xml --xml-decalage -30 --feuilles mt-juste --tableaux mt-ecart --vitesse 1`, `sonde_deux_fichiers.py --doublon video-reenc --feuilles mt-ecart --tableaux mt-ecart`, `--doublon video-reenc --tableaux mt-ecart --feuilles mt-juste --dater`, `sonde_un_fichier_pause.py --tm-decalage 30 --q3-codage --q3-oubli --feuilles mt-juste --tableaux mt-ecart`.
- [x] **SONDE PASSAGE 633 (faite)** : `sonde_youtube_capture.py --debut 465 --vitesse 1 --xml --xml-decalage 30 --feuilles ecart` → **P2-1930** ; `sonde_un_fichier_pause.py --tm-decalage 30 --feuilles mt-juste --tableaux mt-ecart` → **P3-1932** ; lacunes 632 → **P3-1930**, **P3-1931** ; rien de faux : `sonde_youtube_capture.py --debut 465 --vitesse 1 --feuilles mt-ecart --tableaux mt-juste`, `--recapture courte-avant --vitesse 1 --debut 465 --feuilles mt-juste --tableaux ecart`, `--parties 2 --debut 465 --vitesse 1 --feuilles mt-juste --tableaux mt-ecart --xml`, `--parties 2 --recapture courte-avant --recapture-partie 2 --debut 465 --vitesse 1 --feuilles mt-ecart --tableaux mt-juste`, `sonde_un_fichier_pause.py --feuilles mt-ecart --tableaux mt-ecart`, `sonde_deux_fichiers.py --chevauchement --feuilles mt-ecart --tableaux mt-ecart --dater`.
- [x] **P3-1932 CODAGE PARTIEL, FEUILLE PAR JOUEUSE 2 – 1 ET TABLEAU D'ÉQUIPES 3 – 1 : EN-TÊTE « SCORE FINAL 3 – 1 (TABLEAU D'ÉQUIPES IMPORTÉ ; À VÉRIFIER : …) » SANS RAPPELER LA FEUILLE** (sonde 633 `sonde_un_fichier_pause.py --tm-decalage 30 --feuilles mt-juste --tableaux mt-ecart` ; l'écart n'était dit qu'en fin de rapport, alors que la page sans codage dit « compte aussi des buts sans joueuse ; feuille par joueuse : … ») **FAIT (passage 633)** : `match_stats_routes._imported_final_score` : tableau d'équipes source du score pour les deux équipes → « (tableau d'équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : 2 – 1 ; à vérifier : …) » (page Statistiques, héros de la page résultat, report.html). Score pris dans les deux fichiers (P3-1822) : inchangé. Test `tests/test_final_score_team_sheet_above_box_p3_1932.py` (2) ; attente de `test_partial_coding_imported_final_score_p2_1217.py::test_team_sheet_goals_without_player_named_as_source` mise à jour (source toujours nommée, feuille ajoutée).
- [x] **P2-1930 TIMELINE CODÉE SUR UN AUTRE FICHIER (INSTANTS DÉCALÉS DE +30 S) : « LILLE BUT CODÉ À 495 S ; AU MÊME MOMENT LE TABLEAU MONTRE UN BUT DE GRANVILLE — ÉQUIPE DU BUT À VÉRIFIER » (FAUX INDICE) ET « PÉRIODE, CHRONO OU INSTANT VIDÉO À VÉRIFIER » SANS REPÈRE** (sonde 633 `sonde_youtube_capture.py --debut 465 --vitesse 1 --xml --xml-decalage 30 --feuilles ecart` ; le chrono codé P1 0:30 est lu vers 524 s, où le score passe à 1–1 : l'équipe est juste, l'instant est décalé) **FAIT (passage 633)** : `analytics/scoreboard_clock._chrono_on_own_team_change` : `coded_goal_team_mismatch` ne dit plus l'équipe en cause quand le chrono codé (but avec instant vidéo) est lu sur UN seul autre changement de score, but de l'équipe codée ; `_which_is_wrong` : instant vidéo et chrono codé chacun sur un changement de score différent → « instant vidéo ou chrono codé à vérifier (à cet instant vidéo, le score lu passe de 0–0 à 1–0 ; le chrono codé P1 0:30 est lu au tableau vers 524,4 s de vidéo, où il passe de 1–0 à 1–1) ». Chrono sur le but de l'autre équipe : indice d'équipe gardé. Rien n'est corrigé. Test `tests/test_shifted_timeline_team_hint_p2_1930.py` (3, 2 échouent sans le correctif).
- [x] **P3-1931 FEUILLES / TABLEAU D'ÉQUIPES DE MI-TEMPS, FIN DE MT2 NON LUE : LE CONTRÔLE P2-1692 S'INTITULAIT « P3 (FIN DE P4 NON LUE AU TABLEAU) … JUSQU'À LA FIN DE P4 »** (lacune 632 ; rien de faux, mais le lien avec la MT2 du fichier comparé n'était pas dit) **FAIT (passage 633)** : `analytics/scoreboard_clock._board_ahead_of_sheets` (mi-temps, période lue ≠ fin de mi-temps) → « P3 (fin de MT2, P4, non lue au tableau) … jusqu'à la fin de MT2 (P4) ». Fichiers de période et lecture en fin de mi-temps : inchangés ; `_new_gap_periods` (regex `P(\d)`) inchangé. Test `tests/test_half_label_board_ahead_p3_1931.py` (2) ; attente de `test_period_sheets_board_ahead_p2_1692.py::test_mi_temps_lecture_de_p1` mise à jour au nouveau libellé (même contrôle, texte exact).
- [x] **P3-1930 PARTIE DU LIEN CAPTURÉE DEPUIS SON CURSEUR (&t=465s) : LA LISTE DES PARTIES DE LA PAGE RÉSULTAT (ET DU RAPPORT PORTABLE) DISAIT « CAPTURE ANALYSÉE · 1:30 LUES » SANS DIRE QUELLE PORTION DE LA PARTIE** (lacune 632) **FAIT (passage 633)** : `analysis_result_clean_v2._part_captures` : clé `start_s` (début de `services/analysis_product._capture_row_span`, curseur de l'analyse automatique, None si ≤ 0,5 s) → `templates/analysis_result_clean_v2.html` et `analysis_report_portable.html` : « 1:30 lues (de 7:45 à 9:15 de la partie, capture ouverte au curseur du lien) ». Capture depuis 0:00 : inchangé. Test `tests/test_part_capture_span_at_cursor_p3_1930.py` (2).
- [x] **SONDE PASSAGE 632 (faite)** : `sonde_un_fichier_pause.py --q3-codage --reimport-after-parts --tableaux mt-ecart --feuilles mt-juste` → **P3-1920** ; `sonde_youtube_capture.py --parties 2 --recapture courte-apres --recapture-partie 2 --vitesse 1 --debut 465 --feuilles mt-ecart --tableaux ecart` et `--debut 465 --xml --feuilles juste` → **P2-1920** ; le reste juste.
- [x] **P3-1920 EN-TÊTE « SCORE CODÉ 3 – 2, PARTIEL : PÉRIODE 4 NON CODÉE · SCORE FINAL 3 – 1 (TABLEAU D'ÉQUIPES IMPORTÉ ; À VÉRIFIER : … EN FIN DE P2) » : LE SCORE FINAL IMPORTÉ COMPTE MOINS DE BUTS POUR LILLE QUE LES SEULES PÉRIODES CODÉES** (sonde 632 ; impossible, dit seulement plus bas dans la section du fichier ; P3-1790 ne compare pas une mi-temps codée en partie) **FAIT (passage 632)** : `match_stats_routes._final_score_below_coded_doubt` (appelé par `_imported_final_score`, à la place de `_final_score_uncoded_gap_doubt` quand il s'applique : page Statistiques, héros de la page résultat, report.html) → « … ; le score codé, même partiel (3 – 2), compte déjà plus de buts que ce score final pour Lille (2 codés, 1 dans ce score) — but codé en trop ou mal attribué, ou fichier importé faux (un score ne redescend pas) ». Rien n'est corrigé. Test `tests/test_final_score_below_coded_p3_1920.py` (2).
- [x] **P2-1920 LIEN YOUTUBE (OU PARTIE 1 DU LIEN) CAPTURÉ DEPUIS SON CURSEUR (&t=465s), PREMIÈRE LECTURE Q1 1:30 : RIEN NE DISAIT QUE LE DÉBUT DE Q1 MANQUE** (sonde 632 : `video_start_in_period` / `assumed_video_start` comptaient les 7:45 d'avant la capture comme du jeu filmé : 8:00 − 1:30 − 465 s < 0) **FAIT (passage 632)** : `services/analysis_product` : `aggregate['capture_start']` (partie 1 capturée, début `_capture_row_span` > 0) ou `_link_capture_start(auto)` (lien seul, sans fichier) → `analysis_diagnostics(…, capture_start=)` → `video_start_in_period(…, origin_s=)` / `assumed_video_start(…, origin_s=)` (jeu compté depuis le début de la capture) + `capture_start_sentence` : « Capture du lien commencée à 7:45 (curseur du lien), en cours de Q1 : première lecture du tableau Q1 1:30 à 465,0 s de la chronologie du match — début de Q1 pas encore capturé (6:30 de jeu si les périodes durent 8:00 (…)) : de 0:00 à 7:45 du lien, rien n’est mesuré ; recapturer le lien depuis 0:00 pour le mesurer … » (jamais « non filmé » ; clé `capture_start` dans le diagnostic). Page Statistiques : `_video_diag` renvoie None pour ces débuts (début codable sur le lecteur du lien, rien n'est borné, comme P2-1612). Test `tests/test_capture_start_at_cursor_p2_1920.py` (4).
- [x] **SONDE PASSAGE 631 (faite)** : `sonde_youtube_capture.py --parties 2 --recapture courte-apres --vitesse 1 --debut 465 --feuilles mt-ecart --tableaux mt-ecart` → **P2-1910** ; `sonde_deux_fichiers.py --chevauchement --chevauchement-variante seul2 --feuilles mt-ecart --tableaux ecart` → **P3-1910** ; `sonde_youtube_capture.py --recapture courte-avant --vitesse 1 --avant-capture --feuilles mt-ecart --tableaux ecart`, `--parties 2 --recapture courte-apres --recapture-partie 2 --vitesse 1 --feuilles mt-juste --tableaux mt-ecart --xml`, `--recapture courte-apres --vitesse 1 --debut 465 --feuilles ecart --tableaux juste --avant-capture`, `--parties 2 --debut 465 --xml --xml-decalage -20 --feuilles mt-juste --sans-but-lille`, `sonde_un_fichier_pause.py --tm-vide 20 --tm-exclusion --feuilles mt-ecart --tableaux ecart`, `sonde_deux_fichiers.py --doublon xml --feuilles q12 --tableaux mt-ecart --sans-chrono` : rien d'autre de faux.
- [x] **P2-1910 PARTIE DU LIEN OUVERTE AU CURSEUR (&t=465s) ET RECAPTURÉE TROP COURT : « PARTIE 1 DU LIEN CAPTURÉE SEULEMENT SUR 8:12 » ALORS QUE 0:28 SEULEMENT SONT LUES (7:45 → 8:13), « UNE CAPTURE PRÉCÉDENTE COUVRAIT 9:14 »** (sonde 631 `--parties 2 --recapture courte-apres --vitesse 1 --debut 465` ; la durée décodée (relative) et la dernière lecture (instant de la partie) étaient mélangées par `_capture_row_length` : fin fausse sans lecture du tableau) **FAIT (passage 631)** : `services/analysis_product._capture_row_span` (début = `source_time_offset_seconds` de l'analyse automatique, fin = début + durée décodée ou dernière lecture) ; `short_parts[].start_s` → `analysis_diagnostics.short_part_span` (« sur 0:28 » inchangé sans curseur ; « de 7:45 à 8:13, soit 0:28 lues » avec curseur) utilisé par `short_captured_parts` (+ « Une capture précédente de cette partie allait jusqu’à 9:15 de la partie »), `_short_last_part` (P3-1733), `_mark_junctions_after_short_parts` (P2-1900), `match_stats_routes._period_sheets_board_checks` (P3-1900). Test `tests/test_short_capture_with_cursor_p2_1910.py` (2).
- [x] **P3-1910 EN-TÊTE « SCORE FINAL 3 – 1 (FEUILLE PAR JOUEUSE IMPORTÉE) » SANS RÉSERVE ALORS QUE LE TABLEAU D'ÉQUIPES DE PÉRIODE IMPORTÉ, AU MÊME TOTAL, CONTREDIT LE TABLEAU DE SCORE LU (P1 2–0 AU FICHIER, 1–1 LU EN P1)** (sonde 631 `sonde_deux_fichiers.py --chevauchement --chevauchement-variante seul2 --feuilles mt-ecart --tableaux ecart` : feuilles de mi-temps, fin de MT1 non lue → aucun contrôle des feuilles ; l'écart n'était dit qu'en bas de la page Statistiques) **FAIT (passage 631)** : `match_stats_routes._final_score_board_doubt` : branche feuilles sans écart nouveau (`_new_gap_periods`, factorisé) → contrôle du tableau d'équipes s'il est complet (`_team_sheet_scope`) et au même total que la feuille (`_box_goals`) → « 3 – 1 (feuille par joueuse importée ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1) » (page Statistiques, page résultat, rapport exporté : même fonction). Écart des feuilles : gardé en premier, inchangé. Test `tests/test_board_doubt_team_sheet_fallback_p3_1910.py` (3).
- [x] **SONDE PASSAGE 630 (faite)** : `sonde_youtube_capture.py --parties 2 --recapture courte-apres --vitesse 1 --feuilles ecart --tableaux ecart` → **P2-1900**, **P3-1900** ; `--debut 465 --feuilles ecart --tableaux mt-ecart`, `sonde_deux_fichiers.py --feuilles q12 --tableaux mt-ecart --lille-goal-unfilmed` : rien de faux.
- [x] **P2-1900 CANDIDAT DE JONCTION APRÈS UNE PARTIE DU LIEN CAPTURÉE TROP COURT : « Q1 LUE POUR LA DERNIÈRE FOIS À 1:02 ET Q2 DÈS 1:30, 62,2 S DE VIDÉO PLUS TARD (SAUT DE LA VIDÉO) : SI LES PÉRIODES DURENT PLUS DE 2:32, LE DÉBUT DE Q2 N'EST PAS FILMÉ … »** (sonde 630 : ces 62 s sont la fin de la partie 1, pas encore capturée — 0:28 lues sur 1:30 —, pas de la vidéo vue ; la fin de Q1, où le but a été marqué, n'était jamais citée) **FAIT (passage 630)** : `services/analysis_product._mark_junctions_after_short_parts` (appelé par `_youtube_parts_aggregate` quand `short_parts`, P2-1731) : candidats `across_parts` dont la 1re partie est courte → « 62,2 s plus tard dans la chronologie du match, dont la fin de la partie 1 du lien pas encore capturée : … La partie 1 du lien n’est capturée que sur 0:28 (durée de la partie : 1:30) : de 0:28 à 1:30 de la chronologie du match, rien n’est encore mesuré, et le but a pu être marqué dans ce passage (fin de période comprise) — recapturer la partie 1 en entier. » (+ `evidence.short_part_before`). Rien n'est déplacé ni compté. Partie complète : inchangé. Test `tests/test_junction_after_short_part_p2_1900.py` (2).
- [x] **P3-1900 « P1 (FIN DE PÉRIODE NON LUE AU TABLEAU) » QUAND LA FIN DE P1 EST DANS UNE PARTIE DU LIEN PAS ENCORE CAPTURÉE** (lacune 629) **FAIT (passage 630)** : `analytics/scoreboard_clock._pending_end_txt` + `period_sheets_vs_board(…, pending=)` (passages `short_captured_parts` du diagnostic, donnés par `match_stats_routes._period_sheets_board_checks`) → « P1 (fin de période non lue au tableau : pas encore capturée, partie 1 du lien capturée seulement sur 0:28) : tableau lu ensuite en P2 1:30 … » (seulement si le passage tombe entre la dernière lecture de la période et la lecture suivante). Test `tests/test_period_end_pending_capture_p3_1900.py` (2).
- [x] **SONDE PASSAGE 629 (faite)** : `sonde_deux_fichiers.py --chevauchement --duree 8:00 --feuilles mt-ecart --tableaux mt-ecart` (rien de faux ; note : `--duree 8:00` = défaut, non retenu par `_explicit_period_s` sans lecture au-delà de 7:00, P2-1262 voulu — le formulaire de création n'envoie de toute façon jamais « 8 »), `--duree 8:00 --q2-start 360 --feuilles ecart --tableaux ecart` → **P3-1890**, `--duree 7:00 --q2-start 360 --lille-goal-unfilmed --feuilles q12 --tableaux ecart` → **P3-1891**, `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --tableaux ecart`, `--parties 2 --feuilles mt-ecart --tableaux ecart --sans-but-lille`, `sonde_un_fichier_pause.py --sans-chrono --dater --feuilles mt-ecart --tableaux mt-ecart --q1-coupe 30` : rien d'autre de faux.
- [x] **P3-1890 EN-TÊTE « … NON EXPLIQUÉ PAR LES PÉRIODES NON CODÉES (FEUILLES DE P3, P4 : 0 – 0) ; FIN DE P2 NON FILMÉE (VIDÉO ARRÊTÉE EN P2 4:30) : DES BUTS MARQUÉS ENSUITE PEUVENT MANQUER AU CODAGE » ALORS QUE LA FEUILLE DE P2 COMPTE AUTANT DE BUTS QUE LE CODAGE DE P2** (sonde 629 : l'écart est en P1, dont la fin est filmée ; P3-1850 ne regardait pas les fichiers de période) **FAIT (passage 629)** : `match_stats_routes._period_file_may_lack_coded_goals` (fichier de la période / mi-temps qui compte plus de buts que son codage pour une équipe ; absent ou valeur manquante : inconnu → cause gardée) filtre les périodes codées de `_uncoded_gap_unfilmed_end` (fin non filmée P3-1831 et morceau absent P3-1840). Test `tests/test_uncoded_gap_period_file_p3_1890.py` (3) ; `test_uncoded_gap_unfilmed_end_p3_1850::test_coded_half_end_unfilmed_cited` : cas des quarts réécrit avec un tableau de P2 plus grand que le codage de P2 (même assertion exacte ; l'ancien cas, P2 égal au codage, est désormais attendu SANS la cause, testé dans le nouveau fichier).
- [x] **P3-1891 FEUILLE PAR JOUEUSE D'UNE PARTIE DU MATCH (Q1.csv + Q2.csv, P3 / P4 EN ATTENTE, TOTAUX DE Q1.csv AFFICHÉS, P1-1090) + TABLEAU D'ÉQUIPES DU MATCH ENTIER : « GRANVILLE 3 DANS LE TABLEAU, 1 SUR LA FEUILLE PAR JOUEUSE (2 BUTS DE CETTE ÉQUIPE SANS JOUEUSE SUR LA FEUILLE) », « TABLEAU D'ÉQUIPES IMPORTÉ, QUI COMPTE AUSSI DES BUTS SANS JOUEUSE », FAUX ÉCARTS DE TIRS** (sonde 629) **FAIT (passage 629)** : `match_stats_routes._box_partial_scope` (« la feuille par joueuse ne couvre qu'une partie du match (totaux de « Q1.csv » ; manque(nt) : P3, P4) ») : `box_gaps` plus appelé tant que la feuille est partielle (points clés, section « Tableau d'équipes » → « feuille par joueuse non comparée à ce tableau : … », comparatif `#cmpFeuilleTableau`, page résultat `_team_sheet_summary` / `_team_sheet_report`) ; libellés « compte aussi des buts sans joueuse » remplacés par la portée (bandeau `_box_only_banner`, héros et `#boxScoreSummary` de la page résultat, rapport exporté). Feuille complète : inchangé. Test `tests/test_partial_player_sheet_vs_team_sheet_p3_1891.py` (2, le 1er échoue sans le correctif).
- [x] **SONDE PASSAGE 628 (faite)** : `sonde_deux_fichiers.py --chevauchement --feuilles mt-ecart --tableaux mt-ecart` → **P2-1880** ; `sonde_youtube_capture.py --parties 2 --vitesse 1 --feuilles mt-ecart --tableaux mt-ecart --recapture courte-avant --recapture-partie 2` (même défaut : début de Q1 tu alors que le début de Q2 « peut-être absent » était dit), `sonde_youtube_capture.py --xml`, `sonde_un_fichier_pause.py --q3-codage --reimport-after-parts --feuilles mt-ecart --tableaux mt-juste` : rien d'autre de faux.
- [x] **P2-1880 VIDÉO / CAPTURE COMMENCÉE EN COURS DE Q1 (PREMIÈRE LECTURE Q1 3:00), DURÉE DE PÉRIODE NON RÉGLÉE : RIEN NE LE DISAIT, ET LA PAGE STATISTIQUES ÉCRIVAIT « TEMPS DE JEU EN TÊTE … (SUR 7:40 DE JEU FILMÉ : VIDÉO ARRÊTÉE À P1 0:20) » ALORS QUE 2:40 SEULEMENT SONT FILMÉES** (sonde 628 ; P2-1469 exige une durée réglée ou une borne lue P2-1519, alors que P2-1524 disait déjà « Début de Q2 peut-être absent … si les périodes durent 8:00 ») **FAIT (passage 628)** : `services/analysis_diagnostics.assumed_video_start` (durée non réglée et `video_start_in_period` → None : mêmes critères sous l'hypothèse de 8:00, clé `assumed`) → message « Début de Q1 peut-être absent de la vidéo : première lecture du tableau Q1 3:00 à 0,0 s de la vidéo : 5:00 de jeu non filmées si les périodes durent 8:00 (durée de période non réglée, supposée ; la régler dans « Coder le match » pour l’affirmer) ; aucune action de ces moments n’est vue. » + clé `assumed_video_start` ; `match_stats_routes` meta `debut_video_suppose` → `analytics/cli.generate_report` (`S['debut_video_suppose']`, seulement si c'est la première période codée et sans `debut_video` prouvé) → `report.score_flow_html` : « sur 7:40 de jeu : début de P1 peut-être non filmé (première lecture du tableau à P1 3:00, durée de période non réglée), vidéo arrêtée à P1 0:20, suite non filmée » (jamais « jeu filmé » ; chiffres inchangés, rien n'est borné sous une hypothèse). Durée réglée ou début dans la tolérance : inchangé. Test `tests/test_assumed_video_start_p2_1880.py` (3).
- [x] **P3-1870 « BUTS DES FEUILLES DE P1 À P2 : 2–1, ALORS QUE LE TABLEAU AFFICHAIT 1–1 À LA FIN DE P2 (CHRONO À 0:00) : À VÉRIFIER » SANS RENVOYER À LA PÉRIODE OÙ L'ÉCART APPARAÎT** (lacune 626) **FAIT (passage 627)** : `analytics/app_bridge._start_behind_previous` (condition P3-1760 factorisée : première lecture confirmée de la période de l'arrêt en retard sur le cumul des fichiers des périodes précédentes) utilisée aussi par la branche P3-1722 (fin de période lue à 0:00) → « … à vérifier (feuille ou lecture du tableau). L'écart apparaît avant P2 : le tableau lu en P2 7:58 (1–0, première lecture de P2) compte déjà moins de buts que la feuille de P1. » (tableau d'équipes : « le tableau de score … que le tableau d'équipes de P1 »). Début de période conforme ou non lu : inchangé. Page Statistiques, page résultat, rapport (même `score_check`). Test `tests/test_end_of_period_gap_since_p3_1870.py` (3).
- [x] **P3-1860 EN-TÊTE « À VÉRIFIER : TABLEAU D'ÉQUIPES DIFFÉRENT DU TABLEAU DE SCORE LU … EN FIN DE P1 ET P2 » QUAND P2 N'AJOUTE AUCUN ÉCART** (sonde 626) **FAIT (passage 626)** : `analytics/scoreboard_clock.period_sheets_vs_board` : l'écart P2-1721 (fin de P1 non lue, tableau lu au début de P2 en dessous du fichier) n'était pas retenu comme écart de la période, la fin de P2 au même écart était redite comme nouvel écart (« Fin de P2 : tableau d'équipes, score cumulé de P1 à P2 2 – 1, … 1–1 — à vérifier ») et l'en-tête des pages résultat / rapport disait « en fin de P1 et P2 » (avec des feuilles lues en fin de P1 : « en fin de P1 ») → retenu quand les côtés sont connus et que le tableau n'est en avance pour aucune équipe : « Fin de P2 : même écart … (aucun écart nouveau dans cette période) », en-tête « … en fin de P1 ». Test `tests/test_board_behind_same_gap_next_end_p3_1860.py` (3).
- [x] **SONDE PASSAGE 626 (faite)** : `sonde_youtube_capture.py --feuilles ecart --tableaux ecart --sans-but-lille`, `--parties 2 --feuilles ecart --recapture courte-apres --recapture-partie 2`, `--parties 2 --tableaux ecart --avant-capture --sans-but-lille` (→ **P3-1860**), `sonde_deux_fichiers.py --feuilles ecart --tableaux ecart --lille-goal-unfilmed` : rien d'autre de faux. Note sonde : avec `--vitesse 2` (défaut), la recapture courte (28 s lus en 14 s, 47 Ko : fond uni très compressible) est refusée « Capture trop courte » (seuil 64 Kio de `capture_turbo_routes_v14` /finish) — artefact de la vidéo synthétique (une vraie capture d'onglet fait ~1–2 Mbit/s) ; utiliser `--vitesse 1` avec `--recapture`.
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

### 2026-12-30 ~04:40–05:30 UTC (passage 641)
- Audit : CI de main verte (4feb326) ; aucun item EN COURS ; sonde 641 marquée et poussée avant le code (numéros 2010–2019 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`) ; remote remis sur `aquametric-Waterpolo`.
- Items : **P3-2010** [x] (lacune 640), sonde 641 (3 sondes).
- Tests : 1 fichier ajouté (`test_prev_period_end_cited_p3_2010.py` (3)). Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 8 041 passés, 33 ignorés, 0 échec (22 min).
- Lacunes : (rien de faux, mineur) page résultat, chronologie : la variation de bandeau 1–0 → 1–1 entre la fin de Q1 et Q2 6:00 est datée « P1 0:00 (tableau) » dans la colonne temps de jeu alors que le détail dit que le but a pu être marqué au début de Q2 non filmé ; « Périodes détectées : Période 2 108,4 s → … » (reprise du chrono après 20 s figé) alors que Q2 est lue dès 93,1 s.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; lacunes 641 ci-dessus ; harmoniser la base du temps en tête (lacune 639).

### 2026-12-30 ~03:40–04:35 UTC (passage 640)
- Audit : CI de main verte (426ae52) ; aucun item EN COURS ; sonde 640 marquée et poussée avant le code (numéros 2000–2009 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`) ; remote remis sur `aquametric-Waterpolo`.
- Items : sonde 640 (2 sondes), **P3-2000** [x], **P3-2001** [x].
- Tests : 2 fichiers ajoutés (`test_end_unfilmed_team_reached_p3_2000.py` (3), `test_start_behind_one_team_p3_2001.py` (2)). Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 8 036 passés, 33 ignorés, 0 échec (21 min) sur P3-2000, 8 038 passés, 33 ignorés, 0 échec (20 min) sur P3-2001.
- Lacunes : (rien de faux) page résultat « Buts des feuilles de P1 à P2 … L'écart apparaît avant P2 : le tableau lu en P2 1:30 (1–0, première lecture de P2) … » alors que la fin de P1 est lue (P1 0:00, 1–0) : renvoyer à la fin de P1 lue serait plus précis.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; P3-1870 : citer la fin de période précédente lue quand elle existe ; sondes `--q2-fige` avec `--feuilles ecart` / `--code-lille`.

### 2026-12-30 ~02:40–03:35 UTC (passage 639)
- Audit : CI de main verte (35e0dfb) ; aucun item EN COURS ; sonde 639 marquée et poussée avant le code (numéros 1990–1999 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`) ; remote remis sur `aquametric-Waterpolo`.
- Items : sonde 639 (4 sondes, option `--q2-fige` ajoutée à `sonde_deux_fichiers.py`), **P3-1990** [x], **P3-1991** [x].
- Tests : 2 fichiers ajoutés (`test_gap_summary_wording_p3_1990.py` (2), `test_start_banner_quantity_p3_1991.py` (2)) ; 2 attentes mises à jour au nouveau libellé (renforcées). Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 8 031 passés, 33 ignorés, 0 échec (23 min) sur P3-1990, 8 033 passés, 33 ignorés, 0 échec (23 min) sur P3-1991.
- Lacunes : (rien de faux) lien YouTube commencé à Q1 1:30, durée non réglée (P3-1960 « sûr ») : la page Statistiques n'a pas de bandeau `#debutVideo` et le temps en tête compte le début non filmé (égalité 0–0, connue) sur 16:00, alors qu'un fichier commencé au même chrono, période bornée par une lecture, mesure le temps en tête à partir du début de la vidéo (3:00) : deux bases de mesure selon l'entrée, chacune dite ; feuilles par joueuse Q1 + Q2 : totaux de « Q1.csv » lus comme ceux du match (P1-1090, voulu, déjà connu).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; harmoniser la base du temps en tête quand le début de P1 non filmé est sûr mais non borné (lien / fichier) ; sondes `--q2-fige` avec `--lille-goal-unfilmed` et `--tableaux ecart`.

### 2026-12-30 ~01:40–02:35 UTC (passage 638)
- Audit : CI de main verte (35e0dfb) ; aucun item EN COURS ; P3-1980 marqué et poussé avant le code (numéros 1980–1989 réservés). Environnement : pip OK.
- Items : **P3-1980** [x] (lacune 637 : durée d'un morceau de fin de période non filmé harmonisée entre page Statistiques et page résultat).
- Tests : 1 fichier ajouté (`test_unfilmed_gap_lower_bound_p3_1980.py` (3)) ; 2 dicts exacts complétés (renforcés). Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 8 029 passés, 33 ignorés, 0 échec (20 min). Sonde `--q1-coupe 60 --feuilles ecart --tableaux juste` relancée : les deux pages disent « au moins 27 s ».
- Lacunes : aucune nouvelle (passage court : une seule sonde, la suite complète occupant la machine).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; sondes `--q1-coupe` avec `--tableaux` par quart, deux fichiers dont le second s'ouvre sur un chrono arrêté.

### 2026-12-30 ~00:40–01:25 UTC (passage 637)
- Audit : CI de main verte (f80e26f) ; aucun item EN COURS ; sonde 637 marquée et poussée avant le code (numéros 1970–1979 réservés). Environnement : pip OK. Vérification par la CI GitHub (branches `agent/p2-1970`, `agent/p3-1970`, dispatch) : ~25 min par passage de CI maintenant (plus 2–3 min) ; deux branches peuvent tourner en parallèle.
- Items : sonde 637 (8 sondes, correction de `--q1-coupe`), **P2-1970** [x], **P2-1971** [x], **P3-1970** [x], archivage du backlog (items P0 faits des passages 595–625, journaux avant le passage 629).
- Tests : 2 fichiers ajoutés (`test_period_end_gap_frozen_clock_p2_1970.py` (4), `test_assumed_start_quantity_p3_1970.py` (2)) ; tests ciblés (période / trou / diagnostic : 1 184 passés) ; CI GitHub verte sur 35e0dfb (P2-1970, P2-1971) et sur ad7f7d2 (P3-1970).
- Lacunes : (rien de faux) fin de période non filmée : la page Statistiques dit « P1 0:45 → fin de P1 (0:45 de jeu) » (chronos), la page résultat « au moins 42 s » (temps de vidéo écoulé entre les deux lectures retiré) : valeur exacte entre les deux, à harmoniser ; bandeau retiré pendant une pause : fin de Q1 non affirmée (voulu, prudent).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; harmoniser la durée d'un morceau de fin de période non filmé (Statistiques / résultat) ; sondes `--q1-coupe` avec `--tableaux` par quart et deux fichiers dont le second s'ouvre sur un chrono arrêté.

### 2026-12-29 ~23:40 – 2026-12-30 ~00:20 UTC (passage 636)
- Audit : CI de main en cours sur a8ae3ce au départ ; sonde 635 et P2-1950 marqués EN COURS (22:45 / 23:05) mais leurs commits (P2-1950, P3-1950, P3-1951) déjà poussés, sans journal au départ : le passage 635 a fini pendant ce passage (P3-1952 et journal poussés avant notre rebase ; tests ciblés relancés après rebase : 65 passés). Sonde 636 puis P3-1960 marqués et poussés avant le code (numéros 1960–1969 réservés). Archivage du backlog (> 150 Ko) repoussé pour ne pas entrer en conflit avec le passage 635.
- Items : sonde 636 (7 sondes), **P3-1960** [x], **P3-1961** [x].
- Tests : 2 fichiers ajoutés (`test_assumed_video_start_sure_p3_1960.py` (3), `test_period_goal_gaps_compensate_p3_1961.py` (3)). Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) sur 45ca17c : 8 018 passés, 33 ignorés, 0 échec (18 min). Les deux items vérifiés de bout en bout par sonde relancée.
- Lacunes : (rien de faux) sondes : `sonde_un_fichier_pause.py --q1-coupe N` ne coupe plus Q1 (à corriger dans la sonde) ; une capture courte refaite APRÈS la capture complète remplace celle-ci (dit : « dernière capture du lien plus courte qu’une capture précédente », voulu).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; archiver le backlog (> 150 Ko) ; sondes `--feuilles ecart` (par quart) avec `--tableaux` par quart et `--lille-goal-unfilmed`.

### 2026-12-29 ~22:40 – 2026-12-30 ~00:05 UTC (passage 635)
- Audit : CI de main verte (e67e08d) ; aucun item EN COURS ; sonde 635 puis P2-1950 marqués et poussés avant le code (numéros 1950–1959 réservés). Environnement : pip OK. Suite complète lancée dans un worktree (`git worktree add`) pendant le code ; les sondes en parallèle la ralentissent (~25 min au lieu de 20).
- Items : sonde 635 (7 sondes), **P2-1950** [x], **P3-1951** [x], **P3-1950** [x], **P3-1952** [x].
- Tests : 3 fichiers ajoutés (`test_all_goals_shifted_p2_1950.py` (5), `test_period_check_other_file_agrees_p3_1950.py` (4), `test_journal_note_after_dating_p3_1952.py` (2)). Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) sur 693c6d9 : 8 006 passés ; sur a8ae3ce : 8 012 passés ; sur 11e7fc6 : 8 014 passés, 33 ignorés, 0 échec (~23 min chacune).
- Lacunes : (rien de faux) l'en-tête « Score final 3 – 1 (feuille par joueuse importée ; à vérifier : le tableau d'équipes importé dit 2 – 1 …) » ne dit pas que ce tableau (2 – 1) égale aussi le score codé et le dernier score lu (dit dans la section par P3-1950). La section « Actions annotées » n'affiche, après datation au tableau, que la note automatique « période/chrono lus au tableau (vidéo) » (provenance utile, mais pas une annotation de l'utilisatrice).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; sondes `--xml-decalage` négatif avec `--parties 2 --recapture`, `sonde_deux_fichiers.py --doublon xml2 --feuilles mt-ecart --tableaux mt-juste`.

### 2026-12-29 ~21:40–23:00 UTC (passage 634)
- Audit : CI de main verte (dbbf85d) ; aucun item EN COURS ; sonde 634 puis P2-1940 marqués et poussés avant le code (numéros 1940–1949 réservés). Environnement : pip OK ; machine à 2 cœurs : ne pas lancer de sondes pendant la suite complète (elle passe de ~20 à ~50 min).
- Items : sonde 634 (7 sondes), **P2-1940** [x], **P3-1940** [x].
- Tests : 2 fichiers ajoutés (`test_end_unfilmed_already_reached_p2_1940.py` (3), `test_board_goal_coded_chrono_here_p3_1940.py` (2)) ; `test_video_end_unfilmed_p2_1455` : dict exact complété par `score` (renforcé). Suite complète locale (measurement_recovery / ocr_lazy désélectionnés)  sur 96ed1bf : 8 003 passés, 33 ignorés, 0 échec (20 min).
- Lacunes : (rien de faux) « But lu au tableau … sans but codé » n'est contrôlé que dans la partie couverte par le codage (premier → dernier instant codé ± 20 s) : avec une timeline décalée, le but de la fin n'est dit que par le contrôle du chrono codé (asymétrie voulue, le contrôle du chrono le nomme).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; sondes `--lille-goal-unfilmed` avec tableaux de mi-temps et `--dater-fin`, `sonde_youtube_capture.py --recapture` avec `--xml-decalage`.

### 2026-12-29 ~20:40–21:40 UTC (passage 633)
- Audit : CI de main en cours sur 84be027 au départ (Web Smoke vert) ; aucun item EN COURS ; sonde 633 marquée et poussée avant le code (numéros 1930–1939 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`). Suite complète lancée dans un worktree (`git worktree add /tmp/.../wt HEAD`) pour pouvoir coder pendant qu'elle tourne.
- Items : sonde 633 (9 sondes), **P3-1930** [x], **P3-1931** [x], **P2-1930** [x], **P3-1932** [x].
- Tests : 4 fichiers ajoutés (`test_part_capture_span_at_cursor_p3_1930.py` (2), `test_half_label_board_ahead_p3_1931.py` (2), `test_shifted_timeline_team_hint_p2_1930.py` (3), `test_final_score_team_sheet_above_box_p3_1932.py` (2)) ; 2 attentes de texte exact mises à jour au nouveau libellé (P2-1692 mi-temps, P2-1217 source nommée) — mêmes contrôles, rien d'affaibli. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) sur e139b60 : 7 998 passés, 33 ignorés, 0 échec (18 min).
- Lacunes : (rien de faux) timeline décalée de +30 s sur 2 buts : dits un par un (seuil de 3 événements de l'« écart constant » voulu) ; capture au curseur : la page Statistiques ne dit pas « début de P1 non filmé » (voulu, P2-1920 : codable sur le lecteur du lien).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; sondes `--xml-decalage` combinées à `--parties 2` et aux feuilles, `sonde_deux_fichiers.py --doublon video-reenc` avec feuilles de mi-temps.

### 2026-12-29 ~19:40–20:40 UTC (passage 632)
- Audit : CI de main verte (25a5fc6) ; aucun item EN COURS ; sonde 632 marquée et poussée avant le code (numéros 1920–1929 réservés). Environnement : pip OK. Remote : `https://github.com/azertyuiop95200/aquametric-Waterpolo.git` (l'ancien nom redirige).
- Items : sonde 632 (3 sondes), **P3-1920** [x], **P2-1920** [x].
- Tests : 2 fichiers ajoutés (`test_final_score_below_coded_p3_1920.py` (2), `test_capture_start_at_cursor_p2_1920.py` (4)) ; aucun test existant modifié. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 989 passés, 33 ignorés, 0 échec (30 min).
- Lacunes : (rien de faux) feuilles de mi-temps, fin de match non lue : le contrôle P2-1692 s'intitule « P3 (fin de P4 non lue au tableau) » (période de la lecture + fin de la mi-temps) — « MT2 (fin de P4 non lue …) » serait plus clair ; la liste des parties de la page résultat dit « 1:30 lues » sans « de 7:45 à 9:15 » pour une capture au curseur.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; sondes `--debut` combinées aux feuilles de mi-temps et `--recapture courte-avant`, libellé « MT2 » du contrôle P2-1692.

### 2026-12-29 ~18:40–19:50 UTC (passage 631)
- Audit : CI de main verte (39d0324) ; aucun item EN COURS ; sonde 631 marquée et poussée avant le code (numéros 1910–1919 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`). Remote mis à jour vers `aquametric-Waterpolo` (nom actuel).
- Items : sonde 631 (8 sondes), **P2-1910** [x], **P3-1910** [x].
- Tests : 2 fichiers ajoutés (`test_short_capture_with_cursor_p2_1910.py` (2), `test_board_doubt_team_sheet_fallback_p3_1910.py` (3)) ; aucun test existant modifié. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 983 passés, 33 ignorés, 0 échec (24 min, sans sonde en parallèle — avec sondes en parallèle, deux fois plus lent).
- Lacunes : (rien de faux) avec des feuilles de mi-temps et un codage partiel de MT1, l'écart score importé / codé n'est pas comparé aux périodes non codées du tableau d'équipes de période (P3-1790 ne regarde que le fichier qui donne le score) ; la borne « si les périodes durent plus de 2:32 » (lacune 630) reste prudente, voulu (une vidéo YouTube montée peut couper la fin de période).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; sondes `--debut` combinées à `--recapture-partie 2`, `sonde_un_fichier_pause.py` avec `--tableaux mt-*` et `--q3-codage`.

### 2026-12-29 ~17:40–18:35 UTC (passage 630)
- Audit : CI de main en cours sur a99cf27 au départ (c3dd7ca vert) ; aucun item EN COURS ; sonde 630 marquée et poussée avant le code (numéros 1900–1909 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : sonde 630 (3 sondes), **P2-1900** [x], **P3-1900** [x].
- Tests : 2 fichiers ajoutés (`test_junction_after_short_part_p2_1900.py` (2), `test_period_end_pending_capture_p3_1900.py` (2)) ; aucun test existant modifié ; voisins verts. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 978 passés, 33 ignorés, 0 échec (23 min).
- Lacunes : (rien de faux) la borne « si les périodes durent plus de 2:32 » des candidats de jonction (`autonomous_engine._across_period_jump_note`) est prudente (temps restant de Qp non retiré) — juste, mais faible.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; sondes YouTube `--recapture` combinées à `--debut`, `--avant-capture`, feuilles de mi-temps.

### 2026-12-29 ~16:40–17:35 UTC (passage 629)
- Audit : CI de main verte (c3dd7ca) ; aucun item EN COURS ; sonde 629 marquée et poussée avant le code (numéros 1890–1899 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : sonde 629 (6 sondes), **P3-1890** [x], **P3-1891** [x].
- Tests : 2 fichiers ajoutés (`test_uncoded_gap_period_file_p3_1890.py` (3), `test_partial_player_sheet_vs_team_sheet_p3_1891.py` (2)) ; 1 cas de `test_uncoded_gap_unfilmed_end_p3_1850` réécrit (voir P3-1890) ; voisins verts. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 974 passés, 33 ignorés, 0 échec (31 min, sondes en parallèle).
- Lacunes : (rien de faux) avec une capture courte de la partie 1, « P1 (fin de période non lue au tableau) » pourrait dire « pas encore capturée ».
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~98 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; sondes feuilles par joueuse partielles (q12) combinées aux autres options, YouTube avec `--debut` et feuilles.
