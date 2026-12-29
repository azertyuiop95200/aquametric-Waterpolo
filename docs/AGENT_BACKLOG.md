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

> **Archivage (passages 433, 461, 483, 504, 520, 548, 569, 590 et 609)** : items P0 faits des passages 579–595 et journaux avant le passage 602 (passage 609) ; les items terminés jusqu’à P2-1439 (passage 548) et les plus anciens items P0 faits (passage 569), les journaux avant le passage 582, les items P0 faits des passages 565–578 (passage 590), P2-1213 / P1-975 (journaux jusqu'au passage 511) et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.
> **Passage 471 : DEUX passages ont traité le même item en parallèle** (le 470 a tourné jusqu'à 02:55, après le départ du 471 à 02:40,
> sans marque EN COURS poussée). Désormais : marquer l'item « EN COURS <horodatage> » ET pousser ce marquage sur main (`[skip ci]`) AVANT
> d'écrire du code ; refaire `git fetch` avant de choisir l'item.

### P0 — bloque l'objectif

- [ ] **SONDE PASSAGE 615 — EN COURS 2026-12-29T02:45Z** : option `--recapture-partie 2` de `sonde_youtube_capture.py` (recapture courte de la DERNIÈRE partie) puis sondes (numéros 1750–1759 réservés).
- [x] **SONDE PASSAGE 613 (faite)** : `sonde_youtube_capture.py --parties 2 --xml --tableaux ecart` → **P3-1730** ; nouvelle option `--recapture courte-avant|courte-apres` (partie 1 capturée deux fois, une capture arrêtée à 28 s ; à lancer avec `--vitesse 1`, sinon capture < 64 Ko refusée « trop courte ») : `--parties 2 --xml --recapture courte-apres --vitesse 1` → **P2-1731** ; `--xml --recapture courte-apres --vitesse 1` (un seul lien) → **P2-1732** ; `--parties 2 --xml --recapture courte-avant --vitesse 1`, `--parties 2 --feuilles ecart --tableaux juste --avant-capture` : rien de faux.
- [x] **P2-1732 LIEN YOUTUBE (UNE PARTIE) CAPTURÉ DEUX FOIS, DERNIÈRE CAPTURE ARRÊTÉE BIEN AVANT LA PRÉCÉDENTE : « VIDÉO ARRÊTÉE AVANT LA FIN DU MATCH … FIN DE Q1 ET Q2, Q3, Q4 NON FILMÉES », CAPTURE COMPLÈTE ÉCARTÉE SANS UN MOT** (sonde 613) **FAIT** : `services/analysis_product._note_shorter_than_earlier_capture` (sans agrégat de parties, sans fichier, un seul lien ; analyses automatiques antérieures du match) → `analysis_diagnostics.shorter_than_earlier_capture` (dernière lecture fiable de chaque capture ; la plus longue des précédentes si ≥ 10 s plus loin) : « Une capture précédente de ce match allait plus loin (dernière lecture du tableau : Q1 0:00, score 1–1 à 89,8 s, contre Q1 1:02, score 0–0 à 27,8 s pour la dernière capture) : si c'est le même lien, la vidéo continue après l'arrêt de la dernière capture, et ce qui suit n'est pas encore mesuré plutôt que non filmé — le rapport ne garde que la dernière capture ; recapturer le lien en entier. » (clé `shorter_than_earlier_capture` ; « si c'est le même lien » : le lien n'est pas enregistré avec l'analyse). Test `tests/test_shorter_than_earlier_capture_p2_1732.py` (2).
- [x] **P3-1733 (lacune 613) CAPTURE COURTE DE LA DERNIÈRE PARTIE (P2-1731) OU DU LIEN UNIQUE (P2-1732) : « VIDÉO ARRÊTÉE … NON FILMÉES » GARDÉ, PAGE STATISTIQUES / CONTRÔLE DES FEUILLES « NON FILMÉS »** **FAIT (passage 614)** : `services/analysis_diagnostics` : phrase historique extraite (`video_end_sentence`, texte inchangé) ; dernière lecture dans une partie courte (`_short_last_part`, P2-1731 : `short_captured_parts` porte désormais `captured_s` / `duration_s`) → « Captures arrêtées avant la fin du match (dernière lecture du tableau : Q3 3:10, à … de la chronologie du match) : fin de Q3 et Q4 pas encore mesurées jusqu’à 32:00 au moins (fin de la partie 2 du lien, capturée seulement sur 4:50) — recapturer la partie 2 en entier … » ; lien unique (P2-1732) : `mark_shorter_than_earlier_capture` (appelé par `analysis_product._note_shorter_than_earlier_capture`) remplace la phrase par « Dernière capture arrêtée avant la fin du match … pas encore mesurées (non filmées seulement si la vidéo s’arrête là : une capture précédente allait plus loin) ». Les deux posent `video_end_unfilmed.capture_short` (`txt` : « partie 2 du lien capturée seulement sur 4:50 (durée de la partie : 16:00) » / « dernière capture du lien plus courte qu’une capture précédente ») ; `app_bridge._uncaptured_txt` (+ copie de la clé dans les fins de codage bornées), `box_score._waiting_parts_txt`, `match_stats_routes._video_diag` (None, comme `uncaptured_parts`), `_video_end_pending`, avis « Les captures s’arrêtent avant la fin du match (…) » de `#scoreBoardOnly`. Sonde `--recapture courte-apres --vitesse 1 --feuilles ecart --tableaux ecart` : contrôle des feuilles « les captures du lien s'arrêtent … pas encore été vus ». Test `tests/test_capture_short_end_p3_1733.py` (3).
- [x] **P3-1730 CODAGE + TABLEAU D'ÉQUIPES IMPORTÉ (SANS FEUILLE PAR JOUEUSE) DIFFÉRENT DU CODAGE : PAGE RÉSULTAT « DIFFÉRENT DU SCORE CODÉ : BUT MANQUANT… ? » SANS LE CONTRÔLE AVEC LE TABLEAU DE SCORE LU, RAPPORT EXPORTÉ : CONTRÔLE SEULEMENT SANS CODAGE** (sonde 613 : tableau d'équipes 2–1, codage et tableau lu 1–1) **FAIT** : `templates/analysis_result_clean_v2.html` `#teamSheetScoreCheck` sous `#teamSheetWithCoding` (« Contrôle du tableau d’équipes importé avec le tableau de score relu par la vidéo : … ») ; `templates/analysis_report_portable.html` : « Score codé 1 – 1, différent de ce tableau (…). Contrôle du tableau d’équipes avec le tableau de score relu par la vidéo : … ». Même `_team_sheet_score_check` (P3-1630) ; score égal au codage : rien (pas de doublon du contrôle du codage). Test `tests/test_team_sheet_board_check_with_coding_p3_1730.py` (2, l'un échoue sans le correctif).
- [x] **P2-1731 DERNIÈRE CAPTURE D'UNE PARTIE DU LIEN PLUS COURTE QUE LA PARTIE (RECAPTURE INTERROMPUE) : FIN DE LA PARTIE NON DITE, CAPTURE PRÉCÉDENTE COMPLÈTE ÉCARTÉE SANS UN MOT** (sonde 613 : partie 1 recapturée 0:28 sur 1:30 ; tableau 0–0 à Q1 1:02 puis 1–0 à Q2 1:30, but jamais vu ; aucun message) **FAIT** : `services/analysis_product._short_captured_parts` (durée de partie relevée, durée lue = durée décodée ou dernière lecture, écart > max(10 s, 10 %)) → `aggregate['short_parts']` → `analysis_diagnostics(…, short_parts=)` → `short_captured_parts` : « Partie 1 du lien capturée seulement sur 0:28 (durée de la partie : 1:30, dernière capture de cette partie) : de 0:28 à 1:30 de la chronologie du match, pas encore mesuré (dernière lecture … ; lecture suivante …) — recapturer la partie 1 en entier ; aucune action de ce passage n’est vue. Score lu 0–0 avant, 1–0 après : but(s) marqué(s) pendant ce passage, pas encore vu(s). Une capture précédente de cette partie couvrait 1:30 : le rapport ne garde que la dernière capture de chaque partie. » (clé `short_captured_parts`). Règle « dernière capture » inchangée. Test `tests/test_short_capture_of_part_p2_1731.py` (2).
- [x] **SONDE PASSAGE 612 (faite)** : `sonde_youtube_capture.py --vitesse 1 --sans-but-lille --tableaux ecart` → **P3-1720** ; `--parties 2 --sans-but-lille --tableaux ecart --feuilles ecart` → **P2-1721**, **P3-1722** ; `--parties 2 --xml --xml-decalage -30` (2 buts décalés de 30 s : dits un par un, seuil de 3 événements de l'« écart constant » voulu), `--vitesse 1 --sans-but-lille --tableaux juste --feuilles juste`, `--parties 2 --avant-capture --tableaux juste --feuilles juste --sans-but-lille` : rien de faux.
- [x] **P3-1720 TABLEAU D'ÉQUIPES IMPORTÉ SEUL (SCORE PAR PÉRIODE) + VIDÉO ARRÊTÉE EN P1 : SEULEMENT « LE TOTAL DU TABLEAU D'ÉQUIPES N'EST DONC PAS VÉRIFIÉ »** (sonde 612 : tableau d'équipes de P1 2–1, tableau lu 1–0 à Q1 0:40 ; P3-1617 ne traitait que les feuilles par joueuse de période) **FAIT** : `match_stats_routes._team_period_goals_arg(sheet)` (périodes 1–4 ou mi-temps, valeur manquante → None ; `{'doc': 'tableau', …}`) passé à `score_check(sheet_period_goals=)` par `_scoreboard_check_html` (tableau d'équipes seul) et `analysis_result_clean_v2._team_sheet_score_check` ; `app_bridge._sheet_periods_at_video_end` nomme « du tableau d'équipes de P1 … alors que le tableau de score affichait 1–0 à ce moment : à vérifier (but marqué à la fin de P1 après la dernière lecture, tableau d'équipes ou lecture du tableau de score) ». Feuilles par joueuse : libellés inchangés. Page Statistiques, page résultat, rapport. Test `tests/test_team_sheet_periods_video_end_p3_1720.py` (3).
- [x] **P2-1721 FEUILLE / TABLEAU D'ÉQUIPES DE P1 2–0, FIN DE P1 NON FILMÉE, TABLEAU LU AU DÉBUT DE P2 À 1–0 : RIEN NE LE DISAIT POUR P1** (sonde 612 ; P2-1692 ne voyait que le tableau EN AVANCE, P3-1569 seulement une lecture au chrono plein) **FAIT** : `analytics/scoreboard_clock._first_stable_in_period` + `_board_behind_sheets` appelés par `period_sheets_vs_board` quand la fin de la période n'est pas lue : la première lecture stable de la période suivante compte MOINS de buts pour une équipe que le cumul des feuilles jusqu'à la fin de la période (côtés inconnus : aucune attribution possible) → « P1 (fin de période non lue au tableau) : tableau lu ensuite en P2 1:30 (90 s de vidéo) Granville 1–0 Lille, alors que la feuille de P1 compte Granville 2 – 0 Lille jusqu'à la fin de P1 : Granville a moins de buts au tableau de score pendant P2 que sur les feuilles à la fin de P1 — feuille ou lecture du tableau à vérifier (un score ne redescend pas ; rien n'est corrigé). » Feuilles par joueuse et tableau d'équipes. Test `tests/test_board_behind_sheets_next_period_p2_1721.py` (3).
- [x] **P3-1722 « … ALORS QUE LE TABLEAU AFFICHAIT 1–1 À CE MOMENT : À VÉRIFIER (BUT MARQUÉ À LA FIN DE P2 APRÈS LA DERNIÈRE LECTURE …) » QUAND LA DERNIÈRE LECTURE EST LE CHRONO À 0:00** (même sonde : cause impossible) **FAIT** : `_sheet_periods_at_video_end(…, clock=)` : « … affichait 1–1 à la fin de P2 (chrono à 0:00) : à vérifier (feuille ou lecture du tableau). » Même test.
- [x] **P3-1710 SONDE DE BOUT EN BOUT « LIEN YOUTUBE CAPTURÉ (partage d'onglet) + FEUILLES » FAITE** (passage 611) : `source/tools/sonde_youtube_capture.py` (crée le match par `/analysis/url/create`, envoie une capture WebM VP8 synthétique à bandeau par morceaux `session` / `chunk` / `finish`, `playback_rate` réel ; options `--vitesse 1|2`, `--debut`, `--parties 2` (deux liens, durées relevées, `youtube_part`), `--sans-but-lille` (capture arrêtée à Q1 0:40), `--xml` (+ `--xml-decalage N` : timeline faite sur un autre fichier), `--feuilles juste|ecart`, `--tableaux juste|ecart`, `--avant-capture`). Sondes : vitesse 1 / 2 (temps source justes), `--debut 465 --xml --feuilles juste`, `--xml --feuilles ecart --tableaux ecart`, `--sans-but-lille --feuilles juste --tableaux juste`, `--avant-capture --xml --feuilles juste`, `--avant-capture --tableaux ecart --xml`, `--xml --xml-decalage -30`, `--parties 2 --xml`, `--parties 2 --feuilles juste --tableaux juste` → **P2-1711**, **P2-1712**, **P2-1713** ; le reste juste.
- [x] **P2-1711 « BUT LU AU TABLEAU ABSENT DU CODAGE, SCORE CODÉ FAUX ENSUITE » ALORS QUE LE BUT EST CODÉ AU MÊME CHRONO** (sonde 611 `--debut 465 --xml --xml-decalage 465` : timeline Sportscode aux instants d'un autre fichier, chronos justes ; « Granville 0:00 en tête ») **FAIT** : `analytics/scoreboard_clock.board_goal_cut` : pas de coupure quand un but codé (de l'équipe si le côté est prouvé), avec instant vidéo CODÉ qu'aucun passage au tableau n'explique déjà, a un chrono codé dans la fenêtre du passage (± 10 s). Test `test_coded_goals_off_capture_p2_1711.py` (la coupure reste pour un but vraiment absent ou un but déjà placé par la vidéo).
- [x] **P2-1712 BUTS CODÉS À DES INSTANTS VIDÉO HORS DE LA PARTIE LUE AU TABLEAU, CHRONOS JUSTES : RIEN NE LE DISAIT** (même sonde ; liens ▶ faux, `coding_vs_board` ne contrôle que les événements encadrés par des lectures, seuil de 3) **FAIT** : `scoreboard_clock.coded_goals_off_capture` (appariement au SEUL passage au score du même chrono sans but codé proche ; écart constant ± 5 s sur ≥ 2 buts dit une fois) → `app_bridge._board_checks` (rapport, page résultat) et `match_stats_routes._clock_check_html` (`#goalBoardCheck`). Même test.
- [x] **P2-1713 « TEMPS PASSÉ EN TÊTE NON MESURÉ (BORNES DES PÉRIODES INCONNUES) » QUAND UN BUT EST CODÉ JUSTE APRÈS L'ARRÊT DE LA VIDÉO** (sonde 611 `--sans-but-lille --xml` : capture arrêtée à Q1 0:40, but de Lille codé à Q1 0:30, dans la tolérance de 10 s de `cli.filmed_end`) **FAIT** : `events.score_flow` renvoie `buts_hors_bornes_video` (buts après la fin / avant le début filmés) ; `report.score_flow_html` : « temps passé en tête et plus longue période sans marquer non mesurés (1 but codé après le dernier chrono lu au tableau, vidéo arrêtée à P1 0:40 : non filmé ou chrono codé à vérifier) ». Même test.
- [x] **SONDE PASSAGE 610 (faite)** : `sonde_un_fichier_pause.py --pause 20 --q1-coupe 40 --feuilles q3 --q3-codage --reimport-after-parts` → **P3-1701** ; `--sans-bandeau --feuilles ecart`, `sonde_deux_fichiers.py --doublon video-reenc --tableaux ecart --sans-chrono --dater-fin --feuilles ecart`, `--chevauchement --chevauchement-variante seul2 --feuilles ecart --tableaux mt-ecart` : rien de faux.
- [x] **P3-1701 CONTRÔLE FEUILLE DE TOTAUX / TABLEAU DE SCORE, STATUT « ÉCART », VIDÉO ARRÊTÉE AVANT LA FIN : ARRÊT NON DIT** (sonde 610 : page résultat et rapport « le tableau affiche 3–1 à 210 s … dans l'ordre du total de la feuille importée (2–2) : des buts manquent ou sont attribués à la mauvaise équipe », vidéo arrêtée en Q3 7:00 ; P2-1615 ne traitait que partiel / concordant) **FAIT** : `analytics/app_bridge._sheet_ecart_video_end_note` (appelé par `_sheet_video_end_check`, qui reçoit maintenant les buts de la feuille) : une équipe a plus de buts sur la feuille qu'au tableau ET l'autre en a déjà plus au tableau → « La vidéo s'arrête avant la fin du match (dernier chrono lu au tableau : Q3 7:00, à 209,8 s) : des buts marqués ensuite, non filmés, peuvent expliquer l'écart de l'équipe à 1 au tableau et 2 sur la feuille, pas celui de l'équipe à 3 au tableau et 2 sur la feuille (un score ne redescend pas). » + phrase des feuilles de période (P3-1617 / P3-1693) ; côtés inconnus : même idée « quel que soit l'ordre des équipes » ; captures du lien en attente : « pas encore vus ». Tableau seulement au-dessus de la feuille : inchangé (P2-1615, test existant gardé). Page Statistiques, page résultat, rapport. Test `tests/test_sheet_ecart_video_end_p3_1701.py` (3).
- [x] **P3-1700 AVIS `#boxPartialCoding` « UNE PARTIE DE CES ÉCARTS PEUT VENIR DE CES PÉRIODES » À CÔTÉ DE FEUILLES DE PÉRIODE SANS BUT DANS CES PÉRIODES** (lacune 609) **FAIT** : `match_stats_routes._goal_free_periods` (périodes non codées dont la feuille de période, ou de mi-temps, compte 0 but pour les deux équipes) → `analytics/box_score.render_html(…, goal_free=)` + `_goal_free_txt` : « … Aucun but sur les feuilles de période de P3, P4 : les écarts de buts ne viennent pas de ces périodes, seuls ceux des autres statistiques peuvent en venir. » (une partie seulement : « Aucun but sur la feuille de période de P4 : les écarts de buts ne viennent pas de cette période. »). Sans feuilles de période : inchangé. Test `tests/test_box_partial_coding_goal_free_p3_1700.py` (4). Sondes 609 / 610 : avis vu sur la page Statistiques.
- [x] **SONDE PASSAGE 609 (faite)** : `sonde_deux_fichiers.py --chevauchement --feuilles ecart --tableaux juste` → **P3-1690**, **P3-1693** ; `--doublon xml --feuilles juste --tableaux mt-ecart` → **P3-1691** ; `--chevauchement --chevauchement-variante chrono --tableaux ecart` → **P2-1692** ; `--doublon both` : refus juste (vidéo en double) ; `--feuilles q12 --chevauchement`, `--sup-trou --tableaux juste --feuilles juste --lille-goal-unfilmed`, `sonde_un_fichier_pause.py --pause 20 --q1-coupe 60 --feuilles ecart --reimport-after-parts --q3-codage` : rien de faux.
- [x] **P3-1693 PAGE RÉSULTAT / RAPPORT, VIDÉO ARRÊTÉE : « BUTS DE LA FEUILLE DE P1 : 2–0, ALORS QUE LE TABLEAU AFFICHAIT 1–1 À CE MOMENT : À VÉRIFIER (BUT MARQUÉ À LA FIN DE P1 APRÈS LA DERNIÈRE LECTURE, …) »** (sonde 609 : cause impossible, le tableau compte déjà plus de buts pour Lille que la feuille) **FAIT** : `analytics/app_bridge._sheet_periods_at_video_end` : tableau en avance pour une équipe (côtés inconnus : aucune attribution possible) → « … affichait déjà 1–1 à ce moment : à vérifier (feuille ou lecture du tableau ; le tableau compte déjà plus de buts que la feuille jusqu'à la fin de P1, un but marqué après la dernière lecture ne l'explique pas). » Tableau en retard : inchangé. Test `tests/test_sheet_periods_board_ahead_video_end_p3_1693.py` (2).
- [x] **P2-1692 FEUILLES / TABLEAU D'ÉQUIPES DE PÉRIODE CONTREDITS PAR LE TABLEAU DE SCORE LU PENDANT LA PÉRIODE (FIN DE PÉRIODE NON LUE) : NON DIT** (sonde 609 `--chevauchement --chevauchement-variante chrono --tableaux ecart` : vidéo arrêtée à P1 0:20, tableau lu 1–1, tableau d'équipes de P1 « Granville 2 – 0 Lille » ; P2-1565 / P2-1566 ne comparaient qu'en fin de période) **FAIT** : `analytics/scoreboard_clock._last_stable_in_period` (dernière lecture fiable confirmée par la précédente au même score, mêmes filtres que `_period_end_scores`) + `_board_ahead_of_sheets` appelé par `period_sheets_vs_board` quand la fin de la période n'est pas lue : une équipe a déjà PLUS de buts au tableau lu que le cumul des feuilles jusqu'à la fin de la période (côtés inconnus : aucune attribution possible) → « P1 (fin de période non lue au tableau) : tableau lu en P1 0:20 (180 s de vidéo) Granville 1–1 Lille, alors que le tableau d'équipes de P1 compte Granville 2 – 0 Lille jusqu'à la fin de P1 : Lille a déjà plus de buts au tableau de score que dans le tableau d'équipes — … à vérifier (un score ne redescend pas ; rien n'est corrigé). » Tableau qui compte moins (buts marqués après la dernière lecture), lecture isolée : rien. Feuilles par joueuse et tableau d'équipes (page Statistiques). Mi-temps : lecture de P2, sinon de P1, comparée au cumul de MT1 (« P1 (fin de P2 non lue au tableau) … »). Test `tests/test_period_sheets_board_ahead_p2_1692.py` (3).
- [x] **P3-1691 MATCH CODÉ + FEUILLE PAR JOUEUSE 2 – 1 + TABLEAU D'ÉQUIPES 3 – 1 : « SCORE FINAL 3 – 1 (TABLEAU D'ÉQUIPES IMPORTÉ) » SANS DIRE NULLE PART SUR LA PAGE STATISTIQUES QUE LA FEUILLE N'EN COMPTE QUE 2** (sonde 609 `--doublon xml --feuilles juste --tableaux mt-ecart` ; l'avis P2-1210 « il compte des buts absents des lignes de joueuses » n'est affiché que dans le comparatif de la feuille, sans codage) **FAIT** : `analytics/team_sheet.box_gaps(…, more_goals=)` ; `_team_sheet_section` : « Buts : Granville 3 dans le tableau, 2 sur la feuille par joueuse (1 but de cette équipe sans joueuse sur la feuille) ». Comparatif de la feuille et page résultat (qui le disent déjà) : inchangés. Test ajouté dans `tests/test_team_sheet_period_unfilmed_p3_1690.py`.
- [x] **P3-1690 TABLEAU D'ÉQUIPES PAR PÉRIODE + VIDÉO ARRÊTÉE : « P2 : … 1 BUT AU TABLEAU D'ÉQUIPES DE P2, NON CODÉ(S) (AUCUNE ACTION CODÉE DANS CETTE PÉRIODE) » SANS DIRE QUE P2 N'EST PAS FILMÉE** (sonde 609 ; la section des feuilles juste en dessous le disait depuis P3-1642) **FAIT** : `match_stats_routes._team_sheet_section(…, video_end=)` passe `video_end` à `box_score.period_goal_checks(doc="tableau")` ; l'appelant donne `_video_diag(…, "video_end_unfilmed") or _video_end_pending(…)` (captures du lien en attente : « pas encore mesurée », P3-1661). Sans arrêt connu : inchangé. Test `tests/test_team_sheet_period_unfilmed_p3_1690.py` (3, échouent sans le correctif).
- [x] **P3-1680 LIEN ▶ DE LA LISTE DES BUTS (ET DE LA CHRONOLOGIE DE LA PAGE RÉSULTAT) SANS RÉSERVE POUR UN BUT CODÉ AU SAUT DE LA VIDÉO, CHRONO DANS LE PASSAGE ABSENT** (lacune 607, sonde `sonde_deux_fichiers.py --sup-trou` : ligne « P2 07:55 Granville #4 … ▶ 1:31 » sans avis, le morceau du saut n'étant pas dans `trous_video`, P2-1527 ne le voyait pas) **FAIT** : `analytics/scoreboard_clock.unfilmed_jump_span` (critères de P3-1670, factorisés) ; `analytics/cli.generate_report` ajoute à `buts_hors_video` les buts non déjà couverts avec `saut` ; `report.goals_table` : « instant vidéo au saut de la vidéo (tableau lu P1 0:00 à 89,9 s puis P2 5:56 à 93,1 s) : chrono codé dans le passage absent, ce but ne se voit pas à cet instant, à vérifier » ; `analysis_result_clean_v2._mark_off_video` → `hors_video_saut` + gabarit `analysis_result_clean_v2.html`. Test `tests/test_goal_link_unfilmed_jump_p3_1680.py` (3). Sonde rejouée : avis sur Statistiques, Résultat et import.
- [x] **P3-1670 ACTION CODÉE AVEC UN INSTANT VIDÉO AU SAUT DE LA VIDÉO (DÉBUT / FIN DE PÉRIODE NON FILMÉ) ALORS QUE SON CHRONO TOMBE DANS LE PASSAGE ABSENT : RIEN N'ÉTAIT DIT** (sonde 607 `sonde_deux_fichiers.py --sup-trou` : but de Granville codé P2 7:55 à 91 s, le tableau lit P1 0:00 à 89,9 s puis P2 5:56 à 93,1 s ; `clock_at` renvoyait « changement de période » donc aucun contrôle, et le lien ▶ de la liste des buts menait à un moment qui ne le montre pas) **FAIT** : `analytics/scoreboard_clock._unfilmed_jump` (appelé par `coding_vs_board` quand l'instant n'est pas daté) : lectures avant / après de périodes différentes (la suivante plus grande), chacune à ≤ 8 s de l'instant et confirmée par sa voisine (`_confirmed`), période codée = l'une des deux et chrono codé inatteignable depuis elle (au-delà du temps vidéo + 10 s) → « Granville but codé P2 7:55 à 91 s de vidéo : le tableau lit P1 0:00 à 89,9 s puis P2 5:56 à 93,1 s — ce moment du match tombe entre les deux, dans un passage absent de la vidéo (saut de la vidéo à cet endroit) : l'action n'est pas filmée et son instant vidéo ne la montre pas (chrono codé ou instant vidéo à vérifier, rien n'est corrigé). » Page Statistiques `#clockBoardCheck`, page résultat et rapport. Chrono atteignable, lecture isolée : rien. Test `tests/test_coded_action_in_video_jump_p3_1670.py` (4).
- [x] **SONDE PASSAGE 607 (faite)** : `sonde_deux_fichiers.py --feuilles ecart --tableaux ecart --sup-trou` puis `--sup-trou` seul : défaut **P3-1670** (but codé au saut de la vidéo, chrono dans le passage non filmé, non dit). `sonde_un_fichier_pause.py --q3-codage --feuilles ecart --tm-exclusion` : rien de faux (écarts de tirs de Granville non comparés au-dessus de 3 buts seuls codés : seuil voulu P1-252 / P2-1216 ; `--q3-codage` sans `--reimport-after-parts` ne code pas Q3).
- [x] **P3-1660 FEUILLE DE TOTAUX + CAPTURES DU LIEN YOUTUBE EN ATTENTE : « PÉRIODES … SANS ÉVÉNEMENT CODÉ … CODAGE INCOMPLET » SANS DIRE QUE CES PÉRIODES NE SONT PAS ENCORE MESURÉES** (lacune 605) **FAIT** : `analytics/box_score._waiting_parts_txt` + `render_html` (fin de vidéo avec `uncaptured_parts`) : « Périodes 3, 4 sans événement codé, pas encore mesurées (captures arrêtées en P2, partie 3 du lien pas encore capturée) : la feuille couvre le match entier, les captures et le codage pas encore — … à coder une fois capturées (ou sur le lecteur du lien) » ; cas mixte « (P3, P4 pas encore mesurées, …) … codage incomplet ou des parties pas encore capturées ». Jamais « non filmée ». `match_stats_routes._video_end_pending` (fin des captures écartée par `_video_diag`, P2-1612) passée seulement à cet avis. Test `tests/test_box_partial_coding_pending_captures_p3_1660.py` (3, dont 1 de bout en bout).
- [x] **P3-1661 FEUILLES DE PÉRIODE + CAPTURES DU LIEN EN ATTENTE : « P3 : LILLE 1 BUT SUR LA FEUILLE DE P3, NON CODÉ(S) (AUCUNE ACTION CODÉE DANS CETTE PÉRIODE) » SANS DIRE QUE P3 N'EST PAS ENCORE CAPTURÉE** (vu en faisant P3-1660 ; pendant de P3-1642) **FAIT** : `box_score.period_goal_checks` : « … : P3 pas encore mesurée, captures arrêtées en P2, partie 3 du lien pas encore capturée » ; `_box_score_html` passe `video_end or _video_end_pending(…)`. Test `tests/test_period_sheet_pending_captures_p3_1661.py` (2, dont 1 de bout en bout).
- [x] **P3-1651 EN-TÊTE DE COLONNE « SCORE CODÉ » DES LISTES DE MATCHS AUSSI POUR UN SCORE DE FEUILLE / TABLEAU D'ÉQUIPES IMPORTÉ** (lacune 603) **FAIT** : `matches.html` (en-tête + étiquette des cartes mobiles), `my_team.html`, `team_detail.html` : `score_head` = « Score codé / importé » dès qu'un score de la liste a `source` ≠ `codage` (`main._coded_scores`), sinon « Score codé » (inchangé). Test `tests/test_lists_score_header_imported_p3_1651.py` (2). CI de la branche `agent/p3-1651` verte.
- [x] **P3-1650 FEUILLE DE TOTAUX + VIDÉO ARRÊTÉE : « PÉRIODES 3, 4 SANS ÉVÉNEMENT CODÉ : … UNE PARTIE DE CES ÉCARTS PEUT VENIR DU CODAGE INCOMPLET » NE DISAIT PAS QUE CES PÉRIODES NE SONT PAS FILMÉES** (lacune 604, retrouvée par la sonde 605 `sonde_deux_fichiers.py --feuilles juste --tableaux juste`) **FAIT** : `analytics/box_score.render_html(…, video_end=)` + `_unfilmed_missing` ; `match_stats_routes._box_score_html` passe `_video_diag(…, "video_end_unfilmed")` (déjà None pour des captures du lien en attente, P2-1612). Toutes les périodes non codées non filmées → « Périodes 3, 4 sans événement codé, non filmées (vidéo arrêtée en P2) : la feuille couvre le match entier, la vidéo et le codage non — une partie de ces écarts peut venir de ces périodes, impossibles à coder depuis la vidéo. » ; une partie seulement → « Périodes 2, 3, 4 sans événement codé (P3, P4 non filmées, vidéo arrêtée en P2) : … du codage incomplet ou des moments non filmés. » ; sans arrêt connu : inchangé. Test `tests/test_box_partial_coding_unfilmed_p3_1650.py` (4, dont 1 de bout en bout ; tous échouent sans le correctif).
- [x] **P3-1641 FEUILLES DE PÉRIODE + VIDÉO D'UN SEUL FICHIER ARRÊTÉE EN P2 : « LE BUT DES FEUILLES DE P3, P4 N'A PAS ENCORE ÉTÉ VU »** (sonde 604 : « pas encore » laisse croire qu'il le sera, vrai seulement pour des captures du lien en attente ; feuille de P4 sans but nommée avec celle de P3) **FAIT** : `analytics/app_bridge._sheet_periods_at_video_end(…, waiting=)` (passé par `_sheet_video_end_check` : parties du lien pas encore capturées) : vidéo vraiment arrêtée → « le but de la feuille de P3 n'a pas été filmé (aucun but de la feuille de P4) » ; captures en attente : « pas encore été vu » gardé ; seules les feuilles qui ont des buts sont nommées. Page résultat et rapport HTML (vérifié par la sonde). Test `tests/test_sheet_periods_stopped_video_p3_1641.py` (2).
- [x] **P3-1642 PAGE STATISTIQUES « P3 : LILLE 1 BUT SUR LA FEUILLE DE P3, NON CODÉ(S) (AUCUNE ACTION CODÉE DANS CETTE PÉRIODE) » SANS DIRE QUE P3 N'EST PAS FILMÉE** (sonde 604) **FAIT** : `analytics/box_score.period_goal_checks(…, video_end=)` (`_video_diag(…, "video_end_unfilmed")` depuis `_box_score_html` ; captures en attente : None, P2-1612) : « … non codé(s) (aucune action codée dans cette période : P3 non filmée, vidéo arrêtée en P2) ». Quarts seulement (mi-temps : inchangé). Test `tests/test_period_sheet_unfilmed_period_p3_1642.py` (2).
- [~] **P3-1640 — DOUBLON DE P3-1631 (fait par le passage 603 ; la version du passage 604, codée en parallèle, a été abandonnée au rebase)** ÉCART D'EXCLUSIONS AVEC LE TABLEAU D'ÉQUIPES SANS RENVOI À L'EXCLUSION DU PASSAGE FILMÉ DEUX FOIS COMPTÉE UNE FOIS** (lacune 589) (passage 604)
- [x] **P3-1633 LISTES DE MATCHS (HISTORIQUE DES ANALYSES, « VOS MATCHS ») : SCORE D'UN TABLEAU D'ÉQUIPES IMPORTÉ SEUL ÉCRIT « BUTS DE LA FEUILLE GRANVILLE 0 – 1 LILLE » / INFOBULLE « BUTS CODÉS »** (sonde 603) **FAIT** : `main._coded_scores` ajoute `source` (`tableau` / `feuille` / `codage`, d'après `coded_stats_notice`) ; `templates/analysis_history.html` « score du tableau d’équipes … » ; `templates/matches.html` infobulle « Score du tableau de totaux par équipe importé » / « Buts de la feuille de totaux importée » / « Buts codés » + `data-score-source`. Test `tests/test_lists_team_sheet_score_source_p3_1633.py` (2, échouent sans le correctif).
- [x] **P3-1632 `07_STATISTIQUES/README.TXT` DU DOSSIER .ZIP, TABLEAU D'ÉQUIPES IMPORTÉ SEUL : « AUCUN CODAGE ; LE RAPPORT NE REPOSE SUR AUCUNE DONNÉE (TOUTES LES STATISTIQUES NON MESURÉES) »** alors que `rapport_statistique.html` détaille ce tableau et compare ses buts au tableau de score lu (sonde 603) **FAIT** : `match_stats_routes.append_statistics_to_zip` : « le rapport repose sur le tableau de totaux par équipe importé seul (sans joueuses ni chronologie : statistiques du codage non mesurées) » ; si le rapport contient `#scoreBoardCheck` (sans codage) : « Buts importés comparés au tableau de score lu par l’analyse vidéo : contrôle dit dans rapport_statistique.html, à vérifier (rien n’est corrigé). » Test `tests/test_zip_readme_team_sheet_only_p3_1632.py` (1, échoue sans le correctif).
- [x] **P3-1631 ÉCART « EXCLUSIONS COMMISES : LILLE 2 DANS LE TABLEAU, 1 CODÉ » SANS RENVOI À LA FUSION À L'IMPORT DE L'EXCLUSION DU PASSAGE FILMÉ DEUX FOIS** (lacune 589) **FAIT** : à l'import, `match_stats_routes._refilmed_counts(conflicts)` (notes P1-1541 `REFILMED_MARK` « … codée dans deux parties vidéo différentes », lues avant les noms d'équipes) → `summary.refilmed` [{type, equipe, n}] du journal d'import ; `_refilmed_merges(match, coding)` (même révision du codage, sinon rien) → `analytics/team_sheet.coding_gaps(…, refilmed=)` : quand le tableau compte PLUS que le codage pour ce type et cette équipe, « (1 exclusion de cette équipe codée dans deux parties vidéo qui se recouvrent a été comptée une seule fois à l'import, comme le même passage filmé deux fois : si c'étaient deux actions distinctes, l'écart peut venir de là) ». Section « Tableau de totaux par équipe importé » du rapport et README de l'export. Rien n'est corrigé. Test `tests/test_team_sheet_gap_refilmed_merge_p3_1631.py` (3, dont 1 de bout en bout ; échouent sans le correctif).
- [x] **LACUNE 592 « PÉRIODE D'AU MOINS 5:53 : CHRONO LU À Q2 5:53 » ALORS QUE Q2 5:56 EST LU JUSTE AVANT : NON CORRIGÉ, VOULU** (passage 603) : `services/analysis_diagnostics.observed_period_floor` garde le plus petit chrono d'une paire de lectures concordantes (5:56 → 5:53) pour une BORNE BASSE robuste à une erreur d'OCR sur la première lecture ; écart de 3 s sans effet sur les comptes.
- [x] **P3-1630 PAGE RÉSULTAT / RAPPORT HTML AVEC TABLEAU D'ÉQUIPES IMPORTÉ SEUL : SCORE LU ET SCORE DU TABLEAU D'ÉQUIPES DITS SÉPARÉMENT, SANS CONTRÔLE ENTRE EUX** (lacune 601) **FAIT** : `analysis_result_clean_v2._team_sheet_score_check(db, match, sheet, snapshot)` (sans feuille par joueuse — sinon `_box_score_summary` contrôle déjà les buts complétés ; buts absents ou tableau de score non relu : rien) = même `score_check(source="feuille", video_end=, later_uncertain=)` que la page Statistiques (P2-1618), libellé `_team_sheet_wording` ; `_team_sheet_summary(…, snapshot)` → page résultat `#teamSheetScoreCheck` (« Contrôle avec le tableau de score relu par la vidéo : … total du tableau d'équipes importé (2–1) … ») sous `#teamSheetOnlyNote` ; `_team_sheet_report(…, snapshot)` → rapport exporté (section « Tableau de totaux par équipe importé », sans codage) et « Écart avec le tableau de score à vérifier (voir plus haut) » dans `#scoreBasis`. Test `tests/test_team_sheet_only_board_check_result_p3_1630.py` (3, échouent sans le correctif).
- [x] **P3-1620 « EXCLUSIONS ADVERSES SUIVIES D'UN BUT : LYON 0/1 » ALORS QU'UN BUT REJETÉ À L'IMPORT (CHRONO ILLISIBLE, INSTANT NON DATÉ AU TABLEAU…) A PU SUIVRE L'EXCLUSION** (lacune P3 du passage 595 ; l'avis de rejet n'était qu'en tête de page) **FAIT** : `match_stats_routes._rejected_goals(match, coding)` (buts hors penalty / tirs au but parmi les lignes à recoder `summary.recode` du dernier import, même révision du codage, sinon rien ; plancher : 20 lignes gardées) → meta `buts_rejetes` → `analytics/cli.generate_report` `S['buts_rejetes']` → `analytics/report.rejected_goals_note` ajouté à `#apresExclusion` et à la ligne « Exclusions adverses suivies d'un but » des Points clés : « 1 but rejeté au dernier import (Lyon 1, instant inconnu) n’est pas compté ici : une exclusion peut avoir été suivie d'un but rejeté — à recoder pour le savoir. » Rien n'est compté ni deviné. Test `tests/test_rejected_goal_after_exclusion_p3_1620.py` (3, dont 1 de bout en bout ; échouent sans le correctif).
- [x] **P2-1618 TABLEAU DE TOTAUX PAR ÉQUIPE IMPORTÉ SEUL, VIDÉO ANALYSÉE : AUCUN CONTRÔLE AVEC LE TABLEAU DE SCORE, SCORE LU JAMAIS DIT SUR LA PAGE STATISTIQUES** (sonde 601 ; `_scoreboard_check_html` ne regardait que la feuille par joueuse, puis « feuille importée sans contrôle possible : rien ») **FAIT** : `match_stats_routes._scoreboard_check_html` : buts = `_box_goals` (feuille par joueuse complétée par le tableau d'équipes, comme le rapport P0-926 ; tableau d'équipes seul : ses buts), même contrôle qu'une feuille de totaux (P2-1615 compris) ; tableau d'équipes seul nommé comme tel (`_team_sheet_wording` : « dans l'ordre du total du tableau d'équipes importé (2–1) », « des buts manquent … dans le tableau d'équipes »). Test `tests/test_team_sheet_only_board_check_p2_1618.py` (2, dont 1 de bout en bout).
- [x] **P3-1617 FEUILLES PAR JOUEUSE DE PÉRIODE ADDITIONNÉES + VIDÉO / CAPTURES ARRÊTÉES PENDANT Q3 : SEULEMENT « LE TOTAL DE LA FEUILLE N'EST DONC PAS VÉRIFIÉ »** (sonde 601, Q1.csv … Q4.csv) **FAIT** : `analytics/app_bridge._sheet_periods_at_video_end` (via `score_check(…, sheet_period_goals=)`, buts par période de `match_stats_routes._sheet_period_goals_arg` ; page Statistiques et rapport) : « Buts des feuilles de P1 à P3 : 1–1, comme le tableau à ce moment ; le but de la feuille de P4 n'a pas encore été vu. » / écart : « … alors que le tableau affichait 1–1 à ce moment : à vérifier (but marqué à la fin de P3 après la dernière lecture, feuille ou lecture du tableau) » ; mi-temps (MT1 si arrêt en P2). Aucune feuille finissant à la période de l'arrêt ou cumul incomplet : rien ajouté. Test `tests/test_sheet_periods_video_end_p3_1617.py` (4, dont 1 de bout en bout).
- [x] **P3-1616 « LE CODAGE CORRESPOND AUX BUTS MARQUÉS PENDANT LA VIDÉO JUSQU'À SA FIN » QUAND CE SONT LES CAPTURES DU LIEN QUI S'ARRÊTENT** (lacune 600, `_filmed_only_until_end`) **FAIT** : « Le codage correspond aux buts marqués pendant les captures du lien, jusqu'à leur arrêt : le tableau affichait déjà 4–3 à la première lecture … (partie 3 du lien pas encore capturée) ». Vidéo vraiment arrêtée : inchangé. Test ajouté dans `tests/test_score_check_filmed_until_end_p2_1488.py`.
- [x] **SONDE PASSAGE 601 (faite)** : 3 liens YouTube, parties 1–2 capturées (Q1–Q3, tableau 1–1 à la fin), partie 3 (Q4) pas encore capturée, feuille par joueuse importée seule (2–1, 1–1, 0–1) ; page Statistiques. 0–1 : écart dit, juste. Défaut : **P2-1615**.
- [x] **P2-1615 FEUILLE DE TOTAUX + VIDÉO / CAPTURES DU LIEN ARRÊTÉES AVANT LA FIN DU MATCH : « LA LECTURE DU TABLEAU PEUT S'ARRÊTER AVANT LA FIN DU MATCH » (cause connue non dite), « LE TOTAL DE LA FEUILLE IMPORTÉE CORRESPOND AU DERNIER SCORE RELU » SANS DIRE QUE LA FIN DU MATCH N'EST PAS RELUE** **FAIT** : `analytics/app_bridge.score_check(…, video_end=)` → `_sheet_video_end_check` (source « feuille » seulement) : partiel → « les captures du lien s'arrêtent avant la fin du match (dernier chrono lu au tableau : Q3 0:10, à 1430,3 s ; partie 3 du lien pas encore capturée) : les buts marqués ensuite n'ont pas encore été vus, le total de la feuille n'est donc pas vérifié par le tableau » (vidéo vraiment arrêtée : « la vidéo s'arrête … n'ont pas été filmés ») ; concordant → « Tableau relu seulement jusqu'à Q3 0:10, à 1430,3 s (captures du lien arrêtées avant la fin du match ; partie 3 …) : d'après la feuille, aucun but n'est marqué ensuite ; la fin du match n'est pas vérifiée par le tableau ». Statuts et écart inchangés ; codage inchangé. Branché page Statistiques (`match_stats_routes`) et rapport (`analysis_result_clean_v2`), `video_end` = `video_end_unfilmed` du diagnostic. Test `tests/test_sheet_check_video_end_p2_1615.py` (4, dont 1 de bout en bout).
- [x] **P3-1613 PARTIE DU MILIEU D'UN MATCH EN PLUSIEURS LIENS YOUTUBE NON CAPTURÉE (PARTIES 1 ET 3 CAPTURÉES) : LA PÉRIODE QU'ELLE CONTIENT N'ÉTAIT NOMMÉE NULLE PART** (lacune 599 : seule l'en-tête « Parties non capturées : 2 » ; aucun changement de période n'est lu à travers une partie manquante, donc ni « absente » ni « non mesurée ») **FAIT** : `services/analysis_diagnostics.uncaptured_middle_parts(observations, captured, missing, period_s)` (dernière lecture en jeu avant la suite de parties manquantes, première après, étiquette `partie` de l'agrégat) → `analysis_diagnostics(…, uncaptured_middle=)` (passé par `analysis_product` depuis l'agrégat) : « Partie 2 du lien pas encore capturée (dernière lecture du tableau avant : Q2 0:10, score 1–0 à 950,3 s de la chronologie du match, partie 1 ; première lecture après : Q4 8:00, score 1–0 à 1440,3 s, partie 3) : fin de Q2 et Q3 pas encore mesurées — la capturer pour compléter le match ; aucune action de ces moments n’est vue. Score lu inchangé (1–0) avant et après. » (score différent : « but(s) marqué(s) pendant cette partie, pas encore vu(s) » ; « début de Qn » seulement si la durée de période est réglée ; clé `uncaptured_middle`). Parties manquantes au début / à la fin : non concernées (P2-1458 / P2-1612). Test `tests/test_uncaptured_middle_part_p3_1613.py` (3, dont 1 de bout en bout).
- [x] **P3-1614 « À LA FIN DE LA VIDÉO … LES BUTS CODÉS APRÈS CE MOMENT N'ONT PAS ÉTÉ FILMÉS (VIDÉO ARRÊTÉE AVANT LA FIN DU MATCH) » / « PÉRIODES 3, 4 … NON FILMÉES (VIDÉO ARRÊTÉE À …) » QUAND CE SONT LES CAPTURES YOUTUBE QUI S'ARRÊTENT** (lacune 599 ; `_scoreboard_check_html` lit `video_end_unfilmed` sans passer par `_video_diag`) **FAIT** : `coded_score_at_video_end` / `coding_bounded_by_video_end` reportent `uncaptured_parts` (seulement s'il y en a : sorties inchangées sinon) ; `analytics/app_bridge._uncaptured_txt` → `_video_end_note` (« À la fin des captures du lien (dernier chrono lu au tableau : Q1 7:30, à 29,8 s ; partie 3 du lien pas encore capturée) … n'ont pas encore été vus »), `_missing_after_video_end_note` (« pas encore mesurées (captures arrêtées à …) … Le codage s'arrête avec les captures »), `_filmed_only_until_end`. Vidéo vraiment arrêtée : textes inchangés. Test `tests/test_score_check_uncaptured_parts_p3_1614.py` (3, dont 1 de bout en bout page Statistiques).
- [x] **P2-1610 SONDE (passage 599) : capture simulée en 3 liens YouTube (Q1–Q2, Q3, Q4), parties 1 et 2 capturées, durée de la partie 2 jamais relevée (portée manuelle) → partie 3 non calée, non capturée** : deux défauts trouvés → P1-1611, P2-1612. Partie du milieu non capturée (parties 1 et 3) : rien de faux affirmé (en-tête « Parties non capturées : 2 — non mesurées, pas zéro »).
- [x] **P1-1611 PÉRIODE LUE AU TABLEAU DITE « ABSENTE DE LA VIDÉO »** (agrégat de parties dont seule la jonction porte un changement de période « Q2 → Q3 » : « Période Q1 absente de la vidéo : aucune action de cette période n’est comptée » alors que la partie 1 montre Q1) **FAIT** : `services/analysis_diagnostics.periods_read` (période lue au moins deux fois de suite, relectures / lectures isolées contredites écartées) retire ces périodes de `missing_periods` dans `analysis_diagnostics`. Période jamais lue (vidéo commencée en Q3) : toujours dite absente. Test `tests/test_period_read_never_absent_p1_1611.py` (2).
- [x] **P2-1612 DERNIÈRES PARTIES YOUTUBE PAS ENCORE CAPTURÉES : « VIDÉO ARRÊTÉE AVANT LA FIN DU MATCH … Q4 NON FILMÉE »** (Q4 est dans le lien 3, pas encore capturé) **FAIT** : `analysis_product._uncaptured_after(aggregate)` → `analysis_diagnostics(…, uncaptured_after=)` : « Captures arrêtées à la partie 2 du lien (dernière lecture du tableau : Q3 0:10, à 1430,3 s de la chronologie du match) : fin de Q3 et Q4 pas encore mesurées — partie 3 du lien pas encore capturée : la capturer pour mesurer la fin du match… » ; `video_end_unfilmed.uncaptured_parts` ; page Statistiques : `_video_diag` ne borne plus le codage (Q4 codé sur le lien 3 jamais « non filmé »), phrase `scoreBoardOnly` « Les captures s’arrêtent avant la fin du match (partie 3 du lien pas encore capturée). ». Toutes les parties capturées : message inchangé. Test `tests/test_uncaptured_last_parts_p2_1612.py` (2, dont 1 de bout en bout).
- [x] **P3-1600 ACTION DATÉE AU TABLEAU AU TOUT DÉBUT D'UNE 2ᵉ PARTIE VIDÉO (AVANT LA 1re LECTURE DE CETTE PARTIE) : REFUSÉE « CHANGEMENT DE PÉRIODE AU TABLEAU AUTOUR DE 91 S »** (lacune 595/597 : vrai, mais la cause est la jonction ; la lecture précédente vient de la partie d'avant) **FAIT** : `analytics/app_bridge._part_start_reason` (appelé par `_board_clock(row, readings, part_offsets)`) : instant dans la partie k ≥ 2 sans aucune lecture entre le début de la partie et lui → « instant au début de la partie 2 de la vidéo (commence à 90 s) : aucune lecture du tableau dans cette partie avant 91 s ; première lecture de cette partie à 94 s (P2 8:00) ; la lecture précédente vient de la partie 1 — instant non daté (écrire la période et le chrono de l'action dans le fichier) ». Rien n'est daté (chrono possiblement arrêté avant la 1re lecture). Vidéo d'un seul tenant, lecture déjà faite dans la partie : inchangé. Test `tests/test_part_start_board_reason_p3_1600.py` (3, 1 échoue sans le correctif).
- [x] **P3-1601 ANCIEN LIEN COURT `youtube.com/e/ID` : PRIS POUR UNE PAGE GÉNÉRIQUE À CAPTURER** (lacune 596/597) **FAIT** : `services/video.youtube_embed` (motif `/e/ID`) et `truncated_youtube_link` (`/e/` tronqué dit). Test `tests/test_youtube_old_short_link_p3_1601.py` (2).
- [x] **SONDE PASSAGE 597 (faite)** : entrée YouTube — lien de liste de lecture / chaîne / recherche en lien principal → **P2-1595**. Capture en plusieurs liens avec une partie de durée inconnue : relu (`youtube_parts.offsets` / `capture_offset` / `remap_capture`, P1-125, P2-1400, P2-1224) — décalage jamais deviné, captures non calées hors agrégat ; rien de faux trouvé à la lecture (pas de sonde de bout en bout : aucun script de capture simulée).
- [x] **P2-1595 LIEN DE LISTE DE LECTURE / CHAÎNE / RECHERCHE / ACCUEIL YOUTUBE EN LIEN PRINCIPAL : ACCEPTÉ COMME PAGE À CAPTURER** (partage d'onglet d'une liste de vignettes, ou vidéos enchaînées par la lecture automatique sans chronologie des parties ; décision de la sonde 596 tranchée : refuser) **FAIT** : `services/video.youtube_listing_page` (`/playlist`, `/@x[/videos|streams|…]`, `/channel|c|user/x[/onglet]`, `/results`, `/`, `/feed`) + `youtube_listing_reason` (« Ce lien est une liste de lecture YouTube, pas une vidéo : ouvrez la vidéo du match et copiez son lien … Match en plusieurs vidéos : collez un lien par partie ») → 400 dans `/analysis/url/create`, `POST /matches` (sauf fichier vidéo choisi aussi : le lien ne sert pas) et `/stats/import/new`. Restent acceptés : `watch?v=…&list=…`, `/@club/live`, `/channel/UC…/live`, `/embed/videoseries`, `/embed/live_stream`. Liens des autres parties (`youtube_parts.parse_links`) : « ligne N : … mène à une liste de lecture YouTube, pas à une vidéo … » au lieu de « n'est pas un lien de vidéo ». Test `tests/test_youtube_listing_page_sonde_597.py` (3).
- [x] **SONDE PASSAGE 596 (faite)** : entrée YouTube, formes de liens (youtu.be `?si=&t=`, `watch?app=desktop&v=`, m., shorts, live, `#t=`, liste `&list=`, `<…>`, majuscules, `@club/live`, playlist) : toutes justes, sauf les liens TRONQUÉS → **P2-1590**. `watch?v%3DID` encodé hors enveloppe → **P3-1591**. Non traités (rares / à trancher) : ancien format court `youtube.com/e/ID`, `gaming.youtube.com` (fermé) ; lien de LISTE DE LECTURE seule (`/playlist?list=`) en lien principal : accepté comme page générique à capturer (chronologie des parties non calée) — à trancher : refuser en demandant un lien par partie ?
- [x] **P3-1591 LIEN `youtube.com/watch?v%3DID%26t%3D30` (REQUÊTE ENCODÉE UNE FOIS DE TROP, HORS ENVELOPPE P2-406) : REFUSÉ** **FAIT** : `services/video.normalize_video_url` décode une fois la requête `v%3D…`. Test ajouté dans `tests/test_truncated_youtube_link_p2_1590.py`.
- [x] **P2-1590 LIEN YOUTUBE TRONQUÉ À L'AFFICHAGE (« https://youtu.be/dQw4w9W… » COPIÉ D'UN MESSAGE, IDENTIFIANT DE 6–10 CARACTÈRES) OU TROP LONG : PRIS POUR UNE AUTRE VIDÉO, INEXISTANTE** (capture et lecteurs du rapport vides, partie de match enregistrée sous un faux identifiant, sans un mot) **FAIT** : `services/video.youtube_embed` : identifiant de EXACTEMENT 11 caractères (suivi d'un caractère hors identifiant) ; `truncated_youtube_link` (lien de vidéo dont l'identifiant de ≥ 6 caractères n'en a pas 11 ; plus court : lien générique inchangé, les tests utilisent `watch?v=abc` comme lien quelconque) → `/analysis/url/create` : 400 « Ce lien YouTube semble tronqué … recopiez le lien complet depuis le bouton « Partager » » ; `youtube_parts.parse_links` (liens des autres parties, page Statistiques) : erreur « ligne N : … semble tronqué … ». Test `tests/test_truncated_youtube_link_p2_1590.py` (3, échouent sans le correctif).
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

### 2026-12-29 ~01:40–02:15 UTC (passage 614)
- Audit : CI de main en cours sur e37f26e au départ (passage 613 terminé) ; aucun item EN COURS ; P3-1733 marqué et poussé avant le code (numéros 1740–1749 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : **P3-1733** [x] (capture courte de la dernière partie / du lien unique : « pas encore mesuré » au diagnostic, page Statistiques, contrôle des feuilles).
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 910 passés, 33 ignorés, 0 échec (25 min).
- Sondes : `sonde_youtube_capture.py --recapture courte-apres --vitesse 1 --feuilles ecart --tableaux ecart` (après correctif : cohérent partout) ; `--parties 2 --sans-but-lille --feuilles ecart` : rien de faux (Q3, Q4 réellement non filmées : la sonde ne filme que deux quarts).
- Lacunes vues, non traitées : aucune nouvelle. La sonde ne sait pas recapturer courte la DERNIÈRE partie (cas couvert par le test seulement) : option possible `--recapture-partie 2`.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97,6 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644 ; nouvelles sondes (`--recapture-partie 2`, `--parties 2 --recapture courte-apres --feuilles ecart --tableaux ecart`).

### 2026-12-29 ~00:40–01:35 UTC (passage 613)
- Audit : CI de main verte (2dd8764). Passage 612 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code (numéros 1730–1739 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`). Le dépôt a été renommé `aquametric-Waterpolo` (push redirigé, sans effet).
- Items : **P3-1730** [x], **P2-1731** [x], **P2-1732** [x] (sonde 613 ; nouvelle option `--recapture` de `sonde_youtube_capture.py`). P2-1731 / P2-1732 préparés dans un worktree (scratchpad) pendant la suite complète de P3-1730.
- Tests : 3 fichiers ajoutés (2 + 2 + 2) ; aucun test existant modifié. Suites complètes locales (measurement_recovery / ocr_lazy désélectionnés) : P3-1730 7 903 passés, 33 ignorés, 0 échec (21 min) ; P3-1730 + P2-1731 + P2-1732 : 7 907 passés, 0 échec (19 min). CI GitHub `agent/p2-1731` / `agent/p2-1732` lancées (encore en cours au départ ; main poussé après la suite locale verte).
- Lacunes vues, non traitées : **P3-1733** (capture courte : « vidéo arrêtée … non filmées » gardé avant la note, et en aval sur la page Statistiques).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97,5 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; P3-1733 ; reste P1-1411 / P1-644. Sondes possibles : `--recapture courte-apres --parties 2` avec la partie 2 recapturée courte (dernière partie), `--parties 2 --sans-but-lille --feuilles ecart`.

### 2026-12-28 ~23:40 – 2026-12-29 ~00:25 UTC (passage 612)
- Audit : CI de main verte (2dd8764). Passage 611 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code (numéros 1720–1729 réservés). Environnement : pip OK.
- Items : **P3-1720** [x], **P2-1721** [x], **P3-1722** [x] (sonde 612, `sonde_youtube_capture.py`).
- Tests : 2 fichiers ajoutés (3 + 3) ; aucun test existant modifié. Suite complète locale (P3-1720 ; measurement_recovery / ocr_lazy désélectionnés) : 7 898 passés, 33 ignorés, 0 échec (22 min) ; 64 tests ciblés (feuilles de période, tableau d'équipes, scoreboard_clock) verts avec P2-1721 ; CI GitHub `agent/p3-1720` (les trois) : succès.
- Lacunes vues, non traitées (P3) : 2 buts codés décalés d'un même écart (30 s) dits un par un (« écart constant » exige 3 événements : voulu) ; dans le cas P2-1721, « Fin de P2 … à vérifier » répète l'écart déjà localisé en P1.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes possibles : deux captures de la même partie (option à ajouter à `sonde_youtube_capture.py`), `--parties 2 --xml --tableaux ecart`.

### 2026-12-28 ~22:40–23:20 UTC (passage 611)
- Audit : CI de main verte (2dd8764). Passage 610 terminé ; aucun item EN COURS ; P3-1710 marqué et poussé avant le code (numéros 1710–1719 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : **P3-1710** [x] (outil de sonde de capture d'un lien YouTube, demandé depuis le passage 605), **P2-1711** [x], **P2-1712** [x], **P2-1713** [x] (sonde 611).
- Tests : 1 fichier ajouté (`test_coded_goals_off_capture_p2_1711.py`, 6 tests) ; aucun test existant modifié. Suite complète locale (P2-1711/1712 ; measurement_recovery / ocr_lazy désélectionnés) : 7 894 passés, 33 ignorés, 0 échec (19 min) ; CI GitHub `agent/p2-1711-1713` : succès (la CI dure maintenant ~20 min).
- Lacunes vues, non traitées : aucune nouvelle. Note sonde : le curseur « &t= » du lien est ignoré par la page de capture (départ réel 0) ; `--debut` simule une capture commencée plus loin (plage choisie).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sondes possibles : `sonde_youtube_capture.py --parties 2 --xml --xml-decalage N`, `--vitesse 1 --sans-but-lille --tableaux ecart`, deux captures de la même partie.

### 2026-12-28 ~21:40–22:25 UTC (passage 610)
- Audit : CI de main verte (2dd8764). Passage 609 terminé ; aucun item EN COURS ; P3-1700 puis P3-1701 marqués et poussés avant le code (numéros 1700–1709 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : **P3-1700** [x] (lacune 609), **P3-1701** [x] (sonde 610).
- Tests : 2 fichiers ajoutés (4 + 3) ; aucun test existant modifié (une première version de P3-1701 contredisait `test_sheet_check_video_end_p2_1615::test_ecart_et_codage_inchanges` : restreinte au cas où l'arrêt explique une partie de l'écart). Suite complète locale de P3-1700 (measurement_recovery / ocr_lazy désélectionnés) : 7 886 passés, 33 ignorés, 0 échec (22 min) ; CI GitHub `agent/p3-1700` puis `agent/p3-1700-1701` (P3-1701 préparé dans un worktree pendant la suite) : succès.
- Lacunes vues, non traitées : aucune nouvelle.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : outil de sonde de capture du lien YouTube (toujours non écrit).

### 2026-12-28 ~20:40–21:25 UTC (passage 609)
- Audit : CI de main verte (e1d62a8). Passage 608 terminé ; aucun item EN COURS ; sonde marquée et poussée avant le code (numéros 1690–1699 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : **P3-1690** [x], **P3-1691** [x], **P2-1692** [x], **P3-1693** [x] (tous de la sonde 609 : feuilles / tableau d'équipes de période + vidéo en deux fichiers qui se recouvrent, arrêtée en P1).
- Tests : 3 fichiers ajoutés (4 + 3 + 2 tests) ; aucun test existant modifié. Ciblés (team_sheet, period_sheets, scoreboard_clock, sheet_periods) : tous passés. Suite complète locale (à P2-1692, measurement_recovery / ocr_lazy désélectionnés) : 7 879 passés, 33 ignorés, 0 échec (24 min) ; CI GitHub de `agent/p3-1690` (4 items) : succès, puis fast-forward sur main.
- Lacunes vues, non traitées (P3) : avis `#boxPartialCoding` « une partie de ces écarts peut venir de ces périodes (non filmées) » à côté de « P3, P4 … aucun but sur leurs feuilles de période (les écarts de buts ne viennent pas de ces périodes) » — pas faux (écarts de tirs), mais à préciser ; feuilles de QUELQUES périodes (`--feuilles q12`) : seule la 1re affichée (règle voulue « rien n'est additionné tant qu'une période manque », décision humaine P2-1106 / P1-1092).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : outil de sonde de capture du lien YouTube (toujours non écrit).

### 2026-12-28 ~19:40–20:35 UTC (passage 608)
- Audit : CI de main verte (e1d62a8). Passage 607 terminé ; aucun item EN COURS ; P3-1680 marqué et poussé avant le code (numéros 1680–1689 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : **P3-1680** [x] (lacune 607).
- Sonde : `sonde_deux_fichiers.py --sup-trou` (défaut reproduit puis corrigé : avis sur Statistiques, Résultat, import) ; `--sup-trou --sans-chrono --dater` : rien de faux (le but codé au saut est rejeté au datage, « 1 but rejeté au dernier import … instant inconnu », et le déroulé dit le but du début de P2 absent du codage).
- Tests : 1 fichier ajouté (3 tests) ; aucun test existant modifié. Ciblés (1670, 1527, scoreboard_clock, unfilmed) : 89 passés. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 873 passés, 33 ignorés, 0 échec (24 min) ; CI GitHub de `agent/p3-1680` : succès.
- Lacunes vues, non traitées : aucune nouvelle. Sonde de capture du lien YouTube toujours non écrite (cas couverts par tests unitaires P3-1614 / P3-1660 / P3-1661).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644.

### 2026-12-28 ~18:40–19:35 UTC (passage 607)
- Audit : CI de main verte (2814053). Passage 606 terminé ; aucun item EN COURS (marque périmée de P3-1640 retirée) ; sonde marquée et poussée avant le code (numéros 1670–1679 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : **P3-1670** [x] (sonde 607).
- Tests : 1 fichier ajouté (4 tests) ; aucun test existant modifié. 35 fichiers ciblés (`scoreboard_clock`, contrôles du chrono) : 174 passés. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 870 passés, 33 ignorés, 0 échec (23 min) ; CI GitHub de `agent/p3-1670` : succès.
- Lacunes vues, non traitées : le lien ▶ de la liste des buts reste affiché pour une action dite « non filmée » par P3-1670 (le contrôle le dit juste au-dessus) — P3.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : outil de sonde « captures du lien YouTube partielles + feuille / codage » (proposée par 606).

### 2026-12-28 ~17:40–18:40 UTC (passage 606)
- Audit : CI de main verte (2814053). Passage 605 terminé ; aucun item EN COURS ; P3-1660 marqué et poussé avant le code (numéros 1660–1669 réservés). Environnement : pip OK après `pip install --break-system-packages -r source/requirements.txt` (fastapi absent au départ).
- Items : **P3-1660** [x] (lacune 605), **P3-1661** [x] (même lacune côté feuilles de période, P3-1642).
- Tests : 2 fichiers ajoutés (3 + 2) ; aucun test existant modifié. CI GitHub de `agent/p3-1660` (deux items) : succès ; suite complète locale (P3-1660 seul au départ, measurement_recovery / ocr_lazy désélectionnés) : 7 864 passés, 33 ignorés, 0 échec (31 min).
- Lacunes vues, non traitées : aucune nouvelle. Pas de sonde de bout en bout « lien YouTube capturé + feuilles » (aucun outil de sonde de capture navigateur dans `source/tools/`) — à écrire si utile (P3).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : outil de sonde « captures du lien YouTube partielles + feuille / codage » (diagnostic `uncaptured_parts`).

### 2026-12-28 ~16:40–17:55 UTC (passage 605)
- Audit : CI de main verte (2814053). Passage 604 terminé ; aucun item EN COURS ; items marqués et poussés avant le code (numéros 1650–1659 réservés). Environnement : pip OK (Python 3.13).
- Items : **P3-1650** [x] (lacune 604), **P3-1651** [x] (lacune 603, préparé dans un worktree marqué EN COURS sur main, vérifié par la CI de la branche pendant la suite locale).
- Sonde : `sonde_deux_fichiers.py --feuilles juste --tableaux juste` (deux fichiers vidéo, vidéo arrêtée à Q2 4:30, feuilles Q1–Q4 + tableaux d'équipes par période, P3/P4 non codées) : seule lacune = P3-1650 (« Périodes 3, 4 sans événement codé … codage incomplet ») ; « période d'au moins 5:53 » = lacune 592 déjà tranchée « voulu ».
- Tests : 2 fichiers ajoutés (4 + 2) ; aucun test existant modifié. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 859 passés, 33 ignorés, 0 échec (P3-1650, 22 min) ; CI GitHub de `agent/p3-1651` : succès (~14 min, plus lente qu'avant).
- Lacunes vues, non traitées : aucune nouvelle. P3-1650 ne couvre pas les captures du lien en attente (`_video_diag` → None, phrase générique « codage incomplet », juste mais moins précise que « pas encore mesurées ») — P3.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : feuille de totaux + captures YouTube en attente (variante P3 ci-dessus).

### 2026-12-28 ~15:40–16:40 UTC (passage 604)
- Audit : CI de main verte (257b991). Passage 603 encore actif ; P3-1640 marqué et poussé avant le code — mais le 603 avait déjà la même lacune en cours dans un worktree, non marquée → **doublon** : P3-1640 (fait, suite complète verte) abandonné au rebase (conflit avec P3-1631, même correctif), rien poussé. Environnement : pip OK (Python 3.13).
- Sonde : `sonde_un_fichier_pause.py --pause 20 --feuilles juste|q3` (nouvelle variante `q3` : Lille 1 but sur la feuille de P3, après la fin de la vidéo arrêtée à Q2 6:30). `juste` : rien de faux. `q3` : **P3-1641** [x], **P3-1642** [x].
- Tests : 2 fichiers ajoutés (2 + 2) ; aucun test existant modifié. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 834 passés, 0 échec (P3-1640, abandonné) ; puis 7 841 passés, 30 ignorés, 0 échec avec P3-1641 / P3-1642 sur main du passage 603 (25 min).
- Lacunes vues, non traitées : « Périodes 3, 4 sans événement codé : … une partie de ces écarts peut venir du codage incomplet » (`box_score.render_html`, `#boxPartialCoding`) ne dit pas non plus que ces périodes ne sont pas filmées — P3.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : feuille par joueuse + tableau d'équipes + codage partiel sur un fichier vidéo en deux parties (proposée par 603).

### 2026-12-28 ~14:40–15:50 UTC (passage 603)
- Audit : CI de main verte (d2143e1). Passage 602 terminé ; aucun item EN COURS ; item marqué et poussé avant le code (numéros 1630–1639 réservés). Environnement : pip OK (`pip install --break-system-packages -r source/requirements.txt`).
- Items : **P3-1630** [x] (lacune 601), **P3-1631** [x] (lacune 589), **P3-1632** [x] et **P3-1633** [x] (sonde 603 : tableau d'équipes importé seul + captures YouTube : page résultat, rapport HTML, dossier .zip, listes de matchs) ; lacune 592 tranchée « voulu ».
- Tests : 4 fichiers ajoutés (3 + 3 + 1 + 2 tests) ; aucun test existant modifié. Suite complète locale (measurement_recovery / ocr_lazy désélectionnés) : 7 845 passés, 33 ignorés, 0 échec après P3-1630 (30 min) ; puis 7 851 passés, 33 ignorés, 0 échec avec P3-1631–1633 (28 min).
- Méthode : items 2–4 préparés dans un `git worktree` (scratchpad) pendant la suite complète, puis cherry-pick sur main. **Collision** : ces items n'étaient marqués nulle part pendant la suite → le passage 604 (départ 15:45) a pris la même lacune (P3-1640 = P3-1631, marqué doublon). Leçon : marquer EN COURS sur main CHAQUE item préparé en worktree dès qu'on le commence.
- Lacunes vues, non traitées : en-tête de colonne « Score codé » des listes (`matches.html`, `my_team.html`) aussi pour un score de feuille / tableau d'équipes (l'infobulle le précise désormais dans `matches.html`) — P3.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Sonde possible : feuille par joueuse + tableau d'équipes + codage partiel ensemble sur un fichier vidéo en deux parties.
### 2026-12-28 ~13:40–14:30 UTC (passage 602)
- Audit : CI de main verte (207546b). Passage 601 encore actif (son journal poussé à 13:43, pendant ce passage ; P3-1617 / P2-1618 hors de mes numéros réservés, zone différente) ; aucun item EN COURS ; item marqué et poussé avant le code (numéros 1620–1629 réservés). Environnement : pip OK.
- Item : **P3-1620** [x] (but rejeté à l'import dit à côté des suites d'exclusion).
- Tests : 1 fichier ajouté (`test_rejected_goal_after_exclusion_p3_1620`, 3) ; aucun test existant modifié. 210 tests ciblés (rejets, exclusions, rapport, page Statistiques) verts ; suite complète locale (rapidocr / measurement_recovery / ocr_lazy désélectionnés) : 7 822 passés, 30 ignorés, 0 échec (22 min).
- Lacunes vues, non traitées : aucune nouvelle.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~97 % (en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 / P2-1106 (humain) ; reste P1-1411 / P1-644. Lacunes P3 anciennes : écart d'exclusions avec le tableau d'équipes sans renvoi à la fusion du passage filmé deux fois (589) ; « période d'au moins 5:53 » (592).
