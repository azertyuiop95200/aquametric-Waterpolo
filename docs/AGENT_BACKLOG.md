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

> **Archivage (passages 433, 461, 483, 504 et 520)** : les items P0 terminés jusqu'à P2-1330 (passage 520), P2-1213 / P1-975 (journaux jusqu'au passage 511) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [x] **P1-1438 SÉANCE DE TIRS AU BUT : TIREUSE EXCLUE POUR LE RESTE DU MATCH / MÊME BONNET DEUX FOIS DANS LES 5 PREMIERS TIRS : SILENCIEUX** (passage 535, sonde `compute` : #5 avec 3 fautes personnelles tire en séance → rien ; #5 codée sur les tirs 1 et 4 de son équipe → rien) `analytics/consistency._shootout_shooter_checks` (appelé par `shootout_checks`) : (a) tireuse exclue pour le reste du match (`events.definitive_foul` dans l'ordre du jeu : 3e faute, exclusion définitive / brutalité notée) → « Séance de tirs au but : N tirs codés pour une joueuse exclue pour le reste du match (1er : Nice #5, exclue à P3 04:00) … bonnet de la tireuse ou fautes à vérifier » ; (b) même bonnet sur ≥ 2 des 5 premiers tirs d'une équipe → « … les 5 premiers tirs sont tirés par 5 joueuses différentes (annexe 3 art. 1.4.1) ». Mort subite (au-delà du 5e tir) : jamais signalé (règle de répétition incertaine). Rien retiré. `tests/test_shootout_shooter_eligibility_p1_1438.py` (3 tests, 2 échouent sans le correctif).
- [x] **P2-1437 POSSESSION / PASSE DE L'ÉQUIPE QUI VIENT DE MARQUER < 3 s APRÈS SON BUT : SILENCIEUX** (passage 534, sonde `checks` : but de A à 05:00 + possession de A à 04:59 → rien) `analytics/consistency.py` contrôle 10 quater (même règle que 10 bis / P2-1435) : possession ou passe de la même équipe 0 < écart < 3 s après son but, même période, aucune ligne adverse entre les deux → « … après un but, l'adversaire remet en jeu au centre avec le ballon : équipe de la ligne ou chrono à vérifier ». Exclus (pourraient être la ligne du but saisie en retard) : possession d'issue « but », passe vers la buteuse ; aussi action adverse entre les deux, 3 s ou plus. Rien corrigé. `tests/test_ball_after_own_goal_p2_1437.py` (2 tests).
- [x] **P2-1436 RELANCE CODÉE POUR L'ÉQUIPE QUI VIENT DE TIRER : SILENCIEUX** (passage 534, sonde `checks` : tir de A arrêté à 05:00 + relance de la gardienne #1 de A à 04:59 → rien) `analytics/consistency.py` contrôle 10 ter : relance de l'équipe T entre 1 s avant et 3 s après un tir de T « arrêt » / « hors cadre » / « but » (même période), sans relance adverse à ≤ 3 s → « N relances codées pour l'équipe qui vient de tirer (1re : …) — après ce tir, le ballon revient à l'adversaire (gardienne, ou remise en jeu au centre après un but) : équipe de la relance inversée ? ». Tir contré (ballon disputé), relance adverse, relance des deux équipes, 4 s : rien. Rien inversé. `tests/test_relance_after_own_shot_p2_1436.py` (2 tests).
- [x] **P2-1434 TIRS DES DEUX ÉQUIPES AU MÊME INSTANT (≤ 1 s) : SILENCIEUX** (passage 534, sonde `checks` : but de A + tir arrêté de B à 05:00 → rien) `analytics/consistency.py` contrôle 10 : tirs A et B à ≤ 1 s, même période, hors tirs au but → « N paires de tirs codées pour les deux équipes au même instant (1re : …) — un tir adverse ne peut pas suivre un tir d'aussi près : équipe d'une ligne inversée ou chrono à vérifier ». 2 s (contre-attaque éclair), autre période : rien. Rien corrigé. `tests/test_shots_both_teams_p2_1434.py` (2 tests).
- [x] **P2-1435 TIR DE L'ÉQUIPE QUI VIENT DE MARQUER < 3 s APRÈS SON BUT, SANS ACTION ADVERSE : SILENCIEUX** (passage 534 ; le contrôle 4a / P1-57 ne regardait que deux BUTS) contrôle 10 bis : tir non marqué de la même équipe 0 < écart < 3 s après son but, même période, aucune ligne adverse codée entre les deux → « … après un but, l'adversaire remet en jeu au centre : chrono ou équipe du tir à vérifier ». Action adverse entre les deux, 3 s ou plus, tir arrêté AVANT le but (rebond) : rien. Rien corrigé. Mêmes tests (2 tests).
- [x] **P2-1433 RELANCE (ACTION DE GARDIENNE) CODÉE POUR UNE JOUEUSE DE CHAMP : SILENCIEUX** (passage 533, sonde `checks` : relance de « #7 » → rien) contrôle 2a de P2-1431 étendu : bonnets de gardienne pris aussi dans la colonne « joueur » des relances (même équipe) ; même règle sûre (gardienne 1 / 13 / 15 aussi codée, ou ≥ 3 bonnets de champ) ; détail « #7 (1 tir, 1 relance) ». Rien corrigé. `tests/test_relance_field_cap_p2_1433.py` (3 tests).
- [x] **P2-1432 CONTRE CODÉ AU MÊME INSTANT QU'UN BUT ADVERSE (SANS AUTRE TIR) : SILENCIEUX** (passage 533, sonde `checks` : but de A + contre de B à 05:00 → rien) `analytics/consistency.py` contrôle 8 bis : contre à ≤ 1 s (même période) de tirs adverses tous « but » → « N contres codés au même instant qu'un but adverse, sans autre tir à cet instant (1er : …) — un tir contré ne finit pas au fond : issue du tir ou contre à vérifier ». Tir « contre » / « hors cadre » / « arrêt » (déviation possible), autre tir non marqué au même instant, > 1 s, autre période : rien. Rien corrigé. `tests/test_block_on_goal_p2_1432.py` (2 tests).
- [x] **P2-1431 GARDIENNE D'UN TIR CODÉE AVEC UN BONNET DE JOUEUSE DE CHAMP (CODAGE) : SILENCIEUX** (passage 533, sonde `checks` : tirs de Nice arrêtés par « gardienne 7 » de Lille à côté de la gardienne #1 → rien) `analytics/consistency.py` contrôle 2a : « Lille : gardienne codée avec un bonnet de joueuse de champ (#7 (2 tirs)) — les gardiennes portent les bonnets 1 et 13 : bonnet d'une autre joueuse saisi dans la colonne « gardienne » ? Tableau des gardiennes à vérifier ». Seulement si sûr : gardienne 1 / 13 / 15 aussi codée pour l'équipe, ou ≥ 3 bonnets de champ ; une seule gardienne non réglementaire : rien. Hors 1–14 : contrôle 2 (inchangé). Rien corrigé. `tests/test_keeper_field_cap_coding_p2_1431.py` (3 tests).
- [x] **P2-1430 ARRÊTS / BUTS ENCAISSÉS SUR UNE JOUEUSE DE CHAMP (FEUILLE DE TOTAUX) : SILENCIEUX** (passage 533) `analytics/box_score.py::keeper_checks` (branché dans `match_stats_routes.py` après `cap_checks`) : joueuse de bonnet 2–12 / 14 avec arrêts ou buts encaissés > 0 → « Lille : arrêts / buts encaissés de gardienne sur une joueuse de champ (#7 (3 arrêts)) — les gardiennes portent les bonnets 1 et 13 : à vérifier (colonne décalée ? contres saisis en « arrêts » ?) ». Seulement si sûr : gardienne 1 / 13 / 15 de l'équipe aussi renseignée, ou ≥ 3 joueuses de champ concernées ; 1–2 bonnets non réglementaires sans gardienne 1 / 13 : rien (numérotation propre à la compétition). Rien retiré. `_SINGULAR` : « 1 arrêt ». `tests/test_box_field_player_saves_p2_1430.py` (4 tests, dont rapport `/statistiques`).
- [x] **P2-1429 DUEL CODÉ « GAGNÉ » (OU « PERDU ») POUR LES DEUX ÉQUIPES AU MÊME INSTANT : SILENCIEUX** (passage 532, sonde `checks`) `analytics/consistency.py` contrôle 9 : duels A et B à ≤ 1 s (même période) avec la même issue → « N duels codés avec la même issue par les deux équipes au même instant … issue d'une ligne inversée ? ». Issues opposées, > 1 s, autre période, même équipe : rien. Rien corrigé. `tests/test_duel_same_outcome_both_teams_p2_1429.py` (2 tests).
- [x] **P1-1428 CONTRE CODÉ POUR L'ÉQUIPE DONT LE TIR EST CONTRÉ / INTERCEPTION CODÉE POUR L'ÉQUIPE QUI PERD LE BALLON (MÊME INSTANT) : SILENCIEUX** (passage 532, sonde `checks` : « tir contré de A + contre de A » → rien) `analytics/consistency.py` contrôle 8 : contre à ≤ 1 s d'un tir « contre » de la même équipe, interception à ≤ 2 s d'une perte de la même équipe, sans la ligne adverse à cet instant → « … équipe inversée ? Contres / interceptions comptés à la mauvaise équipe ». Lignes des deux équipes au même instant, contre isolé, tir non contré : rien. Rien inversé. `tests/test_block_steal_same_team_p1_1428.py` (3 tests).
- [x] **P2-1427 MÊME TIREUSE, DEUX TIRS AU MÊME INSTANT AVEC DES ISSUES DIFFÉRENTES (ex. hors cadre + but) : SILENCIEUX** (passage 532 ; P2-1424 ne regardait que la même issue) `analytics/consistency.py` contrôle 4 ter : « Nice #5 : tirs aux issues différentes (but / hors cadre) codés au même instant (P1 05:00) (et N autres cas) — un seul tir codé deux fois avec deux issues ? … à vérifier » (1er cas dans l'ordre du match). Autre tireuse / instant / équipe / période, même issue (4 bis) : rien ici. Rien retiré. `tests/test_same_shot_two_outcomes_p2_1427.py` (2 tests).
- [x] **P2-1426 TIR DE PENALTY DE L'ÉQUIPE QUI VIENT DE CONCÉDER LE PENALTY (ÉQUIPE INVERSÉE) : SEULEMENT « FAUTES PROBABLEMENT NON CODÉES »** (passage 531) `analytics/consistency.py` contrôle 4c ter : tir « penalty » dont toutes les fautes de penalty codées dans les 30 s précédentes (même période) sont de l'équipe qui tire → « … équipe du tir ou de la faute inversée ? ». Fautes des deux équipes, > 30 s, autre période, aucune faute : rien. Rien inversé. `tests/test_penalty_shot_by_conceding_team_p2_1426.py` (2 tests).
- [x] **P1-1425 JOUEUSE EXCLUE CODÉE EN 2E JOUEUSE (PASSEUSE D'UN BUT, RECEVEUSE, PROVOCATRICE) : SILENCIEUX** (passage 531, sonde `checks` : 3e faute de #5 à 05:00 puis but de #7 passe décisive de #5 à 04:00 → rien ; idem pendant les 20 s) `analytics/consistency.py` contrôle 1d : 2e joueuse (équipe via `_second_player_team`) exclue pour le reste du match (3e faute ou note définitive) avant l'action → signalé, y compris provocatrice ; passeuse / receveuse dans ses 20 s sans but ni changement de possession codé entre les deux (sortie de 1b) → signalé ; tolérance de 3 s sur un but (P1-1422). Faute provoquée pendant les 20 s : non signalée (son équipe a sans doute repris le ballon, réentrée). Rien corrigé. `tests/test_excluded_second_player_p1_1425.py` (3 tests).
- [x] **P2-1424 MÊME TIR NON MARQUÉ (MÊME TIREUSE, MÊME ISSUE) CODÉ DEUX FOIS AU MÊME INSTANT : SILENCIEUX** (passage 531, sonde `checks` : deux lignes « 1,6:00,A,5,tir,arret » → rien ; tirs, arrêts, cadrés comptés en trop ; les buts avaient déjà le contrôle 4) `analytics/consistency.py` contrôle 4 bis : « Nice #5 : 2 tirs « arrêt » codés au même instant (P1 06:00) (et N autres cas) — doublon probable … à vérifier ». Rien fusionné. Autre tireuse / issue / instant / équipe, buts : rien ici. `tests/test_same_shot_coded_twice_p2_1424.py` (2 tests).
- [x] **P1-1423 MÊME EXCLUSION (OU MÊME PENALTY CONCÉDÉ) DE LA MÊME JOUEUSE CODÉE DEUX FOIS (MÊME INSTANT OU PENDANT SES 20 S) : SILENCIEUX, 2 FAUTES PERSONNELLES COMPTÉES** (passage 531, sonde `checks` : deux lignes « 1,6:00,A,5,exclusion » → rien, 3e faute avancée) `analytics/consistency.py` contrôle 1c : même type, même joueuse, même période, ≤ 20 s (18 s règles 2025), sans but ni changement de possession codé entre les deux (même sortie que 1b) → « 1 faute personnelle peut-être codée deux fois (… exclusion au même instant / à 5 s d'écart …) — doublon probable : 2 fautes personnelles comptées, à vérifier ». Rien fusionné. Exclusion + penalty au même instant (brutalité, P1-1050), autre joueuse, après réentrée : rien. `tests/test_personal_foul_coded_twice_p1_1423.py` (2 tests).
- [x] **P1-1422 JOUEUSE EXCLUE QUI MARQUE ELLE-MÊME PENDANT SES 20 S D'EXCLUSION : NON SIGNALÉ** (passage 531, sonde `checks` : « exclusion #5 à 06:00, but de #5 à 05:50 » → rien, alors que le même tir arrêté était signalé : le contrôle 1b s'arrêtait sur le but avant de regarder la tireuse) `analytics/consistency.py` contrôle 1b : l'action de la joueuse exclue est regardée avant la sortie « but / changement de possession » ; son propre but dans les 3 dernières secondes de l'exclusion reste accepté (chrono à la seconde, réentrée juste avant ; cas du test existant `test_clean_coding_has_no_issue`, but à 20 s pile). But d'une coéquipière ou ballon récupéré avant : rien. `tests/test_excluded_player_own_goal_p1_1422.py` (3 tests, le 1er échoue sans le correctif).
- [x] **P2-1421 FEUILLE / TABLEAU DE TOTAUX : BUTS (TIRS) EN SUPÉRIORITÉ + SUR PENALTY + EN CONTRE-ATTAQUE > BUTS (TIRS) AU TOTAL ACCEPTÉ SANS UN MOT** (passage 530, sonde `parse_files` : « 1 + 1 + 1 pour 2 buts » sans erreur ; une situation SEULE au-dessus du total était déjà refusée) `analytics/box_score.situation_sum_checks` (branché dans `match_stats_routes._box_score_html`) : « Lille #3 : buts 1 en supériorité + 1 en penalty + 1 en contre-attaque = 3, plus que ses 2 buts au total (une seule situation par but) — à vérifier » ; `analytics/team_sheet` : même contrôle par équipe (somme, aussi une seule situation). Ligne gardée, rien corrigé. `tests/test_situation_sum_over_total_p2_1421.py` (3 tests dont rapport /statistiques).
- [x] **P1-1420 FEUILLE / TABLEAU DE TOTAUX : PENALTIES TIRÉS (OU BUTS SUR PENALTY) D'UNE ÉQUIPE > PENALTIES CONCÉDÉS PAR L'ADVERSAIRE, BUTS EN SUPÉRIORITÉ > EXCLUSIONS COMMISES ADVERSES : ACCEPTÉS SANS UN MOT** (passage 530, suite P1-1418 / P1-1419) `analytics/box_score._situation_cross_checks` (appelé par `team_cross_checks`) : penalties tirés (sinon buts pen.) de T > penalties concédés de O (toutes ses lignes) → « … (chaque penalty suit une faute adverse) — à vérifier (séance de tirs au but comptée ? colonnes décalées ?) » ; buts sup. de T > exclusions commises de O (complètes) → « … (un but met fin à l'exclusion, sauf brutalité) — à vérifier ». `analytics/team_sheet` : mêmes contrôles dans « verifier ». Rien n'est corrigé ; sens inverse jamais signalé. `tests/test_penalty_powerplay_cross_checks_p1_1420.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-1419 TABLEAU DE TOTAUX PAR ÉQUIPE : AUCUN CONTRÔLE ENTRE LES DEUX ÉQUIPES (arrêts + buts adverses > tirs adverses, passes décisives > buts, provoquées / obtenus > commis adverses, sprints > 4)** (passage 529, suite P1-1418) `analytics/team_sheet.checks` : mêmes contrôles que la feuille par joueuse, dits dans « Tableau de totaux par équipe : à vérifier » (`verifier`) ; rien n'est corrigé. Sens inverse (moins de provoquées que de commises) jamais signalé. `tests/test_team_sheet_cross_checks_p1_1419.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P1-1418 FEUILLE DE TOTAUX : CONTRÔLES CROISÉS D'ÉQUIPE MANQUANTS** (passage 529, sonde `parse_files` : 7 passes décisives pour 3 buts, 8 sprints → « aucune incohérence ») `analytics/box_score.team_cross_checks` (branché dans `match_stats_routes._box_score_html` avec `foul_checks` / `cap_checks`) : passes décisives d'une équipe > ses buts (buts complets : toutes ses lignes ou `_box_goals` complétés par le tableau d'équipes) ; exclusions provoquées > exclusions commises par l'adversaire et penalties obtenus > concédés par l'adversaire (côté adverse complet ; côté gauche partiel permis) ; sprints des deux équipes > périodes (4, ou la plus haute période codée si prolongation). Sens inverse jamais signalé (exclusion non attribuée). `tests/test_box_team_cross_checks_p1_1418.py` (3 tests dont rapport /statistiques).
- [x] **P1-1417 FEUILLE DE TOTAUX : BUTS > TIRS DANS UNE SITUATION (« Buts sup. 2 / Tirs sup. 1 », penalty, contre-attaque) ACCEPTÉ SANS UN MOT** (passage 528, sonde `box_score.parse_files`) `analytics/box_score._shot_order_error` : buts ≤ tirs dans chaque situation, ligne refusée avec le motif (« 2 buts pour 1 tirs en supériorité (buts ≤ tirs) ») comme buts > tirs au total ; vaut aussi pour les colonnes réunies depuis deux fichiers. `tests/test_box_situation_goals_over_shots_p1_1417.py` (2 tests).
- [x] **P2-1416 FEUILLE DE TOTAUX : BONNET HORS 1–14 (« 0 », « 21 », « 15 ») ACCEPTÉ SANS UN MOT** (passage 528, même sonde ; le codage le signale déjà, consistency contrôle 2) `analytics/box_score.cap_checks` (branché avec `foul_checks`) : « Lille : bonnets #0, #21 sur la feuille, hors 1–14 — à vérifier » (+ « le 15 n'existe que pour une 3e gardienne, dans certains tournois », P3-890) ; ligne gardée, rien corrigé. Bonnets lettrés (« 1A ») / noms : rien. `tests/test_box_cap_range_p2_1416.py` (2 tests).
- [x] **P1-1415 FEUILLE DE TOTAUX : PLUS DE 3 FAUTES PERSONNELLES POUR UNE JOUEUSE (« Exclusions 4 », exclusions + penalties concédés = 4, « Fautes personnelles 5 ») AFFICHÉ SANS UN MOT** (passage 528, même sonde) `analytics/box_score.foul_checks` (branché dans `match_stats_routes` à côté de `conceded_checks`) : fautes = colonne « fautes personnelles » si donnée, sinon exclusions commises + penalties concédés ; > 3 → « … plus que les 3 fautes personnelles possibles (la 3e exclut pour le reste du match) — à vérifier (exclusions provoquées ? colonne décalée ?) » dans la section « Feuille de match importée ». 3 : inchangé (⛔). Rien n'est corrigé. `tests/test_box_too_many_fouls_p1_1415.py` (2 tests).
- [x] **P1-1414 FEUILLE DE TOTAUX : ARRÊTS + BUTS ADVERSES > TIRS ADVERSES (sans colonne « tirs cadrés ») : « AUCUNE INCOHÉRENCE », % D'ARRÊTS AFFICHÉ SUR UN DÉNOMINATEUR IMPOSSIBLE** (passage 528, sonde TestClient /stats/import/new d'une feuille Équipe / Bonnet / Nom / Buts / Tirs / Exclusions / Arrêts : 9 arrêts + 4 buts de Nice pour 11 tirs de Nice → « Arrêts % 69 % (9/13) » et « Aucune incohérence détectée ») `analytics/box_score._saves_over_shots` (appelé par `conceded_checks` et `key_points`) : arrêts de T + buts subis (buts encaissés des gardiennes s'ils sont donnés, sinon buts de l'adversaire si toutes ses lignes les donnent) > tirs de l'adversaire (toutes ses lignes les donnent, sinon rien) → « … tirs subis, plus que les N tirs … — à vérifier ; % d'arrêts non fiable » dans les points clés et la section « Feuille de match importée » ; si tirs cadrés complets, le contrôle P2-494 (plus strict) reste seul. Rien n'est corrigé. `tests/test_box_saves_over_shots_p1_1414.py` (4 tests, 2 échouent sans le correctif).
- [x] **P1-1413 CHRONO / TEMPS ÉCOULÉ / video_s EXPORTÉ D'EXCEL EN FRACTION DE JOURNÉE (« 0.003472222 » = 5:00, « 0.3125 » = « 7:30 » saisi puis compté en h:mm) : LU COMME 0,003 s / 0,31 s SANS UN MOT** (passage 527, sonde `merge_csv_files` d'un classeur dont la case chrono est un nombre sans format d'heure : action placée à la dernière seconde de la période) `analytics/events._excel_day_fraction` (dans `parse_clock`) : nombre < 1 à ≥ 3 décimales (point ou virgule ; un tableau affiche au plus les centièmes) → ligne refusée avec la lecture probable, JAMAIS appliquée (« sans doute 5:00 (saisi 0:m:ss) » et / ou « 7:30 (saisi m:ss, compté en heures:minutes) », seulement si elle tombe sur une seconde entière ≤ 20 min) ; temps écoulé : même motif (`app_bridge._elapsed_to_clock`) ; `events._number('video_s')` : idem, lecture h:mm:ss. « 0.5 », « 0.05 », « 12.345 », m:ss : inchangés. `tests/test_excel_day_fraction_clock_p1_1413.py` (4 tests, échouent sans le correctif). Décidé aussi (sans code) : « 5m penalty missed » / « Shot missed » anglais = hors cadre, gardé (les flux anglais distinguent « Saved » et « Missed »).
- [x] **P2-1412 LIGNE DÉDOUBLÉE À LA LECTURE (BRUTALITÉ = EXCLUSION + PENALTY CONCÉDÉ, « Exclusion + penalty ») PUIS REFUSÉE (équipe « Away » sans « Notre équipe », chrono…) : MÊME MOTIF ÉCRIT DEUX FOIS, LIGNE COMPTÉE DEUX FOIS DANS LES REJETS** (passage 526, sonde `merge_csv_files` d'un play-by-play anglais Home / Away) `analytics/app_bridge._merge_rows` : `_drop_twin_rejection` retire un motif identique (même fichier, même n° de ligne) produit par la copie de la même ligne, jamais quand un penalty nu est mis en attente (index d'erreur gardé, P2-290) ; brutalité déjà en erreur non dédoublée. Ligne valide : toujours 2 événements. `tests/test_split_row_single_rejection_p2_1412.py` (3 tests, 2 échouent sans le correctif).
- [x] **P2-1410 EN-TÊTES DE GABARIT AVEC LES VALEURS ATTENDUES ENTRE PARENTHÈSES (« Équipe (A/B) », « Période (1-4) », « Résultat (but/arrêt/raté) », « Cap (1-13) ») : COLONNES NON LUES, FICHIER ENTIER REFUSÉ** (passage 523, même sonde) `analytics/app_bridge._hinted_header` (appelé par `_canon_header`) : indication entre PARENTHÈSES retirée seulement si l'en-tête devant est connu (hors temps : « Chrono (min) » reste non lu), que l'indication ressemble à une liste / un format (« / », « , », « - », chiffre, « … », « ou », « à », « nom », « n° », « texte libre ») et ne nomme aucune autre colonne (« Joueuse (passeuse/receveuse) », « Joueur (passeur) » : non lues). Crochets exclus : « player [2 objets] » = liste JSON aplatie (P1-230 ; 1er essai avec crochets → test P1-230 rouge, corrigé). `tests/test_hinted_template_headers_p2_1410.py` (3 tests).
- [x] **P2-1409 COLONNE « Play » (EXPORTS PLAY-BY-PLAY : « Quarter, Clock, Team, Cap, Play, Result ») : FICHIER ENTIER REFUSÉ « colonnes obligatoires absentes : type »** (passage 523, même sonde) `analytics/app_bridge.HEADER_SYNONYMS['play'] = 'type'` + `WEAK_HEADERS` : lue comme type SEULEMENT sans autre colonne de type ; à côté de « Event » / « Action » (souvent un n° d'action), ignorée sans contrôle de contradiction (jamais de ligne rejetée pour « Play = 2 »). `tests/test_play_header_p2_1409.py` (2 tests).
- [x] **P2-1408 EN-TÊTE DE TEMPS AVEC UNITÉ / FORMAT (« Temps restant (s) », « Chrono (mm:ss) », « Temps vidéo (s) ») : COLONNE NON LUE, FICHIER ENTIER REFUSÉ** (passage 523, sonde `merge_csv_files` d'en-têtes d'exports : « colonnes obligatoires absentes : chrono ») `analytics/app_bridge._canon_header` + `_TIME_UNIT_SUFFIX` : suffixe secondes (s, sec, secondes, en secondes…) ou format (mm:ss, m:ss, hh:mm:ss) retiré SEULEMENT si le reste est un en-tête de temps connu (chrono, temps écoulé, vidéo) ou un temps ambigu (« Time (s) » → sens demandé, jamais deviné). « Chrono (min) » (minutes entières) et « Joueur(s) » inchangés. Valeurs déjà lues en secondes / m:ss par `parse_clock`. `tests/test_time_header_unit_suffix_p2_1408.py` (4 tests, 3 échouent sans le correctif).
- [x] **P1-1405 SÉANCE DE TIRS AU BUT : ÉQUIPE SANS AUCUN TIR CODÉ AFFICHÉE « 0/0 », VAINQUEUR AFFIRMÉ ALORS QUE LE SCORE DU MATCH N'EST PAS À ÉGALITÉ** (passage 522, sonde TestClient /stats/import/new : journal français « TAB » avec un seul tir au but de Granville, match 3–1 → en-tête « Tirs au but : 1/– – 0/0 — vainqueur : Granville », tableur « vainqueur oui », alors que la cohérence disait déjà « séance codée … pas d'égalité ») `analytics/events.shootout_summary` : équipe sans aucun tir dans la séance → `tirs_mesures` False (« 0/– ») ; `analytics/report.py` : note « Aucun tir de la séance codé pour … », et score codé du match non nul → « X devant, vainqueur non affirmé : le score codé du match est a–b (pas d'égalité …) » ; `analytics/stats_export._shootout_rows` : vainqueur vide dans ce cas. `tests/test_shootout_team_without_shots_p1_1405.py` (5 tests).
- [x] **P2-1407 JOURNAL AVEC UNE COLONNE « Temps match » (TEMPS DEPUIS LE DÉBUT DU MATCH, SANS COLONNE PÉRIODE) : COMPTÉ COMME FEUILLE DE TOTAUX SANS CHRONOLOGIE** (passage 522, sonde TestClient /stats/import/new : « temps_match » 0:20 … 31:50 → « journal sans temps », « colonnes non lues : temps_match », ni périodes ni supériorités) `analytics/app_bridge.AMBIGUOUS_TIME_HEADERS` += temps_match, temps_de_match, temps_du_match, match_time, game_time, tps_match, chrono_match : le sens est demandé (refus explicite avec l'aide « temps » ; jamais deviné) ; déclaré « temps écoulé » → `journal_layout.match_elapsed` (P1-939) ramène à chaque quart (« quart déduit — à vérifier »). Aide et libellé du choix (3 gabarits) : « temps écoulé (dans la période ou depuis le début du match) ». `tests/test_match_time_header_p2_1407.py` (3 tests).
- [x] **P1-1406 FAUTE DE PENALTY ADVERSE CODÉE SANS TIR DE PENALTY : « PENALTIES OBTENUS 1 » ET « AUCUNE INCOHÉRENCE DÉTECTÉE »** (passage 522, sonde `generate_report`) `analytics/consistency.checks` 4c bis (inverse du 4c) : signalé seulement si les tirs manqués de l'équipe sont codés (codage des seuls buts : rien) ; message avec l'instant de la 1re faute, « sauf but marqué malgré la faute » ; rien n'est retiré. `tests/test_penalty_foul_without_shot_p1_1406.py` (3 tests).
- [x] **P2-1400 INSTANTS « partie N » RETIRÉS FAUTE DE DURÉE (MATCH YOUTUBE MULTI-LIENS, STATS IMPORTÉES À LA CRÉATION OU AVANT D'OUVRIR CHAQUE PARTIE) : RIEN NE LES RECALAIT NI NE LE RAPPELAIT** (passage 521, reste noté au passage 520) `analytics/app_bridge.PENDING_PART_INSTANTS` (ContextVar posée par `match_stats_routes._coding_import`) : `_apply_part_offset` garde l'instant relatif (`_video_rel`), `_merge_rows` range {partie, video_rel, periode, chrono, equipe, joueur, type, issue}. Nouvelle table `MatchPendingPartInstants` (create_all) via `services/pending_part_instants.py` (`store` : « Remplacer » oublie l'ancien, « Ajouter » cumule ; `recalibrate`). Posé (instant + début de la partie) quand la partie est calée ET sa durée relevée (sauf dernière partie : P1-226, un instant plus long que sa partie n'est jamais posé, gardé et dit « à vérifier ») ; action retrouvée de façon UNIQUE sans instant vidéo (période, chrono, équipe, type, issue, puis joueuse), sinon oubliée sans rien changer. Déclencheurs : `/api/matches/{id}/youtube/parts/{n}/duration` (page sans modification en attente : `revision` envoyée = celle enregistrée → posé, la page relit le codage ; sinon `instants_a_recaler`, rien n'est écrasé) et ouverture de `/matches/{id}/codage` (`#pendingPartInstants` : posés / encore en attente). Liste de liens modifiée (`video_id` changés) → instants en attente oubliés. Message d'import P1-317 : « … seront alors posés sans réimporter ». `tests/test_pending_part_instants_p2_1400.py` (6 tests).
- [x] **P2-1402 POST /matches (« Analyser sur téléphone », formulaire sans JavaScript) : AUTRES LIENS YOUTUBE IGNORÉS, CHAMP PRINCIPAL À LIBELLÉS REFUSÉ** (passage 521, sonde TestClient : lien + « Autres liens » + journal `partie` → pas de partie 2, score 1–0 au lieu de 1–1 ; « Q1 lien ; Q2 lien » → 400 « http/https ») `premium_ingest_routes.premium_create_match` : paramètre `extra_video_urls`, lien entouré de texte normalisé, liste lue par `_youtube_parts_from_form` (comme `/analysis/url/create`) et enregistrée (`MatchYoutubeParts`) AVANT l'import des stats ; liste refusée → 400 sans rien créer, sauf si un fichier vidéo est choisi (c'est lui la vidéo du match : liens sans effet). `tests/test_matches_route_youtube_parts_p2_1402.py` (3 tests).
- [x] **P2-1401 CRÉATION DEPUIS LES STATISTIQUES (/stats/import/new) AVEC PLUSIEURS LIENS YOUTUBE DANS LE CHAMP PRINCIPAL : SEUL LE 1ER GARDÉ, LIGNES « partie 2 » REJETÉES** (passage 521, sonde TestClient : « Q1 : lien ; Q2 : lien » + journal `partie` → score 1–0 au lieu de 1–1, « partie 2 inconnue » ×2, pas de partie 2 sur la page de codage) `match_stats_routes.create_match_from_stats_files` lit le champ principal comme `/analysis/url/create` (P2-407 / P2-1397 : `_youtube_parts_from_form(…, main_text)`). `tests/test_stats_new_main_field_links_p2_1401.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P2-1396 LIENS YOUTUBE EN 2 PARTIES + UN JOURNAL PAR PARTIE (NOMS QUELCONQUES) : LE CONSEIL P2-1395 PARLAIT DE « FICHIER VIDÉO » ET DE « NOMMER LE FICHIER COMME SA PARTIE »** (passage 520, sonde TestClient : `/analysis/url/create` + `/youtube/parts` 2 liens + durées 20 s / 12 s relevées par `/api/.../duration`, import Q1.csv + Q2.csv video_s relatif depuis la page de codage → instants 7 / 11 de Q2 gardés absolus et signalés, mais conseil inapplicable à un lien). `app_bridge._part_relative_hint(…, youtube_links=)` (+ `merge_csv_files(youtube_links=…)`, passé par `match_stats_routes._coding_import` quand le match n'a pas de vidéo importée et ≥ 2 liens) : « … Gardés comme instants de la suite des liens YouTube … colonne « partie » (n° du lien YouTube dans la liste des parties, 1 = premier) ». `tests/test_youtube_part_journals_p2_1396.py`.
- [x] **P2-1397 LIBELLÉ ÉCRIT DEVANT UN LIEN YOUTUBE (« Q2 : https://… ») GARDÉ : JOURNAL « Q2.csv » LU RELATIF À CETTE PARTIE** (passage 520) `services/youtube_parts.parse_links` → clé `label` (texte devant CHAQUE lien d'une ligne, séparateurs retirés, ≤ 40 caractères, au moins une lettre / un chiffre ; rien si les débuts de liens ne correspondent pas aux liens lus — liens collés / enveloppés) ; `loads` la garde. `match_stats_routes._part_spans(match, db)` → `_youtube_spans` (libellé, début, durée relevée) pour un match YouTube : la règle P2-1394 s'applique telle quelle (nom EXACT du journal = libellé, instants qui ne tiennent QUE relatifs, durée de la partie relevée ; sinon rien). Création `/analysis/url/create` : plusieurs liens dans le champ principal → lignes à lien lues telles quelles (`_youtube_parts_from_form(…, main_text)`, lignes sans lien ignorées) ; libellé repris dans la liste à modifier et sur le bouton « Partie 2 · Q2 » de la page de codage. Tests dans le même fichier (libellés, création, durée inconnue → rien).
- [x] **P2-1398 COLONNE « partie » REMPLIE MAIS INSTANTS DE LA VIDÉO ASSEMBLÉE : REFUS « AU-DELÀ DE LA DURÉE DE LA PARTIE 2 » SANS DIRE POURQUOI** (passage 520, sonde `merge_csv_files` 3 parties de 8 min, 520 s en partie 2) `app_bridge._apply_part_offset` (P1-226) : si l'instant tombe dans l'étendue absolue de CETTE partie → « ; lu comme instant de la vidéo assemblée, il tombe dans cette partie (8:00–16:00) : si les instants comptent depuis le début de la vidéo assemblée, vider la colonne « partie » ». Ligne toujours refusée. `tests/test_absolute_instants_with_part_column_p2_1398.py` (2 tests).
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

### 2026-12-25 ~03:40–04:40 UTC (passage 520)
- Audit : CI de main en cours sur 5a8f12d au départ (verte). Passage 519 terminé ; aucun item EN COURS ; P2-1396 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Archivage : backlog à 190 Ko → items P0 terminés < P2-1335 (76) et journaux 496–511 déplacés dans l'archive (87 Ko ici).
- Sonde (priorité notée au passage 519) : liens YouTube en 2 parties, durées relevées, journaux par partie importés depuis la page de codage.
- Items : **P2-1396** [x] conseil adapté aux liens YouTube ; **P2-1397** [x] libellés « Q2 : lien » gardés → journal « Q2.csv » calé sur sa partie ;
  **P2-1398** [x] refus d'un instant absolu avec colonne « partie » expliqué.
- Tests : 2 fichiers ajoutés (6 + 2 tests), aucun test existant modifié. Local (Python 3.12) : 125 fichiers youtube / parties / journaux / codage / import = 514 passés,
  27 ignorés ; + 109 tests YouTube / création par lien. CI GitHub sur `agent/p2-1396`, `agent/p2-1398`, `agent/p2-1397` (empilées) avant poussée sur main.
- Nouvelles lacunes : aucune de bloquante. Noté : stats importées à la création d'un match YouTube multi-liens (durées pas encore relevées) → instants « partie 2 »
  retirés avec message « réimporter » (P1-317, voulu) ; rien ne les recale automatiquement une fois les durées relevées.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96,5 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; recalage automatique (ou rappel visible sur la page de codage) des instants
  « partie N » retirés faute de durée quand la durée est relevée ensuite ; P1-644 (k = 1,3).

### 2026-12-25 ~04:40–05:20 UTC (passage 521)
- Audit : CI de main verte (74eb445). Passage 520 terminé ; aucun item EN COURS ; P2-1400 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Items : **P2-1400** [x] instants « partie N » retirés faute de calage gardés et posés quand la durée des parties est relevée (rappel sur la page de codage) ;
  **P2-1401** [x] /stats/import/new : plusieurs liens YouTube dans le champ principal → toutes les parties (avant : partie 2 perdue, lignes rejetées) ;
  **P2-1402** [x] POST /matches : autres liens YouTube (et champ principal à libellés) lus → parties enregistrées avant l'import des stats.
- Chromium (uvicorn + Playwright) : `#pendingPartInstants` affiché, `recalDone` relit le codage (5:00 → 700 s, révision suivie), aucune erreur JS.
- Sonde complémentaire : liens des rapports (/statistiques, report.html) d'un match 2 liens après recalage : partie 2 à 1:40 (début 10:00), justes.
- Tests : 3 fichiers ajoutés (6 + 2 + 3 tests), aucun test existant modifié. Local (Python 3.12) : 184 fichiers youtube / parties / codage / import = 992 passés,
  55 ignorés ; 33 fichiers postant sur /matches = 183 passés ; CI GitHub sur `agent/p2-1402` (empilée sur `agent/p2-1401`, `agent/p2-1400`) avant poussée sur main.
- Nouvelles lacunes : aucune de bloquante. Noté : le recalage exige la durée de SA partie (sauf dernière) — une partie jamais ouverte garde ses instants en attente (dit sur la page).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; sonde Chromium de la page de codage (relecture du codage après recalage P2-1400).

### 2026-12-25 ~05:40–06:45 UTC (passage 522)
- Audit : CI de main en cours sur 2bd8d35 au départ (dbe0c77 verte). Passage 521 terminé ; aucun item EN COURS ; P1-1405 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Sondes (TestClient + `generate_report`) : journal riche français (« manque » ambigu bien rejeté et expliqué), journal anglais (Goal / Saved / Missed / Blocked / Steal : justes),
  journal à formats mêlés (Q1, « 1er quart », « 7'50 », « 0:10.4 », « 3.00 » rejeté ambigu, « TAB »), prolongations + brutalité, lien YouTube seul (rapports honnêtes : « non mesuré »).
- Items : **P1-1405** [x] séance de tirs au but : équipe sans tir codé « 0/– », vainqueur non affirmé quand le match n'est pas à égalité (en-tête + tableur) ;
  **P1-1406** [x] faute de penalty adverse sans tir de penalty signalée (cohérence) ; **P2-1407** [x] colonne « Temps match » : sens demandé, puis ramenée à chaque quart.
- Tests : 3 fichiers ajoutés (5 + 3 + 3 tests), aucun test existant modifié. Local (Python 3.12) : 39 fichiers séance de tirs au but = 254 passés ; tests analytics = 1 173 passés ;
  54 fichiers penalty / cohérence = 509 passés ; 310 fichiers import / en-têtes / temps / codage = 1 924 passés, 78 ignorés. CI GitHub sur `agent/p1-1405`, `agent/p1-1406`,
  `agent/p2-1407` (empilées) avant poussée sur main.
- Nouvelles lacunes : aucune de bloquante. Noté (voulu, P1-306) : « Pertes de balle – » pour l'équipe sans ligne « perte » même quand l'adversaire a codé une interception.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; autres en-têtes de temps non lus (sonder des exports réels d'applis de stats).

### 2026-12-25 ~06:40–08:05 UTC (passage 523)
- Audit : CI de main en cours sur 9e9702c au départ. Passage 522 terminé ; aucun item EN COURS ; P2-1408 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Sonde `merge_csv_files` d'en-têtes d'exports réels (unités, play-by-play, Sportscode, horodatage, équipes domicile / extérieur, valeurs d'actions anglaises) :
  justes sauf les deux défauts ci-dessous.
- Items : **P2-1408** [x] en-tête de temps avec unité / format (« Temps restant (s) », « Chrono (mm:ss) ») lu ; **P2-1409** [x] colonne « Play » = type (sans autre colonne de type) ;
  **P2-1410** [x] en-têtes de gabarit « Équipe (A/B) », « Période (1-4) », « Résultat (but/arrêt/raté) » lus.
- Tests : 3 fichiers ajoutés (4 + 2 + 3 tests), aucun test existant modifié. P2-1410 : 645 fichiers en-têtes / import / xlsx / json = 4 195 passés, 3 échecs ENVIRONNEMENTAUX connus
  (`test_analysis_measurement_recovery` ×3, RapidOCR). Local (Python 3.12) : 431 fichiers en-têtes / import = 3 447 passés, 69 ignorés ;
  542 fichiers import / feuilles de totaux = 3 705 passés, 98 ignorés. CI GitHub sur `agent/p2-1408`, `agent/p2-1409`, `agent/p2-1410` (empilées) avant poussée sur main.
- Écarté exprès (noté pour les suivants) : « Timestamp » / « Horodateur » NON rendus ambigus — c'est la 1re colonne des exports Google Forms (heure de saisie) :
  à côté d'une colonne « Temps » déclarée, deux colonnes ambiguës annuleraient la déclaration (`_declared_time` exige une seule). « LOSC Lille » pour « Lille » :
  refus voulu (mot en plus non générique, P1-900 ; déclaration de sigle P2-1319 possible). « Video (sec) » reste non lu, comme « Video » seul (lien ? clip ?).
  Exports Sportscode (« Start time, Code, Label ») : structure différente (une ligne = un clip codé), non lue — chantier à part si demandé.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-644 (k = 1,3) ; import d'exports Sportscode / Hudl (timeline de clips) si un vrai fichier est fourni.

### 2026-12-25 ~07:40–08:40 UTC (passage 524)
- Audit : CI de main verte (93f53e4) puis en cours sur f396cf0. Passage 523 terminé ; aucun item EN COURS ; P1-644 marqué et poussé avant le code.
  Un AUTRE passage a poussé P2-1410 (en-têtes de gabarit) à 07:59 sur main pendant ce passage : pas de conflit (fichiers différents).
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Sondes sans défaut (`generate_report`, `stats_export`, `merge_csv_files`) : match complet codé (supériorités 2/4 et 1/2, temps en tête, plus longue période
  sans marquer, arrêts par période, situations par joueuse — tout recalculé à la main = juste), règles 2025 (fenêtre de 18 s appliquée partout), entrées /
  sorties (+/- et minutes justes, minutes arrêtées à la 3e faute), gardienne codée, prolongations 3 min + séance « TAB », passes décisives et réseau,
  noms « DUPONT Marie » / « Lea MARTIN » reliés au bonnet (« Dupont » seul signalé, jamais deviné — voulu : sœurs possibles), encodages UTF-16 /
  cp1252 / fins de ligne Mac. 1 090 lignes : rapport en 0,06 s. Contrôle de propriété des routes `{match_id}` : toutes vérifiées.
- Item : **P1-644** [~] paires claires presque superposées (1,2–1,4 rayon, JPEG 70–85) : 200 → 214 justes sur 252, 0 devenu faux ; reste r = 8 / k = 1,3 / JPEG 70.
  Nouveau : **P1-1411** [ ] paires claires sous JPEG 50–60 (causes mesurées, essai retiré car 2 cas devenus faux).
- Tests : 1 fichier ajouté (4 tests, le 1er échoue sans le correctif), aucun test existant modifié. CI GitHub `agent/p1-644-close` VERTE, poussé sur main (391ad94). Local : 28 fichiers détection / suivi /
  pipeline = 153 passés (dont banc P2-307 et suivi synthétique de bout en bout) ; banc P2-307 mesuré identique ; CI GitHub sur `agent/p1-644-close`.
- Scripts de sonde (non versionnés) : grille = deux `_player` (tests/test_marked_pair_p1_642) clair / foncé, r × k × qualité JPEG, juste si 2 têtes à ±3 px.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P1-1411 (paires claires JPEG 50–60) ; P1-644 r = 8 / k = 1,3.

### 2026-12-25 ~08:40–09:30 UTC (passage 525)
- Audit : CI de main en cours sur 391ad94 au départ (310452e verte). Passage 524 terminé ; aucun item EN COURS ; P1-1411 marqué et poussé avant le code.
  P0-886 / P0-887 / P1-530 / P1-534 / PR #111 / P1-1092 / P2-1106 : décisions humaines.
- Sonde sans défaut (`generate_report`, journal 4 quarts : sprints, supériorités, penalty, 3e faute puis faute en plus, temps morts) : temps en tête, plus longue
  période sans marquer, arrêts %, infériorité défendue recalculés à la main = justes ; action après exclusion définitive et tir « en supériorité » hors fenêtre signalés.
- Item : **P1-1411** [~] paires claires JPEG 50–60 : 99 → 117 justes sur 168, 0 devenu faux, banc P2-307 identique (détail dans l'item).
- Tests : 1 fichier ajouté (3 tests, le 1er échoue sans le correctif), aucun test existant modifié. Local : 25 fichiers détection / suivi / pipeline = 85 passés
  (banc P2-307, suivi synthétique de bout en bout). CI GitHub sur `agent/p1-1411` avant poussée sur main.
- Scripts de sonde (non versionnés) : grille du passage 524 (+ JPEG 50 / 60), ellipses + visage × 5 qualités, banc P2-307 via `_recall_and_false_positives`.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 (paires à 1,2–1,4 rayon, r = 6) ; vraie vidéo H.264.

### 2026-12-25 ~09:40–10:20 UTC (passage 526)
- Audit : CI de main verte (391ad94). Passage 525 terminé ; aucun item EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sondes : play-by-play anglais (Sprint won, Power play goal, Penalty goal, Shot blocked, Steal, Timeout, 5m penalty missed, Brutality, OT1), journal français équivalent,
  fichiers par équipe sans colonne équipe (« Lille.csv » / « Nice.csv »), rapport complet (score, supériorités 1/2 avec brutalité, prolongation) : justes.
  Noté (non changé, voulu ?) : « 5m penalty missed » / « Shot missed » = hors cadre (choix des passages précédents pour « Missed ») alors que « Penalty raté » demande l'issue.
- Item : **P2-1412** [x] ligne dédoublée puis refusée : un seul motif.
- Tests : 1 fichier ajouté (3 tests), aucun test existant modifié. Local : 120 fichiers brutalité / rejets / penalty / import = 838 passés ; analytics = 1 179 passés.
  CI GitHub `agent/p2-1412` VERTE avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; trancher « Penalty missed » anglais (hors cadre ou issue demandée).

### 2026-12-25 ~10:40–11:50 UTC (passage 527)
- Audit : CI de main verte (391ad94). Passage 526 terminé ; aucun item EN COURS ; P1-1413 marqué et poussé avant le code. P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sondes `merge_csv_files` : en-têtes espagnols / italiens (Periodo, Tiempo, Equipo, Gorro, Accion, Resultado ; Squadra, Calottina, Esito) justes une fois le sens du temps déclaré ; play-by-play anglais (Counterattack / Center forward / Action / Extra man goal, Save, Blocked) justes ; « 6m goal » refusé « type inconnu » (honnête, non traité) ; classeur avec ligne de titre, ligne vide et ligne « Total » : juste ; colonne de score courant contrôlée (P1-53). Défaut : fraction de journée d'Excel → P1-1413.
- Item : **P1-1413** [x] chrono / temps écoulé / video_s en fraction de journée d'Excel refusé avec la lecture probable.
- Tests : 1 fichier ajouté (4 tests), aucun test existant modifié. Local : analytics + 108 fichiers chrono / temps / xlsx / période / en-têtes = 2 423 passés ; 150 fichiers vidéo / parties = 412 passés. Suite complète locale > 10 min (abandonnée) : juge = CI GitHub sur `agent/p1-1413` avant poussée sur main (la CI prend ~16–20 min désormais).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; « 6m goal » (LEN : tir de 6 m ? à confirmer sur un vrai export).

### 2026-12-25 ~11:40–12:30 UTC (passage 528)
- Audit : CI de main verte (e0b752b). Passage 527 terminé ; aucun item EN COURS ; P1-1414 marqué et poussé avant le code. P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sondes TestClient /stats/import/new : journal 4 quarts (sprints, supériorités, penalty, temps mort) : temps en tête 25:38 / égalité 6:22, plus longue période sans marquer, % arrêts, cadrés, situations par joueuse recalculés à la main = justes ; tir « en supériorité » hors fenêtre signalé. Feuille de totaux seule (buts / tirs / exclusions / arrêts) : 4 défauts de contrôle → items ci-dessous.
- Items : **P1-1414** [x] arrêts + buts adverses > tirs adverses ; **P1-1415** [x] plus de 3 fautes personnelles ; **P2-1416** [x] bonnet hors 1–14 ; **P1-1417** [x] buts > tirs dans une situation (feuilles de totaux).
- Tests : 4 fichiers ajoutés (10 tests), aucun test existant modifié. Local : 233 fichiers feuille / totaux / box = 1 796 passés (3 échecs environnementaux rapidocr attendus). CI GitHub `agent/p1-1414` VERTE ; P1-1415 poussé sur main avec P1-1414 (couvert par la CI `agent/p2-1416`, lancée avant) ; `agent/p2-1416` et `agent/p1-1417` VERTES avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; autres contrôles croisés des feuilles de totaux (exclusions provoquées vs commises adverses, à signaler seulement si sûr).

### 2026-12-25 ~12:40–13:30 UTC (passage 529)
- Audit : CI de main en cours sur 73e7dcb au départ (ae22062 verte). Passage 528 terminé ; aucun item EN COURS ; P1-1418 marqué et poussé avant le code. Dépôt renommé `aquametric-Waterpolo` (redirection GitHub ; `git remote set-url` fait localement). P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sonde `parse_files` feuille de totaux complète (passes décisives, provoquées, penalties, sprints, arrêts) : 2 défauts de contrôle (passes > buts, sprints > 4) ; même absence dans le tableau par équipe.
- Items : **P1-1418** [x] contrôles croisés d'équipe de la feuille par joueuse ; **P1-1419** [x] mêmes contrôles (+ arrêts > tirs adverses) dans le tableau par équipe.
- Tests : 2 fichiers ajoutés (5 tests), aucun test existant modifié. Local : 121 fichiers feuille / box / sprints = 1 217 passés ; 40 fichiers tableau d'équipes = 351 passés. CI GitHub `agent/p1-1418` et `agent/p1-1419` avant poussée sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; tirs de penalty d'une équipe > penalties concédés adverses (feuilles, à signaler seulement si complet).

### 2026-12-25 ~13:40–14:10 UTC (passage 530)
- Audit : CI de main verte (b9341eb). Passage 529 terminé ; aucun item EN COURS ; P1-1420 marqué et poussé avant le code. P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sonde `parse_files` feuille de totaux avec situations (sup., penalty, contre-attaque) : 2 défauts de contrôle → items ci-dessous.
- Items : **P1-1420** [x] penalties tirés > penalties concédés adverses, buts sup. > exclusions commises adverses (feuille + tableau d'équipes) ; **P2-1421** [x] somme des buts / tirs par situation > total.
- Tests : 2 fichiers ajoutés (6 tests), aucun test existant modifié. Local : 155 fichiers feuille / box / tableau / situations / import stats = 820 passés. CI GitHub `agent/p1-1420` et `agent/p2-1421` VERTES avant poussée sur main.
- Écarté exprès : contres d'une équipe > tirs adverses (les « tirs » d'une feuille n'incluent pas toujours les tirs contrés : faux signalements possibles).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; « 6m goal » (export LEN à confirmer).

### 2026-12-25 ~14:40–15:30 UTC (passage 531)
- Audit : CI de main verte (c2eb50b). Passage 530 terminé ; aucun item EN COURS ; P1-1422 puis P1-1423 marqués et poussés avant le code (P2-1424 / P1-1425 / P2-1426 enchaînés sans autre passage en cours). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt pytest`). P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sondes `checks` sur journaux play-by-play (exclusions, penalties, doublons, 2e joueuse) : 5 défauts de contrôle → items ci-dessous. Sains : 3e temps mort, 2 sprints dans une période, but en supériorité sans exclusion adverse, buts simultanés.
- Items : **P1-1422** [x] joueuse exclue qui marque elle-même pendant ses 20 s ; **P1-1423** [x] même exclusion / penalty concédé codé deux fois ; **P2-1424** [x] même tir non marqué codé deux fois au même instant ; **P1-1425** [x] joueuse exclue en 2e joueuse (passeuse d'un but, receveuse, provocatrice) ; **P2-1426** [x] tir de penalty de l'équipe qui vient de concéder le penalty.
- Tests : 5 fichiers ajoutés (12 tests), aucun test existant modifié (le test existant `test_clean_coding_has_no_issue` — but à 20 s pile de l'exclusion — a imposé la tolérance de 3 s de P1-1422). Local : analytics + tous les fichiers exclusion / penalty / cohérence / passe = 3 442 passés. CI GitHub `agent/p1-1422` … `agent/p2-1426` (chaque branche contient les précédentes) VERTES (~27 min chacune) avant poussée sur main.
- Écarté exprès : faute provoquée par une joueuse dans ses 20 s d'exclusion (son équipe a sans doute repris le ballon → réentrée) ; temps mort suivi d'un tir adverse sans possessions codées (perte non codée possible).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; « 6m goal » (export LEN à confirmer).

### 2026-12-25 ~15:40–16:30 UTC (passage 532)
- Audit : CI de main verte (965dfe5). Passage 531 terminé ; aucun item EN COURS ; P2-1427 marqué et poussé avant le code. P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sondes `checks` (tirs, contres, interceptions, duels, passes, fusion de fichiers qui se chevauchent) : 3 défauts de contrôle → items ci-dessous. Sains : même fichier importé deux fois, fichiers de périodes qui se chevauchent (dédupliqués).
- Items : **P2-1427** [x] même tireuse, deux issues au même instant ; **P1-1428** [x] contre / interception codé pour l'équipe du tir contré / de la perte ; **P2-1429** [x] duel « gagné » (ou « perdu ») des deux côtés au même instant.
- Tests : 3 fichiers ajoutés (7 tests), aucun test existant modifié. Local : analytics + cohérence / tirs / penalty / doublons / duels / interceptions = 1 455 passés. **La suite complète locale dépasse maintenant 10 min (limite d'une commande) : se fier à la CI GitHub par branche.** CI GitHub `agent/p2-1427`, `agent/p1-1428`, `agent/p2-1429` (chaque branche contient les précédentes) VERTES (~27 min chacune) avant poussée sur main.
- Écarté exprès : 3 exclusions simultanées ou plus d'une même équipe (rare mais réglementaire) ; passe « ratée » vers une receveuse qui marque 2 s après (ballon récupéré possible) ; deux temps morts au même instant après un but (les deux équipes peuvent en demander un).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; « 6m goal » (export LEN à confirmer).

### 2026-12-25 ~16:40–17:40 UTC (passage 533)
- Audit : CI de main verte (64c672e). Passage 532 terminé ; aucun item EN COURS ; P2-1430 puis P2-1431 / P2-1432 / P2-1433 marqués et poussés avant le code. Environnement : pip OK. P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sondes `checks` (gardiennes, relances, contres, sprints, temps morts, tirs au but) et `parse_files` feuille de totaux (colonnes de gardienne) : 4 défauts de contrôle → items ci-dessous. Sains : sprint gagné des deux côtés (déjà « 2 sprints »), faute de penalty sans tir, exclusion en séance de tirs au but (refusée à l'import), bonnet hors 1–14 en gardienne.
- Items : **P2-1430** [x] arrêts / buts encaissés sur une joueuse de champ (feuille de totaux) ; **P2-1431** [x] gardienne d'un tir codée avec un bonnet de champ ; **P2-1432** [x] contre au même instant qu'un but adverse ; **P2-1433** [x] relance codée pour une joueuse de champ.
- Tests : 4 fichiers ajoutés (12 tests), aucun test existant modifié. Local : 603 (feuilles / box / statistiques), 1 723, 1 533 et 1 555 (analytics / cohérence / codage / gardienne / tirs) passés. CI GitHub `agent/p2-1430` … `agent/p2-1433` (chaque branche contient les précédentes) VERTES avant poussée sur main.
- Écarté exprès : deux temps morts au même instant sans but (règle « équipe en possession ou après un but » ; cas du début de période incertain) ; passe réussie + interception adverse à la même seconde (réception puis vol possibles) ; tir de penalty > 30 s après la seule faute de penalty (comptes justes, seul l'instant serait faux).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; « 6m goal » (export LEN à confirmer).

### 2026-12-25 ~17:40–18:50 UTC (passage 534)
- Audit : CI de main verte (caff48c ; 6c6fa20 en cours au départ). Passage 533 terminé ; aucun item EN COURS ; P2-1434 / P2-1435 marqués et poussés avant le code (P2-1436 / P2-1437 enchaînés sans autre passage en cours). Environnement : pip OK. P0-886 / P0-887 / P1-530 / P1-534 / P1-1092 / P2-1106 : décisions humaines.
- Sondes `checks` (tirs proches des deux équipes, actions juste après un but, relances, possessions, passes, exclusions multiples) : 4 défauts de contrôle → items ci-dessous. Sains : temps mort au même instant qu'un but, tir contré avec gardienne, 3 exclusions simultanées (réglementaire, déjà écarté).
- Items : **P2-1434** [x] tirs des deux équipes au même instant ; **P2-1435** [x] tir de l'équipe qui vient de marquer < 3 s après son but ; **P2-1436** [x] relance codée pour l'équipe qui vient de tirer ; **P2-1437** [x] possession / passe de l'équipe qui vient de marquer < 3 s après son but.
- Tests : 3 fichiers ajoutés (8 tests), aucun test existant modifié. Local : les 752 fichiers de tests qui touchent analytics / cohérence / statistiques, en 6 lots parallèles (bases distinctes) = 4 816 passés, 22 ignorés (avant et après P2-1437) ; 33 fichiers « relance » = 316 passés. CI GitHub `agent/p2-1434`, `agent/p2-1436`, `agent/p2-1437` (chaque branche contient les précédentes) avant poussée sur main.
- Astuce : la suite complète locale dépasse 10 min ; lancer les fichiers ciblés en 6 lots `nohup … &` (chacun ses `DATABASE_URL` / `UPLOAD_DIR` / `EVIDENCE_DIR`), ~5 min.
- Écarté exprès : exclusion + penalty concédé de la même joueuse au même instant (cas de règlement incertain) ; interception juste après un but de la même équipe (remise en jeu interceptée possible) ; tir adverse 2 s après un tir (contre-attaque éclair).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; « 6m goal » (export LEN à confirmer).
