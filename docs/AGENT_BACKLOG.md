# AGENT_BACKLOG — agent d'amélioration continue

Mémoire de l'agent horaire. Lire en entier au début de chaque passage.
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
| Import fichier vidéo | `premium_ingest_routes.py` (`premium_create_match`, `_save_upload`) |
| Lien YouTube | `analysis_input_routes_v3.py` → `/matches/{id}/analysis/browser-capture` (partage d'onglet, `capture_turbo_routes_v16.py` + bases v5/v13…) |
| Analyse vidéo fichier | `video_action_routes.upload_analysis_background` → `services/complete_analysis_runner.py` + `services/deep_analysis_sequences.py` ; actions IA `services/video_action_runner.py` (fournisseur Gemini optionnel) |
| Rapport principal | `analysis_result_clean_v2.py` + `templates/analysis_result_clean_v2.html` (+ `analysis_all_measurements.html`, `analysis_scoreboard_evidence.html`) ; snapshot `services/analysis_product.py` |
| Progression | `services/capture_report_progress.py::report_progress`, `/matches/{id}/analysis/progress` |
| Codage statistique + rapport stats complet | `match_stats_routes.py`, `analytics/` (pur Python : `events.py`, `app_bridge.py`, `cli.generate_report`, `report.py`), `templates/match_coding.html` |
| Événements vérifiés | `services/event_evidence.py::verified_events` |
| Export | `/matches/{id}/analysis/report.html`, `/export.zip`, `/statistiques.csv` |

## Backlog priorisé

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.

### P0 — bloque l'objectif

- [x] **P0-1 Import de fichiers de stats (un ou plusieurs CSV) → rapport statistique.**
  Aucune route n'importe un CSV d'événements (le codage exporte seulement).
  Fichiers : `match_stats_routes.py`, `analytics/app_bridge.py`, `templates/match_coding.html`.
  Critère : `POST /matches/{id}/codage/import` (multipart, `files` multiples, `,` ou `;`) fusionne les
  lignes valides, signale les lignes rejetées, enregistre le codage, et `/statistiques` affiche les buts importés.
- [x] **P0-2 Pipeline d'import vidéo unique et cohérent.** `premium_create_match` lance
  `_run_owned_video` sans `AnalysisJob` : la page résultat ne voit pas l'analyse en cours, et
  `/analysis/start` peut lancer une 2ᵉ analyse concurrente. La catégorie choisie (Men/Women) est ignorée
  (forcée à Women hors catalogue) → mauvais bassin (30×20 vs 25×20).
  Fichiers : `premium_ingest_routes.py`, `video_action_routes.py`.
  Critère : l'import crée un `AnalysisJob video_workflow`, un 2ᵉ démarrage ne duplique pas, `category=Men` respectée.
- [x] **P0-3 Rapport principal relié aux statistiques complètes.** La page `/analysis/result` ne propose
  ni le rapport statistique (`/statistiques`), ni le codage, ni l'import CSV, ni un bouton de lancement/relance
  pour une vidéo importée. Critère : liens + formulaire import + bouton relance présents et testés.
- [x] **P0-4 Plusieurs fichiers vidéo pour un même match** (ex. une vidéo par période).
  Aucun support : `video_file` unique. Piste : table `MatchVideoPart` (match_id, ordre, chemin, offset_s),
  input `multiple`, analyse partie par partie avec décalage temporel cumulé (offset = somme des durées
  ffprobe), fusion des événements/candidats dans la même chronologie. Découper : (a) stockage + formulaire,
  (b) analyse séquentielle avec offset, (c) rapport/lecture par partie.
- [x] **P0-5 Lien YouTube sans partage d'onglet** : la capture exige un ordinateur + partage d'onglet.
  Le téléchargement côté serveur est volontairement absent (CGU YouTube) — ne pas contourner.
  Fait : `POST /matches/{id}/video/attach` (premium_ingest_routes) ajoute le(s) fichier(s) vidéo à un match
  enregistré par lien, garde le lien comme référence, lance le même workflow ; formulaire + explication
  sur la page résultat ; refus 409 si une vidéo importée existe déjà, 404 si pas propriétaire.
- [x] **P0-7** Codage manuel d'un match enregistré par lien YouTube (sans fichier) : la page `/codage` affichait une
  `<video>` vide. Elle charge maintenant le lecteur YouTube (API IFrame, autorisée par la CSP) derrière la même interface
  que `<video>` (instant, sauts, vitesse, revoir) ; `video_s` repris du lecteur. `services/video.youtube_video_id`,
  `match_stats_routes._coding_youtube_id`. Aucun téléchargement.
- [x] **P0-6** Import de fichier(s) vidéo aussi depuis le mode « ordinateur » (`match_new.html`, `analysis-input-mobile.js`).
- [x] **P0-9** Nouvelle analyse depuis plusieurs liens YouTube : champ « Autres liens YouTube du même match » de
  `match_new.html` (`extra_video_urls`, `analysis_input_routes_v3._youtube_parts_from_form`) → `MatchYoutubeParts` dès la
  création, capture de la partie 1 (`&partie=1`) ; liste invalide = 400, rien créé. La session de capture d'une partie note
  la durée lue par le lecteur (`capture_turbo_routes_v16._note_part_duration`, jamais d'écrasement) → la partie suivante
  devient capturable sans passer par la page de codage.
- [x] **P0-8** Nouvelle analyse depuis un ou plusieurs fichiers de stats SANS vidéo : section « Fichier(s) de statistiques »
  de `match_new.html` → `POST /stats/import/new` (`match_stats_routes.create_match_from_stats_files`) crée le match puis
  réutilise `coding_import` ; import en échec = match supprimé (aucun dossier vide), redirection vers `/statistiques`.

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

- [x] **P0-11 Économie du moteur vidéo payant (Gemini)** (demande utilisateur) : avant, toutes les minutes de la vidéo
  (échauffement, mi-temps, pauses) étaient envoyées. Maintenant `video_action_runner.restrict_to_play` n'envoie que
  les séquences de 60 s qui recoupent (± 20 s) une période détectée gratuitement par la lecture locale du tableau
  (`play_windows` = `match_stats_routes._detected_period_bounds`) ; les autres sont « hors_jeu », non mesurées, dites
  sur la page des actions (`#outOfPlay`) ; fenêtres absentes ou suspectes (< 25 % gardé) = toute la vidéo analysée.
  Piste suivante : repli image par image via un modèle NVIDIA (clé `NVIDIA_API_KEY` à configurer sur Render par
  l'utilisateur) quand le tableau n'est pas lisible — non fait, aucune intégration NVIDIA dans le code à ce jour.

- [x] **P0-12 Ergonomie : parcours simple** (demande utilisateur « moins de sections, moins de boutons, des suites
  logiques ») — `templates/base.html` : 4 entrées (Analyser, Tableau de bord, Matchs, Mon équipe) + « Plus d'outils »
  replié (ouvert seulement sur une page qu'il contient), double surlignage /matches/new corrigé ; `static/simple.css`
  (chargée en dernier) ; page résultat = hub en 3 étapes (`#nextSteps` : vidéo → statistiques → suivi), score codé
  dans l'en-tête, un bouton principal selon l'état, exports regroupés (`#exportMenu`), « Analyse vidéo automatique »
  repliée (`#videoAnalysisDetails`, ouverte seulement s'il y a des données) — page de 7 600 px → ~1 400 px pour un
  match sans vidéo ; formulaire de nouvelle analyse en 2 étapes, options avancées repliées ; page match : « Rapport
  du match » + « Outils avancés » repliés ; statuts lisibles (`_match_status.html`) ; listes/codage renvoient au
  rapport du match. Garder ce principe : toute nouvelle fonction s'ajoute DANS une étape ou un menu replié, pas
  en nouveau bouton de premier niveau.
  Méthode de vérification visuelle (pas de FastAPI en local) : branche jetable `agent/ux-dump` avec un test qui
  imprime les pages (gzip+base64) puis échoue volontairement ; récupérer les logs du job, servir `static/` et
  capturer avec Playwright. Ne jamais fusionner cette branche.

- [x] **P0-13 Logiciel local Windows/macOS + station d'analyse** (demande utilisateur : gros fichiers analysés sur le PC,
  sans transfert internet). `source/aquametric_local.py` (lanceur : données durables %LOCALAPPDATA%\AquaMetric ou
  ~/Library/Application Support/AquaMetric, SQLite, 20 Go par fichier, Tracking 3D sur le match entier, clé de session
  générée, navigateur ouvert) ; `source/local_installers/` (install_windows.ps1 : Python via winget si absent, venv,
  dépendances + RapidOCR, module IA YOLO facultatif, Tesseract via winget, raccourcis Bureau/Démarrer ;
  install_unix.sh : idem macOS/Linux ; build_package.py → AquaMetric-Local.zip). Workflow
  `.github/workflows/local-package.yml` (NOUVEAU, nécessité : seule façon de vérifier l'installation réelle) : installe
  le paquet sur windows-latest et macos-latest, démarre l'appli, vérifie /login, publie le zip en artefact.
  `station_routes.py` : clés personnelles hachées (/station), `POST /api/station/import` (Bearer) — codage, feuille de
  totaux, suivi vidéo, jamais la vidéo ; un même match local met à jour le même match en ligne ; envoi depuis le
  logiciel local (Exporter ▾ › Envoyer au site en ligne). Module IA : `tracking3d.detect.merge_detections` (YOLO +
  couleur, doublons fusionnés), modèle via `AQUAMETRIC_YOLO_MODEL`.
  RESTE : YOLO générique (COCO « person ») peu adapté aux têtes dans l'eau → entraîner un modèle water-polo (bonnets,
  ballon) à partir de vidéos annotées ; installeur .exe signé ; envoi des résultats Tracking 3D (tâches, pas encore
  liées aux matchs) ; stockage en ligne durable (base Render expirée, médias en /tmp).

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

### P1 — justesse / sécurité
- [x] **P1-389** (passage 254, entrées 1/2 « fichier(s) de stats ») Colonne « chrono » (temps RESTANT au tableau) qui contient en réalité le temps ÉCOULÉ (exports « Clock » / « Time » d'outils qui comptent en montant, colonne « Temps » déclarée restante par erreur) : lue comme restante, chaque période était jouée À L'ENVERS (déroulé du score, temps en tête, buts de fin de période, suites d'exclusion / temps mort, contre-attaques faussés) sans aucun avertissement. Maintenant `analytics/app_bridge._rising_clock_hint` (appelé par fichier dans `merge_csv_files`, comme P1-265) signale « à vérifier » un fichier rangé dans l'ordre du match (périodes jamais décroissantes, instants vidéo jamais décroissants) dont ≥ 85 % des paires consécutives de même période (≥ 6 paires à chronos différents) ont un chrono qui AUGMENTE ; message : périodes concernées, preuve vidéo s'il y en a, marche à suivre (« temps_ecoule » ou choix à l'import). Symétrique : colonne « temps_ecoule » (ou « Temps » déclarée écoulée) qui DIMINUE = chrono restant mal nommé, signalé de même. Jamais converti d'office (fichier trié par période puis chrono croissant possible). Vraie colonne temps écoulé, fichier en désordre, périodes décroissantes, vidéo qui recule : rien. `tests/test_rising_clock_p1_389.py` (10, 4 échouent sans le correctif ; avertissement vu sur le rapport après « Nouvelle analyse » depuis un fichier de stats).
- [x] **P1-391** (passage 256, entrées 1/2 « fichier(s) de stats ») Classeur Excel / LibreOffice avec des feuilles MASQUÉES (modèle d'entraîneur : feuille « Listes » des listes déroulantes, feuille « Exemple » remplie d'actions d'exemple, cachée) : toutes les feuilles étaient lues, masquées comprises — les buts d'exemple comptaient comme des buts du match (sonde : score 2 – 1 au lieu de 1 – 0), sans rien dire. Maintenant `analytics/xlsx_import.xlsx_sheets` / `ods_sheets` ne lisent plus une feuille `state="hidden"` / `"veryHidden"` (.xlsx/.xlsm) ou de style `table:display="false"` (.ods) ; ses noms (si non vide) remontent par le paramètre `hidden` → `workbook_parts` → `merge_csv_files` : « modele.xlsx › Exemple : feuille masquée non lue (listes, exemple…) — l'afficher dans le classeur pour l'importer ». Seules des feuilles masquées avec données : refus explicite « les afficher dans le classeur (clic droit sur un onglet › Afficher) puis réimporter ». Feuilles visibles : inchangé. `tests/test_xlsx_hidden_sheets_p1_391.py` (5, 4 échouent sans le correctif ; dont « Nouvelle analyse » depuis le modèle → 1 – 0).
- [x] **P1-392** (passage 257, entrées 1/2 « fichier(s) de stats ») Chrono NÉGATIF (« -0:10 », faute de frappe ou export qui compte au-delà de 0:00) : `parse_clock` lisait `int('-0') == 0`, le signe était perdu et l'action comptée à 0:10 restant (7:50 de jeu), sans rien dire (« -5 » était refusé, « -0:10 » non). Maintenant `analytics/events.parse_clock` refuse toute valeur commençant par « - » / « − » : « chrono '-0:10' négatif : un temps de jeu n'est jamais négatif (écrire m:ss, ex. 7:30) », ligne rejetée et listée. Même garde pour la colonne temps écoulé (même fonction). `tests/test_negative_clock_p1_392.py` (7, 6 échouent sans le correctif).
- [x] **P1-393** (passage 257, entrées 1/2 « fichier(s) de stats ») Marque de capitaine / gardienne collée au bonnet (« 7 (C) », « 7C », « 7* », « 1 (GK) », « Dupont (7) (C) ») : la case restait telle quelle, « 7 (C) » devenait une joueuse DISTINCTE de « 7 » — stats de la capitaine coupées en deux lignes du tableau individuel, sans avertissement. Maintenant `analytics/app_bridge._strip_role_mark` (appelé par `_cap_label` et `split_cap_name`) retire UNE marque finale (« (C) », « (Cap.) », « (GK) », « (G) », « (GB) », « * », « C » collé au chiffre) si ce qui reste contient un bonnet ; noms (« Dupont C », « Marc ») et « (C) » seul inchangés. `tests/test_cap_role_mark_p1_393.py` (15, 10 échouent sans le correctif).
- [x] **P1-400** (passage 260, entrée 2 « plusieurs fichiers vidéo ») Ordre des parties : `services/natural_order.natural_key` comparait le nom COMPLET, extension comprise — « match (1).mp4 » passait avant « match.mp4 » (espace / « ( » < « . »), « Q1-suite.mp4 » avant « Q1.mp4 », « video-2.MOV » avant « video.MOV » : copies numérotées par le navigateur ou le téléphone assemblées avec la PREMIÈRE partie en dernier (périodes, instants, preuves faux) dans l'import principal, le suivi 3D et le logiciel local. FAIT : clé = [nom sans extension en ordre naturel, extension] (GoPro inchangé, même forme). `tests/test_natural_order_copies_p1_400.py` (5, dont 4 échouent sans le correctif) ; 3 assertions de forme de clé mises à jour dans les tests P2-336 / P1-307 (même sens).
- [x] **P1-409** (passage 266, entrée 1/2 « fichier vidéo » → Tracking 3D, sonde nouvelle « cadence d'images variable ») Le Tracking 3D (`tracking3d/pipeline.py`, `tracking3d/autocalib.py`) lit les images à la suite et date l'image n de « n / cadence annoncée par OpenCV ». Sur une vidéo à cadence VARIABLE (enregistrement d'écran, certains téléphones, parties assemblées de cadences différentes) cet instant s'écarte de l'instant réel du lecteur : mesuré 4 à 6 s d'écart au milieu d'une vidéo de 30 s alternant 30 et 5 i/s (à 12 s réelles, image verte, le suivi lisait encore le segment rouge) → passes / tirs / pertes datés à côté de l'action, segment analysé décalé. (Le parcours principal et `analytics/pipeline.py` cherchent par instant `POS_MSEC` : non concernés.) Correctif : `services/video_duration.packet_times` (instants des images SANS décodage, `ffmpeg -c copy -f framemd5`, ffprobe absent sur Render), `frame_index_drift`, `ensure_constant_frame_rate` : écart > 0,5 s → la COPIE de l'analyse est réencodée à cadence fixe (même cadence moyenne, .mp4, son gardé ; l'original lié par `os.link` n'est jamais modifié) puis revérifiée ; conversion impossible = refus « Échec de l'analyse : vidéo à cadence d'images variable … » (jamais d'instants faux). Appelé au début de `tracking3d_routes._run_job_inner` (calibration en cache `camera_track.json` effacée après conversion) ; message de fin « Analyse terminée (vidéo à cadence d'images variable — écart jusqu'à 4,6 s — convertie à cadence fixe : instants recalés sur la vidéo) ». Au passage : `local_start_routes._auto_settings` cherchait `video<extension du nom d'origine>` (faux après conversion .mts→.mp4 ou .webm→.mp4) → `tracking._video_path(job)`. `tests/test_tracking3d_vfr_p1_409.py` (6 tests : vraie vidéo VFR ffmpeg rouge/vert/bleu, vidéo fixe intacte octet pour octet, WebM → .mp4, fichier illisible laissé tel quel, refus motivé, copie convertie utilisée + message).
- [x] **P1-410** (passage 267, entrées 1/2 « fichier(s) vidéo », sonde nouvelle « pixels non carrés ») Vidéos à pixels
  NON CARRÉS (caméscope HDV 1440×1080 en 4:3, DV 720×576, exports anamorphiques) : (a) assemblage multi-fichiers
  (`services/video_parts._norm`) mis à l'échelle sur la taille STOCKÉE → partie HDV écrasée de 25 % en largeur dans le
  cadre 16:9 (1440 px de contenu au lieu de 1920, bandes noires), bassin et distances faux sur cette partie ; deux parties
  de même taille mais de rapport différent jointes par copie de flux (un seul rapport gardé) ; (b) Tracking 3D (modèle de
  caméra à UNE focale, `tracking3d/autocalib.py`) calibré sur l'image écrasée. FAIT : (a) `_norm` convertit d'abord en
  pixels carrés (`scale=trunc(iw*sar/2)*2:ih,setsar=1`, sans effet pour des pixels carrés), rapport des pixels ajouté à
  la signature de copie ; (b) `services/video_duration.sample_aspect` (lu par ffmpeg seul, pas de ffprobe sur Render) +
  `ensure_square_pixels` (copie analysée réencodée en pixels carrés, instants conservés, sinon refus motivé), appelé par
  la tâche Tracking 3D après la vérification de cadence ; calibration en cache supprimée, note dans le message final.
  `tests/test_video_parts_sar_p1_410.py` (6). Reste → P1-411.
- [x] **P1-411** (passage 267, suite de P1-410) Suivi vidéo du match (`tracking_routes._run_single` / `_run_parts` →
  `analytics/pipeline.run`) sur un fichier UNIQUE à pixels non carrés : l'homographie plane absorbe l'écrasement, mais
  (a) la calibration AUTOMATIQUE (`services/tracking_setup.auto_points` → `tracking3d.autocalib`, caméra à une focale)
  donnait des repères faux de 5 à 8 m (mesuré : banc synthétique P2-305 stocké en 4:3) ; (b) la caméra retrouvée pour
  la correction de hauteur des têtes (`analytics/head_height.camera_from_homography`) était refusée ou fausse. FAIT :
  (a) `services/video_duration.square_pixel_window` : calibration automatique sur une copie TEMPORAIRE de la fenêtre en
  pixels carrés, repères ramenés en pixels stockés (x ÷ rapport) — la vidéo du match n'est jamais modifiée (repères
  cliqués, extraits, OCR) ; écart max 0,25 m comme en pixels carrés ; (b) paramètre `pixel_aspect` (lu par ffmpeg dans
  `pipeline._pixel_aspect`). `tests/test_anamorphic_tracking_p1_411.py` (3 ; le test (a) échoue sans le correctif).
- [x] **P1-414** (passage 268, entrée 2 « plusieurs fichiers vidéo ») Parties de même taille / cadence / son mais de
  CODEC différent (H.264 + HEVC : téléphone « le plus compatible » + « haute efficacité », ou deux téléphones ; H.264
  8 bits 4:2:0 + 4:4:4 / 10 bits) jointes par COPIE de flux (`concat_parts` : codec absent de la signature) : fichier de
  la bonne durée (contrôle passé) mais seconde partie INDÉCODABLE (mesuré : 100 images sur 200, 129 erreurs « no
  frame! ») → moitié du match jamais analysée, sans message. FAIT : `services/video_duration.video_format` (codec,
  profil, format de pixels lus dans l'en-tête par ffmpeg seul) ajouté à la signature de copie
  (`video_parts._video_format`) → réencodage commun ; parties identiques toujours copiées. L'ajout de parties passe par
  `concat_parts` (couvert), l'insertion réencode déjà. `tests/test_video_parts_codec_mix_p1_414.py` (4 ; les 2 cas
  mélangés échouent sans le correctif).
- [x] **P2-413** (passage 268, entrées 1/2 « fichier(s) vidéo ») .mp4 / .mov / .m4v / .webm dans un codec qu'AUCUN
  navigateur ne lit (ProRes d'iPhone ou de montage, DNxHD, MPEG-2, MPEG-4 partie 2, MJPEG, ou H.264 High 10 / 4:2:2 /
  4:4:4) gardé tel quel : l'analyse (OpenCV) passait mais le lecteur du rapport restait noir (avis P2-121 seulement) et
  une partie 4:4:4 était même remuxée telle quelle. FAIT : `services/video_convert.needs_conversion` sonde le codec
  (ffprobe) de ces extensions et `browser_unplayable` décide (H.264 8 bits 4:2:0, VP8/VP9/AV1 gardés ; HEVC gardé :
  décision P2-121) ; `convert_to_mp4` ne remuxe plus un H.264 illisible (réencodage H.264 yuv420p) ; message de
  progression « Conversion de la vidéo .mov (codec prores) en H.264 » et refus motivé si le réencodage échoue.
  `tests/test_browser_unplayable_codecs_p2_413.py` (6, dont parcours réel fichier unique ProRes et 2 parties dont une 4:4:4).
- [x] **P2-415** (passage 268, entrées 1/2 « fichier(s) vidéo ») Vidéo ENTRELACÉE (caméscope AVCHD .mts / HDV / .mp4
  1080i 50i, très courant en club) : remuxée telle quelle → chaque image mêle deux instants à 20 ms d'écart ; ni OpenCV
  ni les navigateurs ne désentrelacent : peignes sur les joueuses en mouvement et ballon dédoublé pour la détection, le
  suivi et le lecteur. FAIT : `probe_streams` lit `field_order` (tt / bb / tb / bt = entrelacé) ; `browser_unplayable`
  → conversion ; réencodage H.264 avec `yadif=mode=0:deint=1` (une image par image : instants inchangés ; seules les
  images marquées entrelacées traitées) ; délai du réencodage proportionnel à la durée (3 × durée, min. 1 h) ; si le
  réencodage échoue alors que le codec est lisible : comportement d'avant (remux, ou .mp4 gardé tel quel :
  `(source, "unchanged")`), rien n'est perdu. 3 tests dans `tests/test_browser_unplayable_codecs_p2_413.py`.
  À mesurer sur Render : temps de réencodage d'une heure de 1080i (progression affichée, P2-123).
- [x] **P1-388** (passage 253, sonde sécurité) Le seul audit de propriété des données datait du passage 41 (lecture de
  code par sous-agent) ; plus de 200 passages ont ajouté des routes depuis, sans test qui les couvre toutes. Sonde
  dynamique : un 2ᵉ utilisateur connecté appelle CHAQUE route servie portant `{match_id}` ou `{team_id}` (76 couples
  méthode/adresse, routeurs inclus compris via `original_router`), sur le match d'un autre (créé par import de stats).
  Résultat : aucune fuite (aucune réponse 2xx ne contient le nom d'équipe témoin), aucune écriture acceptée, match et
  codage intacts. Seules réponses 2xx : `/scouting/{team_id}` et `/api/scouting/{team_id}/…` = catalogue de scouting
  PARTAGÉ (table `ScoutingTeam`, pas l'équipe de l'utilisateur ; ses matchs propres y restent filtrés par
  `owner_id`) — voulu. FAIT : sonde transformée en garde permanente `tests/test_route_ownership_sweep_p1_388.py`
  (≈ 4 s) : toute nouvelle route sans contrôle de propriété la fait échouer sans modification du test (vérifié en
  ajoutant une route fuyante temporaire : détectée) ; garde contre une énumération cassée (≥ 30 routes GET de match).
  Étendu dans le même passage aux joueuses (`{player_id}`, créée par `/teams/{id}/players`) et sessions vidéo
  (`{session_id}`, `/api/video-sessions`) du propriétaire : aucune fuite, aucune écriture. Piste : `{job_id}` des
  tâches 3D (`tracking3d_routes`, il faut une vidéo) et `/analyser/couleurs/{job_id}` (station locale) : contrôlés
  par lecture (`_job()` / `owner_id` sur chaque route), à couvrir dynamiquement si une vidéo de test légère est disponible.
- [x] **P1-384** (passage 249, sonde multi-fichiers de stats) Deux fichiers d'un même match codés chacun avec « A = notre équipe » (staff de chaque club) : les mêmes actions (même instant, bonnet, action, issue) y portent des équipes opposées ; aucune n'était reconnue comme doublon (l'équipe diffère) → score, tirs, exclusions DOUBLÉS pour les deux équipes, sans aucun signalement. FAIT : `analytics/app_bridge.py::_flag_swapped_teams` (appelée en fin de `merge_csv_files`) : ≥ 3 actions miroir ET ≥ la moitié des actions du plus petit fichier → message en TÊTE des « Points à vérifier dans les fichiers » (inversion probable, statistiques comptées deux fois, comment corriger). Rien n'est inversé ni retiré d'office (le sens n'est jamais deviné). Fichiers par équipe avec une coïncidence isolée, fichiers identiques ou à moitié recouvrants : non signalés. `tests/test_swapped_teams_between_files_p1_384.py` (5 tests, 2 échouent sans le correctif). Piste : proposer à l'import un bouton « inverser A/B de ce fichier » (réglage déclaré, comme `equipe_fichiers`) plutôt qu'une correction manuelle du fichier.
- [x] **P1-387** (passage 252, sonde multi-fichiers vidéo) Parties d'un même match de MÊME encodage image mais de
  FRÉQUENCE D'ÉCHANTILLONNAGE du son différente (48 kHz + 44,1 kHz : deux téléphones / caméra + téléphone) : copie de
  flux choisie (la signature ne regardait que la présence du son) → un seul format son gardé, la partie 44,1 kHz relue
  trop vite (vérifié : 2 × 10 s → son de 18,4 s, la 2ᵉ partie raccourcie de 8 %, tonalité faussée) ; la durée VIDÉO
  restant juste, le contrôle de durée ne voyait rien ; sifflets de la partie décalés (≈ 40 s d'écart en fin de période
  de 8 min). FAIT : `services/video_parts._audio_format` (codec, fréquence, canaux, ffprobe) dans la signature de
  `concat_parts` (sert aussi à `append_parts`) + garde-fou `_audio_duration` : son copié plus court que prévu au-delà
  de la tolérance → réencodage (son rééchantillonné à 48 kHz, déjà en place). Même format : copie gardée.
  `tests/test_video_parts_audio_rate_p1_387.py` (3 ; le test 44,1 / 48 kHz échoue sans le correctif).
- [x] **P1-386** (passage 251, sonde multi-fichiers vidéo) Parties d'un même match de MÊME encodage (conteneur,
  taille, cadence, son) mais de rotation d'affichage différente (téléphone retourné à 180° pour une période, matrice
  d'affichage des vidéos de téléphone) : copie de flux choisie, qui ne garde qu'une matrice pour tout le fichier → la
  partie retournée ressortait À L'ENVERS dans la vidéo assemblée (vérifié : image de la partie 2 = image source
  retournée, écart 0) ; analyse, extraits et suivi faux sur cette partie. FAIT : `services/video_parts._rotation`
  (ffprobe, matrice d'affichage ou étiquette « rotate ») ajoutée à la signature de `concat_parts` (sert aussi à
  `append_parts`) → réencodage, où ffmpeg remet chaque partie à l'endroit ; parties toutes tournées pareil : copie
  gardée, rotation conservée. `insert_parts` réencode toujours (déjà juste). `tests/test_video_parts_rotation_p1_386.py`
  (3, échouent sans le correctif).
- [x] **P2-390** (passage 255, entrées 1/2 « fichier(s) de stats ») Colonne équipe écrite avec des NOMS qui ne sont pas ceux saisis pour le match (match créé « Marseille – Toulouse », fichier « Lyon » / « Nice », ou faute de frappe dans le nom) : chaque ligne était refusée avec « equipe doit être A ou B » — l'utilisateur ne comprenait pas que c'était le nom qui ne correspondait pas. Maintenant `analytics/app_bridge.unknown_team_hint` (après `venue_hint`, même endroit de `_merge_rows`) : « équipe « Lyon » : ni A / B ni le nom exact d'une des deux équipes saisies pour le match — corriger les noms d'équipe du match (ou la colonne équipe du fichier) puis réimporter ; jamais deviné ». Case vide : message d'origine. Noms correspondants : traduits comme avant (vérifié : match « Nice – Lyon » avec fichier Lyon / Nice → Nice 2 – 1 Lyon, juste). `tests/test_unknown_team_name_p2_390.py` (2, 1 échoue sans le correctif).
- [x] **P2-394** (passage 257, entrées 1/2 « fichier(s) de stats ») Périodes écrites « 1T » / « 2°T » (tempo / tiempo, feuilles italiennes / espagnoles), en chiffres romains « I »…« IV » (feuilles d'Europe centrale) ou « 1re prolongation » / « 2e prolongation » / « 2nd OT » : refusées « periode illisible » alors que sans ambiguïté. Maintenant lues par `analytics/app_bridge._period_label` (`_TEMPO_SHORT` 1–4 seulement, `_ROMAN_PERIOD` I–IV seulement, `_OVERTIME_ORDINAL`). Restent refusées : « 5T », « V », « 1st half », « Ia ». Choix documenté : nom de fichier « match - 3e periode.csv » toujours NON lu comme période (P2-51 : seuls les noms entièrement « période » comptent). `tests/test_period_labels_p2_394.py` (19).
- [x] **P2-395** (passage 257, entrées 1/2 « fichier(s) de stats ») Écritures de feuilles de club françaises refusées « type inconnu » : « Tir réussi » (en type ; l'issue « Réussi » était déjà lue, P2-240), « Exclu » / « Exclue », « TM » (temps mort), « Contre-attaque but » / « But contre-attaque », « Engagement gagné » (« engagement » = sprint déjà lu, P2-89). Ajoutées à `TYPE_SYNONYMS` / `COMPOSITE_TYPES` (`analytics/app_bridge.py`). « EX » reste REFUSÉ : ailleurs dans le même module « EX » = extra (supériorité, situation de « Tir (EX) ») — ambigu. Restent aussi refusés (ambigus, signalés) : « Tir cadré » sans issue, « Raté » seul, « Arrêt GB » (qui a tiré ?). `tests/test_club_sheet_words_p2_395.py` (2).
- [x] **P2-396** (passage 258, entrées 1/2 « fichier(s) de stats ») Écritures de feuilles de club françaises encore refusées « type inconnu » ou « issue inconnue », et périodes dans les noms de fichiers à tirets. (a) Types lus : « Faute grave » / « Faute de 20s » / « Exclusion 20" » (= exclusion, même lecture que l'issue « faute grave » déjà admise), « Nage gagnée » (= sprint) / « Nage perdue » / « Engagement perdu » (= sprint de l'autre équipe, comme « sprint perdu »), « Mauvaise passe » / « Passe ratée » (= perte, comme l'événement d'appli `bad_pass`), « Tir au-dessus », « Transversale », « Tir capté », « But CA » / « Tir CA » / « CA » + issue de tir (CA = contre-attaque, abréviation déjà lue en situation), « Tir lob », « Tir dévié » (technique gardée en note, issue exigée), « Mise en jeu » (refus expliqué : remise en jeu sans statistique). « Tir raté / manqué » : lu seulement avec une issue non marquée dans la colonne issue (`FAILED_SHOT_TYPES`), sinon refus expliqué. (b) Issues de tir lues : « Capté », « GB » / « Arrêt GB » / « Gardien(ne) » (arrêt), « Pas cadré », « Bloqué par défense » / « Contre défenseur » ; « Repoussé », « Dévié » refusés avec la raison (ambigus). (c) `period_from_name` : « match - 3e periode.csv », « Nice - Lyon - Q2.csv » lus quand UN SEUL segment (séparé par un tiret entouré d'espaces) est une période et n'est pas un nombre nu (« U17 - 2 », « Q1 - Q2 », « match_q2 » restent refusés). Restent REFUSÉS (ambigus, décision P2-118) : « Tir sauvé / stoppé / repoussé », « Penalty sauvé / stoppé », « Duel gagné / perdu », « Hors-jeu », « EDCR / EDAR / exclusion sans remplacement / pour le match » (brutalité ou exclusion définitive ? règle FFN à confirmer). `tests/test_club_sheet_words_p2_396.py` (7 ; 4 échouaient sans le correctif).
- [x] **P2-397** (passage 258, entrées 1/2 « fichier(s) de stats ») Colonne équipe écrite avec le nom COURT du club (match créé « OGC Nice Natation – Lyon Natation Métropole », fichier « Nice » / « Lyon ») : chaque ligne était refusée (message P2-390), l'utilisateur devait renommer le match. `analytics/app_bridge.short_team_name` (appelé dans `_file_rows` seulement quand le nom exact n'est pas trouvé) : lu A / B si les mots de la case forment une suite consécutive du nom complet d'UNE SEULE des deux équipes et contiennent un mot distinctif (≥ 4 lettres, hors mots génériques « Natation », « Club », « OGC », « Water Polo »…). Restent refusés (message P2-390) : mot commun aux deux équipes (« Lyon » pour « Lyon Natation – Lyon Water Polo »), mot générique (« Natation »), sigle (« LNM »), mot trop court (« Aix »), mots de domicile / couleur (règle P2-90 / P2-93 inchangée). Le nom de fichier (`team_from_name`) et le type (`_team_in_type`, P2-367) restent en correspondance EXACTE (risque : « CA » club / « CA » contre-attaque). `tests/test_short_team_name_p2_397.py` (3).
- [x] **P2-398** (passage 259, entrée 3 « lien YouTube ») Lien du lecteur intégré d'un DIRECT de chaîne (« youtube.com/embed/live_stream?channel=UC… », code d'intégration du site d'un club) ou d'une liste de lecture (« /embed/videoseries?list=… ») : « live_stream » / « videoseries » (11 caractères) étaient pris pour l'identifiant d'une vidéo → match « youtube » au lecteur vide (paramètre channel perdu), liens horodatés « watch?v=live_stream&t=… » morts, lien accepté comme « partie » d'un match multi-liens. Maintenant `services/video.youtube_embed` ignore ces pseudo-identifiants (`_EMBED_PSEUDO_IDS`) : le lien est traité comme une liste de lecture (source « url », capture d'onglet possible ; refus clair « n'est pas un lien de vidéo YouTube » dans la liste des parties). `tests/test_youtube_live_stream_embed_p2_398.py` (3, 2 échouent sans le correctif). Non retenus (rares) : « /e/ID », « attribution_link?u=… ».
- [x] **P2-399** (passage 259, entrées 1/2 « fichier(s) de stats ») Chrono « 7:00 restant », « reste 7:00 », « 7:00 rest. », « 6:30 remaining / left » et deux-points pleine chasse « 7：00 » refusés « illisible » (les chiffres pleine chasse étaient déjà lus). `analytics/events.parse_clock` retire le mot (qui répète que le chrono est un temps restant) quand il entoure un temps ; « 7:00 écoulé », « restant » seul, « -0:10 restant » restent refusés. Dans une colonne de temps ÉCOULÉ (`app_bridge._elapsed_to_clock`), « 1:00 restant » est une contradiction : refusé « marqué « restant » — le mettre dans une colonne chrono », jamais converti. `tests/test_clock_remaining_words_p2_399.py` (10).
- [x] **P2-401** (passage 260, entrées 1/2 « fichier(s) de stats ») Nom de fichier portant la période / l'équipe mais avec une marque de COPIE : « Q2 (1).csv » (export téléchargé deux fois), « Copie de Q3 » / « Copy of Q4 » (Google Drive), « Nice (1).csv » : plus de période ni d'équipe lue → lignes refusées. Et « Q2.ods » / « Q3.xlsm » à une seule feuille (formats acceptés depuis P2-335) : extension non retirée → période jamais lue. FAIT : `analytics/app_bridge._file_stem` (extension .xlsm / .ods comprises, « (n) » final et « Copie de » / « Copy of » initial retirés) partagé par `period_from_name` et `team_from_name` ; « 2 (1).csv », « match (1).csv » restent refusés. Même fichier importé deux fois (« Q2.csv » + « Q2 (1).csv ») : lignes identiques fusionnées sans doublon (vérifié). `tests/test_file_copy_marks_p2_401.py` (16).
- [x] **P2-402** (passage 261, entrées 1/2 « fichier(s) de stats ») Écritures d'applis de stats anglophones (NCAA / USA WP) et de feuilles de club encore refusées : (a) effectifs AVANT le type (« 6v5 Goal », « 5v6 Goal », « 6x5 Shot » ; « Goal 6v5 » était déjà lu, P2-186) → `_COUNTS_THEN_TYPE` dans `_type_situation` ; (b) arrêt « Goalie save » / « GK » / « Goalkeeper » / « Keeper » en issue, « Goalie save » en type (= « GB » / « gardienne », P2-396 ; type = tir arrêté de l'autre équipe, P2-94) ; (c) but sur coup franc direct en type (« Free throw goal », « Coup franc but », « But sur coup franc ») ; (d) « Drawn / Earned ejection » (faute obtenue, P2-91), « Field block » (contre), « Shot attempt » (tir), « 5 meter » / « 5 metre » (penalty) ; (e) BUT qualifié comme le tir connu (« But de loin », « But à 2 m », « But en lob », « Lob goal », « Wing goal », « But en jeu placé » → `_goal_as_shot_type` : même zone / technique / situation que « Tir de loin »…, issue but) ; (f) « CA » / « C.A. » dans la colonne SITUATION (= contre-attaque, déjà lu en type depuis P2-396). Restent refusés (ambigus) : « Attempt » seul, « 7v6 » (gardienne sortie ou comptée ?), « contre » en situation, « surnombre » (supériorité ou surnombre de contre-attaque ?), « But en lob » + issue arrêt (contradiction). `tests/test_english_app_words_p2_402.py` (8 ; 6 échouent sans le correctif).
- [x] **P2-403** (passage 262, entrées 1/2 « fichier(s) de stats ») Écritures encore refusées sans raison utile : (a) dépassement des 30 s codé comme TYPE (« 30 secondes », « 30 s », « Shot clock », « Dépassement des 30 secondes », « Violation 30 s ») → perte de l'équipe de la ligne (comme « Shot clock violation », P2-99) ; « Shot clock reset » reste un arrêt de jeu ; (b) tir de PENALTY « sauvé » / « stoppé » / « repoussé » → arrêt (seule la gardienne défend un penalty : `PENALTY_KEEPER_ONLY_ISSUES`) ; sur un tir ordinaire ces issues restent refusées (arrêté ou contré ?), « stoppé » avec la raison (avant « issue inconnue ») ; (c) « Double exclusion » / « Exclusion double » / « Double ejection » refusée AVEC la raison (jamais convertie en deux exclusions : chacune ouvrirait une occasion de supériorité fictive) ; (d) « Neutre », « Ballon neutre », « Jet neutre » → message remise en jeu (= entre-deux). Non retenus : « Contre-faute », « 3e faute » (exclusion ou penalty ?), « Nage » + « perdue », « Fin de possession », période « PR ». `tests/test_import_vocab_p2_403.py` (6 ; 5 échouent sans le correctif).
- [x] **P2-404** (passage 263, entrées 1/2 « fichier(s) de stats ») En-tête RÉPÉTÉ au milieu d'un fichier (exports Q1, Q2… collés bout à bout dans un seul CSV / une seule feuille) et lignes de TOTAUX : (a) l'en-tête répété était rejeté « periode illisible « periode » » (fausse erreur) ; (b) sur une colonne drapeau (« PowerPlay » 1 / 0, P1-235), la valeur « PowerPlay » de l'en-tête répété faisait abandonner la lecture de la colonne : buts de supériorité comptés en jeu placé SANS LE DIRE ; (c) un bloc aux colonnes réordonnées était lu dans les mauvaises colonnes ; (d) « Total » / « Totaux » / « Sous-total » refusés « periode illisible ». FAIT : `analytics/app_bridge._repeated_headers` (appelé dès la lecture dans `_file_rows`) : même en-tête (casse / accents ignorés) = ligne vide ; mêmes colonnes dans un autre ordre = bloc remis dans l'ordre du 1er en-tête ; colonnes différentes = lignes du bloc refusées avec la raison (« en-tête répété ligne N… mettre ce bloc dans un fichier séparé »), jamais réalignées ; ligne de totaux refusée avec la raison (« recalculés à partir des actions »). `tests/test_repeated_header_p2_404.py` (6 ; 5 échouent sans le correctif).
- [x] **P3-405** (passage 263) Type ou issue écrits en symbole / émoji (« ⚽ », « ✓ », « ✗ ») : message « type inconnu '' » (valeur effacée) et « issue du tir manquante » alors qu'elle est écrite. FAIT : « type illisible « ⚽ » » / « issue du tir illisible « ✓ » » ; jamais traduits (✓ = but ou tir cadré selon la feuille) ; tirets / points de case vide inchangés (`_PLACEHOLDER`). `tests/test_symbol_values_p3_405.py` (3).
- [x] **P2-406** (passage 264, entrée 3 « lien YouTube ») Liens YouTube « enveloppés » refusés (400 « n'est pas un lien de vidéo YouTube ») alors qu'ils désignent une vidéo précise : redirection d'un résultat Google (« google.fr/url?q=…watch%3Fv%3D… »), lien partagé sur Facebook / Messenger (« l.facebook.com/l.php?u=… »), page de consentement aux cookies (« consent.youtube.com/m?continue=… », fréquente en Europe), ancien partage « attribution_link?u=/watch%3Fv%3D… », lien YouTube Studio du club (« studio.youtube.com/video/ID/edit »), caractère invisible (U+200B) collé en fin de lien. FAIT : `services/video._unwrap_text` / `_unwrap_link` (appelés par `normalize_video_url` et `youtube_links`) : seule la cible YouTube est extraite ; enveloppe vers un autre site (« google.com/url?q=https://evil… », « youtube.com/redirect?q=… », Studio « /channel/… ») toujours refusée. `tests/test_wrapped_youtube_links_p2_406.py` (3 ; 2 échouent sans le correctif).
- [x] **P2-407** (passage 264, entrée 3 « plusieurs liens YouTube d'un même match ») PARTIES PERDUES SANS LE DIRE : (a) liens collés sur une ligne séparés par « ; » ou « | » → un seul lien « …AAAA;https://youtu.be/BBBB », 2e vidéo perdue ; (b) liens collés sans espace (« …AAAAAAAAAAAhttps://youtu.be/BBBB ») → identifiant faux « AAAAAAAAAAAhttps » (lecteur cassé) et 2e vidéo perdue ; (c) TOUS les liens collés dans le champ PRINCIPAL (« Q1 lien ; Q2 lien ») → seul le 1er gardé, les autres parties du match ignorées ; (d) « … » final et « &amp; » (copie d'une page HTML) gardés dans le lien. FAIT : `_YT_LINK` s'arrête sur « ; », « | », « … » ; liens collés séparés (sauf derrière « = » / « / » : redirection, chemin d'un autre site, inchangés) ; `analysis_input_routes_v3.create_flexible_url_analysis` passe les liens suivants du champ principal avant ceux d'« autres parties » (même ordre ; doublon = 400 « déjà listée », rien créé). `tests/test_pasted_youtube_list_p2_407.py` (2 ; échouent sans le correctif).
- [x] **P2-408** (passage 265, entrées 1/2 « fichier(s) de stats ») Classeur d'actions avec une feuille « Bilan » PAR ÉQUIPE (« Équipe | Buts [| Tirs…] » ou score par période « Équipe | Q1 | Q2 | Q3 | Q4 [| Total] », une ligne par équipe) : refusée « feuille ignorée — colonnes obligatoires absentes : periode, chrono, type » (comptée comme rejet, l'utilisateur croit à une erreur) et le score officiel qu'elle porte n'était jamais comparé au score codé (but oublié / mal attribué invisible). FAIT : `analytics/app_bridge.team_goal_sheet` (équipe A / B ou nom du match, buts lisibles, aucune colonne d'action, ≤ 2 équipes + ligne Total ; sinon toujours « feuille ignorée ») et `team_sheet_conflicts` : jamais importée comme actions ; écart de score final ET par période signalé dans « Points à vérifier » (« P1 : feuille A 2 – 0 B, codé A 1 – 0 B ») ; score identique = aucun message ; aucun tir codé ou équipe non codée = non contrôlé ; rien n'est corrigé. Prolongation vide = non lue ; total déduit des périodes seulement si les 4 périodes sont remplies. `tests/test_team_totals_sheet_p2_408.py` (4).
- [x] **P3-412** (passage 267, entrées 1/2 « fichier(s) vidéo ») Fichier SON seul en .mp4 (dictaphone, audio extrait)
  importé comme vidéo : match créé puis analyse en échec « fichier corrompu, export incomplet ou format non vidéo », ou
  « Assemblage impossible : aucune piste vidéo décodable » pour une partie. FAIT : `services/video_parts.audio_only`
  (en-tête lu par ffmpeg seul ; pochette « attached pic » ignorée ; illisible = non décidé) appelé par
  `premium_ingest_routes._store_uploads` → 400 « « Q2.mp4 » ne contient que du son, aucune image… », aucun match créé,
  aucun fichier gardé. `tests/test_audio_only_upload_p3_412.py` (2). Non traité : ajout de parties (`/video/append`), où
  l'échec de l'assemblage reste expliqué par partie.
- [x] **P2-385** (passage 250, suite de P1-384) Inversion A / B DÉCLARÉE par fichier à l'import : une case « A / B inversées dans « fichier » » apparaît pour chaque fichier choisi (`static/stats-swap-files.js`, formulaires de `match_new.html`, `match_coding.html`, `analysis_result_clean_v2.html`) → champ `fichiers_inverses` (`coding_import`, `/stats/import/new`, `POST /matches` vidéo + stats via `premium_ingest_routes._import_stats_with_new_match`) → `merge_csv_files(swapped_files=…)` → `_file_rows(swapped=…)`. Seules les LETTRES A / B de la colonne équipe sont inversées (+ colonne score « x-y ») ; un nom d'équipe, Home / Away ou l'équipe du nom de fichier ne sont jamais inversés, et si aucune ligne n'a de lettre A / B c'est dit (« rien n'a été inversé »). Nom de fichier inconnu = 400 ; feuille de totaux = 400 (non prise en charge). Le message P1-384 cite la case. Limite connue : un export XML dont les boutons portent les noms d'équipe (« Lyon Shot ») est converti en A / B avant l'inversion — la case l'inverserait aussi. `tests/test_declared_swapped_file_p2_385.py` (9 tests ; le test « colonne score » passe aussi sans l'inversion du score, le contrôle de score détectant déjà l'ordre inverse).
- [x] **P1-349** (passage 224, match en plusieurs liens YouTube, trouvé par revue des appels `youtube_segment_embed(match.video_url, …)`) Lecteurs bornés calculés sur la 1re partie (`match.video_url`) avec l'instant de la chronologie assemblée : séance vidéo (`video_session_routes.get_video_session` ; le JS réécrivait en plus start/end), signets de l'instantané (`analysis_product.analysis_snapshot`, colonne `segment_embed` de `external_segments.csv` dans l'export .zip), cartes de séquences tactiques (`tactical_media_routes.enrich_sequence_cards`) → mauvaise partie, mauvais moment. FAIT : `video_moment.remote_links` partout (bonne partie, instant local, fin bornée à la durée de la partie ; vide si l'instant n'est dans aucune partie calée) ; `embed_bounded` → `video-session-builder.js` garde les bornes du serveur. Import inutilisé retiré de `analysis_result_clean_v2`. `tests/test_multipart_youtube_embeds_p1_349.py` (3, échouent sans le correctif).
- [x] **P1-322** (passage 162, suite de P1-321) Même tir dans une source SANS situation (feuille de match) et dans une autre codé « supériorité » : deux tirs (but compté deux fois, « détails différents »), car la situation vide est lue « jeu placé ». DÉCISION : la situation vide n'est « non codée » (donc complémentaire) que si la source (fichier / feuille) ne code AUCUNE situation ; une source qui code des situations ailleurs → vide = jeu placé = contradiction, rien fusionné (signalé). Tirs seulement ; séance de tirs au but jamais complétée. FAIT : `_merge_rows` (`sit_open`, `_sit_ok`, situation copiée sur la ligne gardée). `tests/test_merge_situation_column_p1_322.py` (4, ordre des fichiers indifférent).
- [x] **P1-348** (passage 207, trouvé par parcours de bout en bout « lien YouTube + feuille de totaux par joueuse ») Rapport statistique d'un match sans codage mais avec une feuille de totaux : « Couverture des 12 familles » affichait « Buts et score ○ Non mesuré », « Tirs… ○ Non mesuré », « Fautes, exclusions… ○ Non mesuré » au-dessus d'un en-tête « 5 – 3 » et d'un comparatif tirés de la feuille. FAIT : `analytics/advanced.with_box_sheet` (table `BOX_FAMILIES` : colonne de la feuille → famille) : une famille « Non mesuré » par le codage mais renseignée par une colonne de la feuille devient « ◐ Partiel — Feuille de totaux importée : buts par joueuse (totaux sans chronologie) — manque : codage action par action (…) » ; familles mesurées/partielles par le codage inchangées (jamais mélangées). `cli.generate_report(box_rows=)`, `match_stats_routes._box_rows`. `tests/test_coverage_box_sheet_p1_348.py` (4 ; le test de page échoue sans le correctif).
- [x] **P1-347** (passage 206, trouvé par parcours de bout en bout « vidéo en 3 fichiers + CSV ») « Bilan des exclusions favorable à Rivales (+1) » affirmé alors que le rapport infère lui-même des exclusions manquantes (tirs « superiorite » sans exclusion adverse codée → occasions de supériorité en plancher « ≥ »). DÉCISION : plancher hors brutalité (`sup_occasions_plancher` sans `_brutalite`) chez l'équipe derrière au bilan → « Bilan des exclusions non établi … à vérifier » (le sens peut s'inverser) ; chez l'équipe devant → « (au moins +n) » ; sinon inchangé. `analytics/report.py` (points clés). `tests/test_exclusion_balance_floor_p1_347.py` (3, 2 échouent sans le correctif). Non fait : tuile « Exclusions obtenues » du comparatif reste le compte codé (le plancher est donné dans Supériorité).
- [x] **P1-346** (passage 205, multi-fichiers de stats, suite de P1-345) Fichier P1-P2 AVEC situation + fichier P3-P4 SANS : les POSSESSIONS du second restaient « jeu placé » → nombre de contre-attaques (P1-P2 seulement) présenté comme total mesuré, tableau « Lecture du codage par situation » (P2-208) les rangeait en jeu placé (et n'avait pas de ligne pour les tirs « non codée » : somme ≠ tirs). FAIT : `app_bridge` marque aussi les possessions d'une source sans situation `non_codee` (conflit d'import « 1 tir et 2 possessions sans situation codée ») ; `_coded_situations` liste `non_codee` ; `events.compute` expose `contre_attaques_possessions_non_codees` par équipe ; rapport : ligne « Contre-attaques (minimum : possessions sans situation) », phrase « au moins N contre-attaques (k possessions sans situation codée…) », tuile « x/y (minimum) », « Buts encaissés en contre-attaque … (minimum) » quand l'adversaire a des possessions sans situation. Aucune source ne code de situation ou toutes codées : inchangé. `tests/test_uncoded_possession_situation_p1_346.py` (5, échouent sans le correctif).
- [x] **P1-345** (passage 204, multi-fichiers de stats) Fichier P1-P2 AVEC colonne « situation » + fichier P3-P4 SANS : les tirs du second comptés « Jeu placé (6c6) » (cellule vide = défaut) → tableau par situation gonflé (Granville « jeu placé 2/5 » au lieu de 1/3) et buts de P3-P4 listés « Jeu placé (6c6) ». FAIT : nouvelle valeur `events.NOT_CODED` = `non_codee` (libellé « Situation non codée », alias `inconnue`), posée par `app_bridge._mark_uncoded_situations` sur les tirs d'une source sans aucune situation quand une autre source (ou le codage existant en « Ajouter ») en code ; écart signalé dans les conflits d'import ; ligne « Situation non codée » dans le tableau par situation (somme = tirs) ; un tir `non_codee` hérite toujours de la situation 6c5/5c6/CA d'une possession (P1-77) ; critères « situation codée » (`situations_tirs_codees`, `contre_attaques_codees`, couverture, box_score, `situations_coded`) ignorent `non_codee`. Aucune source ne code de situation : inchangé. Possessions d'une source sans situation : NON traitées (toujours « jeu placé ») — piste si un vrai fichier le montre. `tests/test_uncoded_situation_source_p1_345.py` (3).
- [x] **P1-323** (passage 163, fichier(s) de stats / tout match sans événement tagué) Page « Analyse approfondie » (`/matches/{id}/intelligence`) : le tableau JS « Analyst engineer » (`static/elite-analyst.js::renderMatchEngineer`, lu depuis `/api/…/performance`) affichait « Tirs 0, Cadrés 0, Pertes 0 », une « Comparaison brute » 0 – 0 et « 0/0 buts / tirs » par joueuse, juste sous le bandeau du score codé 2 – 1 : zéros présentés comme mesurés. FAIT : `event_count` 0 → message « non mesurés ici (pas « 0 ») » + lien `coded_stats.report_url` ; joueuse sans événement → « — » ; cache `elite-analyst.js?…&r=20261210`. Constaté : `analysis-metrics-surface.js` ne se monte plus nulle part (pas de `.result-hero` sur la page résultat actuelle) — code mort, P3. `tests/test_engineer_lab_untagged_p1_323.py` (2, Chromium ; le 1er échoue sans le correctif).
- [x] **P1-324** (passage 163, fichier vidéo importé) Parcours réel (vidéo synthétique 20 s importée, analyse complète, page résultat dans Chromium) : le dernier extrait annonçait « 14,4–24,6 s » pour une vidéo de 20 s (`services/media.create_clip` renvoyait la fenêtre DEMANDÉE ; ffmpeg s'arrête à la dernière image). FAIT : fin = début + durée réelle de l'extrait produit (OpenCV ; illisible = fenêtre demandée). `tests/test_clip_end_and_whistle_text_p1_324.py`.
- [x] **P2-222** (passage 163, toutes entrées vidéo) Candidat audio « Referee-whistle-like audio burst near 3000 Hz. » affiché en anglais (candidats, extraits, export). FAIT : `services/candidate_text.py` (`whistle_summary` à l'écriture dans `rapid_match_analysis`, `fr_summary` à l'affichage pour les candidats déjà enregistrés : `analysis_result_clean_v2`, `analysis_product`, `deep_analysis_sequences`) ; reste « à vérifier ». Même fichier de tests (3 au total).
- [x] **P2-223** (passage 163) Tableau « Analyst engineer » de l'analyse approfondie : niveaux et clés internes affichés bruts (« PRELIMINARY », « SPARSE », « sprint 5m s », « max swim speed mps », « ULTIMATE ANALYST V2 », « Qualitatif evidence-linked »). FAIT dans `static/elite-analyst.js` : `confidence_display`, libellés de `services/measurement_report` (Insuffisante…, Sprint 5 m (s)…), titres français. Assertions ajoutées à `tests/test_engineer_lab_untagged_p1_323.py`.
- [x] **P1-325** (passage 163, toutes entrées vidéo) Page vision d'une vidéo de 20 s : fenêtre de jeu probable « 00:00 → 00:20 · 20,8 s » (dernière image prolongée d'une demi-période au-delà de la vidéo) et pourcentages « 68.0 % » / « 0.0 % » à l'anglaise. FAIT : `vision_baseline._group_windows(…, duration=)` borne la fin (appelé avec la durée par `vision_baseline`, `live_frame_match_analysis`, `mosaic_match_analysis`, `report_first_visual`) ; `templates/vision.html` → `dec(…, 0)`. `tests/test_vision_windows_bounded_p1_325.py` (3). Noté P3 : `static/analysis-metrics-surface.js` ne se monte plus (cible `.result-hero` absente de la page résultat v2) mais reste chargé sur chaque page de match et couvert par `test_analysis_metrics_surface_v1.py` — à retirer avec son test seulement si la décision est documentée.
- [x] **P2-224** (passage 163, multi-fichiers vidéo) Page résultat d'une vidéo importée en 2 fichiers : extraits et candidats ne donnaient que l'instant dans la vidéo assemblée (« 00:21 »), introuvable dans les fichiers du club ; le résumé de chaque extrait était affiché deux fois (note de l'extrait identique). FAIT : `analysis_result_clean_v2._with_video_part` (via `video_parts.part_at`) → « Fichier 2 (q2.mp4) · 00:01 dans ce fichier », « la fenêtre se poursuit dans le fichier 2 » si l'extrait chevauche la jonction ; note d'extrait masquée si identique au résumé. `tests/test_result_video_part_labels_p2_224.py` (3).
- [x] **P2-225** (passage 164, toutes entrées vidéo) Page « Interpréteur automatique » (`/matches/{id}/autonomy`) : titre « L1.7 — score validé par … + revue visuelle » (code de niveau interne). FAIT : `autonomous_engine.build_auto_summary` → phrase française sans code ; `main._autonomy_level_fr` nettoie les analyses déjà enregistrées (« L1.7 — … », ancien « L1 — scoreboard + visual + audio evidence »). `tests/test_autonomy_level_label_p2_225.py` (3).
- [x] **P2-226** (passage 164, toutes entrées vidéo) Page vision : zones candidates du tableau à « candidate 0 % » listées (bruit). FAIT : `templates/vision.html` masque les zones < 0,5 % et affiche leur nombre ; `main.vision_page` écarte les zones mal formées (x/y/score non numériques) au lieu de faire planter le gabarit. `tests/test_vision_windows_bounded_p1_325.py::test_vision_page_hides_zero_percent_scoreboard_zones_p2_226`.
- [x] **P1-326** (passage 164, fichiers de stats sans vidéo) Rapport exporté `/analysis/report.html` d'un match créé depuis des fichiers de stats : « Vidéo identifiée mais non analysée … Le lien seul ne permet pas d'observer le match », « Analyse sans mesures sportives », moteur d'actions « non activé », 9 mesures physiques « Non mesuré » — alors qu'il n'existe ni vidéo ni lien (la page résultat était corrigée par P2-217, pas l'export). FAIT : `templates/analysis_report_portable.html` applique la même condition (`has_auto or video_path or video_url`), sinon avis « Match sans vidéo » ; statistiques codées inchangées ; un match avec lien garde son avis. `tests/test_portable_report_no_video_p1_326.py` (2).
- [x] **P1-327** (passage 164, lien YouTube / vidéo importée pas encore analysée) Page résultat et rapport exporté d'un dossier SANS aucune analyse automatique enregistrée : « Analyse sans mesures sportives … 0 lecture du score … La fin du traitement ne signifie pas que toutes les actions ont été reconnues » alors qu'aucun traitement n'avait eu lieu. FAIT : `templates/analysis_scoreboard_evidence.html` (`never_ran` : diagnostic `no_measurements` sans lecture, sans candidat, sans analyse automatique ni vision ni événement vérifié) → « Analyse automatique pas encore faite » (+ « un lien seul ne fournit aucune image » sans fichier) ou « en cours » si une tâche tourne ; une analyse terminée sans lecture garde son diagnostic. `tests/test_scoreboard_not_run_p1_327.py` (4) ; `test_analysis_empty_report_export.py` : l'assertion « Analyse sans mesures sportives » sur un lien jamais capturé remplacée par l'assertion du nouvel avis (aussi stricte, + absence de « La fin du traitement »). Reste (non traité) : le bloc « Analyse automatique des actions — l'administrateur doit connecter le moteur » s'affiche aussi pour un lien seul (vrai côté serveur, mais sans images le moteur ne servirait pas).
- [x] **P1-328** (passage 164, toutes entrées) Le .zip complet (`/analysis/export.zip`) contenait un AUTRE rapport que « Télécharger le rapport (HTML) » : `analysis_product._html_report` (titre anglais « AquaMetric analysis », « Couverture Ultimate », « Passes réussies —% », aucun codage / fichier de stats, « Aucune lecture exploitable du score » pour un match sans vidéo). FAIT : `analysis_result_clean_v2.portable_report_context` / `portable_report_html` (contexte partagé avec le téléchargement) ; `build_analysis_zip` écrit ce rapport portable dans `01_report/report.html` (repli sur l'ancien générateur en cas d'erreur, conservé pour ses tests) ; README du .zip : « officiale » → « officielle », 02_kpis = événements vérifiés de la vidéo, codage dans 07_statistiques. `tests/test_portable_report_no_video_p1_326.py::test_zip_report_is_the_portable_report_p1_328`.
- [x] **P3-67** (passage 164) « Visibilité de chaque famille de mesures » : 10 fois « Cette famille n'a pas été évaluée par le moteur » quand le moteur d'actions n'est jamais passé. FAIT : `templates/analysis_video_actions.html` → une phrase (« Aucune des 10 familles … non mesurées, pas zéro ») ; détail par famille dès qu'une observation existe. `tests/test_video_action_families_not_evaluated_p3_67.py` (2).
- [x] **P2-227** (passage 164, fichiers de stats) Liste « Vos matchs » (`/matches`) : un match créé depuis des fichiers de stats affichait seulement « Vidéo : Aucune · Sans vidéo », son codage était invisible. FAIT : `main.matches_page` (2 requêtes groupées `MatchStatCoding.event_count` / `MatchBoxScore.player_count`) + colonne « Statistiques » de `templates/matches.html` (« N actions codées » → lien vers `/statistiques`, « feuille de totaux (k joueuses) », « — »). `tests/test_matches_list_coding_p2_227.py`.
- [x] **P2-229** (passage 164, fichiers de stats) Tableau de bord, « Reprendre une analyse » : même défaut que P2-227 (« Sans vidéo » seul). FAIT : `main._coded_counts` (partagé avec `/matches`) + « · N actions codées » dans `templates/dashboard.html`. `tests/test_matches_list_coding_p2_227.py::test_dashboard_resume_list_shows_coded_actions_p2_229`.
- [x] **P1-329** (passage 165, fichiers de stats) Ligne « faute » dont la colonne issue donne la NATURE de la faute (« Faute ; Exclusion », « faute, penalty », « major ») : comptée comme faute ORDINAIRE (exclusion commise absente des exclusions, de l'infériorité, des contrôles) ; toute issue inconnue d'une faute acceptée en silence. FAIT : `analytics/app_bridge._foul_kind_from_issue` (exclusion / penalty concédé / ordinaire / brutalité / faute offensive / EWS ; « exclusion obtenue » / « penalty obtenu » retournées comme P1-139) ; issue inconnue = ligne rejetée avec la raison. `tests/test_foul_issue_kind_p1_329.py` (3).
- [x] **P2-230** (passage 165, fichiers de stats) Nom des joueuses jamais lu : colonne « Nom » / « Name », « Player » à côté du bonnet (P1-54) et « 7 Dupont » → « colonne non lue », rapport et tableur limités à « #7 ». FAIT : colonne `nom` ajoutée au codage (`COLS`, `load_events`), nom rattaché au bonnet ET à l'équipe (`_collect_names` ; ligne retournée — faute obtenue, arrêt de gardienne — attribuée à l'autre équipe), propagé à toutes les lignes de la joueuse, conservé quand un doublon d'un autre fichier porte le nom ; deux noms pour un bonnet = premier gardé, signalé ; rapport statistique (« #4 Alice Martin » dans tous les tableaux par joueuse), tableur joueuses (colonne `nom` avant les fautes par période), export CSV de la page de codage. Assertion P2-103 mise à jour (« Player » n'est plus « non lue », nom vérifié). `tests/test_player_names_import_p2_230.py` (7). Lacune : nom d'une gardienne présente seulement en colonne « gardienne » non conservé (pas de ligne où elle est « joueur »).
- [x] **P2-231** (passage 165, fichiers de stats) Zone de tir écrite (« Centre », « Aile gauche », « 2 m », « Zone 4 ») : « colonne non lue », « Tirs non localisés ». FAIT : colonne `zone` (synonymes « zone de tir », « shot zone »…), complémentaire entre deux fichiers (P1-320) ; rapport : tableau « Zone codée (fichier) » buts/tirs/% par libellé tel qu'écrit (casse ignorée, penalties exclus, part des tirs sans zone dite), JAMAIS convertie en position x/y. Exemple P2-103 de colonne non lue remplacé (« Zone » → « Arbitre »). `tests/test_coded_shot_zone_p2_231.py` (2).
- [x] **P2-232** (passage 165) Page résultat : chronologie codée et chronologie unifiée sans le nom importé. FAIT : `coding_summary.timeline[].nom`, « 4 · Alice Martin » (`services/unified_timeline.py`, `analysis_result_clean_v2.html`). Test dans `test_player_names_import_p2_230.py`.
- [x] **P1-330** (passage 165, fichiers de stats) « Passe décisive » codée sur sa propre ligne à l'instant de la passe (1 s avant le but) : rejetée « sans but au même instant ». FAIT : `_attach_orphan_assists` — sans but au même instant, le SEUL but de l'équipe dans les 3 s de chrono qui suivent reçoit la passeuse, rattachement signalé « à vérifier » ; jamais pour un penalty, un but de l'autre équipe, une passe après le but, au-delà de 3 s ou avec deux buts possibles. Clé camelCase « playerName » lue comme nom. `tests/test_assist_before_goal_p1_330.py` (3).
- [x] **P2-233** (passage 165, fichiers de stats) .zip complet : `07_rosters/team_roster.csv` vide alors que le codage importé porte des noms. FAIT : `07_statistiques/effectif_lu.csv` (équipe, bonnet, nom, source « fichier de stats importé ») + ligne du README, seulement si des noms ont été lus. `test_player_names_import_p2_230.py::test_zip_lists_the_roster_read_from_files_p2_233`.
- [x] **P2-234** (passage 166, fichiers de stats) Nom de la gardienne perdu (« 1 Martin » dans la colonne gardienne, colonne « Nom gardienne », JSON `goalkeeper: {cap, name}`) : absent du rapport « Par gardienne », du tableur et de `effectif_lu.csv`. FAIT : colonne canonique `nom_gardienne` (COLS + page de codage), rattachée à l'équipe ADVERSE de la tireuse via le même registre que P2-230 (deux noms pour un bonnet = premier gardé, signalé) ; 2ᵉ colonne gardienne portant un bonnet jamais lue comme nom ; colonne nom seule = identifiant. `tests/test_goalkeeper_name_p2_234.py` (5, dont parcours réel app : import → rapport → CSV joueuses → enregistrement du codage).
- [x] **P2-235** (passage 166, JSON) Bonnet nommé autrement selon l'objet (`player.number` ici, `cap` ailleurs ; `goalie_cap` / `goalkeeper_number`) : 2ᵉ clé « non lue », joueuse / gardienne perdue. FAIT : `json_events._align_keys` range de bonnet à bonnet (jamais une clé de nom vers le bonnet). `tests/test_json_cap_keys_p2_235.py` (2).
- [x] **P2-236** (passage 166, fichiers de stats) Colonne « Shooter » / « Tireuse » / « Scorer » non lue (tireuse perdue). FAIT : synonyme de joueuse si seule, nom si à côté d'une colonne bonnet (`SHOOTER_HEADERS`). `tests/test_shooter_column_p2_236.py` (2).
- [x] **P2-237** (passage 166, fichiers de stats) Nom de la passeuse décisive perdu (« Assist name » « 4 Durand », passeuse « Durand (4) »). FAIT : colonne `nom_joueur2`, nom rattaché à la même équipe seulement sur tir / passe (exclusion : jamais attribué, équipe ambiguë). `tests/test_assist_name_p2_237.py` (2).
- [x] **P3-69** (passage 166) Colonne « Shot type » gardée dans la note (P2-191) mais encore annoncée « colonne non lue — la renommer ». FAIT : `TECHNIQUE_COLUMNS` ajoutées aux colonnes connues. `tests/test_technique_column_not_unread_p3_69.py`.
- [x] **P2-238** (passage 167, fichiers de stats) Situation seule codée comme TYPE (« Contre-attaque » + « But », « Supériorité » / « 6c5 » / « Man down » + « Arrêté ») et « Tir à 5 m » : « type inconnu ». FAIT : `SITUATION_ONLY_TYPES` (ajoutées à `SITUATION_SHOT_TYPES`) = tir dans cette situation SEULEMENT si l'issue est une issue de tir ; sans issue de tir : refus motivé « situation de jeu sans action » ; situation contradictoire : refus. « Tir à 5 m » = tir de penalty (penalty à 5 m, règles 2019). `tests/test_situation_type_p2_238.py`.
- [x] **P2-239** (passage 167) « Récupération » / « Ballon récupéré » / « Recovery » / « Loose ball » : « type inconnu ». FAIT : refus motivé (`UNCOUNTED_TYPES` : interception ou rebond ? jamais deviné). Même fichier de tests.
- [x] **P2-240** (passage 167) Issue d'un tir « Réussi » (= but) et « Raté (arrêt) » / « Raté - hors cadre » / « Manqué : poteau » (échec précisé) refusées. FAIT : `_qualified_shot_issue` (tir, penalty, tir de situation ; PAS les techniques « Lob » + « Réussi », refus voulu par P2-188 et son test) ; « Raté » seul et « Raté (but) » toujours refusés ; « Réussi » sur une passe inchangé. Même fichier de tests.
- [x] **P2-241** (passage 167) En-têtes « Eq » / « Éq. » / « Side » (équipe) et « Res » (issue) : fichier refusé ou issue perdue. FAIT : synonymes ; « Side » / « Play type » traités en dernier (`_CLUB_HEADERS`) : jamais à la place d'une vraie colonne « Team » / « Action » (un « Side » gauche/droite reste « colonne non lue »). « Play » seul NON repris (colonne souvent identifiant d'action → aurait contredit « Action »). `tests/test_header_abbrev_p2_241.py`.
- [x] **P2-242** (passage 167, parcours réel : match créé depuis un CSV de club avec noms) Rapport statistique : « Liste des buts » (buteuse, passe décisive), infobulles de l'évolution du score, tableau « Exclusions et penalties » (fautive, provoquée par), réseau de passes (liaisons, plaque tournante), cartes 3D des tirs et tirs au but n'affichaient que « #7 » alors que le tableau des joueuses montrait « #7 Anna Martin ». FAIT : `_pname` / `_pname_text` (infobulle SVG en texte brut) partout (`analytics/report.py`). `tests/test_names_goal_list_p2_242.py` (2).
- [x] **P2-243** (passage 167, parcours réel : match créé depuis un CSV, rapport portable `/analysis/report.html`) Tableau « Statistiques confirmées dans le dossier » : « Buts : Non mesuré » pour les deux équipes, juste au-dessus de « score codé Granville 4 – 2 Rouen » — juste au sens strict (aucun événement vérifié) mais trompeur pour le lecteur. Critère : quand des statistiques codées / importées existent et aucun événement confirmé, le tableau est remplacé (ou titré) par une phrase renvoyant aux statistiques codées, sans jamais présenter le codage comme « confirmé ». Fichiers : générateur du rapport portable (chercher « Statistiques confirmées dans le dossier »). FAIT passage 168 : `analysis_report_portable.html` et `analysis_result_clean_v2.html` (« Statistiques sportives vérifiées », section visible seulement avec vidéo / lien) — codage présent ET aucun événement confirmé → phrase `#noConfirmedStats` qui renvoie à `#codingSummary` (« ne sont pas des événements confirmés » / « pas présentés comme vérifiés ») ; avec au moins un événement confirmé, le tableau reste. `tests/test_no_confirmed_stats_p2_243.py` (3).
- [x] **P2-244** (passage 168, parcours réel : CSV de club avec noms) Chronologie unifiée (page résultat, rapport portable) : seule la tireuse était affichée — l'arrêt codé seul d'une gardienne apparaissait « Tir Rouen — Arrêt » sans personne, passe décisive et joueuse ayant provoqué une exclusion perdues. FAIT : `coding_summary` timeline porte `joueur2`, `nom_joueur2`, `passeuse_deduite`, `gardienne`, `nom_gardienne` ; `services/unified_timeline._second_player` ajoute au détail « passe déc. #7 Anna Martin » (« déduite des passes codées » si P1-83), « vers » (passe), « provoquée par » (exclusion / penalty), « gardienne #1 … » (tir) ; rien sur un penalty. `tests/test_timeline_second_player_p2_244.py` (3).
- [x] **P2-245** (passage 168) Page résultat, « Chronologie codée » : une exclusion / perte sans situation codée affichait « Jeu placé (6c6) » (défaut des tirs) ; gardienne d'un arrêt codé absente. FAIT : situation affichée seulement pour tir / possession ou situation codée, sinon « — » ; « (gardienne #1 Nom) » à côté de la tireuse. `tests/test_coded_timeline_situation_p2_245.py` (2).
- [x] **P1-331** (passage 169, parcours réel dans Chromium) Liens « ▶ » de TOUTES les chronologies / rapports
  (`/matches/{id}#t=<s>`) : pour un match du parcours d'analyse, `static/premium-product.js` redirigeait la page du match vers
  `result_url` (`location.replace`) → instant perdu, aucune vidéo ouverte (fichier importé comme lien YouTube). FAIT : pas de
  redirection quand l'adresse porte `#t=` ; `premium-product.js?v=12.2.0.5` (cache). Vérifié Chromium : lecteur à 35 s.
  `tests/test_video_link_not_redirected_p1_331.py` (3).
- [x] **P1-332** (passage 180) Couverture des 12 familles : un match complet codé SANS position des tirs (x, y) affichait « Buts et score ◐ Partiel » (exigence « Tirs avec issue « but » » pourtant remplie) à côté d'un score juste — la position ne sert qu'aux zones de tir. FAIT (`analytics/advanced.coverage`) : « Buts et score » mesuré dès que les buts sont codés (une seule équipe codée reste « Partiel », P1-250) ; « Tirs, cadrage, conversion » reste partiel en nommant le manque (« — manque : position des tirs (x, y) pour les zones de tir (n sur N sans position) »). `tests/test_coverage_goals_without_position_p1_332.py` (3).
- [x] **P1-333** (passage 181, relecture d'un match codé avec x/y) Tirs saisis hors du bassin (P1-155) : `coding_summary` (page résultat, contrôle du tableau) ne les retirait pas des tirs localisés → « Tirs, cadrage, conversion ● Mesuré » sur la page résultat mais « ◐ Partiel » dans le rapport complet du même match, et l'alerte « n tirs localisés hors du bassin » absente de la page résultat ; la couverture disait « 20 sur 36 sans position » pour des tirs dont la position était saisie mais hors du bassin. FAIT : `coding_summary(…, pool=)` (bassin du match via `match_pool`, appliqué par `analysis_result_clean_v2._stats_summary` et `match_stats_routes`) + `drop_outside_positions` + cohérence avec le bassin ; `advanced.coverage` distingue « n sans position » et « k hors du bassin : coordonnées à vérifier ». `tests/test_coverage_outside_pool_p1_333.py` (3).
- [x] **P2-246** (passage 169, parcours réel : 2 fichiers vidéo + CSV de club avec noms / gardienne) Chronologies unifiée et
  codée (page résultat, rapport portable) : seul l'instant de la vidéo assemblée (« 00:35 ») — introuvable dans les fichiers du
  club. FAIT : « fichier 2 · 00:05 » sous chaque lien (`analysis_result_clean_v2._timeline_parts/_part_info`), aucune partie pour
  une ligne sans instant. `tests/test_timeline_video_part_p2_246.py` (2).
- [x] **P2-247** (passage 169) Même manque dans le rapport statistique (liste des buts, exclusions) et son exemplaire du .zip.
  FAIT : `analytics/report._video_play` + `meta.video_parts` (`match_stats_routes._assembled_video_parts`).
  `tests/test_analytics_stats_video_part_p2_247.py` (2).
- [x] **P2-248** (passage 169) Match en plusieurs liens YouTube : idem avec « partie n · m:ss » (parties calées seulement ; instant
  au-delà de la dernière partie de durée connue = rien, jamais deviné). `tests/test_timeline_youtube_part_p2_248.py` (3).
- [x] **P2-249** (passage 169) Page de codage d'un match en plusieurs fichiers : boutons « Fichier n » (saut au début) et
  indicateur « fichier 2 (Periode 2.mp4) · 0:05 » en lecture (désactivé si une autre vidéo locale est chargée). Vérifié Chromium,
  aucune erreur JS. `tests/test_coding_file_parts_p2_249.py` (2).
- [x] **P2-250** (passage 169) Page du match (destination des liens « ▶ ») en plusieurs fichiers : liste des fichiers (début,
  « aller au début ») + indicateur du fichier / instant local. `tests/test_match_detail_file_parts_p2_250.py` (1).
- [x] **P2-251** (passage 170, parcours réel dans Chromium : CSV de club → « Coder le match ») Journal de la page de codage :
  codes internes bruts (« hors_cadre », « jeu_place », « superiorite », « exclusion_obtenue ») et nom importé absent. FAIT :
  `templates/match_coding.html::render` — libellés des boutons (code en infobulle ; données, enregistrement et export CSV
  inchangés), nom à côté du bonnet, tout texte échappé (`esc`). `tests/test_coding_journal_labels_p2_251.py` (Chromium).
- [x] **P3-70** (passage 170) Contrôle de cohérence P1-47 : « possession terminée par « exclusion_obtenue » mais 0 ligne
  « penalty_concede » » (codes). FAIT : `analytics/consistency.py` → « exclusion obtenue », « penalty obtenu », « penalty
  concédé » (libellés de la page de codage). Assertions de `test_analytics_consistency.py` et
  `test_analytics_exclusions_from_possessions_p1_181.py` remplacées par les libellés (aussi strictes).
- [x] **P3-71** (passage 170) Page résultat / rapport portable : « score codé 3 – 1 (? / 3 tirs) », « ? » inexpliqué. FAIT :
  « tirs ? – 3 (« ? » : non mesuré, seuls les buts sont codés) » (`#codedShots`). `tests/test_coded_shots_label_p3_71.py` (2).
- [x] **P3-72** (passage 170) Page de codage, « Importer des fichiers de stats » : ≈ 25 lignes d'aide sur les formats
  toujours dépliées au-dessus du formulaire. FAIT : phrase courte `#importShort` + aide complète repliée
  (`<details id="importFormats">`), formulaire inchangé. `tests/test_coding_journal_labels_p2_251.py::test_import_help_is_folded_p3_72`.
- [x] **P2-252** (passage 171, formulaire « Nouvelle analyse » par clics dans Chromium) Toute erreur d'un formulaire envoyé
  par le navigateur (2 fichiers vidéo identiques, format refusé, lien non http, champ manquant, match introuvable…) affichait
  le JSON brut `{"detail": …}` (64 `HTTPException(400)` concernées). FAIT : `main.py` gestionnaires `StarletteHTTPException`
  / `RequestValidationError` → page `templates/form_error.html` (message, « Revenir au formulaire » = Referer du même site
  via `safe_next`, sinon `/matches/new`) UNIQUEMENT pour une navigation (`Sec-Fetch-Mode: navigate`, ou `Accept: text/html`
  sans cet en-tête) ; `fetch` / `/api/` / `.json|.csv|.zip` / clients de test gardent le JSON ; 401 → connexion inchangé.
  `services/html_errors.py`. `tests/test_form_error_page_p2_252.py` (5).
- [x] **P2-253** (passage 171, idem) Import de plusieurs fichiers vidéo : pendant l'assemblage en tâche de fond
  (`video_path` vide), la page résultat disait « Aucune vidéo : facultatif si tu as un fichier de stats » et « pas encore de
  données (importe ou capture la vidéo) ». FAIT : `#partsAssembling` (« assemblage des parties en cours, l'analyse démarre
  ensuite »), résumé et étape 3 cohérents ; assemblage échoué → `#partsAssemblyFailed` + formulaire de réimport.
  `tests/test_parts_assembling_state_p2_253.py` (2).
- [x] **P2-254** (passage 172, parcours Chromium xlsx + options) « Vos matchs » et « Reprendre une analyse » (tableau de
  bord) ne donnaient jamais le RÉSULTAT d'un match codé / créé depuis des fichiers de stats. FAIT : `main._coded_scores`
  (même source que le bandeau du rapport, `coded_stats_notice` : inconnu = « ? », rien sans codage ni si les deux scores
  sont inconnus ; noms écrits si les équipes du codage ne sont pas Équipe / Adversaire) ; colonne « Score codé » et titre
  « Équipe 3 – 2 Adversaire ». `tests/test_matches_list_score_p2_254.py` (2, dont équipe à l'extérieur non inversée).
- [x] **P3-76** (passage 172) « État des sources » du tableau de bord : fournisseur seul (« World Aquatics » affiché deux
  fois : calendrier et classements) et « 0 enregistrements ». FAIT : nom de la source (fournisseur en infobulle), accord
  français comme `calendar.html`. `tests/test_dashboard_sources_p3_76.py` (1).
- [x] **P2-255** (passage 172) « Mon équipe » : « Prochain match » = 1er match de la saison (« 09-12 » affiché le
  10 décembre, déjà joué, date ambiguë) et « Prochains adversaires » = 5 premiers matchs de la saison (passés). FAIT :
  `main._upcoming_fixtures` (non terminés, date ≥ aujourd'hui UTC), date « JJ/MM », « Aucun match à venir » sinon ;
  le calendrier complet reste listé. `tests/test_my_team_next_fixture_p2_255.py` (2).
- [x] **P2-256** (passage 172) Bandeau « Statistiques codées » (page du match, rapport coach, analyse approfondie,
  tactique) : « Supériorité (6c5) 1 / 1 (100 %) » (buts / tirs dans la situation) se lisait comme un taux de conversion
  à 100 % alors que le rapport complet dit « 1/≥2, % non mesuré ». FAIT : lignes « Buts / tirs · <situation> » + note
  `#codedNoticeSituationNote` (taux de supériorité = rapport complet). `tests/test_coded_notice_situation_label_p2_256.py`.
  Noté : arrondi « 66,7 % » (bandeau) vs « 67 % » (rapport complet) — cosmétique, non traité.
- [x] **P2-257** (passage 173, import Sportscode XML + JSON) Bandeau d'import de `/statistiques` : tout avis d'import
  (instant vidéo = DÉBUT de clip d'un export Sportscode, bonnet nommé deux fois, passe rattachée…) était compté et titré
  « 1 recouvrement entre fichiers à vérifier », même avec un seul fichier, et coupé à 200 caractères au milieu d'un mot.
  FAIT : `app_bridge.OVERLAP_MARK` marque les vrais recouvrements (« même instant que ») ; `summary.overlap_count` ; les
  autres avis listés en entier sous « Points à vérifier dans les fichiers » (`#importChecks`, 400 car.). Clé JSON
  `conflits` inchangée. `tests/test_import_checks_not_overlaps_p2_257.py` (2).
- [x] **P3-77** (passage 173, feuille de totaux seule) Bandeau d'import : « 0 événement retenu … 0 doublon entre
  fichiers ignoré » pour une feuille de totaux seule (lu comme un import raté) et « doublon entre fichiers » avec un seul
  fichier. FAIT : `match_stats_routes._import_counts` (compteur d'événements omis pour une feuille seule, doublons
  seulement à partir de 2 fichiers). Libellés des formulaires « CSV ou Excel » → tous les formats acceptés (XML
  Sportscode / Nacsport, JSON) ; virgule manquante dans `match_new.html`. `tests/test_import_banner_counts_p3_77.py` (3).
- [x] **P2-258** (passage 173, Chromium) « Importer » de la page de codage avec une feuille de totaux par joueuse :
  alerte « 0 événement importé » alors que la feuille était enregistrée et le codage intact ; confirmation « Remplacer
  les N événements » sans dire qu'une feuille ne touche pas au codage ; JSON d'un import mixte sans nombre de joueuses.
  FAIT : alerte « Feuille de totaux : N joueuses enregistrées (codage action par action inchangé) », précision dans la
  confirmation, clé `feuille_joueuses` aussi pour un import mixte. `tests/test_coding_box_import_alert_p2_258.py` (2,
  dont 1 Chromium ; NB : Playwright n'expose pas le contenu d'un fichier dans une requête interceptée → remis par le test).
- [x] **P2-259** (passage 173, Chromium) « Mon équipe » ignorait les matchs analysés par l'utilisateur (codés, importés,
  vidéo) : ni liste, ni lien depuis les prochains adversaires. FAIT : onglet « Matchs analysés » (10 derniers : score codé
  comme « Vos matchs », actions codées / feuille de totaux → `/statistiques`, « Ouvrir → »), liste « Contre les prochains
  adversaires » et mention « N match(es) analysé(s) contre cette équipe » sur la carte (pas de lien imbriqué).
  `main._same_club` (sans casse / accents / ponctuation ; inclusion seulement ≥ 4 lettres et mot entier).
  `tests/test_my_team_analysed_matches_p2_259.py` (3).
- [x] **P2-260** (passage 173) Fiche de repérage d'une équipe (`/scouting/{id}`, `evidence_coverage_routes`) : aucun lien
  vers les matchs que l'utilisateur a analysés contre elle. FAIT : section « Vos matchs analysés avec cette équipe »
  (`#analysedAgainst`, matchs de l'utilisateur seulement, → statistiques / ouvrir), `services/club_names.same_club`
  (déplacé de `main`, partagé avec « Mon équipe »). `tests/test_my_team_analysed_matches_p2_259.py::…p2_260`.
- [x] **P2-261** (passage 174) Feuille de totaux par joueuse seule (aucun codage) : « Comparatif des équipes » tout en
  « – ». FAIT : `box_score.comparison_html` (buts, tirs, exclusions… par équipe = somme des lignes lues, libellés complets ;
  réussite au tir seulement si toutes les lignes de l'équipe ont buts ET tirs ; équipe sans colonne = « – ») inséré après
  la légende par `match_stats_routes._box_only_comparison` UNIQUEMENT si la source du rapport n'a aucune action (jamais
  mélangé avec un codage). `tests/test_box_only_team_comparison_p2_261.py` (4 tests).
- [x] **P2-267** (passage 175, suite de P2-266) Un codage arrêté avant la fin (période réglementaire sans aucune action)
  comptait dans le bilan de l'équipe comme un résultat. FAIT : `coded_stats_notice` expose `missing_periods` (du
  `coding_summary`), repris par `main._coded_scores` ; `_team_record` met ces matchs à part (`partial`, « hors bilan ») et
  la ligne du match dit « partiel : périodes 2, 3, 4 non codées ». Données du test P2-266 complétées sur 4 périodes
  (assertion aussi stricte) + cas partiel.
- [x] **P2-266** (passage 175) Fiche équipe (`/teams/{id}`) : aucun match analysé ni bilan. FAIT : section
  `#teamMatches` (30 derniers matchs de l'équipe : score codé comme « Vos matchs », actions codées / feuille → lien
  `/statistiques`) + bilan `main._team_record` (V / N / D, buts pour – contre) sur les seuls matchs aux deux scores
  connus et où l'équipe est reconnue d'un côté du codage (`same_club`) ; autres matchs dits « non comptés ».
  `tests/test_team_matches_record_p2_266.py` (2). Lacune : un codage où il manque une période réglementaire compte quand
  même (le score codé ne porte pas `missing_periods`) — piste : exposer `missing_periods` dans `coded_stats_notice`.
- [x] **P2-265** (passage 175) Fiche équipe (`/teams/{id}`) : une équipe créée depuis des fichiers de stats avait un
  effectif vide alors que ses bonnets / noms sont lus dans ses matchs codés (et la fiche joueuse P2-264 a besoin de
  l'effectif). FAIT : `player_coded_stats.team_coded_roster` (joueuses du côté de l'équipe dans `computed_stats`, absentes
  de l'effectif par bonnet ou nom) ; section `#codedRoster` « Joueuses à ajouter à l'effectif » : un formulaire par
  joueuse (bonnet caché, nom pré-rempli modifiable, autres noms lus signalés), ajout seulement sur confirmation.
  `tests/test_team_coded_roster_p2_265.py`.
- [x] **P2-264** (passage 175) Fiche joueuse de l'effectif (`/players/{id}`, `main.player_detail`) : seuls les événements
  vérifiés de l'appli étaient lus — une joueuse dont tous les matchs sont codés ou importés (fichiers de stats) n'avait
  aucune statistique. FAIT : `services/player_coded_stats.player_coded_history` (matchs de l'équipe avec codage, 20 max)
  réutilise `computed_stats` + `stats_export.players_csv` (mêmes règles « non mesuré » que le tableur joueuses) ;
  section « Match par match » (`#codedHistory`) : buts, tirs, passes déc., exclusions, interceptions, pertes, contres,
  arrêts, minutes, « – » si non mesuré, total « (k / n matchs mesurés) » ; rapprochement par le bonnet de l'effectif (dit
  sur la page ; sans bonnet : nom lu unique), nom lu différent signalé « à vérifier » ; côté B si le codage nomme l'équipe
  en B. `tests/test_player_coded_history_p2_264.py` (2). Limite : un bonnet qui change d'un match à l'autre n'est pas suivi.
- [x] **P3-79** (passage 175) Carte d'un match de la bibliothèque (`/analysis-library`) : étiquette « SPARSE · 0 % »
  (valeur interne anglaise) sans dire que cette couverture ne compte que les preuves vidéo vérifiées — un match codé
  semblait n'avoir aucune donnée. FAIT : « Preuves vidéo : Insuffisante · 0 % » (libellés de `measurement_report.LABELS`)
  + infobulle « statistiques codées ou importées non comptées ». `tests/test_library_video_coverage_label_p3_79.py`.
- [x] **P3-78** (passage 174) Bandeau « Statistiques codées » (page du match…) : efficacité 2/3 = « 66,7 % » alors que le
  rapport complet dit « 67 % ». FAIT : `templates/_coded_stats_notice.html` affiche `pct(…, 0)` (entier, moitié vers le
  haut comme `report.r0`) ; la valeur JSON (`coded_stats_payload`) garde sa décimale. `tests/test_coded_notice_pct_rounding_p3_78.py`.
- [x] **P1-317** (passage 174) Bibliothèque d'analyse (`/analysis-library`, `premium_product_routes.premium_analysis_library`,
  `templates/premium_analysis_library.html`) : sans événement vérifié, « Ballons touchés 0 », « Buts / tirs 0 / 0 »…
  même pour un match codé à 3 buts (non mesuré présenté comme zéro). FAIT : indicateurs affichés seulement si événements
  vérifiés ou lignes joueuses (`row.measured`), sinon « non mesurés (« – », pas 0) » ; résumé « Statistiques codées /
  importées » (actions, feuille, score) + lien `/statistiques`. `tests/test_library_unmeasured_kpis_p1_317.py`.
- [x] **P2-263** (passage 174) Espace de travail du match (`/match-analysis/{id}`, `rapid_analysis_routes`) et séance
  vidéo (`/analysis/video-session-elite`, `video_session_routes`) d'un match codé / importé : seulement « 0 événements
  enregistrés » et, en séance vidéo, « Ballons touchés 0 », « Tirs / buts 0 / 0 ». FAIT : bandeau
  `_coded_stats_notice.html` (avec lien `/statistiques`) sur les deux pages ; indicateurs de séance affichés seulement s'il
  y a des lignes joueuses, sinon « non mesurés (« – », pas 0) ». `tests/test_workspace_session_coded_p2_263.py`.
- [x] **P2-262** (passage 174) « Mon historique d'analyses » (`/analysis-history`, `extensions.analysis_history_page`) :
  « 0 événement codé » pour un match codé ou importé depuis des fichiers de stats (seule la table `Event` — événements
  tagués dans l'appli — était comptée), aucun lien vers `/statistiques`, et « lancez l'analyse vidéo » pour un match sans
  vidéo. FAIT : actions codées / feuille de totaux / score codé (ou « buts de la feuille ») via `main._coded_counts` /
  `_coded_scores` (mêmes règles que « Vos matchs »), libellé « événement tagué » (= traduction JS FR existante), bouton
  « Statistiques », message « Match sans vidéo ». `tests/test_history_coded_matches_p2_262.py`. Assertion de
  `test_rating_labels.py::test_historique_des_analyses_en_francais_p2_165` mise à jour (« 1 événement tagué » + absence de
  « événement codé », même force) : l'ancien libellé était justement le défaut corrigé.
- [x] **P3-73** (passage 171) Catégorie affichée « Women » (valeur enregistrée) sur la page résultat, la page de capture
  d'onglet (« Match ciblé ») et le rapport portable. FAIT : `rating_labels.category_label` → « Féminin ».
  `tests/test_category_label_fr_p3_73.py` (1).
- [x] **P3-74 — faux positif** (passage 171) « Fond de la barre latérale qui s'arrête à ~720 px » : `.sidebar` est en
  `position:fixed` (hauteur de l'écran) ; seule la capture Playwright PLEINE PAGE la coupe. Rien à faire (pour les passages
  suivants : ne pas juger un élément fixe sur une capture `full_page=True`).
- [x] **P3-75** (passage 171) Page de capture d'onglet : « Portée: auto. » → « Portée : automatique. » (libellés français
  des 4 portées, même vocabulaire que `match_new.html`). `capture_turbo_routes_v7._SCOPE_LABELS`. Assertion de
  `test_capture_scope_finite_and_escape_p1_289.py` remplacée par le libellé français (aussi stricte) ;
  `tests/test_category_label_fr_p3_73.py::test_capture_scope_label_in_french_p3_75`.
- [x] **Vérifié passage 165, rien à faire** : bloc « Analyse automatique des actions — l'administrateur doit connecter le moteur » affiché pour un lien seul (lacune du passage 164) : JUSTE, le moteur Gemini lit aussi les liens YouTube publics (`tracking3d_routes._gemini_segment` → `analyze_youtube_segment`).
- [x] **P3-68** (passage 164, rapport statistique) Contrôle de cohérence P2-80 : « tir « jeu_place » dans une possession « superiorite » » (codes internes). FAIT : `analytics/consistency._situation_fr` → « tir « Jeu placé (6c6) » dans une possession « Supériorité (6c5) » ». `tests/test_analytics_consistency.py::test_shot_situation_contradicting_its_possession_is_flagged` (assertion sur le code remplacée par l'assertion sur les deux libellés). Vérifié : les messages de rejet à l'import citent volontairement la valeur saisie (brute).
- [x] **P2-228** (passage 164, fichiers de stats) Colonne « Receveuse » / « Receveur » / « Receiver » / « Pass receiver » d'un export de passes : listée « non lue » → passes reçues et réseau de passes perdus (« Aucune liaison mesurée » alors que le fichier les donnait). FAIT : `analytics/app_bridge.RECEIVER_HEADERS` (synonymes de joueur2) ; `_file_rows` ne garde la receveuse que sur les lignes « passe » (jamais prise pour une passeuse décisive sur un tir) ; avec une colonne passeuse en plus, les DEUX sont lues (passeuse = joueur2 des tirs, receveuse = joueur2 des passes ; deux valeurs différentes sur une passe = ligne rejetée, jamais tranché). `tests/test_receiver_column_p2_228.py` (3).
- [x] **P1-321** (passage 161, suite de P1-320) Tir/but codé sans tireuse dans une source (feuille par équipe) et avec tireuse dans l'autre : deux tirs (score doublé). FAIT : pour le type `tir`, la joueuse est aussi une colonne complémentaire (`_merge_rows`, `fields`). Garde-fou d'ordre : si le fichier en cours a PLUSIEURS lignes au même instant / équipe / type (tir puis rebond), aucune n'est fusionnée (`crowded`), quel que soit l'ordre des fichiers — s'applique aussi à P1-319. Autres types (pertes, fautes…) : la joueuse reste dans l'identité. Test P1-140 (arrêt de gardienne dans un autre fichier, deux tirs possibles) inchangé et vert. `tests/test_merge_complementary_columns_p1_320.py` (+1).
- [x] **P1-320** (passage 161, plusieurs fichiers de stats / « Ajouter au codage ») Généralise P1-319 : la même action dans deux sources dont les colonnes se COMPLÈTENT (feuille de match avec la passeuse, export vidéo avec x/y et instant ; gardienne d'un seul côté) était gardée deux fois — but compté deux fois (2 – 0 au lieu de 1 – 0), seulement signalée « détails différents ». FAIT : `analytics/app_bridge._merge_rows` (`COMPLEMENTARY` = video_s, x, y, joueur2, gardienne, note) : une seule candidate d'une AUTRE source, aucune valeur contradictoire → ligne gardée complétée, comptée comme doublon entre fichiers. Inchangé : valeur différente d'un côté à l'autre (deux lignes + « à vérifier »), plusieurs candidates (jamais de choix au hasard), deux lignes d'un même fichier. Joueur et situation restent dans l'identité de l'action (prudence). `tests/test_merge_complementary_columns_p1_320.py` (4).
- [x] **P2-221** (passage 160, lien YouTube unique) La durée d'un lien YouTube UNIQUE n'est jamais relevée (`notePartDuration` de « Coder le match » et `_note_part_duration` de la capture ne servent qu'aux matchs en plusieurs liens) : conséquences — P1-318 signale toujours les instants codés sur le lien après import d'un fichier (même s'il s'agit de la même vidéo), P1-225 ne retire jamais un instant au-delà de la fin d'un lien unique. Piste : relever la durée du lecteur pour un lien unique (ligne `MatchYoutubeParts` à 1 partie ou champ dédié), vérifier que `_youtube_parts`/`video_link_prefix`/`_part_count` gardent le comportement « lien unique » (len ≤ 1). Critère : lien unique ouvert dans « Coder le match » → `_video_duration` connu ; fichier importé de même durée → aucun avis P1-318. FAIT passage 161 : `match_stats_routes.youtube_part_duration` accepte la partie 1 d'un lien UNIQUE (crée une liste d'une seule partie, état déjà possible via le formulaire des liens) et refuse 409 dès qu'une vidéo est importée ; `match_coding.html::notePartDuration` relève aussi la durée en lien unique. Tous les consommateurs gardent le comportement « lien unique » (len ≤ 1 vérifié : `_part_count`, `_part_offsets`, `video_link_prefix`, blocs « parties » des pages). Effets : P1-225 retire l'instant au-delà de la fin du lien ; P1-318 ne signale plus un fichier importé de même durée. Suite (même passage) : la page de capture d'un lien unique envoie aussi la durée entière lue par le lecteur (`capture_turbo_routes_v16._patch_duration_field`, `_note_single_link_duration` : notée seulement si inconnue, jamais écrasée). `tests/test_single_youtube_duration_p2_221.py` (6, dont 1 Chromium).
- [x] **P1-319** (passage 160, plusieurs fichiers de stats / « Ajouter au codage ») La même action dans deux sources, l'une SANS instant vidéo et l'autre avec (cas typique : codage importé sans instants puis le même fichier réimporté avec instants en « Ajouter », ou feuille de match + export vidéo), était gardée DEUX fois — la clé de doublon comprend video_s : but compté deux fois (score 2 – 0 au lieu de 1 – 0), seulement signalé « détails différents ». FAIT : `analytics/app_bridge._merge_rows` (`video_index`, sources différentes uniquement) garde une seule ligne, complétée par l'instant ; comptée comme doublon entre fichiers. Inchangé : instants différents des deux côtés (deux lignes + « à vérifier »), deux lignes d'un même fichier. `tests/test_merge_video_completion_p1_319.py` (4).
- [x] **P1-318** (passage 160, lien YouTube + fichier vidéo importé + fichier de stats) Match codé sur le lecteur YouTube (ou fichier de codage importé avec instants du lien), puis « Ajouter la vidéo du match » (`/video/attach`) : les instants vidéo des actions codées AVANT l'import se rapportent au lien YouTube, mais étaient présentés comme ceux du fichier importé (liens « Revoir », 3D des tirs du suivi vidéo appariée à des images du fichier) sans avertissement — le fichier peut commencer ailleurs (avant-match, coupures, parties de longueurs différentes). FAIT : table `MatchCodingTimebase` (clés des actions avec video_s au moment de l'import + durée totale des liens si toutes relevées), `services/coding_timebase.py` (`record_on_attach` appelé par `premium_ingest_routes.attach_match_video`, `flagged_keys`, `strip_flagged`, `notice_text`), `match_stats_routes.youtube_timebase_keys` : avis « N actions codées sur le lien YouTube… à vérifier » sur la page résultat (`#youtubeTimebaseNotice`), « Coder le match », bandeau du rapport statistique et README de l'export ; ces instants sont retirés du codage passé au suivi vidéo (3D des tirs) ; jamais recalés ni devinés. L'avis disparaît quand ces actions ne sont plus dans le codage (resynchronisation / réimport). Exception : durées de tous les liens relevées et fichier importé de même durée (± 1 s) = même vidéo, rien signalé. Limite : un lien unique sans durée relevée est toujours signalé (prudence). `tests/test_youtube_timebase_after_attach_p1_318.py` (4).
- [x] **P1-317** (passage 159, lien YouTube en plusieurs parties + fichier de stats) Match en 3 liens YouTube dont les durées des parties précédentes ne sont pas encore relevées (cas normal juste après la création) : un fichier de codage avec une colonne « partie » perdait TOUTES les lignes des parties 2, 3 (« partie 2 inconnue : le match a 1 partie vidéo calée »), buts compris, alors qu'elles sont datées par période / chrono — score 1 – 0 au lieu de 2 – 2. Désormais (même règle que P1-225) : une partie qui EXISTE mais n'est pas calée garde l'événement, retire seulement son instant vidéo (jamais deviné) et le signale « à vérifier » (`instants_video_retires`, message groupé par fichier : lignes, parties, comment caler puis réimporter en « Remplacer le codage »). Une partie au-delà du nombre de parties du match reste rejetée. `analytics/app_bridge._apply_part_offset` (param. `part_count`), `_merge_rows`, `merge_csv_files(part_count=)`, `match_stats_routes._part_count` (liens YouTube seulement ; vidéo importée : manifeste complet, inchangé) ; alerte d'import de la page « Coder le match » affiche aussi l'instant retiré. Test existant `test_several_youtube_links_for_one_match` mis à jour vers le nouveau comportement (assertion aussi stricte : 2 événements, aucun rejet, instant de la partie 2 vide, avis « lien vidéo retiré ») — décision documentée : rejeter un but daté faute de calage vidéo faussait le score. `tests/test_youtube_uncalibrated_part_p1_317.py` (5).
- [x] **P1-316** (passage 158, fichier(s) de stats) Match créé depuis une feuille de totaux par joueuse SEULE (feuille officielle : équipe, bonnet, buts, tirs…) : le rapport statistique disait « Aucun codage statistique ni événement vérifié… toutes les statistiques ci-dessous sont non mesurées… importez un fichier de stats » alors que la feuille (buts 5 – 3) était affichée en fin de rapport ; page résultat « Pas encore de codage… en important un fichier de stats » juste au-dessus de la feuille ; pages rapport coach / intelligence / tactique / match et `report.json` muettes. `match_stats_routes._box_only_banner` (bandeau : joueuses, buts = somme des lignes, sections chronologiques « – » et pourquoi), `templates/analysis_result_clean_v2.html` (`id="boxOnlyNote"`), `services/coded_stats_notice._box_only_notice` + `_coded_stats_notice.html` (bandeau « Feuille de totaux importée (N joueuses) · buts … »), `coded_stats_json` (source feuille) ; README de l'export (« repose sur la feuille de totaux importée seule », plus « sur les événements vérifiés » quand il n'y en a aucun). feuille d'une seule équipe : « buts Granville 5 – ? Rivales » (équipe absente = inconnu, jamais 0). `tests/test_box_sheet_only_banner_p1_316.py` (5).
- [x] **P1-315** (passage 158, fichier(s) de stats) Export CSV par joueuse d'une feuille dont la colonne « situation » n'est remplie sur aucun tir (feuille de buteuses, tirs sans situation) : `buts_superiorite`, `buts_contre_attaque`, `buts_penalty`… écrits « 0 » alors que la situation n'est pas codée (le tableau HTML ne liste que les situations codées ; l'export équipes laisse « Buts en supériorité / contre-attaque » vides). `analytics/events.py` (`situations_tirs_codees`), `analytics/stats_export.py::players_csv` : colonnes hors jeu placé vides ; vrais zéros gardés dès qu'une situation est codée sur un tir. `tests/test_export_player_situations_uncoded_p1_315.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P1-314** (passage 157) Tirs codés avec situation mais AUCUNE exclusion ni possession 6c5 / « exclusion_obtenue » : les occasions de surnombre ne sont pas relevées, pourtant « Nice — supériorité 0/0 · – », « infériorité défendue 0/0 » et « Sup. 0/0 » par période étaient affirmés (l'adversaire, avec un but « superiorite », affichait « 1/≥1 »). `analytics/advanced.py::man_up_opportunities_unknown` (+ plancher par période, famille « Partiel » avec « Exclusions ou possessions 6c5 (aucune codée…) » ; correctif au passage : `sup_floor_brutality` vrai à tort sur liste vide), `analytics/events.py` (`occasions_surnombre_inconnues`, `mu_floor` / `md_floor`), `analytics/report.py::sup_cell` → « 0/– · occasions non mesurées (exclusions non codées) » ; export CSV : plancher nul = cellule vide (pas « ≥0 »). `tests/test_analytics_man_up_unknown_p1_314.py` (4 tests, les 3 premiers tous échouent sans le correctif).
- [x] **P1-313** (passage 157) Codage partiel sans aucun tir (passes seules) : colonne « Passes déc. » du tableau individuel à « 0 » pour chaque passeuse (aucun but connu à attribuer) et qualité des données « Tirs localisés 0/0 », « Tirs avec tireuse identifiée 0/0 » (aussi contres / interceptions / entrées / duels seuls). `analytics/events.py` : `passes_dec_mesurees` exige au moins un tir codé quand seules des passes sont codées ; `analytics/report.py::ratio_or_none` → « – (aucun tir codé) ». `tests/test_analytics_passes_only_p1_313.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-312** (passage 156) Codage de possessions sans aucun tir : section « Possessions et transitions » affichait « buts encaissés juste après une perte 0/1 » et « tirs / possession 0,00 », plus un tableau « Moment du tir dans la possession » rempli de 0. `analytics/report.py` : « –/1 », « – (tirs non codés) » (aussi « – » quand l'équipe adverse n'a aucune action codée), tableau du moment du tir absent sans tir codé. `tests/test_analytics_no_shots_saves_p1_310.py` (P1-312 : 2 tests).
- [x] **P1-311** (passage 156, fichier(s) de stats / match sans codage) Rapport statistique sans AUCUN tir codé (feuille de fautes seule, ou match YouTube / vidéo non encore codé) : section « Tirs » affichait « Équipe — 0/0 (–) » et un demi-bassin vide par équipe ; section supériorité « alors qu'au moins un but suit une exclusion » (faux : aucun but codé) et deux tableaux de situations vides ; liste des exclusions « But adverse ≤ 20 s : non » (inconnu). FAIT (`analytics/report.py`) : message unique « Aucun tir codé… non mesurés » (`id="tirsNonCodes"`), message supériorité dédié, tableaux de situation remplacés par « Aucun tir codé », « – » dans la colonne but adverse (aussi quand l'équipe adverse n'a aucune action codée) ; points clés « buts en supériorité non mesurés (aucun tir codé) ». `tests/test_analytics_no_shots_saves_p1_310.py` (P1-311 : 4 tests).
- [x] **P1-310** (passage 156) Même cas : « Dynamique par période » affichait « Arrêts 0/0 » par période alors que tirs, buts et % de la même ligne étaient « – » (P1-244 n'avait pas couvert `saves_t`). `saves_t` exige maintenant au moins un tir codé. Trouvé par un parcours réel TestClient d'un match YouTube capturé (capture navigateur simulée par une vraie vidéo VP9 ffmpeg) qui suit tous les liens. `tests/test_analytics_no_shots_saves_p1_310.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P1-309** (passage 153, fichier vidéo) Encadré « Résultats automatiques partiels » de la page résultat : « N lectures du score » comptait TOUTES les lectures OCR du bandeau, y compris le texte illisible ou un chrono sans score (vidéo synthétique sans tableau : « 6 lectures du score » alors qu'aucun score n'avait été reconnu — les lectures listées étaient « ane », « ee 7:00:08 »). `services/analysis_diagnostics` ajoute `score_readings` (lectures où un score 0–40 a été reconnu, `_valid_score_rows`) ; `templates/analysis_scoreboard_evidence.html` affiche « 0 lecture du score (sur 6 lectures OCR du bandeau ; les autres n'ont pas donné de score lisible) », compte simple inchangé quand toutes les lectures donnent un score, diagnostics enregistrés sans le champ = ancien compte. Rapport coach (`/report`, qualité des données) : « OUI lecture du tableau d'affichage » (= moteur OCR disponible, même sans aucun score lu) remplacé par « N lecture(s) du score au tableau d'affichage » (`services/reporting._score_readings`). `tests/test_score_readings_count_p1_309.py` (4).
- [x] **P1-308** (passage 153, fichier(s) de stats) Match créé depuis des fichiers de stats (ou codé sur `/codage`) : la page du match (`/matches/{id}`), le rapport coach (`/report`), l'analyse approfondie (`/intelligence`) et l'analyse tactique (`/tactics`) lisent seulement les événements tagués de l'appli et affichaient « 0 événement tagué », « Score tagué —–— », « Données insuffisantes » sans dire que 56 actions importées existaient ; `/vision` parlait d'une « Source tierce » alors qu'il n'y a aucune vidéo, `/autonomy` proposait « Lancer l'analyse automatique » (refus 400 garanti). FAIT : `services/coded_stats_notice.py` + `templates/_coded_stats_notice.html` (bandeau : nombre d'actions codées, score codé via `analysis_result_clean_v2._stats_summary` — mêmes règles que la page résultat, inconnu = « ? » —, liens rapport statistique complet / codage) inclus dans les 4 pages ; vision : « Aucune vidéo pour ce match » + lien vers l'ajout de vidéo (`/analysis/result#attachMatchVideo`) ; interpréteur : bouton seulement avec une vidéo importée, sinon explication (lien seul / aucune vidéo). Rien n'est recopié dans les événements tagués. Repéré par un parcours réel (TestClient) qui suit tous les liens d'un match importé. `tests/test_coded_stats_notice_p1_308.py` (3, échouent sans le correctif).
- [x] **P1-294** (passage 142) Import multi-fichiers de parties enregistrées par un navigateur / un écran (WebM de MediaRecorder, sans durée ni index) : `ffprobe_video` renvoyait `ok=False, duration=0` → `video_parts.concat_parts` refusait TOUT l'import (« Partie 1 illisible : aucune piste vidéo décodable », faux). Parties réparées en place (`video_duration.ensure_known_duration`, copie de flux sans réencodage) avant lecture des métadonnées (couvre l'ajout en fin ; l'insertion d'une partie oubliée `insert_parts` réparée aussi). Fichier unique : même réparation dans `video_action_routes._convert_stored_video` (le suivi vidéo lisait −9·10¹⁵ s → « Plage d'analyse invalide ») ; `tracking_routes._video_info` : durée jamais négative (`plausible_duration`). `tests/test_webm_parts_without_duration_p1_294.py` (3 tests ; l'assemblage échoue sans le correctif).
- [x] **P1-293** (passage 140) Import de timeline XML (Sportscode / Nacsport, `analytics/timeline_xml._seconds`) : début « inf » / « 1e999 » / « Infinity » d'une action accepté par `float()` → `video_s=inf` → l'action ENTIÈRE (un but) rejetée pour « video_s illisible » (score faux), alors que « nan » gardait l'action sans instant ; un segment de période « Q1 » de fin infinie datait toutes les actions suivantes en période 1. Instant non fini = instant illisible (action gardée sans instant vidéo ; segment sans fin = pas un segment de période). `tests/test_analytics_timeline_nonfinite_p1_293.py` (2 tests, échouent sans le correctif).
- [x] **P1-292** (passage 139) Suivi vidéo calibré — distances et sprints par piste (`analytics/spatial.track_physics`, rapport + `pistes.csv` de l'export) : le lissage (moyenne glissante sur 5 points) était appliqué AVANT le rejet des vitesses impossibles ; un changement d'identité de piste (saut de 6 m en un pas, 6 à 12 m/s) était étalé sur 5 pas « plausibles » → 6 m comptés en distance, un faux sprint, 0 rejet. Coupure de la piste aux sauts impossibles mesurés sur les positions BRUTES (`> MAX_SPEED·dt + 1 m` de marge de bruit) et aux trous > 1 s, lissage par segment, un sprint ne traverse plus une coupure ; pas coupés comptés en « points rejetés ». `tests/test_analytics_track_jump_p1_292.py` (5 tests : saut à 0,5 s et 1 s échouent sans le correctif ; bruit de détection gaussien 0,25 m non coupé ; nage régulière inchangée).
- [x] **P1-291** (passage 137) Routes de capture `POST …/browser-capture/session` et `/finish` (`capture_turbo_routes_v16`, chaîne v4…v15) : champs `float = Form` « inf » / « Infinity » / « nan » acceptés par Pydantic et propagés (état JSON de session avec `Infinity`, réponse JSON refusée = 500 ; `client_read_percent` « nan » → lecture « 100 % » car `min(100, nan)` vaut 100). `v16._finite_form` à l'entrée des deux routes (non fini = défaut ; lecture inconnue = 0 %, jamais 100 %). Lacune du passage 135 refermée sans aplatir la chaîne. `tests/test_capture_nonfinite_form_p1_291.py` (2 tests).
- [x] **P1-296** FAIT passage 144 (côté navigateur) : `capture_turbo_routes_v7` — `embeddedPlayersStalled()` repère un lecteur dont `getCurrentTime()` n'avance plus depuis 1,2 s pendant l'enregistrement (hors état 3, hors fin de segment, après 3 s de démarrage) → `enterStallPause` : enregistrement + autres lecteurs en pause, chronologie gelée, le lecteur figé continue (la publicité se termine) ; reprise dès que son temps avance (`checkStallResume`, toutes les 0,5 s), après l'avoir replacé à l'instant attendu (instant figé + délai de détection : ~1,2 s de contenu sautées plutôt qu'un décalage permanent) ; au-delà de 90 s, reprise forcée avec message « à vérifier ». Hors du plafond de 6 pauses qualité (v8). Tests : `tests/test_youtube_player_stall_p1_296.py` (JS extrait et exécuté sous Node, lecteurs et horloge simulés : gel de 30 s → écart final < 0,3 s, témoin sans correctif > 25 s ; mosaïque 4 segments ; lecture normale sans pause ; reprise forcée) + `tests/test_youtube_player_stall_page_p1_296.py` (page servie v16 : garde présente, scripts JS valides — CI). ÉTAPE 2 (même passage) : détection généralisée par DÉRIVE — repère par lecteur pris en pleine lecture (base = temps lu − temps actif × vitesse) ; écart > 1,2 s, ou durée de vidéo plus courte que celle du match (publicité qui remplace la vidéo ET son temps), déclenche la pause ; reprise quand le lecteur a rejoint l'instant attendu. Couvre aussi les micro-coupures sans « buffering » qui s'accumulaient (0,4 s / 5 s → 7 s de dérive en 90 s ; bornée à < 1,7 s désormais) et les lecteurs en retard au redémarrage après une pause qualité. Tests ajoutés : publicité à temps propre (écart final < 0,3 s ; témoin > 20 s), micro-coupures (témoin > 5 s). ÉTAPE 3 (même passage) : instant attendu ABSOLU = `segmentStarts[i]` + temps actif × vitesse (même formule que le serveur `capture_turbo_routes_v5._source_second_for_pane`, qui reçoit les mêmes `source_start_second` / `source_duration_seconds` du navigateur) au lieu d'un repère relatif → corrige aussi le retard de démarrage (`playPlayers` rappelé à 1,3 s re-cherche le début alors que le temps actif court depuis `recorder.start` : ~1,3–2 s de décalage permanent sur TOUS les instants avant ce correctif) et la publicité d'avant-match (durée de la vidéo < fin de la portée `sourceDuration` = autre vidéo). Lecteur jamais reparti après 90 s : reprise forcée, contrôle abandonné pour ce segment (pas de boucle), message « à vérifier ». Tests : retard de démarrage 1,8 s (écart final < 0,3 s ; témoin > 1,5 s), publicité d'avant-match 20 s (< 0,3 s ; témoin > 15 s). RESTE (non vérifiable sans YouTube) : comportement réel de l'API pendant une publicité ; envoi des `player_seconds` réels au serveur non fait (devenu secondaire). Texte d'origine :  **YouTube — instants décalés si le lecteur intégré se fige sans « mise en mémoire tampon »** (publicité insérée, image figée, onglet en arrière-plan). L'instant source de chaque image capturée est calculé `start + wall_second × vitesse` (`capture_turbo_routes_v5._source_second_for_pane`, `wall_second` = horloge du navigateur moins les pauses qualité). La pause automatique (`embeddedQualityPoor`, `capture_turbo_routes_v7`) ne se déclenche que sur l'état 3 (buffering) ou la qualité « small » : un lecteur figé en état 1 / −1 laisse l'enregistrement tourner, tout ce qui suit est décalé de la durée du gel. Piste : envoyer avec chaque image et chaque morceau les `getCurrentTime()` réels des lecteurs (`player_seconds`, JSON), les préférer côté serveur quand ils sont finis et dans le segment ; détecter côté client un `currentTime` qui n'avance pas > 1,5 s pendant la lecture et traiter comme une pause qualité. Non fait : impossible de vérifier le comportement réel du lecteur YouTube (publicités) depuis la session de l'agent (pas d'accès YouTube) ; à tester avec Playwright + lecteur simulé au minimum.
- [x] **P1-295** (passage 143) **Justesse multi-fichiers** — même fichier vidéo sélectionné deux fois (« Q1.mp4 » et « Q1 (1).mp4 » d'un dossier Téléchargements, copie dans un autre dossier) : les deux copies étaient assemblées, la durée du match et chaque action (buts, tirs, temps de jeu) doublées, sans aucun avertissement. `services/video_parts.duplicate_parts` (taille puis SHA-256 seulement à taille égale) + `duplicate_message` ; refus 400 nommant les fichiers et nettoyage des parties enregistrées à l'import (`premium_ingest_routes._store_uploads` : création de match ET import sur un match existant), à l'ajout / insertion de parties (comparées à la vidéo déjà importée ET, via l'empreinte taille + SHA-256 désormais gardée pour chaque partie dans le manifeste par `concat_parts` — calculée avant toute réparation —, à chaque partie déjà assemblée : `duplicate_of_manifest` ; anciens manifestes sans empreinte = pas de comparaison) et au logiciel local (`start_local`). `tests/test_duplicate_video_parts_p1_295.py` (6 tests : détection pure locale ; route `POST /matches` → CI). Regroupement d'analyses locales (`group_existing`) : vidéos des analyses comparées. Fixtures de tests existants qui simulaient deux quart-temps avec LE MÊME fichier (`test_local_match_report` ×2, `test_tracking3d_upload_convert_p2_197`, `test_natural_order_p2_204`) passées à des contenus distincts — assertions inchangées (sinon elles auraient testé le refus de doublon au lieu de leur objet). Suivi 3D multi-fichiers (`tracking3d_routes._new_match_from_uploads`) : fichiers reçus comparés AVANT tout enregistrement (`duplicate_streams`, position de lecture remise au début) ; tests de route → CI.
- [x] **P1-290** (passage 137) **Sécurité** — page de capture par lien (`capture_turbo_routes_v5.turbo_browser_capture_page`, base de la chaîne v6…v16) : `scope_mode` de l'adresse recopié tel quel dans le HTML (« Portée: … ») et dans le script (`json.dumps` n'échappe pas `</script>`) → injection de script par lien piégé envoyé au propriétaire du match (CSP `'unsafe-inline'`) ; noms d'équipe / adversaire non échappés dans le même encadré. Mode limité à auto/single/manual/multiple (sinon auto), noms passés par `html.escape`. `tests/test_capture_scope_finite_and_escape_p1_289.py` (2 tests dédiés, échouent sans le correctif).
- [x] **P1-289** (passage 137) Portée « inf » / « 1e999 » (adresse `scope_start`/`scope_end`, ou champ float du formulaire manuel `analysis_input_routes_v3._scope_query`) → `requestedScopeStart=inf` dans le script de la page de capture = identifiant JS inconnu, tout le script de capture planté (même en mode auto : la regex de v6 ne remplace que des nombres). `capture_turbo_routes_v5._finite_scope_second` (non fini/illisible = défaut) + `_scope_query` (non fini = 0, vidéo entière). Même fichier de tests (2 tests).
- [x] **P1-288** (passage 136) Import Excel (`analytics/xlsx_import._check_time`) : case au format heure « inf » / 1e400 dans la colonne minutes d'une feuille de totaux → OverflowError (erreur 500 de l'import) ; 1e300 dans la colonne chrono → chrono « 00:00 » inventé (fraction de jour perdue). Valeur non finie ou ≥ 1e6 jours : texte brut gardé, refusé par la validation (« min … doit être un nombre ≥ 0 », « chrono invalide »). `tests/test_analytics_xlsx_nonfinite_time_p1_288.py` (3, 2 échouent sans le correctif).
- [x] **P1-287** (passage 135) Calibration du suivi vidéo (`services/tracking_setup.validate_calibration`) : plage `debut_s` / `fin_s` « inf » / « nan » (chaîne ou littéral JSON Infinity / NaN) acceptée (début infini = aucune image, NaN = comparaisons toujours fausses) → « Plage d'analyse invalide ». `tests/test_tracking_range_nonfinite_p1_287.py` (7).
- [x] **P1-286** (passage 135) Feuille de totaux : une case « inf » / « 1e999 » / « nan » était acceptée par `float()` → OverflowError (erreur 500 de l'import) ou minutes infinies ; refusée comme toute case illisible (`math.isfinite`, ligne signalée). Trouvé par fuzz de `box_score.parse_files` (20 000 feuilles aléatoires ; `merge_csv_files` et `generate_report` fuzzés aussi, sans plantage). `tests/test_analytics_box_nonfinite_p1_286.py` (8 cas, 5 échouent sans le correctif).
- [x] **P1-285** (passage 135) Feuille de totaux : la ligne « Total » était ignorée sans contrôle ; une ligne de joueuse rejetée (case illisible) ou absente rendait les totaux recalculés plus faibles que ceux de la feuille, sans le dire. `box_score.parse_files(..., total_checks=, names=)` compare, par fichier et par équipe identifiée (colonne equipe ou titre de bloc ; « Total » dans la colonne equipe = pas de contrôle), chaque valeur entière de la ligne Total (buts/tirs combinés compris) à la somme des lignes lues → « f.csv — Lille : buts 5 sur la ligne Total, 4 dans les lignes lues … — à vérifier » ; rien n'est corrigé. `coding_import` : paragraphe `#boxTotalChecks` du bandeau d'import, clé JSON `ecarts_ligne_total`. `tests/test_analytics_box_total_row_p1_285.py` (3) + `test_match_stats.py::test_box_score_total_row_gap_is_reported`.
- [x] **P1-284** (passage 134) Tir codé « inferiorite » (l'équipe attaque à 5 contre 6) : il atteste une supériorité
  ADVERSE (exclusion de l'équipe), mais « supériorité 0/0 » (adversaire) et « infériorité défendue 0/0 » restaient
  affichés à côté de « Infériorité (5c6) 1/1 ». Ces tirs (groupés comme P1-283) relèvent maintenant les occasions de
  supériorité adverses (total, par période, couverture) ; contrôle 4b : « N supériorités attestées par des tirs de X
  codés « inferiorite » ». Test : `tests/test_analytics_shorthanded_shots_p1_284.py`.
- [x] **P1-283** (passage 134) Même lacune que P1-282 pour la supériorité : un tir raté / arrêté codé « superiorite »
  sans exclusion adverse codée laissait « supériorité 0/0 » (et « infériorité défendue 0/0 » adverse) à côté de
  « Supériorité (6c5) 0/1 », sans alerte. `advanced.situation_attempts` (généralise `counter_attack_shots`) relève les
  occasions (total, par période `_powerplay`, couverture) → « 0/≥1 · % non mesuré (exclusions non codées) » ; contrôle
  de cohérence 4b : « N attaques en supériorité (tirs codés « superiorite », g buts) pour M supériorités codées »
  (rebond dans la même supériorité compté une fois ; fenêtre brutalité respectée). Test :
  `tests/test_analytics_powerplay_missed_shots_p1_283.py`.
- [x] **P1-282** (passage 134) Tir raté / arrêté / contré codé « contre_attaque » (possessions codées, situation
  saisie sur le tir seulement) : le nombre de contre-attaques n'était relevé que par les BUTS en contre-attaque →
  « Contre-attaques 0 » et « contre-attaques converties 0/0 » à côté du tir. `analytics/advanced.py::counter_attack_shots`
  (un tir = une attaque ; rebond même période ≤ 20 s sans action adverse entre-temps = même attaque) sert de plancher
  dans `events.compute` et `advanced.transitions`. Test : `tests/test_analytics_counter_attack_missed_shots_p1_282.py`.
- [x] **P1-281** (passage 134) Ligne temps mort dont la colonne « joueur » porte un libellé (« temps_mort », « coach ») :
  l'alerte de cohérence « joueuses identifiées à la fois par numéro et par nom » se déclenchait à tort (un temps mort
  n'est pas une joueuse). `analytics/consistency.py` ignore les lignes `temps_mort`. Test :
  `tests/test_analytics_timeout_player_label_p1_281.py` (un vrai mélange numéro / nom reste signalé).
- [x] **P1-280** (passage 133) Fautes ordinaires codées pour une seule équipe (cas réel : import d'un fichier par équipe,
  seul celui de Nice note les fautes) : l'autre équipe affichait « Fautes ordinaires 0 » (tableau Défense) et « 0 » pour
  chaque joueuse (colonne Fautes, `statistiques_joueuses.csv`) — zéro impossible au water-polo (faute sifflée sur presque
  chaque possession). `events.compute` pose `S['fautes_inconnues']` ; `player_stat_measured` (types ('faute',)) et
  `report.build` : « – » / vide + phrase d'explication sous le tableau Défense. Autres types (interceptions…) : règle
  P1-103 inchangée (zéro plausible). `tests/test_analytics_fouls_one_team_p1_280.py` (4 tests, 3 échouent sans le correctif ; pas de phrase en double
  quand toute l'équipe est non codée, P1-245).
- [x] **P1-279** (passage 132) Import d'exports XML (Sportscode, Nacsport) et JSON : une ligne rejetée à la validation était citée « Q1.xml, ligne 2 : chrono invalide », numéro de ligne du CSV INTERMÉDIAIRE (actions XML triées par début vidéo, en-tête compté) — introuvable dans la timeline ou le fichier JSON. Le rejet cite maintenant aussi l'action d'origine : « ligne 2 (action n° 5, début 0 s) » / « ligne 3 (action n° 2) », même numérotation que les rejets des convertisseurs (« action n° N »). `timeline_to_csv` / `json_to_csv` (param. `refs`), `app_bridge._file_rows` (param. `refs`, seulement sans préambule), regroupement `group_rejections` compatible. CSV inchangé. Trouvé par essai exploratoire. `tests/test_analytics_import_action_refs_p1_279.py` (3 tests, échouent sans le correctif).
- [x] **P1-278** (passage 131) Contrôle de cohérence 4j-bis (`consistency.checks`) : un temps mort demandé par l'équipe qui vient de récupérer le ballon (tir adverse arrêté / hors cadre, perte adverse, interception ou relance de l'équipe du temps mort depuis la dernière possession adverse, ou possession adverse « perte / tir_rate / fin_30s » commencée ≥ 30 s de chrono avant) était signalé « équipe qui n'a pas le ballon » alors que sa possession n'était simplement pas encore codée. Temps mort pendant la possession adverse (avant le tir), possession sans issue ou « exclusion_obtenue » : toujours signalé. Trouvé par essai exploratoire. `tests/test_analytics_timeout_after_turnover_p1_278.py` (4 tests, 3 échouent sans le correctif).
- [x] **P1-277** (passage 130) Contrôle de cohérence 3 (`consistency.checks`) : un penalty converti après une possession terminée par « penalty_obtenu » (issue documentée) déclenchait « 2 tirs « but » mais 1 possession terminée par un but — une ligne manque d'un côté » à tort (le but du penalty n'a pas à clore une possession « but »). Désormais jusqu'à min(penalties convertis, possessions « penalty_obtenu ») buts de tir sans possession « but » sont cohérents ; un but de jeu sans possession, ou un penalty sans possession « penalty_obtenu », reste signalé. Trouvé par essai exploratoire. `tests/test_analytics_penalty_possession_goals_p1_277.py` (4 tests, 1 échoue sans le correctif).
- [x] **P1-276** (passage 129) Feuille de buteuses d'une équipe : 2 buts seuls (aucun tir manqué) face à un codage adverse avec ≥ 3 tirs manqués par but (ex. 8) = buts seuls codés (`events._goals_only_team`, `GOALS_ONLY_OPP_MISSES_PER_GOAL`) — avant, « 2/2 (100 %) » et « 0 % d'arrêts » de la gardienne adverse affirmés ; seuil ≥ 3 buts inchangé, extrait de 1–2 buts sans codage adverse dense lu tel quel. Points clés (unité de zone) et comparaison aux feuilles de totaux (`box_score`) alignés. `tests/test_analytics_goals_only_two_goals_p1_276.py` (2 tests, 1 échoue sans le correctif).
- [x] **P1-275** (passage 128) Contrôles de cohérence (4h, `analytics/consistency.py`) : après une brutalité (fautive en jeu d'après les entrées/sorties), une entrée qui porte l'effectif de l'équipe à 7 avant 4 min de jeu effectif (−2 s de tolérance, y compris sur la période suivante) est signalée — l'équipe joue à 6 pendant 4 min (World Aquatics) ; changement sortie+entrée au même instant, exclusion ordinaire et fautive jamais entrée : rien. Lacune du passage 125. `tests/test_analytics_brutality_early_sub_p1_275.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-274** (passage 127) Contrôles de cohérence (4e bis, `analytics/consistency.py`) : un sprint codé après d'autres actions de jeu de la même période (chrono plus grand de plus de 3 s ; temps morts, entrées / sorties ignorés) est signalé — le sprint ouvre la période, souvent une contre-attaque codée « sprint ». Signalé, jamais corrigé. `tests/test_analytics_sprint_after_play_p1_274.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-273** (passage 126) Même cas que P1-272 dans les contrôles de cohérence (4b) : « P2 : 2 buts en supériorité
  pour 1 supériorité codée — exclusions probablement non codées » affiché pour 2 buts dans les 4 min d'une brutalité
  adverse. La période dont l'excédent tient dans ces fenêtres n'est plus signalée (`analytics/consistency.py`, réutilise
  `advanced.floor_from_brutality`) ; but hors fenêtre ou exclusion simple : toujours signalé. 2 tests ajoutés au fichier
  de P1-272 (1 échoue sans le correctif).
- [x] **P1-272** (passage 126) Plusieurs buts en supériorité pendant les 4 min d'UNE brutalité adverse : occasions
  relevées au nombre de buts (plancher P1-259, inchangé : attaques ratées de ces 4 min non codées, % non mesuré) mais la
  raison affichée était fausse — « exclusions non codées » / « exclusions non toutes codées » / couverture « Toutes les
  exclusions adverses ». Nouveau `advanced.floor_from_brutality` (excédent de chaque période relevée contenu dans les
  fenêtres de 4 min des brutalités, fenêtre sur la période suivante comprise, aucune possession 6c5 codée dans la période)
  → champs `sup/inf_occasions_plancher_brutalite` de `events.compute`, tuiles « 2/≥2 · % non mesuré (brutalité : 4 min de
  surnombre) », points clés, couverture « Possessions 6c5 des 4 min… ». Exports CSV inchangés (« ≥2 »).
  `tests/test_analytics_brutality_powerplay_floor_p1_272.py` (4 tests, échouent sans le correctif).
- [x] **P1-271** (passage 125) Inverse de P1-270 (contrôle 4b4) : tir saisi « jeu placé » dans les 4 min de jeu qui
  suivent une brutalité adverse, sans exclusion de l'équipe qui tire dans les 20 s précédentes, n'était signalé que
  dans les 20 s et seulement sans but entre-temps (or un but ne met pas fin à l'infériorité d'une brutalité) → message
  dédié « brutalité adverse … supériorité probable ». `analytics/consistency.py`,
  `tests/test_analytics_brutality_man_down_p1_270.py` (2 tests, 1 échoue sans le correctif).
- [x] **P1-270** (passage 125) Brutalité = infériorité de 4 min de jeu effectif (remplaçante après 4 min, règle
  World Aquatics WP 21.13 ; un but n'y met pas fin) — lacune du passage 114 : les contrôles 4b2 / 4b3 (tir « en
  supériorité » / « en infériorité » sans exclusion dans les 20 s) et la couverture des possessions 6c5 / 5c6
  (`_excl_covers`) signalaient à tort les tirs 1 à 4 min après une brutalité, y compris sur la période suivante.
  `analytics/consistency.py` (`BRUTALITY_MAN_DOWN_S`, `_excl_window`), `tests/test_analytics_brutality_man_down_p1_270.py`
  (4 tests, 3 échouent sans le correctif). Non changé (documenté) : « Après exclusion » (premier but dans les 20 s) et le
  compte d'occasions (une brutalité = 1 occasion ; 2 buts en supériorité pendant les 4 min → occasions « plancher »,
  % de supériorité non mesuré — prudent, pas faux).
- [x] **P1-269** (passage 124) Temps morts en prolongation non contrôlés (lacune du passage 123) : plus d'1 temps mort
  par équipe sur l'ensemble des prolongations (périodes 5-8 ; séance de tirs au but non comptée) est signalé — ferme
  (« N sur le match, au-delà de tout règlement connu ») si le total dépasse 2 + 1, sinon prudent (« sauf règlement
  reportant les temps morts non utilisés »). `analytics/consistency.py` (`MAX_TIMEOUTS_EXTRA`),
  `tests/test_analytics_overtime_timeouts_p1_269.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-268** (passage 123) Prolongations 3-4 (périodes 7-8) = but en or (NCAA et anciennes règles FINA) : codées
  alors que le score après la 2e prolongation n'est pas à égalité, ou actions codées après le but en or : rien ne le
  signalait. Contrôle 4f ter de `consistency.checks` (signalé, jamais corrigé).
  `tests/test_analytics_golden_goal_p1_268.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-267** (passage 123) Prolongation p codée (ex. période 7) alors que les prolongations précédentes (5, 6) n'ont
  aucun événement : rien ne le signalait (fichier de prolongation oublié ou « 7 » écrit pour « 5 »). Contrôle 4f bis de
  `consistency.checks` : « Prolongation 3 codée mais Prol. 1, Prol. 2 sans aucun événement codé » ; jamais renuméroté.
  `tests/test_analytics_overtime_gap_p1_267.py` (2 tests, 1 échoue sans le correctif).
- [x] **P1-266** (passage 123) Séance de tirs au but codée AVANT la fin du match (situation tirs_au_but en période 4
  avec un chrono > 0, ou dans une période suivie d'autres actions) : rien ne le signalait. `consistency.shootout_checks`
  ajoute un contrôle « N tirs de séance codés avant le dernier événement du match (période p) » ; lignes jamais
  déplacées, toujours hors score. `tests/test_analytics_shootout_before_end_p1_266.py` (3 tests, 1 échoue sans le correctif).
- [x] **P1-265** (passage 122) Import : chronos tous entiers ≤ durée de période en minutes (« 7 », « 5 », « 2 ») =
  probablement des minutes ; lus comme des secondes restantes (format documenté), tous les événements tombaient dans
  les 8 dernières secondes de leur période (frise, temps forts, possessions faussés) sans rien dire.
  `app_bridge._integer_minutes_hint` (≥ 3 lignes, ≥ 2 valeurs distinctes, seuil = `period_s` / 60) : avertissement
  « à vérifier » dans les recouvrements de l'import, JAMAIS de conversion d'office.
  `tests/test_analytics_integer_minutes_hint_p1_265.py` (3 tests).
- [x] **P1-264** (passage 122) Période 9 = numéro interne de la séance de tirs au but : « 9,0:00,A,5,tir,but » sans la
  situation tirs_au_but devenait un but de « Prol. 5 » AJOUTÉ au score du match. `events.py` : ligne de période 9 hors
  séance rejetée (« periode 9 réservée à la séance de tirs au but : écrire TAB… ») ; `app_bridge._file_rows` : « 9 » +
  situation tirs_au_but sans chrono acceptée (chrono 0:00, comme « TAB »), au lieu de « chrono invalide ». Le codage web
  associe déjà toujours 9 à tirs_au_but. 2 tests ajoutés à `tests/test_analytics_period_upper_bound_p1_263.py`.
- [x] **P1-263** (passage 122) Import / codage : une période hors limites (« 99 », « 10 » : faute de frappe, colonne mal
  reconnue) était acceptée ; le rapport créait alors les prolongations 1 à 95 (94 colonnes « non codée », frise, « meilleure
  période : Prol. 95 »). `analytics/events.py` : `MAX_PERIOD = 9` (4 périodes, prolongations 5–8, 9 = tirs au but), ligne
  rejetée et listée « periode 99 hors limites ». Trouvé par un fuzz d'import (2 000 lots de CSV aléatoires : aucun plantage).
  `tests/test_analytics_period_upper_bound_p1_263.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-262** (passage 121) Couverture des 12 familles : « Supériorité, infériorité, transitions ● Mesuré » affiché
  au-dessus de « 2/≥2 · % non mesuré » (occasions plancher P1-259). `advanced.coverage` : plancher détecté pour l'une
  des équipes (`occasions_floored`, mêmes listes que `events.compute`) -> « Partiel », prérequis « Toutes les exclusions
  adverses… ». Test `test_analytics_powerplay_floor_p1_259.py::test_coverage_marks_floor_partial_p1_262` (échoue sans).
- [x] **P1-261** (passage 121) Exports CSV `teams_csv` / `periods_csv` : occasions de supériorité / infériorité
  relevées au nombre de buts (plancher P1-259 / P1-260) écrites « ≥2 » (texte, fichier UTF-8 avec BOM) au lieu de « 2 »
  présenté comme un compte exact ; `stats_export._cell` + `FLOOR_FLAGS`. Test
  `tests/test_analytics_powerplay_floor_p1_259.py::test_csv_exports_mark_floor_p1_261` (échoue sans le correctif).
- [x] **P1-260** (passage 120) Même plancher par période (`advanced._powerplay`, colonne « Sup. » de « Dynamique par
  période ») : `sup_occasions_plancher` par période, cellule « 2/≥2 ». Test ajouté dans
  `tests/test_analytics_powerplay_floor_p1_259.py::test_period_table_marks_floor_p1_260`. L'export CSV par période garde
  le nombre (plancher) sans marque — lacune mineure.
- [x] **P1-259** (passage 120) Plancher « occasions de supériorité ≥ buts » (P1-127) : 2 buts en supériorité pour 1
  exclusion codée -> « 2/2 · 100 % » (et « 0 % » d'infériorité défendue) affirmés alors que le dénominateur relevé est
  un plancher. `advanced.occasions_floored` ; `sup_pct` / `inf_pct_defendu` = None + `sup_occasions_plancher` /
  `inf_occasions_plancher` ; rapport « 2/≥2 · % non mesuré (exclusions non codées) », constat « 2 supériorités sur au
  moins 2 ». Tests mis à jour sans perte d'intention : `test_analytics_powerplay` (occasions ≥ buts toujours vérifié,
  % attendu None au lieu de 100/0), `test_analytics_situations_not_coded` (« 1/≥1 » au lieu de « 1/1 », toujours
  « mesuré » et pas « – »). `tests/test_analytics_powerplay_floor_p1_259.py` (2 tests, 1 échoue sans le correctif + garde).
- [x] **P1-258** (passage 120) Séance de tirs au but codée avec ses seuls buts : « Tirs au but : 3/3 – 2/2 » (séance
  parfaite impossible : la perdante d'une séance conclue manque toujours au moins un tir). `events.shootout_summary`
  ajoute `tirs_mesures` {A, B} (aucun tir manqué dans la séance -> deux équipes inconnues ; perdante sans tir manqué ->
  perdante inconnue) ; arrêts de gardienne de séance `None` si les tirs adverses sont inconnus ; rapport « 3/– » + note.
  Clé à part (pas dans `so['A']`) pour ne pas changer les dictionnaires comparés par les tests existants.
  `tests/test_analytics_shootout_goals_only_p1_258.py` (4 tests, 3 échouent sans le correctif + garde).
- [x] **P1-257** (passage 119) « Après temps mort » (`report.after_timeouts_html`) : équipe codée avec ses seuls buts
  (P1-243 match / P1-251 équipe, ≥ GOALS_ONLY_TEAM_MIN tirs codés) -> « suivi d'un tir : n » sous-comptait (tirs manqués
  non codés) ; seule la suite en but est donnée, « suite en tir non mesurée ». `test_analytics_report_plural_p3_19` :
  données complétées d'un tir manqué (le test vérifie les pluriels ; son assertion « suivi d'un tir » est inchangée).
  `tests/test_analytics_after_timeouts_goals_only_p1_257.py` (2 tests, 1 échoue sans le correctif + garde).
- [x] **P1-256** (passage 119) « Moment du tir dans la possession » (`report.shot_timing_html`) et constat « prend n/m
  tirs … après 20 s » (`report.insights`) : avec buts seuls codés (match, P1-243, ou équipe, P1-251) chaque tranche
  affichait « 1/1 (100 %) » et le verdict « tirs forcés / pas de signe » comparait des réussites inventées. Tranches
  « n/– » + note, constat retiré pour cette équipe. `test_analytics_shot_timing.py::test_report_shows_table` : l'ancien
  cas (un seul tir codé, « but ») vérifie désormais « 1/– » ; le « 1/1 (100 %) » reste vérifié avec un tir manqué
  adverse codé. `tests/test_analytics_shot_timing_goals_only_p1_256.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-255** (passage 118) Tableaux d'équipe « par zone » (section tirs) et « par situation » (section situations) :
  buts seuls codés (match P1-243 ou une équipe P1-251) -> « 3/3 · 100 % » affiché sous une note qui disait seulement
  que les pourcentages « ne portent que sur les buts ». Corrigé : « n/– » et « – » ; notes `butsSeulsCodes` /
  `butsSeulsCodesEquipe` mises à jour. `test_analytics_team_tables_goals_only_p1_255.py` (2 tests, échouent sans le
  correctif).
- [x] **P1-254** (passage 118) Tableaux « Tirs par joueuse et par situation » et « par zone » : avec buts seuls codés
  (match P1-243 ou une équipe P1-251) ils affichaient « 3/3 » et « cadrés 3/3 (100 %) ». Corrigé : « 3/– », cadrés
  « – », note « n/– : seuls les buts sont codés pour cette équipe ». Paragraphe `butsSeulsCodesEquipe` complété (zones /
  situations de l'équipe ne portent que sur ses buts). `test_analytics_player_shots_goals_only_p1_254.py` (2 tests,
  échouent sans le correctif).
- [x] **P1-253** (passage 118) Points clés et section tirs avec buts seuls codés (match ou une équipe) : « Finition de
  B : +1,4 but par rapport à la réussite des deux équipes… » calculé sur une référence de zones faussée (100 % là où
  l'adversaire n'a que des buts ; écart toujours 0 au niveau match), « choix de tir » et « 20 % des tirs pris de +8 m »
  pour des buts, « zone la plus utilisée (3 tirs) ». Corrigé (`report.insights`, `report.choice`) : équipe aux buts
  seuls -> ni finition ni choix de tir ; l'autre -> choix de tir sans écart à la référence (« non mesuré ») ; zone
  comptée en « buts » (≥ `GOALS_ONLY_TEAM_MIN`, sinon « tir » : test P3-18 inchangé).
  `test_analytics_finishing_goals_only_p1_253.py` (2 tests, 1 échoue sans le correctif).
- [x] **P1-252** (passage 118) Feuille de totaux comparée à un codage de buts seuls (`box_score.compare_with_coding`) :
  « 5 tirs sur la feuille, 2 dans le codage » et « 6 arrêts sur la feuille, 0 dans le codage » pour chaque joueuse,
  écarts inventés par le codage partiel. Corrigé : équipe sans tir manqué codé et au moins `GOALS_ONLY_TEAM_MIN` tirs
  -> ses tirs (par joueuse et total d'équipe P2-59) et les arrêts de la gardienne adverse ne sont pas comparés ; buts
  toujours comparés ; 1–2 buts seuls restent comparés (test historique `test_missing_goals_column_…` inchangé).
  `test_analytics_box_score_goals_only_p1_252.py` (4 tests, 3 échouent sans le correctif).
- [x] **P1-251** (passage 118) Feuille de buteuses d'UNE équipe importée à côté d'un codage complet de l'autre :
  P1-243 ne jouait qu'au niveau du match (un seul tir manqué n'importe où = tout « mesuré ») -> « 4/4 (100 %) » pour
  l'équipe sans tirs manqués et « 0 % d'arrêts » pour la gardienne adverse. Corrigé : `events._goals_only_team`
  (≥ `GOALS_ONLY_TEAM_MIN` = 3 buts, aucun tir manqué, l'adversaire en a) -> `S['tirs_manques_mesures_equipe']` et
  `events.shots_measured(S, T)` ; rapport (comparatif, dynamique par période, en-tête des tirs + paragraphe
  `butsSeulsCodesEquipe`, défense, par gardienne / par zone, joueuses), exports CSV (équipes, périodes, joueuses,
  gardiennes), couverture des 12 familles (« Partiel ») et résumé du codage (tirs « ? »). Seuil 3 : 2/2 dans un codage
  complet reste plausible (test P1-243 conservé). `test_analytics_goals_only_team_p1_251.py` (6 tests).
- [x] **P1-250** (passage 117) Couverture des 12 familles (`advanced.coverage`, rapport complet et résumé de la page
  résultat) : « Buts et score ● Mesuré » au-dessus d'un score « 5 – ? » (codage d'une seule équipe) et « Gardiennes,
  arrêts ● Mesuré » pour une feuille de buteuses. Corrigé : une seule équipe codée -> familles d'actions « Partiel »
  (pour compléter : coder l'équipe adverse) ; seuls des buts -> tirs « Partiel », arrêts « Non mesuré » (ou « Partiel »
  avec relances). Test : `test_analytics_coverage_partial_p1_250.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-249** (passage 117) Résumé du codage (page résultat, rapport portable) pour une feuille de buteuses (seuls
  des tirs « but ») : « (5 / 3 tirs) » affirmait autant de tirs que de buts. Corrigé : nombre de tirs inconnu (« ? »,
  `shots_known`) comme dans le rapport (P1-243), score gardé. Test ajouté à
  `test_analytics_coding_summary_partial_p1_246.py`.
- [x] **P1-248** (passage 117) Colonne « score » d'un export (`app_bridge.score_column_conflicts`) contrôlée contre un
  codage partiel : codage d'une seule équipe -> chaque ligne « 5-3 » en écart (buts adverses non codés) ; aucun tir
  codé -> chaque ligne en écart. Corrigé : seule la part de l'équipe codée est contrôlée (message « équipe B non
  codée », score codé « n-? ») ; aucun contrôle sans tir codé. Test : `test_analytics_score_column_partial_p1_248.py`
  (3 tests, échouent sans le correctif).
- [x] **P1-247** (passage 117) Feuille de totaux comparée à un codage partiel (`box_score.compare_with_coding`) :
  avec le codage d'une seule équipe, chaque joueuse adverse sortait en écart « 3 buts sur la feuille, 0 dans le
  codage » ; avec une feuille de fautes seule (aucun tir) les buts, avec des buts seuls les exclusions. Corrigé : équipe
  sans aucune action propre non comparée sur ses actions (exclusions / penalties provoqués et arrêts, lus sur les
  actions adverses, restent comparés) ; buts / exclusions comparés seulement si ce type est codé. Test :
  `test_analytics_box_score_partial_coding_p1_247.py` (3 tests, 2 échouent sans le correctif).
- [x] **P1-246** (passage 117) Résumé du codage de la page résultat (`analysis_result_clean_v2`, en-tête « score
  codé », rapport portable) et contrôle avec le tableau relu (`match_stats_routes._scoreboard_check_html`) affichaient
  encore « 5 – 0 » pour un codage d'une seule équipe et « 0 – 0 » pour une feuille sans tir, et comparaient ce faux
  score au tableau (« écart à vérifier » trompeur). Corrigé : `app_bridge.coding_summary` applique les règles P1-244 /
  P1-245 (buts / tirs inconnus = None, `uncoded_teams`, `goals_known`, `score_known`) ; `score_check` ne conclut pas sur
  un score inconnu ; templates : « ? » + avis `#uncodedTeams` / `#goalsUnknown`. Test :
  `test_analytics_coding_summary_partial_p1_246.py` (4 tests, échouent sans le correctif).
- [x] **P1-245** (passage 116) Codage d'une seule équipe (cas courant : un staff code sa propre équipe) : l'adversaire
  sans aucune action donnait le score « 2 – 0 », « Nice jamais en tête », « temps en tête 31:00 », « supériorité 0/1 »,
  « Bilan des exclusions favorable à Nice », arrêts de la gardienne codée « 0 ». Maintenant `S['equipes_non_codees']`
  (`events.compute` : aucune action de l'équipe ET ≥ `ONE_TEAM_MIN_EVENTS` = 20 actions de l'autre — un extrait de
  quelques lignes n'est pas un codage d'une seule équipe, et les tests existants à une ligne restent valables) :
  en-tête « 2 – ? », bandeau `#equipeNonCodee`, section score remplacée (`#scoreNonCode`, buts codés listés), colonne de
  l'équipe non codée « – » dans le comparatif / la défense / « Aucune action codée » par période, et chez l'équipe codée
  les indicateurs dépendant de l'adversaire (exclusions obtenues, supériorité, infériorité, arrêts, buts encaissés)
  « – » ; points clés de surnombre / bilan des exclusions et `#apresExclusion` retirés ; exports équipes / périodes vides
  (`stats_export.OPPONENT_DEPENDENT`). Test `tests/test_analytics_one_team_coded_p1_245.py` (3 tests, échouent sans le
  correctif). Complément (même passage) : cartes de tirs et tableau par situation de l'équipe non codée remplacés par
  « Aucune action codée (non mesuré) » ; titre de la carte de tirs sans f-string imbriquée à guillemets identiques
  (syntaxe Python ≥ 3.12 seulement, introduite par P1-243).
- [x] **P1-244** (passage 116) Feuille de fautes importée seule (exclusions / penalties / temps morts, aucun tir codé) :
  le rapport affichait le score « 0 – 0 », « Buts 0 », « supériorité 0/3 · 0 % », « Buts encaissés en infériorité 0 »,
  « Exclusions adverses suivies d'un but : 0/3 » et la suite des temps morts « suivi d'un tir : 0 ». Maintenant (aucun
  type « tir » dans `types_codes`) : en-tête « – – – », section score remplacée par `#scoreNonCode`, comparatif
  « Buts (non codé) », buts / encaissés / tirs par période « – », `sup_buts_inconnus` aussi vrai sans aucun tir
  (`events.compute`, extension de P1-242) → supériorité « –/n · buts non codés », infériorité et défense « – » ; paragraphes
  `#apresExclusion` / `#apresTempsMort` et point clé « suivies d'un but » retirés. Exports déjà vides (type « tir » non
  codé). Test `tests/test_analytics_no_shots_p1_244.py` (2 tests, échouent sans le correctif).
- [x] **P1-243** (passage 116) Feuille de buteuses importée (seuls des tirs « but », aucun arrêt / hors cadre / contre /
  poteau codé) : le rapport affirmait « Réussite au tir 100 % », « Tirs cadrés 100 % », « 0 arrêt · 0 % ». Maintenant
  `S['tirs_manques_mesures']` (`events.compute`, critère global : au moins un tir non « but » dans le match) : comparatif
  « Tirs / Réussite / Tirs cadrés / Arrêts (buts seuls codés) » « – », titre de la carte de tirs « n buts », paragraphe
  `#butsSeulsCodes`, défense « Arrêts » / « % arrêts » « – », tableau par période tirs / % / arrêts « – », tableau
  joueuses Tirs / % « – » ; exports CSV (équipes, périodes, joueuses tirs / cadrés / gardienne / tirs par situation)
  vides (tag `tir_tentative` dans `stats_export`). Un seul tir manqué codé suffit à rétablir les mesures. Test
  `tests/test_analytics_goals_only_p1_243.py` (3 tests, tous échouent sans le correctif). Lacune : critère global — une
  équipe codée avec ses tirs manqués et l'autre avec ses seuls buts garde « 100 % » pour la seconde (signalable par équipe
  seulement avec un seuil, non fait : une équipe peut réellement réussir 2/2 sur une période).
- [x] **P1-242** (passage 116) Supériorité « 0/2 · 0 % » et infériorité « défendue 100 % » affirmées quand les exclusions
  sont codées mais la colonne situation jamais utilisée pour les surnombres, alors qu'un but tombe dans les 20 s d'une
  exclusion adverse (but probablement marqué à 6 contre 5). Maintenant (`events.compute` → `sup_buts_inconnus` par
  équipe, seulement si AUCUN tir / possession n'est codé « superiorite » / « inferiorite » et qu'un but hors penalty suit
  une exclusion adverse de ≤ 20 s dans la même période) : tuiles « –/2 · buts non codés » et « –/2 · buts encaissés non
  codés » (adversaire), cellule « –/n » par période, comparatif « Supériorité % (buts non codés) » « – », point clé
  « obtient n occasions … buts non mesurés », paragraphe `#butsSurnombreNonCodes` ; exports CSV (équipes, périodes,
  colonnes joueuses buts/tirs_superiorite / inferiorite) vides au lieu de 0. Sans but dans ces fenêtres, 0 reste exact
  (P1-41 inchangé : `test_coded_exclusions_make_superiority_measured` passe tel quel). Test
  `tests/test_analytics_surplus_goals_unknown_p1_242.py` (4 tests, tous échouent sans le correctif).
- [x] **P1-241** (passage 114) Cohérence 4h (entrées / sorties) alignée sur P1-239 : la remplaçante d'une joueuse exclue
  pour le reste du match (sans sortie codée) déclenchait « 8 joueuses en jeu … temps de jeu et +/- faussés » alors que
  le temps de jeu est désormais juste, et une sortie codée ensuite « sortie sans entrée préalable ». Fonction partagée
  `events.definitive_foul` (temps de jeu + cohérence). Test : `…_p1_239.py::test_substitute_after_third_foul_is_not_an_eighth_player_p1_241`.
- [x] **P1-240** (passage 114) Cohérence (`consistency.checks`) : des actions codées après une exclusion pour le reste
  du match notée « brutalité » ou « exclusion avec remplacement » (types importés P2-92 / P2-131) n'étaient signalées
  que si la joueuse atteignait 3 fautes personnelles. Signalées maintenant (« … après son exclusion pour le reste du
  match (brutalité, P1 06:00) — numéro ou équipe à vérifier »), sans doublon avec le signalement de 3e faute.
  Test : `test_analytics_definitive_exclusion_time_p1_239.py::test_actions_after_brutality_are_flagged_p1_240`.
- [x] **P1-239** (passage 114) Temps de jeu / +/- (`events.playing_time`) : une joueuse exclue pour le reste du match
  (3e faute personnelle — exclusion ou penalty concédé —, brutalité P2-92, exclusion avec remplacement P2-131) sans
  « sortie » codée gardait un temps de jeu courant jusqu'à la fin du match et un +/- comptant les buts suivants. Elle
  quitte maintenant l'eau à l'instant de cette faute ; une sortie codée plus tard est sans effet, une entrée codée
  ensuite reste lue (déjà signalée par consistency). Test : `test_analytics_definitive_exclusion_time_p1_239.py`
  (3, tous échouent sans le correctif).
- [x] **P1-238** (passage 113) Format natif (logiciel local / CLI `analytics.cli`, `events.load_events`) : « TAB » dans
  la colonne periode rejeté « periode illisible « TAB » (… TAB = tirs au but) » — message contradictoire, séance de tirs
  au but perdue. Lu maintenant comme à l'import de l'application (période interne 9, situation tirs_au_but, chrono
  facultatif, hors score) pour « TAB », « Tirs au but », « Shootout », « Shoot-out », « PSO » ; « Penalties » laissé à
  l'import (ambigu dans le format natif). Test : `test_analytics_native_tab_period_p1_238.py` (3, 2 échouent sans le correctif).
- [x] **P1-237** (passage 113) Statistiques individuelles : la colonne « Excl. prov. » (et `exclusions_provoquees` de
  l'export CSV joueuses) additionnait exclusions ET penalties provoqués → la somme des joueuses dépassait le total
  d'équipe « Exclusions obtenues » (incohérence visible dans le même rapport ; la comparaison feuille officielle /
  codage les séparait déjà, P1-78). Penalties obtenus comptés à part (`penalties_obtenus` par joueuse, colonne
  « Pen. obt. » du tableau, colonne CSV `penalties_obtenus`) ; « non mesuré » calculé par sorte de faute
  (`provocations_sans_joueuse_type`, ancien instantané : règle réunie d'avant). Fichiers : `analytics/events.py`,
  `analytics/report.py`, `analytics/stats_export.py`. Tests : `test_analytics_penalty_drawn_player_p1_237.py`
  (3, échouent sans le correctif). Trouvé en vérifiant à la main chaque chiffre d'un rapport de match fictif 8–6.
- [x] **P1-236** (passage 112) Situations écrites sans ambiguïté mais rejetées « situation inconnue » (alors que les
  mêmes mots sont lus comme drapeaux JSON) : « Extra man », « Man advantage », « Short-handed », « Penalty kill »,
  « Fast break », « Penalty shot », « 6-5 » / « 6:5 » (4–6 joueurs). Aussi lus en étiquettes JSON (« tags: [Penalty
  shot, Goal] » était rejeté). « PP » / « EV » / « MD » volontairement refusés (abréviations non standard).
  Fichier : `analytics/app_bridge.py` (SITUATION_SYNONYMS). Tests : `test_analytics_situation_words_p1_236.py` (11, 10 échouent sans le correctif).
- [x] **P1-235** (passage 112) Import CSV / Excel : colonnes drapeaux de situation (« PowerPlay », « Counter attack »,
  « Man down » : 1 / 0, oui / non, true / false) listées non lues et les buts de supériorité comptés en jeu placé.
  Lues comme en JSON (P2-142/P1-234 : même vocabulaire, mêmes refus — deux drapeaux vrais, ou drapeau contre la
  situation écrite) seulement si TOUTES leurs valeurs sont des drapeaux (« Counter » 1, 2, 3 reste non lue). Drapeau
  « penalty » sur une faute / exclusion toujours non lu et listé (P2-143). Fichier : `analytics/app_bridge.py::_file_rows`.
  Tests : `test_analytics_csv_flag_columns_p1_235.py` (3, 2 échouent sans le correctif).
- [x] **P1-234** (passage 112) Import JSON : drapeau de situation écrit 1 / 0 ou « true » / « yes » / « oui » (exports
  sans booléens JSON) : avant, listé non lu et le but de supériorité compté en JEU PLACÉ (stat fausse). Lu comme un
  booléen (mêmes refus en cas de contradiction) seulement si toute la colonne du fichier est faite de telles valeurs
  (« counter: 0, 1, 2 » n'est jamais une contre-attaque). Fichier : `analytics/json_events.py` (`_as_bool`,
  `_boolish_columns`). Tests : `test_analytics_json_flag_values_p1_234.py` (8, 7 échouent sans le correctif).
  Lacune notée : même problème en CSV (colonne « PowerPlay » 1/0 listée non lue, buts en jeu placé) → P1-235.
- [x] **P1-233** (passage 112) Import JSON : une liste de plusieurs valeurs dans une colonne SANS usage statistique
  (« location: [3, 4] », format courant des coordonnées) faisait rejeter l'action entière — un fichier dont chaque
  action porte une coordonnée était refusé en bloc. Valeurs jointes (« 3 | 4 », comme les timelines XML), colonne listée
  non lue ; dans une colonne lue (joueuse, issue, passeuse, période…) deux valeurs restent refusées. Coordonnées
  imbriquées (« position: {x, y} ») toujours listées non lues : unité / repère inconnus, jamais devinés.
  Fichier : `analytics/json_events.py` (`_stat_role`). Tests : `test_analytics_json_list_non_stat_p1_233.py` (4, 1 échoue sans le correctif).
- [x] **P1-232** (passage 112) Même colonne sous deux graphies : CSV « joueur,Joueur » (fichiers recollés) — la
  DERNIÈRE écrasait la première, même vide (bonnet perdu sans le dire) ; JSON « Player » dans un objet, « player »
  dans un autre — la 2e graphie était « non lue » (joueuse / passeuse perdues). Maintenant : 1re valeur non vide gardée,
  deux valeurs différentes = ligne / action rejetée (jamais tranché) ; graphies JSON réunies (1re du fichier). Et :
  quand TOUTES les actions d'un JSON / XML sont rejetées, leurs motifs sont gardés avant « aucune action lisible »
  (avant : perdus). Fichiers : `analytics/app_bridge.py` (`_file_rows`, `merge_csv_files`), `analytics/json_events.py`
  (`_unify_spelling`). Tests : `test_analytics_duplicate_columns_p1_232.py` (3, tous échouent sans le correctif).
- [x] **P1-231** (passage 112) Import timeline XML (Sportscode / Nacsport) : un même groupe écrit avec deux graphies
  (« Player » / « player », « Period » / « period », espace final) faisait deux colonnes ; la 2e était « non lue » et
  ses actions rejetées (« periode manquante ») ou comptées sans joueuse / issue. Les graphies sont réunies (comparaison
  `_norm_name`, 1re graphie gardée). Fichier : `analytics/timeline_xml.py`. Test :
  `test_analytics_timeline_group_case_p1_231.py` (1, échoue sans le correctif).
- [x] **P1-230** (passage 112) Import JSON : bonnet porté par un objet imbriqué perdu sans le dire —
  « player: {cap: 7} » (colonne « player cap » non reconnue), « player: [{number: 7}] » (liste d'objets ignorée,
  même pas listée non lue), « goalkeeper: {cap: 1} ». Maintenant : « player cap » = bonnet de la joueuse ; « goalkeeper
  cap/number », « goalie cap/number », « keeper cap/number » = bonnet de la gardienne (prime sur le nom, comme P1-54) ;
  une liste d'UN objet est lue comme cet objet ; plusieurs objets : jamais choisi, colonne listée non lue
  (« player [2 objets] »). Fichiers : `analytics/json_events.py::_flatten`, `analytics/app_bridge.py` (synonymes,
  `_CAP_HEADERS`). Tests : `test_analytics_json_object_list_p1_230.py` (4, tous échouent sans le correctif).
- [x] **P1-229** (passage 112) Import CSV : une ligne avec plus de valeurs que d'en-têtes (séparateur non protégé dans
  un nom : « Dupont, M. ») décale toutes les colonnes suivantes ; le surplus était ignoré sans le dire et la ligne
  comptée (issue lue dans la colonne situation…). La ligne est rejetée et listée (« N valeurs de plus que d'en-têtes …
  mettre la valeur entre guillemets »), sauf si la dernière colonne est du texte libre (note ou colonne non lue) : le
  surplus en est alors la suite (« lob, en extension »), la note est recomposée. Valeurs vides en trop (« ,, ») sans
  effet. En Excel, pas de décalage possible (cellules positionnées) : une cellule sans en-tête reste ignorée (P1-228).
  Fichier : `analytics/app_bridge.py::_file_rows`. Tests : `test_analytics_csv_surplus_p1_229.py` (5, 3 échouent sans le correctif).
- [x] **P1-228** (passage 112) Import Excel : les colonnes au-delà de la 40e étaient retirées sans le dire (une colonne
  « joueuse » ou « issue » placée après 40 colonnes d'informations était perdue). Limite portée à 100 colonnes ; un
  en-tête au-delà fait refuser la feuille avec l'explication ; une cellule de donnée isolée au-delà (sans en-tête) ne
  bloque rien. Fichier : `analytics/xlsx_import.py`. Tests : `test_analytics_xlsx_wide_p1_228.py` (3, 2 échouent sans le correctif).
- [x] **P1-227** (passage 112) Import JSON : une entrée de la liste qui n'est pas un objet (« "But du 7" », 12, [..])
  était ignorée sans le dire ; elle est listée parmi les rejets (« action n° N : n'est pas un objet … »), jamais
  interprétée. Entrées vides (null, "", []) toujours ignorées. Fichier : `analytics/json_events.py`.
  Tests : `test_analytics_json_non_object_p1_227.py` (2, 1 échoue sans le correctif).
- [x] **P1-226** (passage 111) Import avec colonne « partie » : un `video_s` relatif plus long que sa partie (durée =
  écart au décalage de la partie suivante, manifeste ou durées YouTube relevées) glissait silencieusement dans la partie
  suivante (lien « ▶ » vers une autre action, tableau lu au mauvais endroit pour une ligne datée par la vidéo). La ligne
  est rejetée avec le motif (`analytics/app_bridge._apply_part_offset`, tolérance 2 s) ; dernière partie couverte par
  P1-225. Tests : `test_analytics_part_length_p1_226.py` (2).
- [x] **P1-225** (passage 111) Import de codage : un `video_s` au-delà de la fin de la vidéo du match (mauvaise vidéo,
  partie oubliée, 1e9 s…) n'est plus gardé comme lien « ▶ » vers le vide. Durée connue sans deviner
  (`match_stats_routes._video_duration` : manifeste d'assemblage / ffprobe du fichier importé, ou liens YouTube dont TOUTES
  les durées sont relevées ; inconnue → rien n'est touché) ; `analytics/app_bridge._drop_video_beyond` retire l'instant
  (tolérance 2 s), l'événement reste compté, chaque retrait est listé à part (« Instants vidéo au-delà de la fin »,
  JSON `instants_video_retires`). Tests : `test_analytics_video_beyond_end_p1_225.py` (4),
  `test_match_stats.py::test_import_drops_video_instant_beyond_known_youtube_duration_p1_225`.
- [x] **P1-224** (passage 110) Contrôles de cohérence (`analytics/consistency.checks`) : le bonnet de la gardienne
  adverse (colonne `gardienne` d'un tir) n'était pas vérifié — « #99 » entrait au tableau des gardiennes sans signal.
  Désormais « Bonnet #99 (<équipe en défense>) utilisé N fois : les bonnets vont de 1 à 14. » Test
  `tests/test_analytics_keeper_cap_range_p1_224.py` (2, 1 échoue sans le correctif).
- [x] **P1-223** (passage 110) Possessions vidéo (`services/video_action_report.bounded_possessions`) : un début et une
  fin « pour » proposés par le modèle étaient appariés même si un début de possession ADVERSE (compté, même séquence)
  tombait entre les deux — durée moyenne, tirs et passes par possession faussés. Intervalle écarté (jamais recoupé) et
  compté dans la note. Test `tests/test_video_possession_crossed_p1_223.py` (3, 1 échoue sans le correctif ; nécessite
  SQLAlchemy → CI).
- [x] **P1-222** (passage 110) Import d'événements (`analytics/events.load_events`) : un `video_s` négatif (« -30 »,
  « -3,5 s ») était gardé ; le rapport affichait un lien « ▶ -1:30 » vers `#t=-30`. Ligne refusée et listée
  (« video_s négatif … ≥ 0 »), comme un video_s illisible ; validé après le décalage de partie. Test
  `tests/test_analytics_negative_video_s_p1_222.py` (4, 3 échouent sans le correctif).
- [x] **P1-221** (passage 109) Séquences 3D du rapport tactique (`tracking3d/tactics_viz.pick_key_sequences`) : « Système
  défensif dominant » / « formation la plus utilisée » écrits même sur quelques secondes analysées, et part dite
  « % des attaques placées » (c'est du temps). Échantillon < 30 s → « Échantillon court (N s analysées) : tendance non
  conclue » ; libellé « du temps d'attaque placée analysé ». Test `tests/test_tracking3d_key_sequences_sample_p1_221.py` (2).
- [x] **P1-220** (passage 109) Observations tactiques (`tracking3d/tactics._observations`) : « défend surtout en … » et
  « attaque majoritairement en … » s'écrivaient même sur 2 images classées (0,4 s). Durées d'échantillon notées
  (`systemes_defensifs_duree_s`, `formations_offensives_duree_s`) ; sous 30 s (`OBS_MIN_SAMPLE_S`) la phrase devient
  « … non conclu(e) » ; échantillon affiché dans le rapport tactique et la section `#tactique` (`services/tactics_link`).
  Résultats anciens sans durée : inchangés. Aussi : tir à x = 0,0 m ne prend plus le point de départ
  (`_action_tendencies`). Test : `tests/test_tracking3d_observations_sample_p1_220.py` (5, 3 échouent sans correctif).
- [x] **P1-219** (passage 108) Heures YouTube / décalage des chronologies (`tracking3d/youtube.parse_clock`, utilisé par
  `/tracking-3d/new` et `/tracking-3d/jobs/{id}/offset`) : « nan », « inf », « 1e400 » passaient (float valides) — début
  NaN accepté, décalage NaN -> aucune action appariée et temps YouTube « nan ». Refusés comme format invalide (400).
  Test `tests/test_tracking3d_parse_clock_nonfinite_p1_219.py`.
- [x] **P1-218** (passage 108) Fusion suivi vidéo + actions Gemini (`tracking3d/fusion.fuse`) : une action Gemini NON
  comptée (confiance < 0,65, doublon, contradiction) appariée à un tir du tracking en faisait un BUT compté dans les
  totaux, une action « confirmée par les deux » et un vote d'identité de bonnet. Seules les actions comptées confirment
  désormais (comme `estimate_offset`) ; les autres restent listées, non comptées. Test
  `tests/test_tracking3d_fusion_uncounted_p1_218.py` (1 échoue sans le correctif).
- [x] **P1-217** (passage 108) Section tactique du suivi vidéo (`tracking3d/tactics._observations`) : « Contre X :
  l'avant-centre est souvent doublée » s'affichait dès qu'un système Brescia / lâcher / zone compacte figurait parmi
  les deux premiers, même à 3 % à côté d'un pressing à 97 %. Maintenant : somme des parts de ces systèmes ≥ 30 % des
  attaques placées adverses analysées, et la part est citée. Test `tests/test_tracking3d_observations_p1_217.py`.
- [x] **P1-216** (passage 108) Tracking 3D, colonne « Sprints » (`tracking3d/stats.player_stats`) : chaque passage
  au-dessus de 2 m/s comptait un sprint, même pour une seule image — une vitesse oscillant autour du seuil (bruit de
  suivi) donnait des dizaines de sprints, et un sprint commencé à la première image n'était jamais compté.
  `count_sprints` : effort au-dessus de 2 m/s tenu ≥ 1 s, creux < 0,4 s (bruit, image non suivie) non coupants.
  Définition affichée sous le tableau (`tracking3d_result.html`). Test `tests/test_tracking3d_sprints_p1_216.py`.
- [x] **P1-208** (passage 97) Données d'avant P1-207 : action d'une joueuse de l'effectif stockée « neutral » toujours
  créditée sur la fiche joueuse mais écartée des stats d'équipe, de sa ligne dans l'espace d'analyse, de la tactique,
  des notes et des exports. Correctif à la LECTURE (aucune migration) : `services/event_perspective.event_perspective`
  (joueuse renseignée + camp autre que for/against → « for » ; « against » jamais réécrit ; sans joueuse, neutre reste
  neutre), utilisé par `match_statistics`, `performance_intelligence`, `tactical_engine`, `team_scoring_patterns`,
  `reporting`, `measurement_report`, `analysis_product`, `ultimate_analytics`. Test `tests/test_event_perspective_legacy_neutral.py`.
- [x] **P1-207** (passage 96) Joueuse de NOTRE effectif saisie au camp « Neutre / incertain » (`main.add_event`,
  `url_analysis_routes` événement rapide) : créditée sur sa fiche joueuse (toutes ses actions) mais écartée des stats
  d'équipe et de sa ligne dans l'espace d'analyse (`== "for"`, P1-198) → chiffres contradictoires. Choix : une joueuse
  de l'effectif est de notre camp par définition → enregistrée « Notre équipe » (sans joueuse, « neutre » reste neutre).
  Tests `tests/test_roster_player_not_opponent.py` (2 nouveaux). Données anciennes non migrées (lacune notée).
- [x] **P1-69 URGENT (passage 30)** `opentelemetry-api` 1.46.0, publié le 4 déc. 2026 vers 17 h 30 UTC, casse la télémétrie
  intégrée de fastapi 0.165.1 (`TypeError: get_logger() takes 1 positional argument…` à CHAQUE requête) : toute la CI
  rouge, et le site Render cassé au prochain déploiement. Borne `opentelemetry-api<1.46` dans `source/requirements.txt`
  (nécessité documentée : aucune autre façon de garder l'appli démarrable). À retirer quand fastapi sera compatible
  (vérifier : CI verte sans la borne).
  RETIRÉE passage 37 : CI verte sans borne (opentelemetry-api 1.46.1 + fastapi 0.165.1, 844 tests) ; seule la version
  cassée 1.46.0 reste exclue (`opentelemetry-api!=1.46.0`).


- [x] **P1-86** (passage 34) Action codée de deux façons possibles (perte : ligne « perte » ou issue de possession ;
  contre : ligne « contre » ou tir contré ; penalty : faute ou tir de penalty ; but en supériorité / contre-attaque :
  ligne de tir ou possession) : le total d'équipe prenait le plus grand des deux comptes SUR LE MATCH ENTIER, donc
  inférieur à la somme de « Dynamique par période » quand le codage changeait de façon d'une période à l'autre (ex.
  pertes 3 au total, 2 + 3 par période). Maintenant `advanced.per_period_max` : plus grand des comptes période par
  période, puis somme (toujours un minimum sûr, jamais une double comptée dans une même période). Pertes, contres,
  penalties obtenus/concédés, buts en supériorité marqués/encaissés, buts en contre-attaque (équipe + transitions).
  `tests/test_analytics_per_period_max.py`. Occasions de supériorité (possessions 6c5 OU exclusions) : choix de source
  inchangé (choix du passage 33).

- [x] **P1-87** (passage 34) Penalty codé seulement par l'issue de possession « penalty_obtenu » (ni faute
  `penalty_concede` ni tir de penalty) : « – » non codé dans le rapport, l'export et la couverture. Maintenant compté dans
  penalties obtenus / concédés (plancher par période, `per_period_max`), `penalties_mesures` et famille « Fautes,
  exclusions, penalties ». Jamais attribué à une fautive (fautes personnelles inchangées) ; l'écart reste signalé par le
  contrôle P1-47. Exclusions obtenues par la seule possession : choix P1-47 conservé (alimentent fautes perso et suites).
  `test_penalty_won_coded_on_possession_only_is_measured`.

- [x] **P1-88** (passage 34) Ratios par possession (% de pertes, buts / possession, tirs / possession) : les pertes, buts et
  tirs des périodes SANS possession codée étaient rapportés aux possessions des autres périodes (ex. 4 pertes / 2
  possessions = 200 %). Maintenant calculés sur les seules périodes où l'équipe a des possessions codées ; plus de pertes
  que de possessions dans ce périmètre = % non affiché (incohérent). Phrase de synthèse : « X % de ses possessions codées
  (n perte(s) sur m possessions) ». Clé `pertes_perimetre_possessions`. Le total « Pertes de balle » reste le match entier.

- [x] **P1-89** (passage 35) +/- : seules les joueuses présentes lors d'un but avaient un +/- ; une joueuse entrée (ligne
  « entree ») sans but pendant son temps de jeu affichait « – » (non mesuré) au lieu de +0. `events.playing_time` initialise
  le +/- de toute joueuse entrée ; jamais entrée = toujours « – ». `tests/test_analytics_opponent_shot_and_plusminus.py`.
- [x] **P1-90** (passage 35) Moment du tir : un TIR adverse codé entre le début de la possession de l'équipe et son tir
  prouve que le ballon a changé de mains (possessions intermédiaires non codées) → « non rattaché » (avant : rangé dans
  « 20 s et plus »). Tir adverse au même instant que le début de la possession (arrêt puis relance) = reste rattaché.
  NON appliqué à la suite des temps morts : `test_after_timeouts_counts_first_shot_of_requesting_team` attend
  explicitement qu'un tir adverse entre le temps mort et le tir soit ignoré. **Décision humaine** : ce test reflète-t-il
  l'intention (l'équipe qui demande le temps mort a le ballon ; un tir adverse ensuite = perte) ? L'agent ne modifie pas ce test.

- [x] **P1-91** (passage 36) « Moment du tir en 3D » : un tir codé avec instant vidéo mais SANS position était replacé
  sur la joueuse suivie la plus avancée (supposition affichée comme mesure : « Tir à X m, tireuse libre de Y m »).
  Désormais ignoré (pistes anonymes : tireuse non identifiable) ; texte de section précisant la règle.
  `tests/test_analytics_shot_context.py`.

- [x] **P1-92** (passage 36) Bloc d'équipe (largeur, profondeur, surface, étirement) : les images où 1 ou 2 joueuses
  seulement étaient suivies (largeur/surface ≈ 0) entraient dans les moyennes et les tiraient vers le bas. Désormais
  mesuré sur les seules images avec au moins 3 joueuses de champ suivies (`spatial.MIN_BLOCK`), libellé « Images
  analysées (au moins 3 joueuses…) » ; marquage et 6 m inchangés. `tests/test_analytics_spatial_block.py`.

- [x] **P1-93** (passage 36) Points clés (suivi vidéo) : « joueuses à plus de 2 m d'une adversaire : 0 % » quand aucune
  adversaire n'était suivie (`libres_2m` None remplacé par 0). Clause omise si non mesurée.
  `test_key_points_do_not_invent_zero_free_players_without_tracked_opponents`.

- [x] **P1-94** (passage 36) Suivi vidéo, `spatial.track_physics` : une piste sans aucun pas exploitable (images à plus
  d'1 s d'écart ou sauts > 3 m/s) avait vitesse moyenne / max = 0,0 → « 0.00 » dans `pistes.csv` de l'export. Désormais
  None → cellule vide (non mesuré). Note : le rapport somme les pistes ≥ 10 s, l'export toutes les pistes — les deux le
  disent dans leur libellé, laissé tel quel. `test_track_with_only_rejected_steps_has_no_speed_not_zero`.

- [x] **P1-95** (passage 37) Import Excel (`analytics/xlsx_import.py`) : une cellule sans attribut `r` (facultatif dans le
  format, omis par certains générateurs/outils de saisie) était placée en colonne A → toutes les cellules d'une ligne
  s'écrasaient, feuille entière rejetée sans raison compréhensible. Sans référence, la cellule suit désormais la
  précédente (comme Excel). `tests/test_analytics_xlsx_no_refs.py`.

- [x] **P1-96** (passage 37) Suivi vidéo : l'attribution A/B se fait par k-moyennes à 2 couleurs de bonnet, toujours, même
  quand une seule couleur est vue (peau, reflets, bonnets de teinte proche) — les « équipes » étaient alors un découpage
  arbitraire, présenté comme des mesures par équipe (seul un chiffre brut `separation_couleurs` dans la qualité).
  `services/tracking_setup.team_split_note` : séparation < 2,5 (mesuré : un nuage coupé en deux ≈ 1,3–2,3 ; deux teintes
  proches ≈ 3,8 ; synthétique ≈ 14) ou couleur minoritaire < 15 % des têtes → « Attribution des équipes du suivi NON
  FIABLE » dans la qualité (`attribution_equipes`), le message de fin du suivi et le bandeau de `/statistiques` (aussi pour
  les suivis déjà calculés). `tests/test_tracking_team_split_note.py`, `test_calibrate_track_and_report_end_to_end`.

- [x] **P1-97** (passage 37) Tracking 3D (`tracking3d/stats.player_stats`) : le but défendu restait celui du début du
  segment pour tout le segment — or le logiciel local analyse le match entier, et les équipes changent de côté à la
  mi-temps → zones et « moitié offensive » de la 2ᵉ mi-temps calculées à l'envers. Champ « Mi-temps (s de vidéo) » sur la
  page Réglages (`halftime_s`, `Config.halftime_s`), côtés inversés image par image après cet instant
  (`pipeline.halftime_swap`) ; inconnu sur un segment ≥ 20 min = dit dans `resume.json` (`cote_attaque`) et sur la page
  résultat (`#t3dSide`), jamais deviné. La section tactique utilise le même instant depuis P1-195.
  `tests/test_tracking3d_halftime.py`, `test_tracking3d_v1`. Piste : pré-remplir l'instant depuis la lecture du tableau.

- [x] **P1-98** (passage 37) Tracking 3D : « Possession Blancs 60 % » était la part du temps où une porteuse est
  identifiée, sans dire sur quelle base (ballon détecté parfois sur quelques % du segment). `stats.team_possession` ajoute
  `base_pct` (part du temps analysé avec porteuse identifiée), affichée sous le KPI (« sur 5 % du temps analysé »).
  `test_team_possession_states_its_base`.

- [x] **P1-99** (passage 37) Rapport du match local (`match_report.consolidate`, `local_match_report.html`) : vitesse max
  d'une joueuse jamais mesurée (None dans chaque quart) affichée « 0.0 m/s ». Reste None → « — ».
  `test_consolidate_keeps_unmeasured_max_speed_empty`.

- [x] **P1-100** (passage 37) Page résultat Tracking 3D : seule la source Gemini portait la mention « à vérifier » ; les
  passes/tirs/pertes/porteuse/numéros du tracking étaient présentés sans réserve (règle du README : candidats à vérifier).
  Note `#t3dTrackingCaveat` sous « Terminé ». `test_tracking3d_v1`.

- [x] **P1-101** (passage 38) Export `.zip` du suivi vidéo (`08_suivi_video/LISEZMOI_suivi.txt`) : l'avertissement
  « Attribution des équipes du suivi NON FIABLE » (P1-96) n'y figurait pas pour les suivis calculés avant P1-96 (seule la
  séparation brute). `analytics/tracking_export.summary_text` le recalcule depuis la qualité brute
  (`team_split_note`). `test_unreliable_team_split_is_written_even_for_old_tracking`.
- [x] **P1-102** (passage 38) Suivi vidéo : mi-temps ni saisie ni déductible du codage = cartes non orientées après la
  mi-temps, alors que la lecture du tableau connaît souvent les 4 périodes de la MÊME vidéo.
  `services/tracking_setup.halftime_from_periods` (exactement 4 périodes ordonnées sans chevauchement : milieu de la pause
  P2→P3 ; 2–3 fenêtres = rien, P3 non prouvée) ; `tracking_routes.load_tracking(period_bounds=…)` alimenté par
  `match_stats_routes._detected_period_bounds` (rapport + export). Source écrite dans la qualité : « pris en compte
  (mi-temps saisie / déduite du codage / déduite des périodes lues au tableau, à vérifier) ».
  `tests/test_tracking_halftime_periods.py`, `test_calibrate_track_and_report_end_to_end`.
  NON FAIT : pré-remplir la mi-temps du Tracking 3D (`tracking3d_calibrate.html`) — la vidéo de la tâche peut différer de
  celle du match et le décalage (`MatchTacticsLink.offset_s`) est vide au rattachement (« jamais deviné ») : rien de sûr
  à proposer avant que l'utilisateur saisisse le décalage.
- [x] **P1-103** (passage 39) Statistiques individuelles : une action codée pour une équipe mais JAMAIS avec la joueuse
  (interceptions sans bonnet, exclusions sans provocatrice en joueur2…) affichait « 0 » pour chaque joueuse de l'équipe
  (zéro inventé, même défaut que P1-83 pour les passes déc.). `events.compute` pose `types_sans_joueuse` /
  `types_avec_joueuse` par équipe et `provocations_sans_joueuse` ; `events.player_stat_measured` ; tableau
  « Statistiques individuelles » (`report.build`) et `stats_export.players_csv` : « – » / vide. Type codé dans le match
  mais pas pour l'équipe = 0 (l'adversaire en a, zéro probable). Ancien instantané sans les clés = comportement d'avant.
  `tests/test_analytics_player_unattributed.py`.
- [x] **P1-104** (passage 39) Même défaut pour « Passes reçues » : passes d'une équipe codées sans receveuse (joueur2)
  = 0 pour chaque joueuse. `S['receptions_sans_receveuse']`, `player_stat_measured(..., received=True)` ; rapport et
  `statistiques_joueuses.csv` : « – » / vide. `test_passes_received_unknown_when_no_receiver_is_coded`.
- [x] **P1-105** (passage 39) Passes décisives par équipe : critère P1-83 global seulement — passeuses codées pour une
  équipe = « 0 passe déc. » pour chaque joueuse de l'autre. `S['passes_dec_inconnues']` (équipe avec ≥ 1 but hors
  penalty, aucun avec passeuse, aucune passe codée) ; `player_stat_measured(..., assist=True)` ; rapport + CSV.
  `test_assists_unknown_for_team_whose_goals_never_carry_the_passer`.
- [x] **P1-106** (passage 40) Suivi vidéo : `pipeline.link_tracks` gardait une absence tolérée fixe de 0,6 s pensée pour un
  pas de 0,2 s, alors que la page Suivi échantillonne à 0,5 s : une seule image manquée (écart 1,0 s) coupait la piste →
  pistes fragmentées, distances d'équipe (pistes ≥ 10 s) sous-estimées. Tolérance = max(0,6 s ; 2 pas), pas passé par
  `run` ou déduit du plus petit écart. `test_link_tracks_tolerates_one_missed_image_at_half_second_step`.
- [x] **P1-107** (passage 40) Suivi vidéo : image clé de calibration illisible (instant hors vidéo / partie) = erreur OpenCV
  qui faisait échouer TOUT le suivi multi-fichiers (`_run_parts` n'attrape que `ValueError`). `pipeline.run` lève
  maintenant une `ValueError` explicite → partie « non mesurée » avec sa raison. `test_unreadable_calibration_image_is_a_value_error`.
- [x] **P1-108** (passage 40) Suivi vidéo : toute tête à < 1,5 m d'une ligne de but était marquée gardienne, même dans un
  coin (aile) → joueuses de champ retirées du bloc d'équipe, de la carte de chaleur et du contexte des tirs. Gardienne =
  près de la ligne de but ET à ≤ 3 m de l'axe du but (`pipeline.is_goalkeeper_position`).
  `test_goalkeeper_flag_requires_being_in_front_of_the_goal`.
- [x] **P1-109** (passage 40) 3D du tir (`shot_context`) : sans adversaire de champ suivie à l'instant du tir, l'espace valait
  99 m (« tireuse libre de 99,0 m ») et toute partenaire plus avancée devenait une « option libre » → tirs « ratés avec
  option » et espace moyen inventés. Espace = None, options non évaluées, `summary` : `tirs_sans_adversaire`, espace moyen
  sur les tirs mesurés ; rapport : « espace non mesuré / options non évaluées ».
  `test_space_and_options_unmeasured_without_tracked_field_opponent`.

- [x] **P1-110** (passage 41) Import d'un temps ÉCOULÉ au centième (`_elapsed_to_clock`) : « 1:00.03 » donnait le chrono
  restant « 6:60.0 » (découpage minutes/secondes avant l'arrondi au dixième) → ligne rejetée « secondes entre 00 et 59 ».
  Arrondi au dixième d'abord. `test_elapsed_time_with_hundredths_never_gives_sixty_seconds`.

- [x] **P1-111** (passage 41) Import Excel : un chrono tapé « 0:05 » (Excel le stocke 0 h 05 et l'affiche « 00:05 », format
  h:mm appliqué d'office) était lu 5 min restantes au lieu de 5 s (l'heuristique « 7 h 00 → 7:00 » ne jouait qu'au-delà de
  8 min). `xlsx_import._time_styles` retient si le format est affiché heures:minutes SANS secondes ; une telle cellule sans
  secondes = chrono m:ss tel qu'affiché. Formats h:mm:ss / mm:ss inchangés ; `video_s` inchangé.
  `test_hours_minutes_cell_without_seconds_is_read_as_displayed_clock`, `test_hours_minutes_seconds_cell_keeps_excel_reading`.

- [x] **P1-112** (passage 41) Tracking 3D, possession (`ball3d.compute_possession`) : lissage fixé en images (trou ≤ 2,
  possession ≥ 3) pensé pour 25-30 i/s ; à 60 i/s (`analysis_fps` = 0) la tolérance tombait à 0,03 s → possessions hachées.
  `possession_smoothing(fps)` en durée (0,07 s / 0,1 s), identique à 25 et 30 i/s. `tests/test_tracking3d_possession_smoothing.py`.
  Reste en images : fenêtre de vitesse `sp[f-1:f+3]` (médiane, sans effet de seuil notable).

- [x] **P1-113** (passage 41) Contrôle de cohérence 4b4 (inverse de 4b2) : tir saisi « jeu placé » dans les 20 s de jeu
  après une exclusion adverse (même période) sans but, sans exclusion de l'équipe qui tire, sans tir ni possession adverse
  codés entre les deux → « supériorité probable : situation à vérifier » (occasions / % de supériorité faussés sinon).
  Signalé, jamais corrigé. `test_even_strength_shot_during_opponent_exclusion_is_flagged`.
- [x] **P1-114** (passage 42) Match en plusieurs liens YouTube : les liens « Voir ce moment dans le replay source » de la
  galerie de séquences du rapport (`deep_analysis_sequences.sequence_gallery`), les signets distants
  (`materialize_deep_sequence_pack`, `analysis_product` preuves exactes, `tactical_media_routes`, `extensions`,
  `team_scoring_patterns`, `main` preuves) ouvraient la PARTIE 1 à l'instant GLOBAL (ex. 11:40 de la partie 1 au lieu de
  1:40 de la partie 2). Nouveau `services/video_moment.py` (`moment_url`, `remote_links`, parties lues via la session de
  l'objet match) + `youtube_parts.part_window` (fin bornée à la durée de la partie), même règle que `/video/at` (P2-17 :
  partie sans durée relevée = instant pris dans cette partie, rien de deviné après ; resserrer `locate` casse
  `test_video_links_open_the_right_youtube_part`, décision P2-17 conservée). Instant hors des parties calées = aucun lien
  plutôt qu'un mauvais. `tests/test_youtube_parts_window.py` ;
  test d'inspection `test_tactical_study_pack_v125` : nom de fonction `timestamped_video_url` → `moment_url(match` (même
  exigence : branche distante = signet, jamais de fichier).
- [x] **P1-115** (passage 42) Galerie de séquences du rapport : TOUT événement du match d'un type intéressant était carte
  `verified` → « Événement confirmé », quelle que soit sa confiance. Désormais même règle que
  `event_evidence.verified_events` : seul CONFIRMED/VERIFIED est confirmé ; une autre confiance = « Candidat · … », séquence
  à vérifier (`deep_analysis_sequences._event_target`). `test_unconfirmed_match_event_is_not_shown_as_confirmed`.
- [x] **P1-116** (passage 43) « Workspace détaillé » (`/match-analysis/{id}`, lié depuis la bibliothèque) :
  `services/match_statistics.build_match_statistics` avait sa propre porte (CONFIRMED/HIGH/VERIFIED/OFFICIAL ou
  `source=manual`) et **retombait sur TOUS les événements** quand aucun n'était confirmé → candidats automatiques comptés
  comme buts/tirs. Désormais `event_evidence.verified_events` (même porte que le rapport principal) ; compteur
  « candidats non confirmés exclus des calculs ». Et la note joueuse sans action vérifiée affichait le 50.0 de
  compatibilité de `calculate_player_rating` (tri compris) → « — ». `tests/test_match_statistics_gate.py`,
  `test_workspace_never_shows_the_compatibility_rating_50_for_unrated_players`.
- [x] **P1-117** (passage 43) OCR du bandeau (`services/scoreboard_ocr.parse_scoreboard_text`) : en dernière minute,
  « 0:45.3 » laissait le dixième « 3 » et « 45.3 » (sans minutes) laissait « 3 » parmi les nombres → lu comme score domicile
  (« Q4 45.3 7 6 » = 3-7) → fausses variations de score / candidats de but. Chrono à dixièmes reconnu (partie entière à 2
  chiffres pour ne pas confondre avec un score « 7.6 ») et retiré des scores. Limite connue : le chrono des 30 s (possession)
  affiché dans le même rectangle reste ambigu selon la mise en page. `tests/test_scoreboard_tenths_clock.py`.
- [x] **P1-119** (passage 44) Médias de preuve : `build_exact_evidence_pack` produisait clips/images/signets titrés
  « événement confirmé » pour TOUT `match.events` (porte `verified_events` ajoutée ; les candidats gardent leur boucle
  « Candidat · ») ; `POST /matches/{id}/evidence/auto` (main.py) titre « Candidat à vérifier — … » un événement non
  confirmé. `test_exact_evidence_pack_never_titles_a_candidate_event_as_confirmed`,
  `test_auto_study_pack_labels_unconfirmed_events_as_candidates`.
- [x] **P1-118** (passage 43) Habitudes de marque (`services/team_scoring_patterns._side_events`, rapport + séance vidéo +
  ZIP) : comptait TOUS les événements du match, sans la porte `verified_events`. Aligné (aujourd'hui les `Event` créés
  sont CONFIRMED, mais tout import futur moins sûr serait compté). `tests/test_team_scoring_patterns_gate.py`.

- [x] **P1-1** `/statistiques` sans codage force `categorie="femmes"` même pour une équipe masculine,
  et le codage par défaut aussi → bassin/zones faux. Dériver de `match.team.category`.
- [x] **P1-2** (sécurité OK : les 3 fonctions vérifient extension, content-type, taille, fichier vide ; la
  suppression des doublons masqués est déplacée en P3-3) Deux implémentations d'upload (`premium_ingest_routes._save_upload`,
  `analysis_input_routes_v2._save_upload`, `main.save_video_upload`) : la premium ne vérifie pas le
  `content_type`. Unifier sur une seule fonction validée.
- [x] **P1-4b** Liens YouTube `youtube.com/live/<id>` (diffusions de matchs) et `youtube-nocookie.com/embed` reconnus
  comme YouTube (`services/video.youtube_embed`) : avant, enregistrés en simple « url » sans lecteur ni saut vidéo.
- [x] **P1-5** Séance de tirs au but séparée du match (`events.split_shootout/shootout_summary`, `situation=tirs_au_but`,
  `periode=TAB/PSO/SO` à l'import) : hors score, hors stats équipe/joueuses/+/-, ligne « Tirs au but x/y – x/y » dans le
  rapport statistique, la page résultat et le portable ; `score_check` accepte un tableau qui inclut la séance.
- [x] **P1-3** `upload_analysis_background` ne met pas à jour `match.status` (l'API statut premium reste
  sur `analysis_queued`).

- [x] **P1-8** Supériorité/infériorité : occasions = max(possessions ou exclusions codées, buts marqués en supériorité)
  (`analytics/events.compute`) ; avant, des buts en supériorité sans exclusion codée donnaient > 100 % ou une défense négative.
  L’écart est signalé dans les contrôles de cohérence (exclusion probablement non codée).

- [x] **P1-9** Contrôles de cohérence : tirs de penalty plus nombreux que les fautes de penalty adverses codées (penalties
  obtenus et fautes personnelles sous-comptés) ; plus de 2 temps morts par équipe en temps réglementaire (prolongations
  exclues ; mention « sauf règlement local »). Signalés seulement (`analytics/consistency.py`).

- [x] **P1-10** Constats du rapport (`report.insights`) : « meilleure période » ne choisit plus arbitrairement la 1re en cas
  d'égalité (toutes les périodes ex æquo nommées ; aucune « meilleure » période si une seule période ou toutes égales).

- [x] **P1-11** Cohérence : plus d'un sprint codé dans une période (un seul sprint ouvre chaque période).
- [x] **P1-12** Cohérence : actions codées en prolongation alors que le score codé du temps réglementaire n'est pas à égalité.

- [x] **P1-13** Cohérence : passeuse identique à la tireuse (tir) ou à la receveuse (passe) signalée.
- [x] **P1-14** Cohérence : plus de 7 joueuses en jeu d'après les entrées/sorties, ou sortie sans entrée (temps de jeu et
  +/- faussés) signalés (`consistency.MAX_ON_WATER`).
- [x] **P1-15** Feuille de totaux : colonne « buts » absente pour une équipe ≠ 0 but (plus de faux écart) ; tirs par joueuse
  comparés au codage quand l'équipe a des tirs codés avec tireuse (`box_score.compare_with_coding`).
- [x] **P1-16** Constats : « x/y buts à moins de 5 m » calculé sur les buts LOCALISÉS (avant : dénominateur = tous les buts,
  un but sans coordonnées comptait comme « loin ») ; buts non localisés indiqués.
- [x] **P1-17** Libellé de possession « 30 s écoulées » remplacé par « Temps de possession écoulé » (règle 28 s actuelle /
  30 s selon règlement ; clé `fin_30s` gardée pour compatibilité) ; exclusion des écarts > 40 s de la durée moyenne écrite.
- [x] **P1-18** Cohérence : tir « en supériorité » sans exclusion adverse codée dans les 20 s (+2 s de tolérance) précédentes
  de la même période, quand l'adversaire a des exclusions codées (`consistency.EXCLUSION_S`).
- [x] **P1-19** Chrono « m:ss » avec secondes ≥ 60 (« 1:75 ») rejeté et listé (`events.parse_clock`) ; avant lu 2:15 sans le dire.
- [x] **P1-20** Cohérence : action codée pour une joueuse qui n'est pas en jeu d'après les entrées/sorties (seulement si l'équipe
  a des entrées codées ; entrée au même instant tolérée).
- [x] **P1-21** Pertes = max(lignes « perte », possessions terminées par « perte ») (équipe + par période) : avant, « 0 perte »
  quand seules les issues de possession étaient codées ; jamais la somme (une même perte est souvent codée deux fois).
- [x] **P1-22** Rapport statistique : type d'action jamais codé dans le match = « – (non codé) » au lieu de 0 (comparatif,
  défense, par période, statistiques individuelles ; section possessions « non mesurée » sans ligne possession).
  `S['types_codes']` (events.compute), helpers `nc`/`nv` dans `report.build`.
- [x] **P1-23** Résumé du codage de la page résultat calculé avec la durée de période réglée (`coding_summary(period_s=)`).
- [x] **P1-24** Enregistrement du codage (`validate_payload`), import CSV (`merge_csv_files(period_s=)`) et comparaison feuille de
  totaux valident les chronos avec la durée réglée du match (avant : 9:30 restant refusé en périodes de 10 min).
- [x] **P1-25** Appels `load_events` restants vérifiés (fusion finale corrigée avec P1-24). `_clock_from_second` (rapport sans
  codage, sans fenêtres détectées) borne à P4 : approximation déjà signalée par le bandeau du rapport — laissé tel quel.
- [x] **P1-26** Page résultat : liste des candidats IA tronquée à 30 et actions attribuées à 20 → le nombre total et l'endroit de la
  liste complète sont indiqués (`#candidatesTruncated`, test de gabarit pur `test_analytics_result_truncation.py`).

- [x] **P1-27** Page résultat (candidats, séquences) et preuves du tableau : confiance absente affichée « non renseignée »
  au lieu de « 0.00 » / « 0 % » (`analysis_result_clean_v2.html`, `analysis_scoreboard_evidence.html`).
- [x] **P1-28 Longueur du terrain réglable par match** (World Aquatics : 25 m pour les deux sexes depuis 2025 ; bassins
  réels variables). Table `match_pool_settings` (`MatchPoolSettings`, create_all) ; champ « Longueur du terrain » (20–30 m,
  vide = défaut de la catégorie) dans `/codage` (`#poolLen`, envoyé avec l'enregistrement, 400 hors 20–30) ;
  `analytics.pool.parse_pool_length`, `Pool.for_category(cat, length)`, `generate_report(pool_length=)` ;
  `match_stats_routes.pool_length/match_pool` utilisés par le rapport statistique, `computed_stats`, le suivi vidéo
  (`tracking_routes._pool`, `longueur_m` gardée dans la calibration et le résultat — le pipeline ne redéduit plus le
  bassin de la catégorie) ; terrain utilisé écrit dans le bandeau du rapport, le README de l'export et la page `/suivi` ;
  suivi calculé sur une autre longueur = avertissement « relancez le suivi ». Défaut inchangé (30 m hommes / 25 m femmes).
- [x] **P1-29** Station locale → site en ligne : durée des périodes/prolongations et longueur du terrain transmises
  (`station_routes.build_payload/validate_payload`, champs facultatifs `period_s`, `overtime_s`, `pool_length`) ; avant,
  un match de jeunes 4 × 7 codé en local était recalculé en ligne sur 4 × 8 min (temps de jeu faux, chronos > 8:00 refusés).

- [x] **P1-30** Nouvelle analyse depuis fichier(s) de stats : « Durée d'une période » et « Longueur du terrain » (repliés dans
  `#statsSettings` de `match_new.html`) vérifiés AVANT création (400, rien créé) et enregistrés avant l'import : chronos
  validés sur la bonne durée dès l'import (avant : 4 × 7 importé puis recalculé sur 8 min) ; échec d'import = match et
  réglages supprimés.

- [x] **P1-32** Import/codage : une ligne `sprint` avec issue « perdu » (ex. `swim_off,lost` d'un autre outil) était
  comptée comme sprint GAGNÉ. Maintenant rejetée et listée (« coder l'équipe qui gagne le sprint ») ; jamais inversée
  d'office (`events.load_events`).

- [x] **P1-33** Cohérence : tir d'une équipe (hors penalty) alors que la dernière possession codée de la période est
  adverse → « possession probablement non codée » (possessions, buts/possession et moment du tir sous-estimés) ;
  seulement si l'équipe a au moins une possession codée (`consistency.checks` 4j). Signalé, jamais corrigé.

- [x] **P1-34** Situation inconnue (faute de frappe, vocabulaire non traduit) : avant gardée telle quelle par
  `events.load_events` → tir compté dans aucune situation (supériorité sous-estimée) sans le dire. Maintenant rejetée et
  listée ; « egalite/égalité/6c6 » = jeu placé (`SITUATION_ALIASES`, aussi dans l'import). Un codage déjà enregistré
  avec une situation inconnue affiche désormais la ligne comme rejetée (au lieu d'un compte faux).

- [x] **P1-35** Issue de possession inconnue (« butt », « perdue »…) rejetée et listée au lieu d'être gardée telle quelle
  (buts/pertes par possession faussés) ; vide = issue non codée (accepté) ; « fin_28s » = temps de possession écoulé.

- [x] **P1-36** Entrée/sortie sans bonnet acceptée par l'import puis ignorée par le temps de jeu (la page de codage exige
  déjà le bonnet). Rejet ANNULÉ passage 18 (casse la donnée neutre de `test_match_stats::test_merge_keeps_identical_rows…`).
  Fait passage 19 : avertissement de cohérence (`consistency` 4h-bis, « ignorée(s) pour le temps de jeu et le +/- »).
  Le rejet strict reste possible sur décision humaine (changer cette donnée de test).

- [x] **P1-37** Cohérence : instants vidéo qui reculent alors que le match avance (> 3 s, `consistency.VIDEO_BACK_TOLERANCE_S`)
  → instant vidéo/chrono/partie à vérifier (vidéo en plusieurs fichiers importée sans colonne `partie`, saisie fausse).

- [x] **P1-38** Section « Défense et gardiennes » : duels, relances, actions défensives et buts encaissés en contre-attaque (calculés sur les possessions), penalties obtenus (tuiles situations) et colonne « F. perso » jamais codés affichaient
  « 0/0 (–) » / « 0 » → « – » comme le reste du rapport (P1-22) (`report.py`, `test_analytics_defense_not_coded.py`).

- [x] **P1-39** Cohérence : temps mort codé pour l'équipe qui n'a pas le ballon d'après la dernière possession codée de la
  période (règle World Aquatics : équipe en possession, ou l'une ou l'autre après un but — exemptée) ; seulement si des
  possessions sont codées (`consistency` 4j-bis).

- [x] **P1-40** Cohérence : penalty localisé loin du point des 5 m (|x−5| > 1,5 m ou |y−10| > 2 m) → coordonnées ou
  situation à vérifier (`consistency` règle 6).

- [x] **P1-41** Supériorité / infériorité sans aucune exclusion ni situation (≠ jeu placé) codée : tuiles, colonne « Sup. »
  par période, ligne « Buts encaissés en infériorité », comparatif « Supériorité % » et export CSV équipes affichaient
  0/0 ou 0 → « – » / vide (non mesuré). Nouveau `S['situations_codees']` (`events.py`), `report.py`, `stats_export.py`
  (ancien snapshot sans la clé : ancien critère), `test_analytics_situations_not_coded.py` ; note explicative en tête
  de la section « Supériorité, infériorité ».

- [x] **P1-42** Cohérence (symétrique de 4b2) : tir « en infériorité » sans exclusion de l'équipe qui tire codée dans les
  20 s précédentes, quand cette équipe a des exclusions codées → situation ou exclusion à vérifier (`consistency` 4b3,
  `test_analytics_consistency.py`).

- [x] **P1-43** Cohérence : entrée d'une joueuse déjà en jeu (sortie non codée ou entrée en double) — `playing_time`
  repart alors de la 2e entrée et perd la période jouée avant, sans le dire → signalé (`consistency` 4h,
  `test_analytics_consistency.py`). Calcul inchangé (aucune sortie devinée).

- [x] **P1-44** Couverture des 12 familles : « Supériorité, infériorité, transitions » disait « Non mesuré » quand seules des
  exclusions étaient codées, alors que le rapport affichait les occasions de supériorité (P1-41) → même critère que
  `S['situations_codees']` (`advanced.coverage`, `test_analytics_situations_not_coded.py`).

- [x] **P1-45** Contre-attaques (= possessions « contre_attaque ») affichées 0 / 0/0 quand les possessions sont codées sans
  aucune situation (colonne vide = jeu placé) → « – » / vide : nouveau `S['contre_attaques_codees']` (`events.py`),
  comparatif, tuile « contre-attaques converties », « Buts encaissés en contre-attaque », export CSV équipes
  (`report.py`, `stats_export.py`, ancien snapshot sans la clé = ancien critère ; `test_analytics_counterattack_not_coded.py`).

- [x] **P1-46** Contres d'équipe : seules les lignes « contre » comptaient ; un tir adverse d'issue « contre » sans ligne
  « contre » laissait la défense à 0 ou « non codé » → contres = max(lignes, tirs adverses contrés) (même règle que les
  pertes P1-21), `S['contres_mesures']`, actions défensives alignées ; colonne joueuse inchangée (lignes seulement,
  un tir contré ne dit pas QUI a contré). `events.py`, `report.py`, `stats_export.py`, `test_analytics_blocks_from_shots.py`.

- [x] **P1-47** Cohérence : possessions terminées par « exclusion_obtenue » / « penalty_obtenu » plus nombreuses que les
  lignes « exclusion » / « penalty_concede » codées pour l'adversaire → exclusions obtenues, supériorités et fautes
  personnelles sous-comptées, signalé (`consistency` 3b). Choix : signalement seul, pas de max() sur les totaux (les
  exclusions alimentent fautes perso, suites d'exclusion, contrôles de situation : un compte sans fautive ni instant
  fiable fausserait ces sections). `test_analytics_consistency.py`.

- [x] **P1-48** Import Excel : SEULE la 1re feuille du classeur était lue — un classeur « une feuille par période »
  (Q1, Q2…) ou précédé d'une feuille « Infos » perdait le reste du match sans le dire. `xlsx_import.xlsx_sheets`
  (toutes les feuilles non vides, plafond de lignes global), `app_bridge.workbook_parts` (« fichier.xlsx › Q2 »,
  feuilles de totaux exclues des événements), feuille annexe = « feuille ignorée — colonnes… » listée, non bloquante ;
  `match_stats_routes._split_box_scores` envoie les feuilles de totaux d'un classeur à `box_score`.
  `test_analytics_xlsx_sheets.py` (classeur écrit à la main : openpyxl absent de la CI), `test_match_stats.py`.
- [x] **P1-49** Cohérence : période réglementaire SANS aucun événement entre deux périodes codées (ex. P1, P2, P4) —
  fichier / feuille d'une période oublié à l'import multi-fichiers → « totaux du match partiels » signalé
  (`consistency` 0). Seulement quand les tirs sont codés (≥ 2 par période codée) : un codage clairsemé peut laisser une
  période vide. Choix : un codage arrêté avant P4 n'est PAS signalé (codage partiel volontaire fréquent ; l'essai
  cassait 5 tests existants qui codent P1–P2 seulement). `test_analytics_consistency.py`.
- [x] **P1-50** Import : bonnet écrit « #4 », « 04 », « N°4 », « No. 4 », « Cap 4 » ramené à « 4 » (`app_bridge._cap_label`,
  joueur / joueur2 / gardienne, et feuilles de totaux) — avant, une même joueuse apparaissait sur deux lignes (stats par
  joueuse, +/-, écarts feuille/codage faux) quand les fichiers venaient d'outils différents. Noms inchangés.
  `test_analytics_import_headers.py`, `test_analytics_import_encodings.py`.

- [x] **P1-51** Import serveur : `.tsv` refusé (« seuls .csv, .txt ou .xlsx ») alors que tous les formulaires le proposent
  (`match_stats_routes.coding_import`). `test_import_accepts_tsv_extension`.
- [x] **P1-52** Page de codage : le lien « Importer » lisait le fichier dans le navigateur (split naïf : guillemets, notes avec
  virgules, synonymes, Excel ignorés ; codage remplacé sans validation). Il envoie maintenant le(s) fichier(s) à
  `/matches/{id}/codage/import` (mode remplacer, confirmation si codage existant, lignes rejetées annoncées, rechargement ;
  modifications locales non poussées conservées si l'import échoue), plusieurs fichiers et .xlsx acceptés.
  `test_coding_page_import_uses_server_import`.
- [x] **P1-53** Colonne « score » d'un export (« 3-2 », aussi marque / running score) : contrôle des buts codés, jamais source du
  score (`app_bridge.score_column_conflicts`) ; ordre des équipes déduit (A ou B en premier, écrit) ; buts de tous les fichiers
  comptés, tirs au but ignorés, valeurs illisibles ignorées ; écarts affichés à part (`#scoreColumnChecks`, JSON
  `ecarts_score`). `test_analytics_score_column.py`, `test_import_flags_score_column_mismatch`.
- [x] **P1-54** « Player » (nom) + « Cap » : le bonnet identifie la joueuse quel que soit l'ordre des colonnes, dans les
  événements (`_header_map`) et la feuille de totaux (`box_score._box_header`, Player → nom). Avant : « Martin » remplaçait 5
  et la comparaison feuille/codage échouait. `test_analytics_import_headers.py`, `test_analytics_box_score.py`.
- [x] **P1-55** Séance de tirs au but : aucun contrôle (une séance codée après un match non nul, ou à égalité, donnait un
  « vainqueur » sans alerte). `consistency.shootout_checks` (appelé par `checks(..., shootout=)` depuis `events.compute` et
  `app_bridge.coding_summary`) signale : score du match non nul, écart de tirs > 1 (alternance), séance à égalité.
  `test_analytics_shootout_checks.py`.
- [x] **P1-56** Action (tir, passe, duel, interception, contre, perte) d'une joueuse pendant ses 20 s d'exclusion, même
  période, sans but ni changement de possession codé entre les deux (tir ou perte adverse, possession / interception /
  relance de son équipe) : signalée (zone de réentrée → numéro ou instant faux). `test_analytics_excluded_player_action.py`.
- [x] **P2-57** Rapport statistique : détail des tirs au but tir par tir (`shootout_summary['detail']`, bloc replié
  `#tirsAuButDetail` : ✓/✗ + bonnet, « ? » si tireuse non codée). `test_analytics_shootout_checks.py`.
- [x] **P1-57** Deux buts de la même équipe à ≤ 3 s de jeu d'écart (instants différents, même période) : doublon probable
  signalé (l'adversaire remet en jeu après un but), buts toujours comptés. `test_analytics_close_goals.py`.

- [x] **P2-58** Feuille de totaux vs codage : comparaison étendue aux passes décisives, arrêts (gardienne codée sur les tirs),
  exclusions provoquées et penalties concédés — chacune seulement si le codage l'attribue dans l'équipe (sinon non codé,
  jamais « 0 dans le codage ») ; buts et exclusions inchangés (`box_score.compare_with_coding`). `test_analytics_box_score.py`.

- [x] **P1-58** Périodes réglementaires (1–4) sans aucun événement codé (codage arrêté à la mi-temps, fichier d'une seule
  période) : signalées « score et statistiques partiels » — page résultat et portable (`#missingPeriods`,
  `coding_summary['missing_periods']`), rapport statistique (ligne `#periodesNonCodees` de « Qualité des données »,
  `S['qualite']['periodes_non_codees']`) et bandeau « Score partiel » sous le score de l'en-tête (`#scorePartiel`) ;
  `events.missing_regular_periods`, tirs au but exclus. Rien n'est complété.

- [x] **P1-59** Feuille de totaux vs codage : un écart par joueuse précise quand l'équipe a des actions de ce type codées SANS
  joueuse (« 1 buts de l'équipe codé(s) sans joueuse ») — avant, un but codé sans tireuse laissait croire qu'il manquait
  au codage. `test_player_gap_mentions_team_events_coded_without_player`.

- [x] **P2-59** Feuille de totaux vs codage : total d'équipe tirs / exclusions comparé quand l'équipe a de telles actions codées
  sans joueuse (l'écart par joueuse ne suffit plus), seulement si la colonne est renseignée pour toutes ses joueuses.
  `test_team_totals_for_shots_and_exclusions_only_when_column_complete`.

- [x] **P1-60** Score codé vs tableau (OCR) : un tableau au-dessus du score codé alors que des périodes ne sont pas codées
  reste un « écart à vérifier » mais nomme la cause probable (périodes sans événement codé, codage incomplet) au lieu de
  « des buts manquent ou sont attribués à la mauvaise équipe » (`app_bridge.score_check(missing_periods=)`,
  `analysis_result_clean_v2`). Statut volontairement inchangé (`test_coded_score_is_checked_against_scoreboard_reading`
  attend « ecart » pour un codage P1 seul — un tableau relu à 30 min peut aussi être juste) ; scores incompatibles = message historique.

- [x] **P2-188** Import : technique de tir codée comme type (« Lob », « Backhand », « Skip shot », « Tir en revers »,
  « Push shot »…) + issue de tir = tir, technique gardée dans la note ; sans issue de tir : ligne rejetée avec la raison
  (`analytics/app_bridge.SHOT_TECHNIQUE_TYPES`, `tests/test_analytics_import_shot_wordings.py`). « Skip » / « Sweep » seuls
  non traduits (trop larges).

- [x] **P2-189** Import : tir qualifié par sa situation codé comme type (« Action / Extra / 5m / Centre / Counter shot »,
  « Man up / Man down shot », français « Tir en supériorité »…) + issue de tir = tir dans cette situation ; sans issue ou
  situation contradictoire : rejeté avec la raison. « Major foul » = exclusion, « Minor foul » = faute (terminologie US).
  « Contra foul » laissé inconnu (sens incertain).

- [x] **P2-190** Import : ponctuation d'emphase finale ignorée (« Goal! », « Saved. » ; « ? » garde le rejet), issues
  « wide left/right », « blocked by defender », types « Faute de penalty », « Perte de balle 30s », « Interception
  réussie », faute ORDINAIRE obtenue (« Foul drawn », « Faute obtenue ») = faute de l'autre équipe (comme P2-91).

- [x] **P2-193** (passage 112) Issue « Poteau rentrant » / « Barre rentrante » / « Post and in » = but (le ballon touche
  le poteau et entre) ; avant : issue de tir inconnue, ligne rejetée. `analytics/app_bridge.py` (ISSUE_SYNONYMS).
  Test : `test_analytics_post_in_p2_193.py` (4, échouent sans le correctif).
- [x] **P2-192** (passage 100) Rapport statistique : pourcentages arrondis au pair par le format Python (1/8 = 12,5 % → « 12 % »
  mais 3/8 → « 38 % », 5/8 → « 62 % ») : incohérent sur les dénominateurs courants (8 exclusions, 16 tirs) et différent des
  feuilles de stats. `analytics/report.r0` arrondit moitié vers le haut ; `p0` et les 7 formats « {v:.0f} % » du rapport
  (comparatif, feuille joueuses, issues de possession) passent par lui. `tests/test_analytics_percent_rounding.py`.
- [x] **P2-191** Import : colonne de technique de tir (« Shot type », « shotType », « Type de tir », « Technique ») gardée
  dans la note des tirs (texte libre, aucune statistique n'en dépend) ; avant, ignorée sans le dire.

- [x] **P1-213** (passage 106) Entrées / sorties au même instant qu'une action : l'ordre des lignes du fichier décidait.
  Changement saisi avant le but au même chrono (arrêt de jeu) → +/- donné à l'entrante et retiré à la sortante ; but au
  buzzer (P1 0:00) avec l'entrée de P2 (8:00, même instant de jeu) saisie avant → +/- faux ; entrée de P2 saisie avant la
  sortie de fin de P1 → joueuse « sortie » pour toute la P2 ; contrôles de cohérence : « 8 joueuses en jeu » / « entrée
  d'une joueuse déjà en jeu » pour un changement codé entrée puis sortie, « action d'une joueuse qui n'est pas en jeu »
  pour une action suivie de sa sortie au même chrono. `events.lineup_order` (tri stable : actions, puis sorties, puis
  entrées au même instant) dans `playing_time` et `consistency` 4h / 4i. Les vraies surcharges restent signalées.
  Exception : au même instant qu'un tir de penalty (tiré chrono arrêté, changement de gardienne avant le tir courant),
  l'ordre du fichier est gardé. `tests/test_analytics_lineup_same_instant_p1_213.py` (8 tests, 5 échouent sans le correctif).

- [x] **P1-215** (passage 107) Liste « Exclusions et penalties », colonne « But adverse ≤ 20 s » : tout but adverse dans
  les 20 s comptait, même après un but de l'équipe en infériorité (qui met fin à l'exclusion) ; la section « Exclusions
  adverses suivies d'un but » (`after_exclusions`) ne retenait que le premier but -> deux sections contradictoires.
  `analytics/events.py` (fautes_graves) : pour une exclusion, seul le premier but non-penalty de la fenêtre compte ;
  penalties concédés inchangés ; note de `report.fouls_table` précisée. `tests/test_analytics_exclusion_first_goal_p1_215.py`
  (3 tests dont 200 cas aléatoires : somme des « oui » = `suivies_but` ; 2 échouent sans le correctif).

- [x] **P1-214** (passage 106) Passe décisive déduite (P1-162) : la passe réussie vers la buteuse codée à la même seconde
  que le but n'était reconnue que rangée AVANT le but dans le fichier ; rangée après (ordre des lignes à égalité de chrono,
  fréquent dans les exports triés par heure de début), « 0 passe décisive ». `events.infer_assists` regarde aussi
  l'événement suivant au même instant (entrées / sorties ignorées) ; passeuse saisie jamais remplacée, passe adverse /
  ratée / vers une autre joueuse / plus tard ignorée. `tests/test_analytics_assist_same_second_p1_214.py` (4 tests, 2
  échouent sans le correctif).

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

- [x] **P1-191** (passage 92) Caméra mobile, ballon suivi dans la caméra virtuelle fixe (`tracking3d/pipeline._reproject`) :
  une direction derrière la caméra de référence (panoramique > 90° depuis l'orientation médiane du segment) était divisée
  par une profondeur ≤ 0 → pixel en miroir = faux ballon. Maintenant `None` : détection écartée (`_to_virtual`), point
  de la traînée retiré de la vidéo annotée. Test dans `tests/test_tracking3d_masks_behind_camera.py`.
  Aussi : `Camera.backproject_to_height` renvoie un point derrière la caméra pour un pixel au-dessus de l'horizon du plan
  visé ; `Detector._blobs` écarte maintenant ce cas (`detect._in_front`) au lieu de compter sur le seul contrôle des bornes
  du bassin. Reste : le chemin YOLO (non couvert) ne fait pas ce contrôle.
- [x] **P2-187** (passage 98) Import : tir de penalty avec l'issue dans le type (« Penalty marqué / saved / post »,
  « Missed penalty » = hors cadre comme P2-138), « Fast break goal », « Goal from centre », « Shot over », « Turnover 30s »,
  « Steal won » étaient « type inconnu ». Reconnus ; « Penalty raté / manqué » (arrêté ou hors cadre ?) accepté seulement
  avec une issue de tir non marqué, sinon rejet expliqué. Non traduits volontairement (ambigus) : « Récupération »,
  « Ball won », « Turnover won », techniques de tir seules (« Lob », « Backhand »…), « Counterattack » seul (situation,
  pas un événement). `analytics/app_bridge.py`, `tests/test_analytics_import_shot_wordings.py` (+3).
- [x] **P2-186** (passage 98) Import (CSV / JSON / classeur) : « Shot blocked », « Shot post », « Crossbar », « Tir bloqué »
  étaient « type inconnu » ; « Goal 6x5 » / « But 6c5 » (effectifs sans parenthèses) aussi ; « Shot on target » / « Tir
  cadré » refusé sans raison même avec l'issue « Saved ». Désormais : tir contré / poteau de la tireuse (« Blocked shot »
  reste le contre de la défenseuse), effectifs lus comme « Goal (6x5) », tir cadré accepté seulement avec l'issue but /
  arrêt (sinon rejet expliqué « but ou arrêt ? »). `analytics/app_bridge.py` (COMPOSITE_TYPES, ON_TARGET_TYPES,
  `_TYPE_WITH_COUNTS`). Test `tests/test_analytics_import_shot_wordings.py` (4 échouent sans le correctif).
- [x] **P2-185** (passage 95, lacune du passage 93) Tracking 3D rattaché à un match : la mi-temps (changement de côté)
  devait toujours être ressaisie. La page Réglages (`tracking3d_routes._suggested_halftime`) la pré-remplit depuis le
  codage du match rattaché (`halftime_from_coding`) quand un décalage a été SAISI (instant tâche = mi-temps match −
  décalage, `services/tracking_setup.job_halftime_from_match`), hors vidéo = rien ; note « à vérifier ». Même vidéo
  YouTube sans décalage = pas de suggestion (le fichier suivi peut commencer ailleurs). Tests
  `tests/test_tracking3d_halftime_from_match.py`, `test_tactics_link_routes::test_tracking3d_halftime_prefilled_…`.
- [x] **P2-184** (passage 95) Espace d'analyse : « Pertes de balle » = pertes seules alors que tableau équipe, fiche
  joueuse et `ultimate_analytics` comptent pertes + passes ratées → deux totaux pour le même match. Aligné (libellé
  « Pertes de balle (dont passes ratées) ») ; « Mauvaises passes » reste affiché à part. Test dans
  `tests/test_match_statistics_passes.py`.
- [x] **P2-183** (passage 95) Espace d'analyse (`services/match_statistics._derive`) : « % passes réussies » n'était
  calculé qu'avec l'événement `pass_attempt`, absent de tous les formulaires → toujours vide ; « Passes réussies » ignorait
  passes clés et décisives. Désormais réussies = complète + décisive + clé (comme P1-205), % = réussies / (réussies +
  ratées) dès qu'une passe ratée est codée (aucune ratée codée = pas de « 100 % » trompeur), `pass_attempt` explicite
  prioritaire. Test `tests/test_match_statistics_passes.py`.
- [x] **P1-206** (passage 95) Saisie manuelle (`main.add_event`, `url_analysis_routes.add_url_analysis_event`) : une
  joueuse de NOTRE effectif pouvait être saisie au camp « Adversaire » → action créditée à sa fiche individuelle mais
  comptée pour l'adversaire dans les statistiques d'équipe (un « but encaissé » de notre gardienne gonflait les buts
  encaissés ADVERSES). Refus 400 avec explication, rien enregistré ; action adverse sans joueuse toujours acceptée.
  Test `tests/test_roster_player_not_opponent.py`.
- [x] **P1-205** (passage 95) Définition de la passe réussie divergente entre sections : « Passes réussies / % » de la
  fiche joueuse (`services/player_deep_metrics`) et du tableau équipe (`services/performance_intelligence._statboard`,
  `team_performance_report`) ignoraient la passe clé (`key_pass`), alors que `ultimate_analytics` la compte → pour un même
  match, 2 passes clés + 1 passe ratée = 0 % réussite dans une section, 67 % dans l'autre. Passe clé = passe réussie
  partout. Test `tests/test_pass_definition_consistency.py` (échoue sans le correctif).
- [x] **P1-204** (passage 94) Espace d'analyse (`services/match_statistics`) : « % supériorité » et « % stops 5v6 »
  reposaient sur `power_play_goal` / `penalty_kill_stop` (absents des formulaires) → toujours 0 % dès qu'un démarrage
  était codé. Désormais déduits des démarrages codés (fenêtre de 35 s avant le démarrage suivant, comme la lecture
  tactique) : supériorité suivie d'un tir / but de l'équipe, infériorité sans but adverse ; comptages explicites prioritaires.
  Test `test_power_play_and_penalty_kill_rates_derived_from_coded_starts`.
- [x] **P1-203** (passage 94) Statistiques de l'espace d'analyse (`services/match_statistics.build_match_statistics`,
  gabarit `match_analysis_workspace.html`) : « Buts encaissés » / « % arrêts » ne lisaient que l'événement `goal_against`
  (absent des formulaires) → 5 arrêts + 10 buts adverses codés = « 100 % d'arrêts ». Désormais buts encaissés = max(
  `goal_against`, buts codés de l'adversaire) (pas de double compte), % d'arrêts seulement si des arrêts / buts encaissés
  explicites sont codés côté équipe ; et `exclusion` générique comptée en exclusion commise (cf. P1-201).
  Test `tests/test_match_statistics_goalkeeping.py`.
- [x] **P1-202** (passage 94) `services/tactical_engine.SHOT_EVENTS` contenait `block` (contre DÉFENSIF) : chaque contre
  de l'équipe comptait comme un tir (« Réussite au tir » faussée : 2 buts + 3 contres = 40 % au lieu de 100 %), idem pour
  l'adversaire, et dans les séquences (tirs, délai avant le 1er tir, séquences productives de la performance d'équipe).
  Retiré. Test `test_defensive_blocks_are_not_shots`.
- [x] **P1-201** (passage 94) Événement générique « exclusion » (= exclusion COMMISE : moteur `exclusion` même équipe,
  rapport mesuré `exclusion_committed + exclusion`) ignoré par `performance_intelligence._statboard` / dimension Discipline,
  `player_deep_metrics` et les habitudes de marque (« Discipline défensive coûteuse ») → 0 exclusion concédée affichée.
  Désormais comptée partout ; détail « Impact défensif » de la fiche joueuse complété (récupérations, déjà dans la valeur).
  Test `tests/test_generic_exclusion_is_committed.py`.
- [x] **P1-200** (passage 94) `shot_blocked` (= NOTRE tir contré : moteur `tir/contre`, même équipe) compté comme
  contre DÉFENSIF de notre équipe dans `services/performance_intelligence.team_performance_report` (dimensions Défense et
  Gardienne / bloc : « blocs ») et dans `tactical_engine.build_phase_sequences` (`blocks_for`). Désormais `block` seul.
  Test `test_own_blocked_shots_are_not_defensive_blocks`.
- [x] **P1-199** (passage 94) Lecture tactique (`services/tactical_engine.analyze_match_tactics`) : « Réussite en Zone+ »
  = somme des buts des fenêtres de 35 s / nombre de séquences (> 100 % possible quand un 2ᵉ but tombe dans la fenêtre),
  « Stops à 5 contre 6 » = (séquences − buts encaissés) / séquences (< 0 % possible). Désormais séquences conclues par
  au moins un but / avec but encaissé (bornés 0–100 %), libellés explicites ; idem « stops » de la dimension Zone− de
  `services/performance_intelligence.team_performance_report` (séquences sans but encaissé). Test `tests/test_tactics_phase_rates_bounded.py`.
- [x] **P1-198** (passage 94) Camp « Neutre / incertain » (`perspective=neutral`, proposé par les formulaires d'ajout
  d'événement et par défaut pour une valeur inconnue) crédité à NOTRE équipe par `services/ultimate_analytics._events_for`
  (rapport de l'analyse par lien, page performance), `services/performance_intelligence.team_performance_report` et
  `services/team_scoring_patterns._side_events` (filtre `!= "against"`), alors que le rapport mesuré, la tactique et le
  rapport principal les écartent (`== "for"`) → buts/tirs contradictoires d'une section à l'autre. Désormais `== "for"`
  partout (camp vide = notre équipe, casse/espaces tolérés). Test `tests/test_neutral_perspective_not_credited.py`.
- [x] **P1-197** (passage 93) Classification des vols du suivi (`tracking3d/ball3d.classify_flights`) : le but attaqué
  restait celui de la 1ʳᵉ mi-temps → en 2ᵉ mi-temps les vrais tirs devenaient de simples « vols » (et un vol vers son
  propre but pouvait passer pour un tir). Maintenant inversé image par image avec `halftime_swap`.
  Test `tests/test_tracking3d_shots_halftime.py`.
- [x] **P1-196** (passage 93) Équipe des gardiennes après la mi-temps (`tracking3d/pipeline._build_players`) : les deux
  gardiennes ont la même couleur, leur équipe vient du but gardé (médiane de x sur le segment) — sans tenir compte du
  changement de but, même avec « mi-temps » renseignée → une gardienne suivie en 2ᵉ mi-temps était attribuée à
  l'équipe adverse (stats, possession, étiquettes). Maintenant côté ramené à la 1ʳᵉ mi-temps avec `halftime_swap`
  (calculé avant la construction des joueuses). Test `tests/test_tracking3d_gk_team_halftime.py`.
- [x] **P1-195** (passage 93) Section tactique (`tracking3d/tactics.analyze`) sur un segment contenant la mi-temps :
  un seul but défendu par équipe (médiane des gardiennes sur tout le segment) → toute la 2ᵉ mi-temps analysée à
  l'envers (attaquantes « loin » du but : situations, formations, zones de tir fausses ; ~50 % de justesse en 2ᵉ
  mi-temps sur match simulé). Maintenant `_halftime` : réglage « mi_temps_s » (écrit dans `resume.json` par le
  pipeline) ou, à défaut, changement de côté net et durable des gardiennes (≥ 90 % stable de part et d'autre, parties
  ≥ 60 s, équipes concordantes) ; sinon rien n'est deviné. Buts défendus inversés après cet instant (formations,
  tirs, tendances) ; `mi_temps_s`, `mi_temps_source`, `buts_defendus_2e_mi_temps` dans `tactique.json` et phrase dans
  le rapport. Test `tests/test_tracking3d_tactics_halftime.py` (5 tests ; 2ᵉ mi-temps ≥ 80 % juste, 50 % avant).
- [x] **P1-194** (passage 93) Vidéo annotée, caméra mobile (`tracking3d/render.draw_overlay`) : une joueuse de la
  trajectoire comblée située derrière la caméra de l'image (panoramique fort vers un but) était projetée en miroir
  → fausse étiquette à l'écran ; près du plan de la caméra, coordonnées > 2³¹ → erreur OpenCV et vidéo annotée
  entière en échec. Maintenant `_project_visible` (devant la caméra, à moins de 200 px de l'image).
  Test `tests/test_tracking3d_overlay_behind_camera.py` (3 tests ; miroir et plantage reproduits sans le correctif).
- [x] **P1-193** (passage 93) Détection par réseau (YOLO, `tracking3d/detect._yolo_boxes_to_detections`) : les boîtes
  « personne » étaient ajoutées sans aucun garde-fou géométrique — une boîte au-dessus de l'horizon du plan des bonnets
  (caméra mobile basse) était rétroprojetée DERRIÈRE la caméra, une personne du public ou du banc devenait une joueuse,
  un gardien hors de sa zone était accepté, et une boîte débordant de l'image était découpée en indices négatifs.
  Maintenant mêmes règles que la détection couleur (devant la caméra, bassin + 1 m, zone gardien, boîte bornée à l'image).
  Test `tests/test_tracking3d_yolo_guards.py` (4 tests ; 2 échouent sans le correctif).
- [x] **P1-192** (passage 92) Vol du ballon (`tracking3d/ball3d.fit_flight`) : l'initialisation prenait l'intersection du
  rayon avec le plan Z = 0,5 m même quand elle est derrière la caméra (ballon vu au-dessus de l'horizon de ce plan :
  caméra basse en tribune, fin de lob) → vol ajusté à 50-80 m du vrai, rms 12-15 px (vol rejeté ou faux). Maintenant
  `_init_point` : intersection gardée si elle est devant la caméra à 2-45 m, sinon point du même rayon à distance bornée.
  Test synthétique (caméra à 2 / 2,5 / 3 m) : départ retrouvé à < 0,3 m, rms < 1 px (avant : 53-80 m).
- [x] **P1-190** (passage 92) Contrôle de calibration (caméra mobile) : `tracking3d/calib_check.iou` projetait aussi le
  bassin en miroir quand une partie était derrière la caméra, et renvoyait 0 dès que la moitié du contour était à moins
  de 0,5 m devant / derrière → un instant JUSTE (panoramique vers un but) était classé douteux, une correction était
  tentée et `fiable_pct` sous-estimé. Réutilise la découpe exacte de P1-189 (`detect._front_points/_fill_convex`).
  Test : IoU > 0,98 avec une caméra juste sur 7 orientations (avant : 4 sur 7 en échec).
- [x] **P1-189** (passage 92) Tracking 3D, caméra mobile : masques du bassin faux dès qu'une partie du bassin passe
  derrière la caméra (panoramique ≳ 45° vers un but, cas réel du match de Granville). `tracking3d/detect.field_masks`
  projetait les coins derrière la caméra (en miroir) puis bornait les coordonnées une à une → masque d'eau / volume faux
  sur 40 à 70 % de l'image (bonnets perdus ou reflets hors bassin acceptés). Maintenant : découpe exacte par le plan
  proche de la caméra (sommets devant + intersections des arêtes), enveloppe convexe, découpe Sutherland-Hodgman au
  rectangle de l'image élargie ; cadres de but tracés segment par segment (partie visible gardée même si un poteau sort
  du champ). `tests/test_tracking3d_masks_behind_camera.py` : vérité terrain pixel par pixel (rayon → plan d'eau) sur
  18 orientations, écart < 0,5 % (avant : 12 cas sur 18 en échec, jusqu'à 70 %) ; cadre visible toujours masqué ;
  caméra dos au bassin = masques vides. Coût ≈ 0,4 ms par recalcul. PR #112 (humaine, ouverte) contenait une version
  partielle de ce correctif (points derrière retirés sans intersection) : sans objet après celui-ci.
- [x] **P1-186** (passage 83) Exports JSON : une liste d'étiquettes (P2-147) créait une colonne « issue » en plus de la
  colonne « result » des autres actions ; une seule des deux était lue, donc « result: Saved » d'une autre action était
  ignoré sans le dire (tir arrêté perdu ou compté faux). Les étiquettes vont maintenant dans la colonne du document qui
  porte déjà ce rôle. `test_tags_reuse_existing_result_column`.
- [x] **P1-185** (passage 79) Timeline XML : une action dont le libellé « Period » contredit le segment de période qui
  l'englobe (« Q1 » de 0 à 600 s, action à 100 s libellée 2) n'était pas signalée. Le libellé est toujours gardé (jamais
  tranché), mais « à vérifier » dit maintenant le nombre d'actions concernées et un exemple.
  `test_period_label_contradicting_the_segment_is_reported`.
- [x] **P1-184** (passage 78) Timeline XML (Sportscode, Nacsport) : chaque action est un CLIP dont le début précède
  l'action de quelques secondes ; `video_s` = début du clip (inchangé : jamais « corrigé » par un décalage inventé), mais
  l'import le dit maintenant dans « à vérifier » (durée médiane des clips) : sauts vidéo et 3D des tirs
  (`shot_context` prend l'image la plus proche de `video_s`) peuvent être en avance. Avertissement seulement si au moins
  la moitié des actions durent ≥ 3 s. `test_clip_start_is_announced_as_possibly_early_p1_184`.

- [x] **P1-61** Feuille de totaux importée : ses buts par équipe sont comparés au dernier score relu au tableau par la vidéo
  (`app_bridge.score_check(source="feuille")`, `#boxScoreCheck` sur la page résultat) — avant, un match analysé depuis une
  feuille de totaux seule n'avait aucun contrôle de score. Mêmes statuts (concordant / partiel / écart), jamais de correction.
  `test_box_score_goals_checked_against_scoreboard_reading`, `test_box_score_goals_checked_against_scoreboard_on_result_page`.

- [x] **P1-63** Rapport statistique SANS codage (événements vérifiés de l'appli) : la période et le chrono de chaque
  événement sont LUS au tableau quand des lectures fiables l'encadrent (`app_bridge.app_events_to_rows(readings=)`,
  `_horloge` = tableau/approx), au lieu d'être tous approximés par la position dans la vidéo ; chrono lu au-delà de la
  durée de période réglée = approximation ; bandeau « lus au tableau pour n événement(s) sur N ; pour les autres,
  chrono approximé ». `test_verified_app_events_read_clock_on_scoreboard_when_possible`,
  `test_report_without_coding_says_when_clock_is_read_on_scoreboard`.

- [x] **P1-64** Période/chrono CODÉS contrôlés contre le tableau lu par la vidéo à l'instant vidéo de chaque événement
  (`scoreboard_clock.coding_vs_board`) : période différente ou chrono à > 10 s = « à vérifier » (5 messages max + reste
  compté) ; écart quasi constant sur ≥ 60 % des événements contrôlés = un seul message « vidéo du codage décalée /
  autre fichier ». Événement sans instant vidéo ou sans lecture fiable proche : rien n'est affirmé. Page résultat
  (`#codingCoherence` via `coding_summary(readings=)`) et rapport `/statistiques` (`#clockBoardCheck`).
  `test_coded_clock_is_checked_against_scoreboard`, `test_constant_offset_is_reported_once`,
  `test_stats_report_checks_coded_clock_against_scoreboard`.

- [x] **P1-65** Lectures du tableau (OCR) et périodes d'une analyse automatique faite sur une version ANTÉRIEURE de la
  vidéo importée (avant ajout/insertion de parties) : chaque `AutonomousAnalysis` retient le fichier lu
  (`summary_json.source_video`, écouteur SQLAlchemy `before_insert` dans `models.py` = un seul point pour toutes les voies
  de création) ; `analysis_snapshot` met de côté lectures et périodes (`services/analysis_source.quarantine_stale`,
  `automatic.previous_video`) → plus de datation P2-66/P1-63, de contrôle P1-64 ni de contrôle de score sur l'ancienne
  vidéo ; avertissement `#staleScoreboard` (page résultat + rapport portable). Analyse ancienne sans nom = rien affirmé.
  `tests/test_analysis_source_stale.py`, `test_scoreboard_readings_of_a_previous_video_version_are_set_aside`.

- [x] **P1-66** Partie vidéo insérée au milieu (P2-64) : les extraits et images déjà découpés (`MediaArtifact`, fichiers
  inchangés) gardaient les instants de l'ancienne vidéo → affichage et sauts vers la mauvaise action, et doublons à la
  régénération. `video_action_routes._shift_after_insertion` décale `second/start_second/end_second` des artefacts après
  la coupe (compté dans le message). `test_missing_part_inserted_before_existing_video_shifts_coded_instants` (assertions ajoutées).

- [x] **P1-67** Pré-analyse Vision antérieure à une analyse automatique déjà périmée (P1-65) = faite sur une ancienne
  version de la vidéo : `analysis_snapshot` le dit en tête de ses limites (`VISION_STALE_NOTE`, `vision.stale_source`) au
  lieu de présenter sa durée/ses images comme celles de la vidéo actuelle. Raisonnement sûr : la vidéo d'un match ne fait
  qu'avancer de version, donc tout ce qui précède une analyse de l'ancienne version la précède aussi.
  `test_scoreboard_readings_of_a_previous_video_version_are_set_aside` (assertions ajoutées).

- [x] **P1-68** Page de codage : les candidats à revoir (saut à l'image, P2-30) venant d'une analyse automatique ou d'actions
  Gemini faites sur une version antérieure de la vidéo (`stale_source`, P1-62/P1-65) ne sont plus proposés (instants
  peut-être décalés). `match_stats_routes._review_candidates`,
  `test_coding_page_does_not_offer_candidates_of_a_previous_video_version`.
- [x] **P1-70** (passage 31) Moment du tir dans la possession (P2-36) : un tir dont la possession n'était pas codée, mais
  précédé d'une possession ADVERSE codée, était mesuré depuis l'ancienne possession de l'équipe (ex. 25 s → « 20 s et
  plus » à tort). Maintenant : dernière possession codée des DEUX équipes ; si c'est l'adversaire → « non rattaché ».
  Possession adverse au même instant que le tir = possession suivante (rebond/relance), le tir reste rattaché.
  `advanced.shot_timing`, `test_analytics_shot_timing.py` (2 tests).
- [x] **P1-71** (passage 31) Contre-attaques : quand la situation « contre_attaque » n'était codée que sur la ligne de tir
  (possessions codées avec d'autres situations), le rapport affichait « Contre-attaques 0 » et « buts encaissés en
  contre-attaque 0 » à côté de buts en contre-attaque dans le tableau par situation. Même règle que la supériorité :
  buts = max(possessions « but », tirs « but »), occasions ≥ buts (jamais la somme). `events.compute`,
  `advanced.transitions`, `test_analytics_counter_attack_floor.py`.
- [x] **P1-72** (passage 31) Penalties : un tir de penalty codé sans la ligne « penalty_concede » donnait « 0 penalty obtenu /
  concédé » à côté du penalty tiré. Désormais penalties obtenus/concédés ≥ tirs de penalty codés (jamais la somme ; tirs
  au but exclus). Le tableau par joueuse (fautes personnelles) reste fondé sur les lignes avec fautive. `events.compute`,
  `test_penalty_shot_without_coded_foul_counts_as_penalty_won_and_conceded`.
- [x] **P1-73** (passage 31) Tir codé avec une seule coordonnée (x sans y ou l'inverse) : le calcul de zone plantait
  (`TypeError`) et TOUT le rapport `/statistiques` échouait. La ligne est maintenant refusée avec un message clair
  (« renseigner x ET y »), comme les autres erreurs de ligne. `events.load_events`,
  `test_single_coordinate_is_a_row_error_not_a_report_crash`.
- [x] **P1-74** (passage 32) Buts encaissés juste après une perte : seule l'issue « but » de la possession adverse
  comptait ; un but adverse codé sur la seule ligne de tir pendant cette possession donnait « 0/N » (même famille que
  P1-71). Le tir adverse « but » entre le début de cette possession et la suivante (même période) compte maintenant,
  sans double compte si les deux lignes sont codées. `advanced._goal_in_possession`,
  `test_goal_after_loss_coded_on_shot_line_only_counts`, `test_goal_coded_on_both_lines_after_loss_counted_once`.
- [x] **P1-75** (passage 32) Transition défensive : une perte n'était vue que par l'issue « perte » de la possession ;
  pertes codées par la seule ligne « perte » (joueuse) -> indicateur « buts encaissés après une perte » jamais affiché.
  Une ligne « perte » de l'équipe pendant sa possession compte maintenant (une fois par possession).
  `advanced._in_possession`, `test_loss_coded_on_player_line_only_counts_for_transition`.
- [x] **P1-76** (passage 32) Supériorité / infériorité : buts comptés sur les seuls tirs « superiorite » ; situation
  codée sur la seule ligne de possession (6c5 terminée par un but, tir sans situation) -> « 0 but en supériorité »
  (équipe, période, infériorité adverse). Plus grand des deux comptes (tirs / possessions 6c5 « but »), jamais la somme.
  `events.compute`, `advanced._powerplay`, `test_power_play_goal_coded_on_possession_only_counts`.
- [x] **P1-77** (passage 32) Tir codé SANS situation pendant une possession de la même équipe codée supériorité /
  infériorité / contre-attaque : il tombait en « jeu placé » (tableau par situation, zones par situation, gardiennes par
  situation contredisaient les totaux de supériorité). Il prend maintenant la situation de sa possession (rattachement
  identique au moment du tir ; situation saisie jamais modifiée), compté dans « Qualité des données »
  (`#situationHeritee`). `events.inherit_shot_situation`, `test_shot_without_situation_inherits_its_possession_situation`.
- [x] **P1-78** (passage 32) Comparaison feuille de totaux / codage : un penalty provoqué (joueur2 d'un
  `penalty_concede`) était ajouté aux exclusions provoquées -> faux écart « 1 excl. prov. sur la feuille, 2 dans le
  codage » sur une feuille officielle qui sépare exclusions provoquées et penalties obtenus. Comparés séparément quand la
  feuille a la colonne « penalties obtenus » ; regroupés sinon (convention historique). En-tête « Excl. prov. » du
  rapport explicité (exclusions ET penalties provoqués). `box_score.compare_with_coding`,
  `test_drawn_penalty_compared_separately_when_sheet_has_the_column`.
- [x] **P1-79** (passage 32) Suite des temps morts : le 1er tir de l'équipe dans les 35 s comptait comme « suivi
  d'un tir » même après une perte (possession adverse codée entre-temps) -> efficacité des temps morts surestimée. Un tir
  précédé d'une possession adverse codée après le temps mort n'est plus une suite (même règle que P1-70).
  `events.after_timeouts`, `test_shot_after_opponent_possession_does_not_follow_timeout`.
- [x] **P2-80** (passage 32) Contrôle de cohérence : tir dont la situation SAISIE contredit sa possession codée
  (possession 6c5 / 5c6 / contre-attaque de la même équipe, tir dans une autre situation, penalty exclu) signalé « à
  vérifier » (tableau par situation et totaux de supériorité divergents). `consistency.checks` 4j-ter,
  `test_shot_situation_contradicting_its_possession_is_flagged`.
- [x] **P1-81** (passage 33) Penalties obtenus / concédés codés seulement par le tir de penalty (faute « penalty_concede »
  non codée) : le plancher P1-72 donnait 1, mais le rapport (tuile « penalties obtenus », tableau Défense) et l'export
  tableur affichaient « – » non codé. `S['penalties_mesures']` (faute OU tir de penalty), `report.nc`, `stats_export._measured`
  (`penalty_tir`). `test_analytics_penalty_measured.py`.
- [x] **P1-82** (passage 33) Couverture des 12 familles : « Fautes, exclusions, penalties » et « Défense, duels, pression »
  disaient « Non mesuré » quand seuls des tirs de penalty / tirs d'issue « contre » étaient codés, à côté des chiffres
  affichés (même famille que P1-44). `advanced.coverage`, `test_coverage_counts_penalty_shots_and_shot_blocks`.
- [x] **P1-83** (passage 33) Passes décisives : codage sans passeuse (colonne joueur2 absente ou vide, aucune passe codée)
  = « – » / vide (non mesuré) dans le tableau joueuses et l'export tableur, au lieu de « 0 » pour toutes les joueuses.
  `S['passes_dec_mesurees']`, `stats_export` (`passe_dec`), `report` ; ancien snapshot sans la clé : inchangé.
  `test_analytics_assists_measured.py`.
- [x] **P1-84** (passage 33) Synthèse : contre-attaques codées sur les seuls tirs (aucune possession en contre-attaque) —
  le comparatif disait « Contre-attaques (non codé) » mais la synthèse affirmait « 1 contre-attaque(s), 1 but(s) » (plancher
  P1-71). Elle cite désormais les buts codés en contre-attaque et dit que le nombre de contre-attaques n'est pas mesuré.
  `report.insights`, `test_insight_does_not_count_counter_attacks_when_possessions_carry_no_situation`.
- [x] **P1-85** (passage 33) Couverture : famille « Possessions, pertes, durée » « Partiel » (et non « Non mesuré ») quand des
  pertes sont codées sans lignes « possession » (les pertes sont affichées). `advanced.coverage`,
  `test_coverage_possession_family_partial_with_turnovers_only`.
- [x] **P1-120** (passage 45) Liens « revoir à t » : un lien YouTube collé « à l'instant » (`…watch?v=…&t=465s`, cas du
  match de référence des tests, `?start=`, `#t=`) recevait un 2ᵉ `t` ajouté en double → chaque lien de la chronologie /
  galerie / signets ouvrait le même instant. Un lien `/embed/` (qui ignore `t`), `/shorts/`, `/live/` ou
  youtube-nocookie ne recevait aucun instant utilisable. `services/video.timestamped_video_url` remplace l'instant
  existant et convertit ces formes en lien `watch?v=…&t=Ns`. `tests/test_video_timestamp_links.py`. Aussi : `/video/at?t=inf`
  = 500 (OverflowError) → instant ramené au début (`test_video_at_with_infinite_instant_opens_the_start`).
- [x] **P1-121** (passage 45) Nouvelle analyse en plusieurs liens YouTube : le champ « autres liens » était coupé à CHAQUE
  espace avant `parse_links` → « https://youtu.be/… (partie 2) » (l'exemple même du formulaire) ou « Q2 : https://… »
  donnaient des morceaux « (partie », « 2) », « Q2 » refusés → 400, match non créé. Seules les virgules sont désormais
  séparées (plusieurs liens par ligne déjà reconnus) ; lien non YouTube toujours refusé.
  `analysis_input_routes_v3._youtube_parts_from_form`, `test_extra_youtube_links_may_carry_labels_like_the_form_example`.
- [x] **P1-122** (passage 46) Liste des parties YouTube modifiée APRÈS codage (partie oubliée ajoutée avant, retirée,
  réordonnée ; ou premier lien unique complété) : les `video_s` du codage restaient sur l'ancienne chronologie → chaque
  « revoir à t » ouvrait une autre action, sans avertissement. `youtube_parts.remap` / `remap_video_seconds` : l'action reste
  dans la même vidéo au même instant local, recalée sur le décalage de sa vidéo dans la nouvelle liste ; vidéo retirée ou
  nouveau décalage inconnu (durée d'une vidéo précédente jamais relevée) = refus 409 sans rien modifier, sauf `force=1`
  (case à cocher) qui vide ces instants (événement gardé). Révision du codage incrémentée (onglet resté ouvert ne réécrit
  pas les anciens instants). `match_stats_routes._remap_coded_instants`, `tests/test_youtube_parts_remap.py`,
  `test_youtube_parts_changed_after_coding_keep_instants_on_the_same_action`.
- [x] **P1-123** (passage 46) Même recalage pour les événements manuels (`Event.second` > 0 ; force → 0 = non placé) et le
  décalage saisi d'une analyse Tracking 3D rattachée (force → décalage retiré, plutôt qu'un faux alignement).
  `test_youtube_parts_reordered_after_coding_move_events_and_tracking_offset`.
- [x] **P1-124** (passage 46) Page de codage : un brouillon local non enregistré (localStorage) fait sur une AUTRE liste de
  parties YouTube n'est plus proposé à la restauration (il aurait réécrit les instants recalés). `PARTS_SIG` dans
  `templates/match_coding.html`, assertion dans `test_several_youtube_links_for_one_match`.
- [x] **P1-125** (passage 47) Captures d'onglet par partie YouTube (`MatchCapturePart`) recalées quand la liste des
  parties change : avant, elles gardaient l'ancien numéro et l'ancien décalage (réordonner = candidats placés dans la
  mauvaise partie, vidéo retirée = toujours agrégée dans le rapport). `youtube_parts.remap_capture/capture_offset`,
  `match_stats_routes._remap_capture_parts` (appelé avec P1-122) ; vidéo retirée = partie 0 (détachée, analyses gardées,
  hors rapport) ; début non calé = décalage -1, recalculé dès que les durées sont relevées ; `_record_part_analyses` ne
  réécrit plus partie/décalage d'une ligne existante, et une ligne créée après un changement de liste suit la vidéo
  capturée (`youtube_part_url` de l'état). `test_youtube_parts_remap`, `test_part_capture_recorded_after_list_change_…`,
  `test_part_captures_follow_their_video_when_youtube_list_changes`.
- [x] **P1-126** (passage 47) Capture d'une partie YouTube : (1) la durée notée pour caler la partie suivante était
  `source_duration_seconds`, c.-à-d. la FIN de la plage analysée (bornée par une portée manuelle `scope_end`) → partie
  suivante décalée. La page envoie maintenant `youtube_part_duration` (durée entière lue par le lecteur) ; une ancienne page
  sans ce champ ne note rien si une portée manuelle est demandée. (2) La capture de la partie n démarrait à l'instant `&t=`
  du lien de la PARTIE 1 (`match.video_url`) : début lu dans le lien de la partie (`_patch_part_start`).
  `capture_turbo_routes_v16`, `test_part_capture_notes_full_video_duration_and_starts_at_its_own_link`.
- [x] **P1-127** (passage 48) Occasions de supériorité / infériorité et contre-attaques : le total du match prenait les
  possessions 6c5 du match ENTIER dès qu'une période en avait (exclusions des périodes codées autrement ignorées) et le
  plancher « jamais moins d'occasions que de buts » sur le match entier → 1/2 supériorités au total à côté de 0/2 + 1/3 dans
  « Dynamique par période ». Désormais `advanced.per_period_occasions` (période par période, comme P1-86) pour
  `sup_occasions`, `inf_occasions`, `contre_attaques` (et `transitions`) ; alerte de cohérence 4b évaluée par période.
  `test_occasions_counted_period_by_period_like_period_table`, `test_missing_exclusion_flagged_per_period`,
  `test_counter_attack_floor_applied_per_period`.
- [x] **P1-128** (passage 48) Penalties (tirés à 5 m) comptés dans les zones de tir de l'équipe (« 2-5 m axe » gonflée),
  les zones par joueuse, la distance moyenne et le constat « X/Y buts localisés marqués à moins de 5 m » — alors que le choix
  de tir et les zones par gardienne les excluaient déjà. Exclus partout (toujours comptés dans « par situation » et le total),
  mention « penalties exclus » / « hors penalty » dans le rapport ; un but de penalty n'est plus compté « non localisé ».
  `tests/test_analytics_penalty_zones.py`.
- [x] **P1-129** (passage 48) Héritage de la situation d'un tir sans situation (P1-77) borné comme le moment du tir (P1-90) :
  plus d'héritage si le tir vient > 35 s après le début de la dernière possession codée ou si un tir adverse a été codé entre
  les deux (avant : tir une minute après une possession 6c5, tir adverse entre-temps = « but en supériorité »).
  `events.INHERIT_MAX_S`, `test_shot_far_from_its_possession_does_not_inherit_situation`.
- [x] **P1-130** (passage 49) But sur penalty codé avec une passeuse (joueur2 du tir, souvent la provocatrice) : compté
  comme passe décisive (équipe, joueuse, liste des buts, comparaison avec la feuille de totaux) alors qu'un penalty n'a
  jamais de passe décisive. Plus compté nulle part (`events.compute`, `box_score.compare_with_coding`), contrôle de
  cohérence qui le signale (coder la provocatrice sur la faute adverse), la saisie `/codage` ne demande plus la passeuse
  sur un but de penalty. `tests/test_analytics_penalty_assist.py`.
- [x] **P1-131** (passage 49) Déroulé du score : une période non codée AVANT la dernière période codée (P2 absente entre
  P1 et P3, P1 absente) était comptée « en tête » / « à égalité » (« sur 32:00 de périodes codées » avec 24 min codées) et
  dans la plus longue période sans marquer (« 31:00 » à travers la P2). Temps en tête et disette = non mesurés avec la
  raison (« P2 non codée(s) : score inconnu »), en-tête « écarts calculés sur les seules périodes codées » ; codage arrêté
  après P2 (périodes absentes à la fin) inchangé. Possession sans issue : ligne « Issue non codée » au lieu d'un libellé
  vide. `test_uncoded_period_before_last_coded_one_is_not_time_in_lead`, `test_missing_first_period_and_trailing_periods`,
  `test_possession_without_issue_is_labelled_not_blank`.
- [x] **P1-132** (passage 49) Constats du rapport avec une période non codée entre deux périodes codées : « marque autant
  dans chaque période » et « plus longue série : 2 buts consécutifs » (série possiblement coupée par un but de la période
  absente) présentés comme complets. Désormais « chaque période codée » et « (périodes codées seulement) » dans ce cas ;
  codage arrêté en cours de match inchangé (bandeau P1-58). `test_insights_say_coded_periods_when_some_are_missing`.
- [x] **P1-133** (passage 49) Courbe « Évolution du score » : une période non codée entre deux périodes codées était
  traversée par une courbe plate (lue comme une période sans but). Zone grisée « P2 non codée » (score inconnu) dans le SVG.
  `test_score_chart_marks_uncoded_period`.
- [x] **P1-134** (passage 49) Tableau des buts par période et « Dynamique par période » : la période non codée entre deux
  périodes codées disparaissait (colonnes P1, P3, P4). Colonne « P2 (non codée) » à « – » et ligne « non codée » à sa place.
  `test_score_and_period_tables_show_uncoded_period`.
- [x] **P1-135** (passage 49) Temps de jeu et +/- à travers une période non codée : une joueuse entrée en P1 « jouait » toute
  la P2 absente du codage, et son +/- ignorait les buts de cette période. Minutes et +/- = non mesurés (« – », CSV vide) avec
  l'avertissement `#tempsDeJeuLacune` ; codage arrêté en cours de match inchangé.
  `test_playing_time_not_measured_across_uncoded_period`.
- [x] **P1-136** (passage 49) Liste « Exclusions et penalties » : une exclusion suivie d'un but adverse sur penalty (autre
  faute, sa propre ligne) affichait « But adverse ≤ 20 s : oui » alors que le résumé « Exclusions adverses suivies d'un but
  (hors penalty) » disait 0/1. Même règle partout : après une exclusion, buts sur penalty exclus ; après un penalty concédé,
  tout but adverse compte. `test_foul_list_ignores_penalty_goal_after_exclusion_like_summary`.
- [x] **P1-137** (passage 50) Page résultat : le bandeau de tête affichait « 11 – 9 score codé » comme un score final alors
  que des périodes réglementaires n'étaient pas codées (l'avertissement n'apparaissait que plus bas). Le bandeau ajoute
  « partiel : période(s) 3, 4 non codée(s) » (`#heroScorePartial`). `test_result_page_summarises_imported_stats_coverage`.
- [x] **P1-138** (passage 50, tranche le point ouvert du passage 49 sur P1-43) Entrée d'une joueuse déjà en jeu
  (titulaires recodés à chaque période, sortie non codée) : le temps de jeu repartait de la 2e entrée (temps déjà joué
  perdu) alors que le +/- comptait les buts de tout l'intervalle → incohérence. Décision : temps continu depuis la
  1re entrée (aucune sortie devinée, cohérent avec le +/-), toujours signalé « à vérifier » (message 4h mis à jour).
  `tests/test_analytics_double_entry.py`.
- [x] **P1-139** (passage 56) JUSTESSE : une exclusion / un penalty / une faute importé avec l'issue « Drawn », « Earned »,
  « Obtenue », « Provoquée »… était accepté tel quel et compté COMMIS par l'équipe de la ligne (exactement inversé,
  supériorités de l'adversaire comprises). Traduit à l'import comme P2-91 (faute de l'autre équipe, joueuse de la ligne en
  provocatrice) ; issue « Committed / Commise » vidée ; issue « obtenue » + provocatrice renseignée = ligne rejetée
  (fautive ambiguë). Codages déjà enregistrés avec une telle issue : contrôle de cohérence « à vérifier » (jamais inversés
  d'office). `tests/test_analytics_import_drawn_foul_issue.py`.

- [x] **P1-140** (passage 57) Arrêt codé sur la ligne de la gardienne dans un fichier (`gardiennes.csv`) et tir arrêté de
  la tireuse dans un AUTRE (`tirs.csv`) : DEUX tirs étaient comptés (tirs, cadrés, arrêts doublés), seul un recouvrement
  « à vérifier » était dit. `app_bridge._merge_cross_file_saves` : un seul tir arrêté sans gardienne (même équipe tireuse,
  même instant) reçoit la gardienne ; même gardienne déjà portée = doublon ignoré ; plusieurs tirs possibles = rien
  fusionné, recouvrement gardé. Ordre des fichiers indifférent. `test_goalkeeper_save_in_another_file_is_not_a_second_shot_p1_140`.

- [x] **P1-141** (passage 57) Même faute codée des deux côtés (« Exclusion drawn » par la provocatrice ET « Exclusion » par
  la fautive au même instant, même fichier ou une feuille par équipe) : DEUX exclusions / penalties étaient comptés (en
  silence dans un seul fichier). `app_bridge._merge_drawn_fouls` : une seule faute commise candidate (même type, même équipe
  fautive, même instant, sans provocatrice ou la même) = une faute (fautive + provocatrice) ; plusieurs candidates (double
  exclusion) ou autre provocatrice = rien fusionné. `test_drawn_and_committed_codings_of_the_same_foul_count_once_p1_141`.
  Codages déjà enregistrés : voir P1-142.
- [x] **P1-142** (passage 57) Contrôle de cohérence 0c (`consistency.checks`) : action peut-être codée deux fois, une fois de
  chaque côté (faute sans fautive + même faute avec fautive ; tir arrêté sans tireuse avec gardienne + tir arrêté avec
  tireuse sans gardienne ; même équipe, même instant, une seule candidate) dans un codage enregistré avant P1-140/P1-141 →
  « à vérifier », jamais fusionné. `test_saved_coding_with_an_action_coded_on_both_sides_is_flagged_p1_142`.

- [x] **P1-143** (passage 57) Sprint codé « perdu » par une équipe ET gagné par l'autre au même instant (même fichier ou une
  feuille par équipe) : DEUX sprints gagnés comptés. `app_bridge._merge_lost_sprints` : un seul sprint gagné candidat = un
  sprint (mention « sprint perdu par … » ajoutée à sa note). `test_sprint_coded_lost_and_won_counts_once_p1_143`.
- [x] **P1-144** (passage 58) Faute commise ANONYME (ni fautive ni provocatrice) + même faute codée « obtenue » au même
  instant (lacune du passage 57) : jamais fusionnée (double exclusion possible) et le contrôle 0c ne la voyait pas →
  contrôle 0d de `consistency.checks` : « action peut-être codée deux fois… garder une seule ligne (sinon double action
  réelle) ». Idem arrêt anonyme en double dans un codage enregistré avant P1-140. Signale, ne corrige jamais.
  `test_anonymous_committed_foul_next_to_the_drawn_coding_is_flagged_not_merged`.
- [x] **P1-145** (passage 58) Feuille de totaux : une case « - » / « – » / « DNP » (joueuse sans stat, très fréquent sur
  les feuilles officielles) faisait REJETER toute la ligne avec un message Python brut (« could not convert string to
  float: '-' doit être un entier ≥ 0 »). `box_score.EMPTY_CELLS` : case non renseignée (jamais lue comme 0) ; erreurs
  lisibles (« buts « x » : doit être un entier ≥ 0 », « 3/5 » dans une colonne buts → conseil « G/Sh »).
  Colonne combinée « G/Sh » : « — » / « DNP » = non renseignée, « 2 of 5 » / « 2 sur 5 » lus ; « 2/5 (1) » refusé (ambigu).
  `tests/test_analytics_box_score_empty_cells.py`.
- [x] **P2-108** (passage 58) Feuille de totaux : colonnes sans statistique (« TF », « EX », « Remarques »…) disparaissaient
  sans le dire (l'import d'événements les liste depuis P2-103). `box_score.parse_files(ignored=)` → « colonnes non lues —
  fichier : … » dans `colonnes_non_lues` (JSON) et `#ignoredColumns` (rapport), feuille seule ou avec un journal.
  « TF » (turnover fouls) volontairement NON traduit en pertes (une partie seulement des pertes) : à l'utilisateur de
  renommer. `test_unread_box_score_columns_are_listed_p2_108`, `test_box_score_import_lists_columns_it_does_not_read`.
- [x] **P1-146** (passage 58) Feuille de totaux Excel : temps de jeu « 24:35 » saisi dans une case au format heure (Excel
  le lit 24 h 35, ou 24 min 35 s en « mm:ss ») était lu comme 1,02 ou 0,02 minute (fraction de jour brute) — faux sans
  avertissement. `xlsx_import._playing_time` : affichage h:mm, ou durée entière au-delà d'une heure = min:s saisi ;
  sinon durée lue telle quelle → « 24:35 » relu par `box_score._playing_minutes`. `tests/test_analytics_xlsx_playing_time.py`.
- [x] **P1-147** (passage 59) Feuille de totaux World Aquatics : colonne « SP » écrite « 2/3 » (sprints gagnés/disputés,
  légende officielle sportresult) faisait REJETER toute la ligne de la joueuse (buts, tirs… perdus). Lu = gagnés ; gagnés >
  disputés = ligne refusée et expliquée. `tests/test_analytics_box_score_world_aquatics.py`.
- [x] **P1-148** (passage 61) Import CSV « à la française » (séparateur « ; », virgule décimale) : x / y écrits « 3,5 »
  faisaient REJETER toute la ligne (le tir disparaissait du score) avec le message Python brut « could not convert string
  to float ». Lus 3.5 (`app_bridge._file_rows` normalise le CSV stocké, `events._number` accepte aussi « 3,5 » entre
  guillemets) ; valeur illisible ou « nan » = message clair « x illisible « abc » ». `tests/test_analytics_import_decimal_comma.py`.
- [x] **P1-149** (passage 61) Import : période « 1.0 » / « 2,0 » (colonne numérique exportée par pandas, LibreOffice)
  faisait rejeter la ligne avec « invalid literal for int() » ; lue 1 / 2 (`app_bridge._period_label`, « 1.5 » toujours
  refusé, jamais arrondi). Période vide / illisible = « periode manquante » / « periode illisible « Q » (numéro attendu…) » ;
  colonne absente via `load_events` = « colonne « periode » absente » au lieu de « 'periode' ». Fuzz 4 000 imports
  aléatoires (`merge_csv_files`) : plus aucun message Python brut. `tests/test_analytics_import_decimal_comma.py`.
- [x] **P1-150** (passage 61) Chrono « 0:05,3 » (dixièmes du tableau, virgule décimale) rejeté → lu 5,3 s
  (`events.parse_clock`) ; « 7,30 » sans deux-points reste refusé comme ambigu (P2-47). `test_clock_tenths_with_decimal_comma`.
- [x] **P1-151** (passage 61) Bonnets exportés en nombres décimaux (« 7.0 », « 3,0 » : colonne pandas/LibreOffice avec
  cases vides) : « 7.0 » et « 7 » faisaient DEUX joueuses (buts, passes décisives, arrêts par gardienne éclatés). Lus « 7 »
  (`app_bridge._CAP`, aussi pour les feuilles de totaux) ; « 7.5 » conservé tel quel. `test_caps_written_as_floats_merge_with_integer_caps`.
- [x] **P1-152** (passage 62) Unité écrite dans la case : « 3,5 m » / « 10m » (x, y) et « 95 s » (video_s) rejetaient toute
  la ligne. Seule l'unité attendue est retirée (`events._UNITS`, `app_bridge.merge_csv_files` → CSV stocké canonique) ;
  « 350 cm », « 3.5 ft », « 2 min » restent refusés (jamais convertis en silence). `test_unit_written_in_coordinate_and_video_cells_is_read`.
- [x] **P1-153** (passage 62) Bonnet ET nom dans la même case (« 7 Dupont », « #7 - Dupont », « Dupont (7) », « Dupont #7 »)
  = bonnet 7 (comme P1-54 : le bonnet l'emporte) ; avant « 7 Dupont » et « 7 » faisaient deux joueuses. Feuille de totaux :
  le nom de la case alimente « nom » si aucune colonne nom (`app_bridge.split_cap_name`). Laissés tels quels (ambigus) :
  « Dupont 7 », « 12 B », « 7 D. » (nom d'une lettre). `tests/test_analytics_cap_and_name_cell.py`.
- [x] **P1-165** (passage 66) Après connexion, retour à la page demandée (lien vers un rapport ouvert déconnecté →
  tableau de bord, `next` ignoré). `services/safe_redirect.py` (`safe_next` : chemins locaux seulement — refuse
  adresse absolue, « //hôte », « /\\hôte », schéma, caractères de contrôle, pages d'authentification ; `login_url_for`
  encode chemin + requête) ; `main.login_required_handler`, `GET/POST /login` (champ caché `next` dans `login.html`,
  conservé après un mauvais mot de passe). `tests/test_safe_redirect.py`,
  `test_extended.py::test_login_returns_to_the_requested_page_but_never_off_site`.
- [x] **P1-164** (passage 65) Import d'un .xlsx endommagé (somme de contrôle fausse, archive chiffrée, compression
  inconnue, `styles.xml` illisible) : BadZipFile / RuntimeError / ParseError non rattrapés → erreur serveur 500 au lieu
  du message « fichier illisible ». `xlsx_import._read` convertit en ValueError (message + piste « réenregistrer en
  .xlsx »), `_time_styles` idem ; archive fermée sur erreur. `tests/test_analytics_xlsx_corrupt.py`.
- [x] **P1-163** (passage 65) Sécurité : injection de formules dans les CSV téléchargés. Un nom de joueuse importé
  (« =HYPERLINK(...) », « @SUM(1) »), un nom d'équipe ou une note IA commençant par = + - @ était écrit tel quel et
  exécuté à l'ouverture dans Excel / LibreOffice. `analytics/csv_safe.py` (apostrophe en tête, nombres « -3 » intacts)
  appliqué à `stats_export` (joueuses / équipes / périodes), `analysis_product._csv_text` (export ZIP),
  `local_start_routes.match_csv`, `tracking3d_routes.tracking_fusion_csv`. `tests/test_analytics_csv_safe.py`.
  Non appliqué : `/statistiques.csv` (codage brut, destiné à être réimporté tel quel — l'apostrophe casserait l'aller-retour).
- [x] **P1-162** (passage 64) Passes codées mais buts sans colonne joueur2 : « 0 passe décisive » pour toutes les joueuses
  (passes codées = passes déc. mesurées, P1-83) alors que la passe vers la buteuse juste avant le but était codée.
  `events.infer_assists` : passe réussie de la même équipe vers la buteuse, ≤ 5 s avant le but, même période, rien de
  codé entre les deux (hors entrées/sorties), hors penalty / tirs au but → passeuse du but (`passeuse_deduite`, liste
  des buts « (passe codée) ») ; passeuse saisie jamais remplacée. `tests/test_analytics_inferred_assist.py`.
  Reste : un but sans passe codée juste avant compte toujours « 0 » pour une équipe qui code ses passes (passe non codée
  ou action individuelle : indiscernable).
- [x] **P1-161** (passage 64) Contrôle 4b (buts en supériorité > supériorités codées) : le message citait les totaux du
  match (« 2 buts pour 6 supériorités ») alors que le défaut est par période (P1-127) → incohérent à la lecture. Il nomme
  maintenant chaque période en défaut (« P4 : 2 but(s) en supériorité pour 1 supériorité(s) codée(s) »).
  `test_missing_exclusion_message_names_the_period_not_match_totals`.
- [x] **P1-160** (passage 64) Défense : « Actions défensives (interc. + contres + duels gagnés) » affichait la somme dès
  qu'UN des trois types était codé (ex. « 7 » = contres seuls, interceptions et duels non codés) : lu comme un total
  complet. `report.defense_sum` : somme suivie de « (hors interceptions, duels : non codés) » ; aucun codé = « – ».
  Tests P2-60 / défense mis à jour (valeur gardée + mention), 2 nouveaux tests.
- [x] **P1-159** (passage 64) Passeuse identique à la tireuse (tir) ou à la receveuse (passe) : la buteuse recevait une
  passe décisive de sa propre action (liste des buts, joueuses, comparaison aux feuilles de totaux) ; le contrôle 4g
  disait « comptée à tort » sans l'empêcher. `events.load_events` garde la ligne, vide joueur2 (gardé dans
  `passeuse_identique`, CSV stocké inchangé) ; message 4g « non comptée ». `tests/test_analytics_self_assist.py`.
- [x] **P1-158** (passage 63) Feuille de totaux : buts en supériorité / contre-attaque du codage (P2-112) comptés sur les
  seuls tirs, alors que le rapport compte aussi les possessions de la situation terminées par un but (P1-76, plafonné
  P1-154) → faux écart « 2 sur la feuille, 0 dans le codage » quand la situation n'était codée que sur la possession.
  `box_score.compare_with_coding` applique maintenant la même règle. `test_situation_goals_also_read_from_possessions_like_the_report`.
- [x] **P1-157** (passage 63) Même chemin (rapport sans codage) avec seulement 2 ou 3 fenêtres de périodes détectées au
  tableau : tous les événements après la dernière fenêtre étaient mis dans la dernière période détectée à 0:00.
  `app_bridge.complete_period_bounds` : si des événements suivent la dernière fenêtre d'au moins la moitié d'une fenêtre
  moyenne, les périodes manquantes (jusqu'à 4) se partagent le temps restant (approximation, nombre de périodes ajoutées
  écrit dans le bandeau). Prolongations détectées (5e/6e fenêtre) toujours tronquées à 4 par `usable_period_bounds` :
  lacune notée. `tests/test_analytics_even_period_bounds.py`.
- [x] **P1-156** (passage 63) Rapport sans codage (événements vérifiés de l'appli) SANS fenêtres de périodes détectées :
  `_clock_from_second` tranchait la vidéo en périodes fixes de 8 min et bornait à P4 → sur une vidéo de match entière
  (60–90 min, arrêts de jeu), tout ce qui suit la 32e minute était entassé en P4 à 0:00 (instants identiques, faux
  « doublons probables », buts par période faux). `app_bridge.even_period_bounds` : vidéo > 4 périodes → 4 fenêtres égales
  du début au dernier événement (approximation dite dans le bandeau de `match_stats_routes._stats_source`) ; vidéo courte :
  inchangé. Revient sur la décision P1-25. `tests/test_analytics_even_period_bounds.py`.
- [x] **P1-155** (passage 63) Tir localisé HORS du bassin (au-delà de la marge 0,5 m de `Pool.inside`) : signalé par la
  cohérence mais compté dans les zones, la distance moyenne (« 27,1 m »), le choix de tir et les cartes (x = -2 rangé
  « 0-2 m »). Maintenant `events.drop_outside_positions` : tir compté partout, mais non localisé (position saisie gardée dans
  `position_saisie`, `qualite.tirs_hors_bassin`) ; appliqué dans `compute` et dans `cli.generate_report` (cartes, 3D,
  couverture) ; message de cohérence complété. `tests/test_analytics_outside_pool_shots.py`.
- [x] **P1-154** (passage 63) Buts d'une situation comptés AUSSI depuis les possessions « but » (P1-71/P1-76) jamais
  plafonnés par le score retenu (tirs « but ») : une possession 6c5 « but » sans tir « but » donnait « 4 buts en supériorité »
  pour 3 buts marqués (idem buts en contre-attaque, buts encaissés en infériorité, buts encaissés après perte). Fuzz 3 000 matchs :
  ~5 % des matchs aléatoires touchés. Correction : `advanced.per_period_max(..., cap=)` plafonne période par période par les buts
  marqués (tirs « but ») ; `_powerplay`, `transitions` (contre-attaques, buts après perte) idem. Somme des périodes = total
  conservée ; l'écart possessions / tirs reste signalé (`consistency` 3). `tests/test_analytics_situation_goals_cap.py`.
- [x] **P2-118** (passage 62) Issues de tir non ambiguës lues : « Scored » = but, « Over » / « Au-dessus » = hors cadre,
  « Bar » / « Montant » = poteau, « Block » = contré, « Keeper save » = arrêt (`app_bridge.ISSUE_SYNONYMS`). Restent refusées
  (ambiguës) : « Off », « On target », « Sauvé », « Raté ».
- [x] **P2-117** (passage 62) Colonne période « Penalties », « Shoot-out », « Séance de tirs au but », « Penalty shoot-out »
  = séance de tirs au but (avant : « période illisible », ligne rejetée) — `app_bridge.SHOOTOUT_PERIODS`.
- [x] **P2-116** (passage 62) Feuille de totaux : en-têtes anglais longs lus (« Penalties drawn », « Exclusions earned »,
  « Kick outs drawn », « Ejections drawn », « Sprints won », « Lost balls », « Time played », « Saves made », « Field
  blocks »…) — avant ignorés alors que les sigles (PD, ED) l'étaient. Restent non lus (ambigus) : « Kickouts »,
  « Ejections » seuls, « Blocked shots », « Offensive fouls ». `tests/test_analytics_box_score_english_headers.py`.
- [x] **P2-115** (passage 62) Catégories de buts des feuilles World Aquatics : types « Action goal », « Extra (player) goal »,
  « 5m goal », « Centre (forward) goal », « Counter goal » et situations « Action / Extra / 5m / Centre forward » rejetés
  comme inconnus → but + situation (`app_bridge.COMPOSITE_TYPES/SITUATION_SYNONYMS`) ; contradiction type/situation
  rejetée (jamais tranchée). Restent refusés : « Yellow/Red card » (cartons = bancs, pas joueuses), « Rebound »,
  « Contra foul ». `tests/test_analytics_import_wa_goal_types.py`.
- [x] **P2-113** (passage 61) Vocabulaire français de feuilles de club traduit sans ambiguïté : « Tir non cadré » /
  « Tir à côté » / issue « Non cadré » = hors cadre, « But marqué » / issue « Marqué » = but, « Bloc » = contre,
  « Exclusion définitive » = exclusion (`app_bridge.TYPE_SYNONYMS/COMPOSITE_TYPES/ISSUE_SYNONYMS`). Restent refusés (ambigus) :
  « Tir cadré », issue « Raté », « Ballon récupéré », « Remplacement ». `tests/test_analytics_import_french_vocabulary.py`.
- [x] **P2-114** (passage 61) Feuille de totaux : en-têtes français longs lus (« Pertes de balle », « Balles perdues »,
  « Penalties provoqués », « Buts marqués », « Tirs tentés », « Temps joué »…) — avant listés « non lus » (pertes perdues).
  « Exclusions subies » (commises ou provoquées ?) reste non lu et listé. `tests/test_analytics_box_score_french_headers.py`.
- [x] **P2-109** (passage 59) Feuille World Aquatics, bloc « Personal Fouls » (légende vérifiée sur
  waterpolo.sportresult.com) : CP/FP/DS/M6/CS/DE = exclusions commises par type → additionnées en « exclusions » (seulement
  sans colonne d'exclusions explicite, cases vides non lues), « P » = faute de penalty → penalties concédés (seulement avec
  ≥ 2 colonnes de type, sinon « P » reste non lu). Lacune du passage 58 tranchée : « EX » = exclusion DÉFINITIVE avec
  remplacement (S/N), PAS le total → jamais lu comme nombre, listé « EX (exclusion définitive S/N, pas le total…) » ;
  « RB » = rebonds (non lu, signalé). « TF » absent de la légende officielle : toujours non traduit.
- [x] **P2-110** (passage 59) Import d'un PDF (feuille de résultats officielle) : refus sec « seuls les fichiers .csv… ».
  Message dédié : PDF non lus (tableaux sur deux lignes d'en-tête, blocs par équipe : relecture non fiable), marche à
  suivre (copier le tableau dans un tableur → .xlsx/CSV, ou demander l'Excel). Lecture PDF non tentée sans vrai PDF de
  test (pypdf/pdfplumber absents de requirements.txt). `test_import_accepts_tsv_extension`.
- [x] **P2-111** (passage 59) Feuille World Aquatics : colonnes buts/tirs par situation lues — X = supériorité, PS = penalty,
  CA = contre-attaque → `buts_sup/tirs_sup`, `buts_pen/tirs_pen`, `buts_ca/tirs_ca` (nouvelles colonnes de la feuille
  importée, tableau du rapport, stockage). Seulement en contexte World Aquatics (≥ 2 types d'exclusion, ou X + PS + CA) :
  un « X » isolé reste non lu. Situation > total de la joueuse ou buts > tirs = ligne refusée et expliquée. A / C / D / 6m
  non lues (aucune statistique correspondante). Piste : comparer les buts en supériorité de la feuille au codage.
- [x] **P2-112** (passage 60) Buts par situation (supériorité, penalty, contre-attaque) de la feuille de totaux comparés au
  codage au total d'équipe, ainsi que les tirs par situation quand le codage contient des tirs non marqués
  (`box_score.compare_with_coding`, bloc « Écarts avec le codage »). Seulement si le codage saisit
  des situations pour l'équipe (au moins une action hors « jeu placé ») ; case vide = non lue : feuille < codage signalé
  seulement si la colonne est renseignée pour toutes les joueuses. `test_goals_by_situation_compared_with_coding_only_when_situations_are_coded`.

- [x] **P1-166** (passage 68) Rapport stats : (a) « plaque tournante » / « jeu articulé autour de la #N » nommait la
  1re joueuse saisie en cas d'égalité ou quand toutes les passes étaient ratées (ordre de saisie, pas un fait) → définie
  sur les passes RÉUSSIES données + reçues avec leader strict, sinon « non déterminée » ; tableau des liaisons vide
  remplacé par une phrase ; (b) « zone la plus rentable (≥ 4 tirs) : … (0/4) » quand une seule zone atteint 4 tirs ou
  sans but → plus citée (`advanced.passing`, `report.insights`, `report.pass_block`). Trouvé en relisant un rapport
  généré sur un match synthétique. Tests dans `tests/test_analytics_opponent_shot_and_plusminus.py`.
- [x] **P1-167** (passage 68) Point clé « N tirs après 20 s de possession … : tirs de fin de possession, souvent forcés »
  affirmé même quand ces tirs réussissaient MIEUX que les autres (57 % contre 52 % sur un match test) → comparaison aux
  tirs pris avant 20 s (≥ 3 tirs) : « moins réussis que les tirs pris plus tôt (X %) » ou « réussite au moins égale…,
  pas de signe de tirs forcés » ; fait seul sinon (`report.insights`). `tests/test_analytics_shot_timing.py`.
- [x] **P1-168** (passage 68) Supériorité / infériorité affichées « 0/0 » et « Buts encaissés en infériorité 0 » quand
  seuls des tirs « penalty » ou « contre_attaque » portaient une situation (aucune exclusion codée) : ces situations ne
  disent rien des exclusions → `S['situations_codees']` ne compte plus que exclusions et situations 6c5 / 5c6 ; famille
  de couverture « Partiel » dans ce cas ; message `situationsNonCodees` reformulé (`events.compute`,
  `advanced.coverage`, `report`). `tests/test_analytics_situations_not_coded.py`.
- [x] **P1-169** (passage 69) Possession saisie « supériorité » (6c5) sans exclusion adverse codée dans les 20 s
  précédentes (même période, ±2 s) : jamais signalée (seuls les tirs l'étaient, contrôle 4b2) alors qu'elle gonfle les
  occasions de supériorité → alerte « occasions de supériorité possiblement surcomptées » ; symétrique pour une
  possession « infériorité » sans exclusion de l'équipe. Seulement quand des exclusions sont codées (sinon 4b suffit)
  (`analytics/consistency.checks`). `test_powerplay_possession_without_recent_opponent_exclusion_is_flagged`.
- [x] **P1-170** (passage 69) Couverture des familles en contradiction avec le comparatif : « Défense, duels, pression
  ● Mesuré » au-dessus de « Interceptions (non codé) » (contres lus sur les tirs seulement) et « Supériorité,
  infériorité, transitions ● Mesuré » au-dessus de « Contre-attaques (non codé) » → « Partiel » tant qu'une composante
  manque (interceptions ou duels ; possessions sans situation) (`advanced.coverage`). Deux assertions anciennes
  (P1-44, P1-82 : « Mesuré ») passées à « Partiel » — but d'origine conservé (jamais « Non mesuré » à côté de chiffres
  affichés) et cas « Mesuré » complet ajoutés (`test_defense_family_measured_only_when_all_components_coded_p1_170`).
- [x] **P1-171** (passage 69) Points clés : « x % des tirs pris dans des zones à faible rendement » affirmé comme un
  fait du match, parfois juste à côté de « zone la plus rentable : 5-8 m aile » (zone comptée « faible rendement ») →
  « pris de +8 m ou des ailes à 5-8 m (zones habituellement moins rentables, penalties exclus) » (`report`).
  `test_low_yield_zones_are_named_as_a_general_reference_p1_171`.
- [x] **P1-172** (passage 70) « Finition ±x buts » / « Choix de tir » : référence = réussite des DEUX équipes réunies
  dans les mêmes zones (référence interne, à somme presque nulle) présentée comme « taux du match » sans le dire ; et
  sans tirs adverses localisés, la référence = la réussite de l'équipe elle-même → écart toujours « +0.0 » affiché
  comme une mesure. Formulation explicite ; écart masqué (`#choixTirNonCompare`) sous 5 tirs adverses localisés, part
  de tirs de +8 m / ailes conservée (`advanced.shot_selection` expose `tirs_localises_adverses`, `report`).
  `test_finishing_reference_is_internal_and_needs_opponent_shots_p1_172`.
- [x] **P1-173** (passage 71) « zone la plus rentable (≥ 4 tirs) » citée pour une zone à 1/4 (25 %) quand elle
  n'était que la meilleure de deux zones faibles. Elle doit maintenant dépasser strictement les autres zones à ≥ 4 tirs
  (égalité = rien) et la réussite moyenne des tirs localisés de l'équipe (`report.insights`).
  `test_most_profitable_zone_must_beat_other_zones_and_team_average_p1_173`.
- [x] **P1-174** (passage 72) Supériorité % : une exclusion adverse à moins de 20 s de la fin d'une période compte comme
  occasion (dénominateur) alors que le surnombre est écourté. Décision : la garder au dénominateur (convention des feuilles
  officielles : toute exclusion = une occasion, comparabilité avec les feuilles FFN/LEN), mais la dénombrer
  (`sup_occasions_fin_periode`, seulement dans les périodes sans possession 6c5 codée) et la signaler sous les tuiles de
  supériorité (`p.supFinPeriode`). `test_superiority_occasions_at_end_of_period_counted_and_flagged`,
  `test_superiority_end_of_period_not_flagged_when_period_uses_coded_possessions`.
- [x] **P1-175** (passage 72) Symétrique de P1-174 : une infériorité sur exclusion commise à moins de 20 s de la fin d'une
  période gonfle « infériorité défendue » (pas de but encaissé faute de temps). Dénombrée (`inf_occasions_fin_periode`)
  et signalée (`p.infFinPeriode`), dénominateur inchangé. `test_inferiority_at_end_of_period_flagged_as_defended_by_default`.
- [x] **P1-176** (passage 72) « Buts / possession 0.75 » affiché à côté de 4 possessions codées toutes terminées par une
  perte (buts codés sur les tirs, possessions incomplètes). Un but clôt une possession : si les buts des périodes à
  possessions codées dépassent les possessions pouvant finir par un but (issue autre que perte, tir raté, fin_30s, fin_periode), le ratio
  n'est plus affiché (« – ») et l'écart est expliqué sous le comparatif (`p.bppIncoherent`,
  `buts_par_possession_incoherent`). `tests/test_analytics_goals_per_possession_coherence.py`.
- [x] **P1-177** (passage 73) Contrôle 4c « tir(s) de penalty pour 0 faute(s) de penalty » disait « penalties obtenus
  sous-comptés » alors que, depuis P1-72, le comparatif et la défense affichent le max (fautes, tirs) : message corrigé
  (seules les fautes personnelles adverses sont sous-comptées). `test_penalty_check_does_not_claim_team_penalties_are_undercounted_p1_177`.
- [x] **P1-178** (passage 73) Contrôle 4j « tir alors que la dernière possession codée est adverse » : une possession
  adverse codée au MÊME instant que le tir (relance après arrêt, rebond — cas très courant) était prise pour la dernière
  possession → 29 faux signalements sur un match synthétique complet. Égalité d'instant traitée comme
  `advanced.shot_timing` (possession de la tireuse prioritaire, possession adverse simultanée = celle qui suit) ; même
  règle pour le contrôle 4j-bis des temps morts. `test_opponent_possession_starting_at_shot_instant_is_not_an_orphan_shot_p1_178`,
  `test_timeout_same_instant_as_own_possession_not_flagged_p1_178`.
- [x] **P1-179** (passage 73) Contrôle P1-169 (possession 6c5 / 5c6 sans exclusion) : seule une exclusion ≤ 2 s après le
  début de la possession était acceptée ; une possession commencée à 6c6 puis codée « superiorite » en entier après une
  exclusion survenue PENDANT la possession était signalée à tort. Fenêtre étendue jusqu'à la possession suivante de la
  période (sinon 35 s) via `consistency._excl_covers` ; message « … ni pendant la possession ».
  `test_exclusion_during_powerplay_possession_justifies_it_p1_179`.
- [x] **P1-180** (passage 73) Codage des seules possessions (issues « but », « tir_rate », sans lignes de tir) : en-tête
  « 0 – 0 » sans explication, « Tirs 0 », « 0.00 but / possession » et « 0.00 tir / possession » à côté de possessions
  « but ». Désormais : bandeau sous le score (`#butsPossessions`, score des possessions et buts sans tir « but »,
  jamais ajoutés en silence au score : buteuse inconnue), « Tirs (non codé) », buts / tirs par possession comptés au
  minimum sûr période par période (`per_period_max` tirs vs issues de possession). Score, liste des buts et
  contre-attaques converties restent ceux des tirs codés (P1-154). `tests/test_analytics_possession_goals_p1_180.py`.
- [x] **P1-181** (passage 73) « Exclusions obtenues (non codé) » à côté de 7 possessions « Exclusion obtenue » (codage sans
  lignes « exclusion ») : exclusions obtenues / commises d'équipe = `per_period_max(lignes, possessions
  « exclusion_obtenue »)` (comme les penalties P1-87), par période aussi ; `S['exclusions_mesurees']` (rapport, exports
  CSV équipes / périodes via le pseudo-type `exclusion_poss`). Message 3b corrigé (seules les fautes personnelles — et
  possiblement les occasions de supériorité — restent sous-comptées). `tests/test_analytics_exclusions_from_possessions_p1_181.py`.
- [x] **P2-129** (passage 74) Bonnet « GB » / « GK » / « Gardienne » (joueur, ou colonne gardienne des tirs adverses)
  importé tel quel : compté comme une joueuse à part, ou signalé à tort comme « nom » de joueuse. Contrôle de cohérence
  dédié (`consistency.KEEPER_LABELS`) : « gardienne probable — bonnet 1 ou 13 indiscernable : remplacer par son numéro » ;
  jamais converti automatiquement. `tests/test_analytics_keeper_label_p2_129.py`.
- [x] **P2-140** (passage 79) Import des exports JSON d'outils de codage (`analytics/json_events.py`) : liste d'objets, ou
  objet contenant UNE liste d'objets (clé « events », « actions », « data »… ou seule liste). Chaque objet = une ligne CSV
  (mêmes synonymes / validation / rejets) ; sous-objet aplati d'un niveau (« team.name » -> « team ») ; liste à plusieurs
  valeurs -> action rejetée et listée (jamais choisie) ; JSON illisible, ambigu (plusieurs listes) ou sans liste expliqué.
  `.json` accepté par la route d'import et les trois formulaires. Les projets LongoMatch / Dartfish natifs (formats
  propriétaires imbriqués) restent non lus : non vérifiables sans fichier réel. `tests/test_analytics_json_events.py`,
  `test_import_accepts_json_event_list`.
- [x] **P2-142** (passage 80) Exports JSON : drapeaux booléens de situation (« powerPlay: true », « isCounterAttack »,
  « manDown », « fastBreak »…) étaient listés « colonnes ignorées » (tirs comptés en jeu placé). `json_events._apply_flags` :
  drapeau vrai -> colonne situation existante du fichier (« phase »…) ou « situation » quand l'action n'en porte pas ;
  situation plus précise écrite (penalty, centre…) gardée ; deux drapeaux vrais différents ou drapeau contredisant
  « even / 6v5… » -> action rejetée et listée (jamais choisi) ; drapeau faux muet. `tests/test_analytics_json_events.py`.
- [x] **P2-143** (passage 80) « penalty: true » / « isPenalty » / « fiveMeter » lu SEULEMENT sur un tir ou un but
  (situation penalty, prioritaire sur un drapeau d'effectif : penalty tiré en supériorité) ; sur une faute / exclusion
  (provoqué ou concédé ?) non lu, colonne listée ignorée ; contredisant une situation écrite « even » -> action rejetée.
  `test_penalty_flag_is_read_on_shots_only_p2_143`, `test_penalty_flag_contradicting_written_situation_rejects`.
- [x] **P2-144** (passage 80) Durées ISO 8601 (« PT5M32S », « PT45.5S », « PT1H2M3.5S »), fréquentes dans les exports
  JSON / API, étaient rejetées (« chrono illisible », « video_s illisible » : le « S » final était pris pour l'unité).
  `app_bridge._iso_seconds` : chrono restant, temps écoulé et instant vidéo les lisent ; un chrono ≥ 1 h reste refusé.
  Vaut aussi pour CSV / XML. `test_iso_8601_durations_are_read_p2_144`.
- [x] **P1-187** (passage 86) Page « Mon équipe » (`my_team.html`) : sans bilan de saison enregistré, elle affichait
  un bilan inventé par défaut (« 12 matches · 10 wins · 2 losses · 166 GF · 119 GA », « #— »). Remplacé par « Bilan
  détaillé indisponible » ; page traduite (P2-171 : jours d'entraînement, domicile / extérieur, statuts d'effectif,
  postes). Assertions de `test_v6.py` / `test_v7.py` passées au français (« Lundi », « Jeudi », mêmes horaires). Test.
- [x] **P1-188** (passage 87) `static/i18n.js::t` renvoyait la CLÉ quand elle manquait aux dictionnaires : `apply`
  remplaçait alors le texte rendu par le serveur par la clé brute (ex. `review.<phase>.objective` d'une phase absente du
  dictionnaire, `dim.<nom>`, clés de lacunes de recherche, `transfer.<type>`). `apply` passe par `lookup` (sans repli sur
  la clé) : une clé absente garde le texte serveur ; `t()` public inchangé. `tests/test_i18n_agreement.py` (vrais scripts
  exécutés dans Node avec un DOM minimal).
- [x] **P2-172** (passage 87) Accords perdus côté navigateur (lacune passage 86) : 18 compteurs accordés par le serveur
  (`{{ 'x' if n >= 2 else 'y' }}`) portant `data-i18n` étaient réécrits au pluriel fixe (et parfois faux : « passes
  enregistrées » pour « passages ») par `i18n.js`, `i18n-v122.js`, `i18n-v122-locales.js`, `i18n-v123.js`. Marqués
  `data-i18n-agree` (historique, intelligence du match, répertoire et profil joueuse) ; en français les 4 scripts les
  laissent intacts, les autres langues restent traduites. Test de garde : tout compteur accordé + `data-i18n` est marqué.
- [x] **P2-173** (passage 87) En français, le dictionnaire du navigateur réécrasait le texte français rendu par le serveur
  (123 écarts : « Aucune passe automatique » pour « Aucun passage », « Non établi » pour une préférence, « Ouvrir
  l'intelligence du match »…), défaisant les traductions des passages 84–86 ; à l'inverse `base.html` (menu, bandeaux)
  et `tactical_chess.html` rendaient de l'ANGLAIS côté serveur (menu « Analyze / Dashboard / Log out » sans JavaScript ou
  avant chargement). Règle commune `i18nSet` dans `i18n.js`, `i18n-v122.js`, `i18n-v122-locales.js`,
  `i18n-v122-chess.js`, `i18n-v123.js` : en français le texte serveur fait foi (restauré seulement s'il avait été
  remplacé par une autre langue) ; autres langues traduites comme avant. 45 textes serveur passés au français (menu,
  tablette tactique, titre de la page connaissances ; assertion `test_v4` passée au français). Tests : retour en
  français restauré, garde « aucun gabarit ne rend le texte anglais d'une clé » (dictionnaires lus dans Node).
- [x] **P2-174** (passage 87) Placeholders : `i18n.js` posait `t(clé)` (donc la clé brute « registry.placeholder » quand
  elle n'était que dans `i18n-v122.js`) puis `i18n-v122.js` réécrasait le texte français du serveur. Même règle
  (`i18nSetPh`) : en français le placeholder du serveur fait foi, jamais de clé brute. Test.
- [x] **P2-175** (passage 87) Tablette tactique (`/tactical-chess`) : tout le contenu (`services/tactical_chess.py` :
  défenses, objectifs, contre-réponses, éléments vidéo à observer, principe) était en anglais et la pastille affichait
  « LOW preuves ». Contenu traduit (vocabulaire water-polo : repli, piston, contre, poste haut, passe mouillée),
  `confidence_label` (« Confiance faible / moyenne / élevée ») ; assertions `test_v10` au français (même exigence :
  arbre de décision, pas un schéma garanti, éléments vidéo nécessaires). Test.
- [x] **P2-176** (passage 87) Simulateur (`/simulation`) : avertissement « Exploratory probabilistic manager projection… »
  en anglais et statuts bruts (« PROVISIONAL », « PARTIAL_CURRENT », « RESEARCH_REQUIRED ») affichés. Avertissement
  traduit (`services/simulation.py`), statuts via `evidence_label` (4 libellés ajoutés à `services/rating_labels.py`).
  Assertions `test_v10` au français (exploratoire, ni un modèle de pari) + statuts bruts absents. Test.
- [x] **P2-182** (passage 94) Habitudes de marque (`services/team_scoring_patterns._current_side_report`) : « Voie de but
  dominante » et « Pertes concentrées dans une phase » pouvaient désigner « Phase non renseignée » (= simple absence de
  codage) ; « 6v5 productif / peu productif » divisait les buts tagués phase 6v5 par les démarrages 6v5 tagués (deux
  codages indépendants → > 100 % ou buts sans démarrage). Désormais phase « auto » exclue, et taux 6v5 = démarrages suivis
  d'un but de la même équipe dans la fenêtre de 35 s (avant le démarrage suivant), comme la lecture tactique.
  Test `tests/test_team_scoring_patterns_phases.py` (sqlalchemy requis : CI).
- [x] **P2-181** (passage 94) Découpage par période du rapport « ultimate » (`services/ultimate_analytics.period_report`) :
  `period=1` et `period=Q1` (saisies mélangées : formulaire rapide = « 1 », notes manuelles = « Q1 ») donnaient DEUX
  lignes pour le même quart-temps. Clé normalisée (`Q`/`P`/zéros initiaux retirés, TAB = SO, prolongation = OT).
  Test `test_period_report_merges_aliases_of_the_same_quarter`.
- [x] **P2-180** (passage 93) Cartes de chaleur du suivi (`tracking3d/stats.heatmap`) sur un segment contenant la
  mi-temps : positions brutes → une joueuse « occupait » les deux buts. Positions de la 2ᵉ mi-temps tournées de 180°
  (orientation de la 1ʳᵉ mi-temps), dit dans `resume.json` (`cartes_chaleur`) et sous la planche (`#t3dHeatSide`).
  Test `tests/test_tracking3d_heatmap_halftime.py`.
- [x] **P2-178** (passage 88) Simulateur (`services/simulation.py`, `match_simulation.html`) encore en partie en anglais :
  facteurs (« Historical results prior », « Home/away history », « Recruitment / selection impact », « Roster
  continuity »), classes de compétition (« Senior international · world elite »…), notes de recrutement, poste par
  défaut « Role to confirm » affiché brut. Traduits ; poste affiché via `role_label` (ajout « role to confirm »,
  « senior international »). Valeurs « Role to confirm » en base inchangées (comparées ailleurs). `test_v11_simulation`
  passé au français (même exigence) + garde anti-anglais ; test `test_rating_labels`.
- [x] **P2-177** (passage 87) Messages d'erreur renvoyés à l'utilisateur en anglais sur le parcours import / capture
  YouTube / codage (« Login required », « Selected team is not available… », « Capture chunk out of order… »,
  « Browser capture exceeds… », « Player does not belong… », « Video source file is missing. », « Match not found »…) :
  ~45 messages traduits (toutes les routes `*_routes*.py`, `main`, `services/capture_chunks`, `url_analysis_routes`,
  `analysis_product_routes`, `main`…). Assertion `test_extended` (« does not belong ») passée au français (« appartient
  pas »). Test de garde sur toutes les routes + 4 services de capture.
- [x] **P2-170** (passage 86) Calendrier (`/calendar`) en anglais côté serveur, statut des matchs brut : traduit, statut
  via la macro commune `_match_status.html` (comme la liste des matchs), lien « Analyser un match ». Test de source.
- [x] **P2-169** (passage 86) Page d'accueil publique (`index.html`, route `/` hors mode local) en anglais, sans lien
  direct vers « Analyser un match » et avec une note « 82 /100 » décorative non signalée : traduite, bouton « Analyser un
  match » pour une personne connectée, les 3 entrées (vidéo, plusieurs parties, fichier de stats, YouTube) annoncées,
  note marquée « exemple », mention « à vérifier » des détections vidéo. `test_core.py::test_home` : même exigence en
  français.
- [x] **P2-168** (passage 86) Répertoire des joueuses (`/player-intelligence`) et dossier Équipe de France
  (`/france-intelligence`) en anglais côté serveur : traduits (accords, postes, statuts d'effectif, mesures et groupes via
  `metric_label` / `metric_group_label`, « /match » au lieu de « /game »). Assertions de `test_v9.py` / `test_v10.py`
  passées au français (« passes clés », « ballons au poste »). Test de source.
- [x] **P2-167** (passage 86) Profil joueuse unifié (`/profiles/players/{id}`, cible des liens du mercato et des
  rapports) entièrement en anglais côté serveur : `unified_player_profile.html` traduit (accords des compteurs, postes,
  dimensions non notées, zones / côté de tir, niveaux de source via les libellés de P2-164), lacunes de recherche et statut
  de club par défaut de `services/player_biography.py` en français. Assertions de `test_public_player_evidence.py` et
  `test_audit_fixes.py` passées au français (mêmes exigences, « 100 % des tirs localisés »). Test de source.
  Complément : portée de la note publique (« single-stat public evidence »…) affichée en français via `evidence_label`
  (valeur interne inchangée, testée par `test_public_rating_v3.py`).
- [x] **P2-166** (passage 86) Analyse approfondie du match (`match_intelligence.html`) : section « dossier de séance
  vidéo » et liste des séquences clés restées en anglais (« VIDEO SESSION PACK », « WHAT TO WATCH », « No clip yet »…),
  alors que les textes du service (`tactical_media_routes.py`) sont déjà français. Traduites, accords but/tir/passe/perte,
  clés `data-i18n` conservées. Test de source dans `test_rating_labels.py`.
- [x] **P2-165** (passage 86) Historique des analyses (`/analysis-history`, « Mes analyses ») rendue en anglais par le serveur
  (traduite seulement après coup par `static/i18n-v122.js` : page anglaise sans JavaScript ou avant chargement). Textes en français côté serveur,
  accords (0 et 1 au singulier), statut des passages via `run_status_label`, détails des passages vision / auto en
  français (`extensions.py`, « candidats d'événements (à vérifier) »). Corrigé au passage les accords de P2-164
  (« 0 tir localisé », règle `services/accords.py`). Test de rendu dans `test_rating_labels.py`.
- [x] **P2-164** (passage 86) Pages de scouting reliées aux joueuses encore en anglais : dossier joueuse
  (`player_intelligence_detail.html`), couverture des preuves (`evidence_coverage.html`), mercato (`transfer_watch.html`).
  Textes traduits côté serveur ; mesures, groupes, zones de tir, niveaux de source / statuts via `metric_label`,
  `metric_group_label`, `zone_label`, `evidence_label` (`services/rating_labels.py`, valeur inconnue rendue lisible sans
  déduction) ; accords « 1 tir localisé ». Clés `data-i18n` conservées (multilingue). Test de rendu dans
  `test_rating_labels.py` ; assertion « Evidence coverage » de `test_team_evidence_coverage.py` passée au français.
  Vérifié au passage : `analysis_result.html` (route `/analysis/result` de `analysis_product_routes`) est bien masqué par
  `clean_analysis_result` (enregistré avant via `install_priority_analysis_routes`) → gabarit mort, gardé car testé (P3).
- [x] **P2-163** (passage 85) Laboratoire vision (`/matches/{id}/vision`, pré-analyse d'une vidéo importée) en anglais :
  page traduite (types de vidéo « Match complet (probable) », zones du tableau, confiance), limites et motif des moments
  (`services/vision_baseline.py`) en français, la mention « à vérifier » conservée. `test_vision.py` (mêmes assertions en
  français).
- [x] **P2-162** (passage 85) Rapport principal (`analysis_result_clean_v2.html`, cœur des 3 parcours) : candidats
  automatiques et événements affichés « Goal Candidate » / « Shot On Target » (valeur interne en titre anglais), confiance
  « LOW » / « HIGH » brute, confiance des périodes brute. Libellés via `event_label` (« But candidat (à vérifier) ») et
  `confidence_label_fr`, installés dans `analysis_product_routes.TEMPLATES` ; idem rapport portable (`report.html`, export).
  `test_rapport_principal_libelles_francais_candidats_p2_162`.
- [x] **P2-161** (passage 85) Interpréteur automatique (`/matches/{id}/autonomy`, lien du rapport coach) en anglais :
  `templates/autonomy.html` traduit (candidats via `event_label` « … (à vérifier) », confiance traduite), textes produits par
  `services/autonomous_engine.py` (changement de période, activité visuelle « jamais comptée comme un but », niveau
  d'autonomie, règle d'honnêteté) et par `main.run_autonomous_analysis` (sifflet candidat, limites) en français. Les analyses
  déjà enregistrées gardent leur texte d'origine (JSON stocké). `test_interpreteur_automatique_en_francais_p2_161`.
- [x] **P2-160** (passage 85) Rapport coach (`/matches/{id}/report`, bouton « Rapport » de la page du match et de l'espace
  d'analyse) en anglais : synthèse (`services/reporting.py`, accords via `nb`), indicateurs, qualité des données, candidats
  automatiques (libellé « But candidat (à vérifier) » via `event_label`, confiance traduite) et types de rapports traduits ;
  valeur absente affichée « — ». `test_rapport_coach_en_francais_et_candidats_signales_p2_160`.
- [x] **P2-158** (passage 85) Moteur tactique (`services/tactical_engine.py`, utilisé par la page du match, l'analyse
  approfondie, `/tactics`, le snapshot produit et les séquences) entièrement en anglais : indicateurs, remarques, résumés de
  phase (« 1 tagged sequences »), libellés « Power Play », limites et grille de recherche rédigés en français accordé
  (`services/accords.nb`), libellés de phase via `phase_label`, contexte de score traduit ; codes de confiance inchangés
  (affichés via `confidence_label_fr`, « HIGH CONFIDENCE » ajouté) ; `templates/tactics.html` traduit (tonalités, tableau).
  `test_moteur_tactique_en_francais_p2_158`, `test_v4.py` (mêmes assertions en français). Reste : `TACTICAL_LIBRARY`
  (principes / schémas de `research_knowledge.py`) en anglais → P2-159.
- [x] **P2-159** (passage 85) Bibliothèque tactique (`services/research_knowledge.py::TACTICAL_LIBRARY` : principes, schémas,
  « à prouver par le suivi ») en anglais, affichée sur `/tactics` et la page d'analyse approfondie : traduite, clés de phase et
  de rubrique inchangées. `test_bibliotheque_tactique_en_francais_cles_stables_p2_159`.
- [x] **P2-157** (passage 85) Textes produits par `/api/matches/{id}/performance` (page d'analyse approfondie et rapport
  `analysis-metrics-surface.js`) en anglais : dimensions d'équipe (`key` anglaise stable + `label` français), motifs
  « Need at least 3 tagged shots… », préférence de tir (« Origine côté gauche », « Cible haute à droite », constante
  `NO_SHOT_PREFERENCE` partagée avec `performance_routes`), champs d'affichage `confidence_display` / `role_display` ; textes
  JavaScript de la page traduits. `test_v12_2_performance.py` (clé ET libellé vérifiés, même exigence).
- [x] **P2-156** (passage 85) Page « analyse approfondie » du match (`/matches/{id}/intelligence`, lien « Toutes les joueuses »
  de la page du match) : titres, états vides et limites encore en anglais hors des clés `data-i18n` (« MATCH READ », « What
  AquaMetric is not claiming », « losses · opponent shots », phases « Power Play ») : traduits, accords, phases via
  `phase_label` (ajouté aux globales Jinja). Reste en anglais : textes produits côté navigateur par `/api/matches/{id}/performance`
  (P2-157 à faire) et remarques du moteur tactique. `test_page_intelligence_du_match_titres_francais_p2_156`.
- [x] **P2-155** (passage 85) Pages équipes (`/teams`, `/teams/{id}`, passage obligé pour créer les joueuses) en anglais
  (« Your squads », « Add player », catégories « Women / Men ») et redirection `?club_exists=` sans aucun message : textes
  traduits, catégories affichées « Féminin / Masculin / Mixte / autre » (valeurs envoyées inchangées), club déjà existant
  signalé et présélectionné, poste en libellé français. `tests/test_rating_labels.py::test_categorie_et_pages_equipes_en_francais_p2_155`.
- [x] **P2-154** (passage 85) Pages joueuses (`/players`, `/players/{id}`) et évaluation des joueuses en anglais (« PLAYER
  PROFILE », dimensions « Attack / Defence », confiance « LOW SAMPLE », points forts « … supported by tagged actions »,
  « action(s) ») : `services/ratings.py` rédige résumé / points forts / axes / note physique en français accordé (clés
  internes `confidence_label` / `rating_band` / dimensions inchangées pour exports et tests) ; `services/rating_labels.py`
  (dimensions, confiance, bilan, poste — « AI to infer » = « Poste à confirmer », poste inconnu laissé tel quel) installé
  comme globales Jinja (`main.templates`, `extensions.TEMPLATES`) ; `players.html`, `player_detail.html`, bloc évaluation de
  `match_intelligence.html` et confiance de `match_detail.html` traduits. `tests/test_rating_labels.py`, `test_extended.py`
  (en-tête français, même exigence).
- [x] **P2-153** (passage 84) Page du match : listes « Événement » / « Phase », chronologie et séquences tactiques
  affichaient les valeurs internes (« Shot On Target », « Power Play »). `services/event_labels.py` (réutilise
  `video_action_schema.EVENT_LABELS` + exclusion / coup de sifflet, phases 6c6 / 6c5 / 5c6…) ; valeurs envoyées inchangées ;
  type inconnu = valeur lisible. `tests/test_event_labels.py` (chaque type de `main.EVENT_TYPES` / `PHASE_TAGS` a son libellé).
- [x] **P2-152** (passage 84) Liste des matchs (`/matches`, entrée « Matchs » du menu principal, `templates/matches.html`) en
  anglais avec la source brute (« upload », « none ») : traduite, source lisible (Fichier importé / YouTube / Lien en ligne /
  Aucune), liste vide = lien vers une première analyse et rappel des 3 entrées. `tests/test_extended.py` : en-tête français.
- [x] **P2-151** (passage 84) Page du match (`/matches/{id}`, `templates/match_detail.html`) encore presque entièrement en
  anglais (« Video & analysis pipeline », « Add verified event », « PLAYER RATINGS », « goal(s) · shot(s) », « STUDY MEDIA »…)
  alors que tout le parcours est en français : textes visibles traduits, accords (« 1 but · 3 tirs », « 2 actions
  attribuées »), valeurs de formulaire inchangées. `tests/test_flow.py` adapté aux libellés français (même exigence :
  titre de l'évaluation + 3 dimensions affichées).
- [x] **P2-150** (passage 83) CSV avec deux colonnes pour le type ou l'issue (« Issue » ET « Result », exports fusionnés à
  la main) : la 2ᵉ était listée « non lue » et ses valeurs perdues (tir rejeté « issue manquante », contradiction jamais
  vue). Elle complète maintenant les cases vides ; deux valeurs de sens différent sur une ligne = ligne rejetée avec les
  deux valeurs (jamais tranché). Situation exclue (« Phase » peut dire autre chose). 
  `test_csv_second_issue_column_fills_and_contradictions_rejected`.
- [x] **P2-149** (passage 83) Exports JSON hétérogènes : un objet « type / result / period », un autre « action / outcome
  / quarter » ; la colonne « action » n'était pas lue (« type » existe dans le fichier) et l'action rejetée « type inconnu
  '' ». Chaque objet est maintenant aligné sur la colonne du fichier pour le même rôle (type, issue, situation, équipe,
  période, chrono ; joueuse / bonnet exclus à cause de leur priorité). `test_objects_with_different_key_names_are_aligned`.
- [x] **P2-148** (passage 83) « Goal » codé avec une issue contradictoire (« Saved », « Missed », « poteau ») ou inconnue :
  avant « type inconnu 'but' » (trompeur), maintenant « but codé avec l'issue de tir « arret » contradictoire — coder soit
  un tir d'issue arret, soit un but sans issue » (ou « issue inconnue »). Jamais tranché : ligne toujours rejetée.
  `test_goal_with_contradictory_issue_explained`.
- [x] **P2-147** (passage 82) Exports JSON : liste d'étiquettes libres (« tags / labels / qualifiers: [Shot, Goal, 6v5] »)
  rangée dans type / issue / situation SEULEMENT si chaque étiquette est un mot connu du vocabulaire (types, issues dont
  « drawn / committed », situations, drapeaux) et qu'UNE seule répartition est possible (une étiquette par colonne,
  colonne déjà écrite dans l'objet exclue, type obligatoire s'il manque : « [Goal, Man Up] » = tir, but, supériorité).
  Sinon action rejetée avec le motif (étiquette inconnue, deux étiquettes pour une colonne, plusieurs répartitions) ;
  une contradiction de sens (« [Goal, Saved] ») reste rejetée par la lecture CSV. Autres listes multi-valeurs (deux
  joueuses) toujours rejetées. Tests `test_tag_list_*`, `test_other_multi_value_lists_still_rejected`.
- [x] **P2-146** (passage 81) Exports JSON : drapeaux de situation rangés dans un sous-objet (« context: {powerPlay: true} »,
  « flags: {isCounterAttack: true} ») étaient listés « colonnes ignorées » (tir compté en jeu placé). `json_events._bool_items`
  les lit comme les drapeaux de premier niveau (mêmes refus si contradiction). `test_nested_situation_flags_are_read_p2_146`,
  `test_nested_flags_contradictions_reject_never_choose_p2_146`.
- [x] **P2-145** (passage 80) Fichier qui porte « chrono » ET « temps écoulé » selon les lignes (JSON aux clés variables) :
  une ligne sans chrono était rejetée « chrono invalide » ; elle prend maintenant son temps écoulé (converti comme P2-52),
  une ligne qui porte les deux garde le chrono. `test_clock_or_elapsed_per_action_in_one_file`.
- [x] **P2-141** (passage 79) En-têtes camelCase (« gameClock », « teamName », « capNumber », « eventType », « videoTime »),
  courants dans les exports JSON / API, n'étaient pas reconnus (« colonnes obligatoires absentes »). `_canon_header` les
  découpe SEULEMENT si la forme découpée est une colonne ou un synonyme connu (« myCustomField » reste tel quel).
  Vaut aussi pour CSV et groupes XML. Aller-retour vérifié : le JSON de `GET /api/matches/{id}/codage` se réimporte à
  l'identique. `test_camel_case_keys_are_read_p2_141`, `test_round_trip_of_the_app_own_json_export`.
- [x] **P2-139** (passage 78) Timeline XML avec segments de période (instances « Q1 », « 2nd Quarter »… sans libellé,
  courantes dans Sportscode) : avant, chacune était rejetée « periode manquante » et comptée comme clip (« durée médiane
  580 s »). Maintenant ce ne sont plus des actions ; une action SANS période dont le début tombe dans exactement un
  segment reçoit cette période (dit dans « à vérifier ») ; hors segment = toujours rejetée ; un libellé « Period » de
  l'action l'emporte. Clips de plus de 60 s exclus de la durée médiane P1-184. Le chrono reste exigé.
  `test_period_segments_are_not_actions_and_date_the_actions_p2_139`.
- [x] **P2-138** (passage 78) Import : « Miss » / « Missed shot » codé comme TYPE (bouton de timeline) = tir hors cadre,
  même lecture que l'issue « Miss » déjà en place (avant : « type inconnu 'miss' ») ; « Miss » + « Goal » reste rejeté.
  `tests/test_analytics_import_miss_type_p2_138.py`.
- [x] **P2-137** (passage 78) Import : exports espagnols / italiens (Nacsport, feuilles de clubs) — en-têtes « Equipo /
  Squadra », « Jugador / Giocatrice », « Periodo / Cuarto », « Acción / Azione », « Resultado / Esito », « Tiempo restante /
  Tempo rimanente », « Asistencia », « Portero » ; types (Tiro, Gol, Expulsión, Pérdida, Robo, Tiempo muerto, Pase,
  Posesión…), issues (Gol, Parada, Fuera / Fuori, Poste / Palo, Bloqueado), situations (Superioridad, Contraataque,
  Contropiede…). « Tiempo » / « Tempo » seuls : consigne P2-87 (jamais devinés) ; « Penalti », « Recuperación » refusés.
  `tests/test_analytics_import_spanish_italian_p2_137.py`.
- [x] **P2-136** (passage 78) Timeline XML : bouton = bonnet de la joueuse (« #7 », « 7 Dupont », « Dupont (7) ») quand type et
  équipe viennent de groupes et qu'aucun groupe joueuse n'existe : bonnet mis en colonne joueur (nom en note) au lieu
  d'une note seule (joueuses perdues). Seulement si TOUS les boutons sont des bonnets. `test_analytics_timeline_xml_buttons.py`.
- [x] **P2-135** (passage 78) Timeline XML sans groupe équipe ni groupe action, boutons « Lyon Shot » / « Exclusion - Nice » :
  découpés en équipe + action quand le début ou la fin du nom est EXACTEMENT un nom d'équipe saisi pour le match (ou A/B) ;
  équipe inconnue = ligne rejetée (avant : fichier entier refusé). `timeline_xml._split_team_button`.
- [x] **P2-134** (passage 78) Timeline XML refusée pour la seule colonne équipe (ou type) : la consigne ajoutée parlait de
  groupes « Period » / « Clock » déjà présents (trompeur). Consigne propre à la colonne manquante (`merge_csv_files`).
- [x] **P2-133** (passage 77) Import : cartons (« Yellow / Red card », « Carton rouge »), rebonds (« Rebound », offensif
  ou défensif ?) et « Misconduct » rejetés avec la raison et la façon de coder (`app_bridge.UNCOUNTED_TYPES`) au lieu de
  « type inconnu ». `tests/test_analytics_import_uncounted_types_p2_133.py`.
- [x] **P2-132** (passage 77) Import : « Sprint » / « Swim off » + issue « Lost » / « Perdu » = sprint gagné par l'autre
  équipe, noté « sprint perdu par n » (avant : ligne rejetée) — même lecture et même dédoublonnage que le type « Sprint
  lost » (P1-143). `tests/test_analytics_import_sprint_lost_issue_p2_132.py`.
- [x] **P2-131** (passage 77) Import : situations « 6 on 5 », « 5 vs 6 », « 6 vs. 4 », « 5 contre 5 », « 4 against 6 »
  lues comme « 6c5 » (avant : situation inconnue, ligne rejetée) ; « Exclusion with substitution » / « EWS » = exclusion de
  l'équipe de la ligne, notée « exclusion avec remplacement » (« Misconduct » seul reste refusé : peut survenir hors jeu) ;
  issue « 20s » / « 20 sec » d'une exclusion vidée (avant gardée telle quelle dans le codage).
  `tests/test_analytics_import_situation_on_p2_131.py`.
- [x] **P2-130** (passage 77) Import : « Penalty » + « Committed / Concédé » = penalty concédé par l'équipe de la ligne ;
  + « Drawn / Obtenu / Won » = penalty obtenu (faute de l'autre équipe, règle P1-139) — avant rejeté « type inconnu
  'penalty' ». « Penalty » sans issue (ou issue inconnue) : message qui dit l'ambiguïté (tir ? concédé ? obtenu ?).
  Issues de tir ambiguës (« Raté », « Manqué », « Cadré », « Off », « On target », « Sauvé », « No goal ») et issue
  absente : message qui nomme l'ambiguïté (`app_bridge.AMBIGUOUS_SHOT_ISSUES`), liste attendue conservée ; jamais devinées.
  `tests/test_analytics_import_penalty_ambiguous_p2_130.py`.
- [x] **P1-183** (passage 74) Codage des seules possessions : possessions « but » en contre-attaque / supériorité
  ramenées à 0 par le plafond P1-154 (aucun tir « but » dans la période) → « 2 contre-attaques, 0 but » sans explication.
  Plafond conservé (cohérence avec le score affiché) ; `events.compute` dénombre les buts écartés
  (`buts_situation_hors_score`) et le bandeau `#butsPossessions` les annonce par équipe (« … plafonnés aux tirs « but »
  codés (Lyon : 1 en supériorité et 1 en contre-attaque) »). `test_capped_situation_goals_from_possessions_are_explained_p1_183`.
- [x] **P1-182** (passage 73) Couverture « Fautes, exclusions, penalties ● Mesuré » avec seulement des fautes ordinaires /
  penalties codés, au-dessus de « Exclusions commises – » : famille « Partiel » sans exclusion codée (ni possession
  « exclusion_obtenue »), règle P1-170. Penalties et fautes ordinaires non exigés (zéro est fréquent). Deux assertions
  de `test_analytics_penalty_measured.py` passées de « Mesuré » à « Partiel » (intention P1-82 conservée : jamais
  « Non mesuré »). `test_fouls_family_partial_without_any_exclusion_p1_182`.
- [x] **P1-209** (passage 104) Rapport statistique, « Définitions » : « Périodes de 8 min » écrit en dur, faux pour un
  match de jeunes (4 x 7 / 4 x 6, `period_s` réglé) ou une prolongation de 3 min. `report.periods_note` (durée réglée,
  « 7 min 30 s », prolongations mentionnées seulement si codées) ; `cli.generate_report` passe `period_s`/`overtime_s` à
  `report.build`. Contrôles de cohérence : numéros internes « (P1-72) », « (P1-87, P1-181) » retirés du texte visible.
  `tests/test_analytics_period_note_p1_209.py` (4 tests, échouent sans le correctif).

- [x] **P1-210** (passage 104) Buts en contre-attaque codés sur la seule ligne de tir : le tableau « par situation »
  affichait « Contre-attaque 1/1 » mais « Buts encaissés en contre-attaque – » (défense) et l'export équipes
  « Buts en contre-attaque » vide. Nouveau `S['buts_contre_attaque_mesures']` (`events.compute`) : possessions en
  situation OU tir « contre_attaque » ; utilisé par `report.build` (ligne défense) et `stats_export._measured`. Le
  NOMBRE de contre-attaques reste non mesuré sans possessions (P1-45, P1-84). `tests/test_analytics_ca_goals_measured_p1_210.py`
  (3 tests, 2 échouent sans le correctif).
- [x] **P1-211** (passage 105) Import d'événements : une colonne « partie » valant « inf » / « 1e999 » levait
  `OverflowError` dans `app_bridge._apply_part_offset` (non rattrapée) -> erreur 500 de tout l'import au lieu d'un
  rejet de la ligne. Trouvé par un fuzzing aléatoire de `merge_csv_files` (CSV / XML / JSON, encodages, 6000 tirages).
  `tests/test_analytics_part_overflow_p1_211.py` (2 tests).
- [x] **P1-212** (passage 105) Lectures du tableau (`scoreboard_clock.usable_readings`) : une période « Infinity »
  (JSON accepté par `json.loads`) levait `OverflowError` non rattrapée ; une seconde ou une confiance « NaN » était
  gardée (tri des lectures et recherche `bisect` faussés, confiance NaN jamais sous le seuil). Lectures non finies
  écartées. `tests/test_analytics_scoreboard_nonfinite_p1_212.py` (2 tests).

- [x] **P1-318** (passage 176) Bilan d'équipe : un codage d'une seule équipe (aucune action adverse, < ONE_TEAM_MIN_EVENTS) affichait un score adverse « 0 » compté comme victoire. `coding_summary` expose `silent_teams` (équipe sans aucune action propre), repris par `coded_stats_notice` / `main._coded_scores` ; `main._team_record` les met hors bilan (`one_team`), dénombrés sur la fiche équipe (`data-one-team`). `tests/test_team_record_one_team_p1_318.py` ; assertion de `test_team_matches_record_p2_266.py` mise à jour (ONE_SIDE n'est plus une victoire 1 – 0 : défaut corrigé, force égale).

- [x] **P1-338** (passage 187, 2 fichiers importés : Q1 « 1-0 » puis Q3 « 5-4 ») Saut de score > 2 au tableau
  (période non filmée entre deux fichiers, capture YouTube interrompue) : `_stable_score` écartait la ligne SANS
  changer la référence → toutes les lectures suivantes étaient écartées aussi, plus aucun but repéré jusqu'à la fin
  et aucun changement de période. Le nouveau score devient la référence s'il est relu à l'identique 2 fois juste
  après (`_jump_confirmed` ; un pic d'OCR isolé reste écarté), jamais compté comme des buts vus ; le changement de
  période dit « Période Q2 absente de la vidéo : bandeau 1-0 → 5-4, buts non filmés, non comptés ».
  `tests/test_autonomy_score_gap_p1_338.py` (3).
- [x] **P1-336** (passage 187, vidéo réelle ffmpeg avec tableau « Q2 7:59 ») Périodes détectées au tableau mais
  renumérotées : `usable_period_bounds` gardait seulement les fenêtres, `_clock_from_bounds` donnait « index + 1 » →
  une vidéo de la 2e mi-temps (P3, P4 lues) mettait les événements hors lectures en P1/P2, et `complete_period_bounds`
  « complétait » jusqu'à 4 fenêtres (P3/P4 fictives après une P4 lue). Numéros lus gardés (`PeriodBounds.numbers`,
  seulement s'ils sont tous lus et croissants ; sinon comportement historique), complétion limitée aux périodes
  après la dernière lue. Carte « Périodes détectées » : « Période 2 » au lieu d'un « 2 » seul (lu comme un nombre de
  périodes). `tests/test_analytics_period_numbers.py` (3), `tests/test_period_rows_label.py` (1).
- [x] **P1-337** (passage 187) Rapport : la limite Vision « aucune lecture du score ou du chrono n'est faite à ce
  stade » s'affichait à côté de 10 lectures horodatées du tableau. Quand l'analyse automatique (non périmée) a des
  lectures, la phrase dit que le passage visuel ne lit pas le tableau et que ses lectures viennent de l'étape
  suivante, à vérifier (`analysis_product.SCOREBOARD_READ_NOTE`). `tests/test_vision_limitation_scoreboard_read.py`.
- [x] **P1-335** (passage 184, fichiers de stats ; lacune du passage 180) Exclusions codées pour une seule équipe (codage des seules exclusions obtenues par l'équipe suivie : Rouen 12 exclusions commises, Granville aucune sur 4 périodes) : « Bilan des exclusions favorable à Granville (+12) », « Exclusions commises 0 », « Rouen — supériorité 0/0 », « Granville — infériorité défendue 0/0 », « Buts encaissés en infériorité 0 » et « Fautes, exclusions ● Mesuré » affirmés. DÉCISION : 0 exclusion d'une équipe face à `advanced.EXCL_ONE_SIDE_MIN` (6) ou plus de l'autre (lignes « exclusion » ou possessions « exclusion_obtenue », minimum sûr par période) = probablement non codées (une équipe sans aucune exclusion face à une adversaire qui en commet autant est rare) ; en dessous, inchangé (0 reste possible). FAIT : `advanced.one_side_exclusions` / `exclusions_committed` ; `events.compute` → `S['exclusions_un_seul_cote']`, occasions de supériorité de l'adversaire et infériorité de l'équipe = plancher (« 0/– » / « –/– »), buts en supériorité de l'adversaire inconnus si la colonne situation n'est pas utilisée pour les surnombres ; rapport : point clé « Exclusions codées d'un seul côté… à vérifier » à la place du bilan, « – » pour exclusions commises / obtenues / buts encaissés en infériorité, note sous le tableau défense ; couverture « Fautes… » et « Supériorité… » « Partiel » avec le manque nommé ; tableurs équipes / joueuses (exclusions commises, provoquées, fautes personnelles et par période) vides = non mesuré ; fiche équipe (cumul saison) suit automatiquement. `tests/test_one_side_exclusions_p1_335.py` (3 tests, échouent sans le correctif). Non fait : les joueuses de l'équipe sans exclusion n'ont pas de ligne dans « Fautes personnelles par joueuse » (inchangé : table limitée aux fautives codées).
- [x] **P1-334** (passage 182) Équipe du même nom, autre catégorie : `_resolve_team` (premium) et `_free_team` (lien YouTube) reprenaient la PREMIÈRE équipe du nom quelle que soit sa catégorie → « Club A » hommes créé après « Club A » femmes devenait un match « Féminin » (bassin 25 m au lieu de 30 m). `premium_ingest_routes._same_name_team` : équipe de même nom ET même catégorie (ou sans catégorie), sinon nouvelle équipe ; sans catégorie choisie, comportement inchangé. Couvre fichier vidéo, lien YouTube, stats seules, station. `tests/test_team_category_same_name_p1_334.py` (2 tests, échouent sans le correctif).

- [x] **P1-339** (passage 188) Période absente de la vidéo (fichiers Q1 + Q3, vidéo commencée en Q3) écrite en tête du
  rapport : `services/analysis_diagnostics.missing_periods` (périodes sautées + périodes avant la 1ʳᵉ période lue, d'après
  les candidats `period_change_candidate` à lectures stables) → `diagnostics.missing_periods` + phrase « Période Q2 absente
  de la vidéo : aucune action de cette période n'est comptée » dans le bandeau « Résultats partiels » et l'export HTML.
  `tests/test_missing_periods_banner_p1_339.py` (4 tests).

- [x] **P1-350** (passage 227) Page de suivi (`/matches/{id}/suivi`) d'un match dont le fichier vidéo importé est **illisible** (fichier corrompu, export incomplet) : **500** (gabarit `match_tracking.html` lisant `info.duration_s` sur le dict vide de `_video_info`), et `POST /suivi/lancer` mettait en file un suivi voué à l'échec. Trouvé par sonde vidéo réelle (corrompue, tronquée, 1 s, sans audio, rotation 90°, fréquence variable, .MOV sans type, fichier vide ; 34 routes GET par match balayées). FAIT : carte « Fichier vidéo illisible » (`id="unreadableVideo"`, ni aperçu ni formulaire), lancement refusé en 409 avec la consigne de réexport. `tests/test_tracking_unreadable_video_p1_350.py` (2 tests, échouent sans le correctif).
- [x] **P1-351** (passage 228) **Deux analyses simultanées du même match** : clics rapprochés sur « Lancer l'analyse » (ou double envoi de « rattacher la vidéo » / « ajouter des parties ») passaient tous la vérification `workflow_active` avant que l'un ait enregistré son job, et la tâche de fond (`upload_analysis_background` / `upload_parts_background` / `append_parts_background`) ne vérifiait rien. Constaté sur un vrai serveur uvicorn (3 POST `/analysis/start` simultanés → 2 analyses complètes en parallèle sur le même dossier de preuves) ; invisible avec TestClient (requêtes sérialisées). FAIT : `video_action_routes.workflow_start_guard` (verrou : vérification + création du job d'un seul tenant, 409 sinon) utilisé par `/analysis/start` (comportement historique gardé : redirection sans relance), `/video/attach` (re-vérifie aussi « déjà une vidéo importée ») et `/video/append` (fichiers reçus supprimés si refus) ; tâche de fond : propriétaire par fil (`_claim_run` réentrant : l'assemblage appelle l'analyse dans le même fil), demande en double = job « en file » retiré + parties jamais assemblées supprimées, rien relancé. Limite : verrou par processus (un seul worker sur Render) ; avec plusieurs workers seule la vérification en base protège. Re-sonde uvicorn : 1 seule analyse. `tests/test_concurrent_analysis_start_p1_351.py` (3 tests, échouent sans le correctif).
  Sonde associée (rien à corriger) : 98 routes GET × 3 matchs (stats importées, vidéo importée analysée, lien YouTube) — aucune ne modifie la base ni les fichiers (hors initialisation paresseuse idempotente de `/my-team` et `/national-teams` au 1er appel).
- [x] **P1-352** (passage 228) **Double clic sur « Lancer le suivi vidéo »** (`tracking_routes.tracking_start`) : la vérification « suivi déjà en file ? » précédait la lecture ffprobe ; deux envois simultanés la passaient tous deux → 1ᵉʳ lancement : **erreur 500** (IntegrityError, `match_trackings.match_id` unique inséré deux fois) ; ligne déjà présente : deux suivis en parallèle écrivant le même `match_{id}.json`. Constaté sur uvicorn (3 envois → [303, 500, 500]). FAIT : re-vérification + écriture de la ligne sous verrou (`_START_LOCK`, `db.expire_all()`), et `run_tracking` refuse un 2ᵉ suivi du même match en cours dans le processus (`_run_tracking` = corps historique). Re-sonde : [303, 303, 303], 1 suivi. `tests/test_tracking_double_start_p1_352.py` (2 tests ; requêtes réellement simultanées via plusieurs `TestClient` partageant le cookie).
- [x] **P1-356** (passage 234, entrée 2 « plusieurs fichiers ») Nouvelle analyse avec un fichier VIDÉO **et** des fichiers de STATISTIQUES dans le même formulaire (`match_new.html` = un seul formulaire) : le bouton d'analyse de la vidéo envoyait aussi le champ `files` à `POST /matches` (`premium_ingest_routes.premium_create_match`), qui ne lisait que `video_file` → fichiers de stats **perdus en silence** (match sans codage, aucun message ; P2-219 ne couvrait que le bouton du lien). FAIT : `premium_create_match` lit `files` + réglages (`duree_periode`, `longueur_terrain`, `notre_equipe`, `equipe_fichiers`, vérifiés AVANT toute création), crée le match, met la vidéo en file, puis importe via `coding_import` (`_import_stats_with_new_match`, `anyio.from_thread.run`) → page d'import (lignes rejetées listées) ; fichiers refusés = match + vidéo gardés, analyse vidéo lancée quand même (réponse = page, pas exception), message explicite avec le lien du match (JSON pour un client non navigateur). Titre / note du panneau mis à jour. `tests/test_new_match_video_and_stats_files_p1_356.py` (5, 3 échouent sans le correctif).
- [x] **P1-359** (passage 238, fichier vidéo importé) **Vidéo importée illisible = impasse** : la page résultat affichait « Fichier vidéo illisible… Réexporte la vidéo en MP4 (H.264) puis importe-la de nouveau » (P1-344), mais aucun formulaire ne le permettait : `/video/attach` refusait en 409 (« ce match a déjà une vidéo importée »), « Lancer / relancer » relisait le même fichier, « Ajouter des parties » assemblait avec le fichier illisible ; seule issue : recréer le match (codage, fichiers de stats, réglages perdus). Trouvé par sonde réelle (faux .mp4 de 200 ko importé, analyse non simulée). FAIT : `POST /matches/{id}/video/replace` (`premium_ingest_routes.replace_unreadable_match_video`) — propriétaire seulement, refusé pendant une analyse, et **seulement si le fichier actuel ne donne aucune image** (`services/video_readable.video_decodes`, OpenCV, 12 premières images) : une vidéo lisible n'est jamais remplacée (instants codés, suivi, candidats s'y rapportent) → 409 explicite ; un ou plusieurs fichiers (même chemin que l'import), double envoi gardé (`workflow_start_guard`), ancien fichier + manifeste effacés s'ils ne servent à aucun autre match. Page résultat : `video_unreadable` (dernière tâche en échec avec le message P1-344) → étape 1 « à faire », encadré `#unreadableVideoReplace` + formulaire `#replaceMatchVideo` à la place de « Relancer » / « Ajouter des parties ». `tests/test_replace_unreadable_video_p1_359.py` (3, 2 échouent sans le correctif).
- [x] **P1-358** (passage 237, sécurité / abus) **« Actualisation forcée » des données officielles sans délai minimal** : `POST /official-data/refresh` (`main.refresh_official_data`) accepte `force=1` de n'importe quel compte connecté (inscription libre ; le bouton a été retiré des gabarits mais la route reste) ; chaque envoi relançait jusqu'à 30 téléchargements séquentiels (délai 10 s chacun) vers les sites des fédérations : fil serveur bloqué jusqu'à plusieurs minutes, trafic répété vers des sites tiers (risque de blocage de l'IP du serveur), une ligne `DataRefreshRun` de plus à chaque fois. Trouvé par la sonde « propriété des données sur les 61 routes POST/PUT/DELETE » (utilisateur B puis visiteur anonyme, identifiants du match / équipe / joueuse / séance / jeton de A, instantané de toute la base avant/après) : aucune donnée de A modifiée, seule cette route agissait sur un état global. FAIT : `services/official_data.checked_recently` + `FORCE_COOLDOWN_MINUTES` (15, variable `OFFICIAL_DATA_FORCE_COOLDOWN_MIN`) : une source vérifiée il y a moins de 15 min n'est pas retéléchargée, même forcée ; sources jamais vérifiées ou plus anciennes : toujours actualisées (fonction conservée) ; boucle automatique inchangée. `tests/test_official_refresh_cooldown_p1_358.py` (2 tests, échouent sans le correctif).
- [x] **P1-353** (passage 229) **Deux « Terminer la capture » simultanés** (double clic, nouvel envoi après coupure réseau) : `capture_turbo_routes_v16.turbo_finish_capture` (route synchrone → pool de fils) vérifiait le marqueur « rapport publié » sans verrou ; 3 envois simultanés → **2 rapports publiés** (2 `VisionAnalysis` + 2 `AutonomousAnalysis` pour une seule capture), vérification / actions IA / enrichissement mis en file 2 fois, et un envoi mort sur `FileNotFoundError` (`progress.tmp` commun du `_write_state` de base, résolu à l'import par v16 quand celui-ci est importé avant `priority_analysis_routes` ; en production l'ordre d'import le masquait). FAIT : verrou par dossier de session (`_finish_lock`, corps dans `_finish_capture_locked`) : le 2ᵉ envoi attend et renvoie le rapport déjà publié ; `capture_turbo_routes._write_state` délègue à `services.capture_state_io.write_state_atomic` (sûr quel que soit l'ordre d'import). Re-sonde : [200, 200, 200], 1 publication, 1 de chaque tâche. `tests/test_capture_double_finish_p1_353.py` (2 tests, échouent sans le correctif).
- [x] **P1-354** (passage 229) **Double clic sur « Créer mon compte »** (`main.register`) : les envois simultanés passaient tous la vérification « e-mail déjà pris ? » pendant le hachage du mot de passe → **erreur 500** (IntegrityError, `users.email` unique) pour le second, page affichée par le navigateur (réponse du dernier envoi). Constaté : 3 envois → [303, 500, 500]. FAIT : `IntegrityError` intercepté ; même e-mail ET même mot de passe = même personne → connectée au compte créé par l'autre envoi ; autre mot de passe → refus 400 « déjà un compte », jamais connecté. Le refus d'une inscription SÉQUENTIELLE sur un e-mail existant (test P3-12) est gardé. `tests/test_register_double_submit_p1_354.py` (2 tests, échouent sans le correctif).
- [x] **P1-355** (passage 229) **Double envoi des formulaires « liens YouTube du match » (`match_stats_routes.youtube_parts_save`) et « lier l'analyse tactique » (`tracking_routes.tactics_link`)** : routes synchrones « lire puis insérer la ligne unique du match » ; envois simultanés → **erreur 500** (IntegrityError, `match_id` unique). Constaté : 4 envois de la liste de liens → [303, 500, 500, 500]. FAIT : `services/match_write_lock.match_write_lock(kind, match_id, db)` (64 verrous rayés, mémoire bornée, relecture fraîche `expire_all`) autour du corps (`_youtube_parts_save`, `_tactics_link_save`). Re-sonde : [303 ×4]. Recensement des autres insertions « une ligne par match » (`MatchStatCoding`, `MatchBoxScore`, `MatchStatSettings`, `MatchPoolSettings`, `MatchCodingTimebase`, station) : routes `async def` sans `await` entre lecture et écriture (atomiques sur la boucle unique d'uvicorn) ou déjà sous verrou (P1-351/352/353). `tests/test_double_submit_unique_rows_p1_355.py` (2 tests, échouent sans le correctif).

- [x] **P1-376** (passage 243) Un tir de penalty faisait croire qu'une source code les situations de jeu. Sonde de bout
  en bout (2 vidéos + 2 fichiers de stats sans colonne « situation », P1-P2 / P3-P4, le second avec une ligne « penalty ») :
  buts de P1-P2 « Situation non codée », buts de P3-P4 « Jeu placé (6c6) » (incohérent ; jeu placé inventé), résumé
  tactique sans l'avertissement « aucune situation codée » ; un seul fichier avec un penalty : `buts_contre_attaque` /
  `buts_superiorite` = 0 exportés comme mesurés. Corrigé (`analytics/app_bridge.py` : `sit_open`, `_mark_uncoded_situations`,
  `situations_coded` ignorent « penalty » ; `analytics/events.py` : `situations_tirs_codees` hors penalty + nouveau
  `tirs_penalty_codes` ; `stats_export.py` : colonne penalty toujours mesurée ; `report.py` : note `#situationsNonCodees`
  sous la liste des buts quand « Jeu placé » n'est que la valeur par défaut). Test : `tests/test_penalty_not_situation_coding_p1_376.py`
  (4 tests, 3 échouent sans le correctif).

- [x] **P1-378** (passage 245) **« Forte activité visuelle détectée » sur une vidéo immobile.** Sonde Chromium (formulaire
  réel : 2 vidéos + 2 CSV ; lien YouTube + 2 CSV ; téléphone 390 px vidéo + CSV) : sur des vidéos d'un plan d'eau figé
  (mouvement nul), le rapport listait 4 candidats « Action non classée · Forte activité visuelle détectée » (confiance
  0,20–0,25). Cause : `vision_baseline._interesting_moments` classait par score d'action, qui garde 0,34 × présence d'eau
  sans aucun mouvement. FAIT : mouvement minimal exigé (`MIN_MOTION_FOR_MOMENT` = 0,01 ≈ 0,55 niveau de gris moyen) ;
  vidéo animée inchangée. `tests/test_static_video_no_activity_p1_378.py` (3 tests, 2 échouent sans le correctif).

### P2 — exhaustivité

- [x] **P2-383** (passage 248) Impression / « Enregistrer en PDF » (Ctrl+P) du rapport statistique et des pages de l'application : aucune feuille `@media print`. Sonde Chromium (PDF A4) : barres du comparatif et pastilles d'équipe absentes (fonds non imprimés), colonne « Données nécessaires » de la couverture coupée au bord droit (`td{white-space:nowrap}`), menus / liens d'export / navigation de sections imprimés, thème sombre du système appliqué au papier ; page résultat : lien « Aller au contenu », barre latérale, sélecteur de langue, champ fichier et boutons imprimés, texte clair du thème sombre. FAIT : `analytics/report.py::CSS` (thème clair forcé, nav masquée, cellules qui reviennent à la ligne, tableaux non défilants, `print-color-adjust:exact` sur barres / pastilles / SVG, pas de coupure dans une ligne / tuile / graphique), barre de liens de `/statistiques` marquée `noprint` ; `static/simple.css` (feuille d'impression commune : chrome de l'appli masqué, texte noir sur blanc). Écran inchangé. `tests/test_report_print_p2_383.py` (3 tests, échouent sans le correctif).
- [x] **P2-323** (passage 207, lien YouTube / fichier + feuille de totaux seule) « Points clés » du rapport statistique : « Pas assez de données codées » au-dessus d'un comparatif rempli par la feuille. FAIT : `analytics/box_score.key_points` (meilleure(s) buteuse(s) d'une équipe seulement si TOUTES ses lignes donnent les buts ; réussite au tir seulement si toutes donnent buts et tirs ; source « feuille de totaux importée, sans chronologie » dite ; accord masculin) injecté par `match_stats_routes` quand le comparatif de la feuille est affiché (aucun codage). `tests/test_coverage_box_sheet_p1_348.py` (2 tests). Vérifié : sections de la feuille déjà accordées au masculin par `services/match_wording_middleware` (test de régression ajouté).
- [x] **P2-324** (passage 207) Export ZIP : la colonne « equipe » de `07_statistiques/evenements_codes.csv` et `feuille_totaux.csv` vaut A / B (codes internes, gardés pour le réimport) sans que rien ne dise à quelle équipe ils correspondent. Ligne « Colonne « equipe » … : A = Granville, B = Rivales » ajoutée au README de 07_statistiques (`match_stats_routes.append_statistics_to_zip`). `tests/test_export_team_codes_p2_324.py` (1, échoue sans le correctif).
- [x] **P2-325** (passage 208) Match à feuille de totaux seule : `statistiques_equipes.csv` (codage action par action) entièrement vide et `statistiques_periodes.csv` avec une ligne « période 1 » vide inventée par équipe. Ajout de `analytics/box_score.teams_csv` (somme des lignes de joueuses, vide = colonne absente, réussite seulement si toutes les lignes donnent buts et tirs), route `GET /matches/{id}/feuille_equipes.csv` (propriétaire), lien « Tableur équipes (feuille de totaux) » dans le menu Exporter quand une feuille existe, `07_statistiques/feuille_totaux_equipes.csv` dans le ZIP + README (« sans codage, statistiques_equipes.csv reste vide : utiliser ce fichier ») ; `stats_export.periods_csv` : aucun événement → en-tête seul. `tests/test_box_teams_csv_p2_325.py` (4).
- [x] **P2-322** (passage 202, piste du passage 201 « possession prise au rebond, distance de passe sous-estimée »)
  Distance / vitesse des passes de la page 3D (`tracking3d.ball3d`). Banc P2-305 à 10 i/s, passe à la rebondie de
  A3 vers A1 (~4,1 m jusqu'à la réception) mesurée 2,8 m à 35 km/h (vrai ~21). Deux causes : (1) `distance_m` prise
  entre la première et la DERNIÈRE image du vol, une image avant la réception (à 10 i/s jusqu'à 0,1 s de vol = 0,5–2 m
  perdus sur TOUTES les passes reçues) ; (2) possession de la passeuse prolongée de 2 images après le lâcher d'une
  passe lente (< 4 m/s : ballon rétroprojeté à hauteur de main encore à son contact). FAIT : `Flight.catch_point`
  (position à l'image de réception, à laquelle l'ajustement est déjà contraint ; rebond compris) pour les passes /
  pertes avec receveuse ; `_trim_moving_edges` (aux deux bouts de chaque possession seulement, ≤ 0,5 s, jamais toute la
  possession) retire les images où le ballon bouge à > 2,5 m/s PAR RAPPORT à la joueuse (mesuré sur ~0,1 s).
  Mesuré : 4,1 m (au lieu de 2,8), lâcher à l'image 20 (au lieu de 21), 31,8 km/h (au lieu de 35,3). ESSAYÉ ET ANNULÉ :
  recherche d'un lâcher plus tôt par l'erreur de reprojection (1,08 → 1,02 px seulement : indécidable) ; la
  réception « au rebond » reste indiscernable en 2D (ballon à l'eau juste devant la receveuse = même pixel que tenu).
  RESTE : vitesse encore surestimée (~32 au lieu de ~21 km/h) car la réception est supposée à hauteur de main alors
  que le ballon est au ras de l'eau ; candidat à vérifier comme tout le suivi.
  Passage 203 — ESSAYÉ ET ANNULÉ (hauteur de réception libre) : contrainte de fin remplacée par le PIXEL de réception
  + hauteur libre dans [rayon du ballon ; 1,2 m] (+ ballon à ≤ 0,6 m de la receveuse). Même passe : 4,1 m → 3,4 m,
  26 km/h, erreur 1,08 → 1,94 px (un seul arc ne peut pas finir bas sur une trajectoire à rebond ; le rebond n'est
  jamais essayé sous 2 px et 3 images à 10 i/s ne le montrent pas). Variante « fin au ras de l'eau » seule : 1,06 px
  contre 1,08 (indécidable), 24,6 km/h ; sur la passe longue A3 → A5 (rebond retenu) l'hypothèse « main » reste
  meilleure (1,41 contre 1,65 px). Conclusion : non décidable à 10 i/s sur le banc ; à reprendre seulement à 25-30 i/s
  ou avec une vraie vidéo (le défaut ne touche que la vitesse affichée d'une passe reçue au rebond).
  `tests/test_tracking3d_pass_distance_to_catch_p2_322.py` (3 ; le 3e échoue sans le correctif).
- [x] **P2-321** (passage 201, piste du passage 200 « passe rebondie vers une receveuse qui nage ») Passe courte
  de la page 3D (`tracking3d.ball3d.reconstruct_ball`). Banc P2-305 à 10 i/s, receveuse qui nage (trajectoires du
  banc) : passe à la rebondie de 4 m de A3 vers A1 (rebond ~1 m devant elle) → seulement 3 images de vol libre entre
  les deux possessions, écartées par `cfg.min_flight_frames` = 4 IMAGES (réglé pour 30 i/s) → AUCUNE passe comptée.
  (L'artefact « receveuse immobile non détectée » du passage 200 ne se reproduit pas avec une receveuse qui nage : la
  passe longue A3 → A5 est juste, `rebond: true`.) FAIT : `min_flight_frames(cfg, fps)` = seuil exprimé en durée
  (`ceil(4 × fps / 30)`, jamais < 3) : inchangé à 25 et 30 i/s (cadence de production), 3 à 10–22 i/s, 8 à 60 i/s
  (`analysis_fps` = 0 : 4 images = 0,07 s laissaient passer une saccade de détection comme « vol »).
  `tests/test_tracking3d_short_bounce_pass_p2_321.py` (2 tests ; échouent sans le correctif). Limite : la possession
  est attribuée à la receveuse dès le rebond (ballon bas rétroprojeté à hauteur de main à < 1,1 m d'elle) → distance
  de passe sous-estimée (2,8 m au lieu de ~4 m) ; candidat à vérifier comme tout le suivi.
- [x] **P2-320** (passage 200, piste du passage 199 « tirs à rebond sur l'eau sur le banc ») Tir « à la rebondie »
  dans la page 3D (`tracking3d.ball3d`). Banc P2-305 (chaîne `pipeline.run` complète sous panoramique) avec un tir
  de 16 m qui rebondit sur l'eau 2,5 m devant le but : UN seul arc balistique ajusté à travers le rebond → erreur
  6–12 px, vitesse surestimée (82 au lieu de 79 km/h) et passage au plan du but extrapolé sous l'eau : 3 tirs à la
  rebondie DANS le but sur 3 comptés « non cadrés ». FAIT : `simulate_bounce` / `bounce_state` (un rebond : restitution
  verticale `e` ∈ [0,15 ; 0,9], part de vitesse horizontale gardée `k` ∈ [0,4 ; 1]), `fit_flight_bounce` +
  `_try_bounce` appelés seulement si l'arc simple dépasse 2 px ; retenu seulement si l'erreur est au moins divisée
  par 2, impact entre deux observations (≥ 1 après) et franc (≥ 1,5 m/s vertical). `Flight.positions` et
  `Flight.goal_crossing` suivent le rebond ; événement `rebond: true` ; fusion : geste « à la rebondie ». Mesuré :
  erreur 1,1–1,3 px, vitesse exacte (± 0,1 km/h), 2 tirs dans le but cadrés, rebond hors cadre non cadré.
  `tests/test_tracking3d_bounce_shot_p2_320.py` (4 tests ; échouent sans le correctif). Limites : un seul rebond
  modélisé (le « ricochet » multiple reste un arc faux) ; `_is_blocked_shot` ignore le rebond (tir rebondi contré →
  interception, conservateur) ; seuils non validés sur vraies vidéos — candidat à vérifier comme tout le suivi.
- [x] **P2-319** (passage 199, piste du passage 198 « tir qui entre dans le but sur le banc ») Tir cadré de la page 3D
  (`tracking3d.ball3d.classify_flights`, `_is_blocked_shot`) : le point de passage au plan du but était extrapolé à
  l'instant `(gx - x0) / vx0` (vitesse horizontale constante, traînée ignorée). Banc P2-305 avec un tir de 15–17 m
  à ~70 km/h dans le filet : vol 3D reconstruit à < 0,2 m près, mais le point pris ~0,15 s trop tôt était encore à
  ~1,4 m de haut → 3 tirs dans le but sur 3 « non cadrés » (% de tirs cadrés faux). FAIT : `goal_plane_crossing`
  (même modèle gravité + traînée, interpolation au plan x = but) ; aussi pour le tir contré. Tir à côté (2,3 m de
  l'axe) et au-dessus de la barre restent non cadrés. `tests/test_tracking3d_goal_on_target_p2_319.py` (3 tests dont
  la chaîne `pipeline.run` complète sous panoramique ; avant : [False, False, False], après : [True, True, False]).
  Complément : gardienne (bonnet rouge, équipe « GK » du rendu `synthetic_autocalib_video.render`) ajoutée au banc —
  tir capté devant sa ligne = « tir » cadré vers la gardienne, détectée comme seule GK (4e test).
- [x] **P2-318** (passage 198, lacune du passage 197 « ballon retrouvé ~0,5 s après une téléportation ») Suivi 2D
  du ballon (`tracking3d.ball3d.track_ball_2d`) : un ballon revu ailleurs (sorti du champ, caché, passe non détectée)
  était rejeté par la fenêtre de prédiction pendant 5 images avant d'être repris, sans jamais remplir ces images
  (possession et vols de la page 3D amputés). FAIT : revu au même endroit (± 40 px par image) sur 3 images
  consécutives hors fenêtre → repris tout de suite, les 2 images précédentes remplies. Un faux candidat isolé ou qui
  saute reste ignoré. `tests/test_ball2d_reacquire_p2_318.py` (2 tests ; le 1er échoue sans le correctif). Bancs
  P2-310…P2-316 inchangés (183 tests tracking verts). Limite : un faux ballon FIXE non filtré pendant que le vrai
  ballon est perdu 3 images en vol serait repris plus tôt qu'avant (3 au lieu de 6 images) — carte des objets fixes
  (P2-310) censée l'écarter ; non mesuré sur vraies vidéos.
- [x] **P2-317** (passage 198, lacune des passages 196/197 « tir contré classé perte/interception ») Classement des vols
  de la page 3D (`tracking3d.ball3d.classify_flights`) : un vol capté par une défenseuse de CHAMP adverse était
  toujours une « perte/interception », même un tir à 60 km/h droit sur le but arrêté à 1,5 m de la tireuse — tirs
  sous-comptés (nb_tirs, zones de tir, % de réussite) et contres comptés comme pertes de balle. FAIT :
  `_is_blocked_shot` → « tir » avec `contre: true`, `cadre: false`, « vers » = la défenseuse, seulement si lâcher à
  ≤ 13 m du but attaqué (`BLOCK_MAX_DIST_M`), ≥ 45 km/h (`BLOCK_MIN_KMH`), vol qui se rapproche du but et trajectoire
  prolongée (gravité + traînée) qui traverse le plan du but dans le cadre élargi de 0,5 m sans toucher l'eau avant.
  Fusion (`tracking3d/fusion.py`) : ligne « Tir bloqué », jamais cadrée ; rapport local : « Tir contré ».
  `tests/test_tracking3d_blocked_shot_p2_317.py` (4 tests ; le 1er échoue sans le correctif ; garde-fous : passe
  latérale, lob lent, tir de 15 m restent des interceptions ; arrêt de la gardienne et passe réussie inchangés).
  Limite : seuils (45 km/h, 13 m) non validés sur vraies vidéos ; une passe très appuyée vers la pointe interceptée
  dans l'axe peut être prise pour un contre — reste un candidat à vérifier comme tout le suivi.
- [x] **P2-316** (passage 197, scénarios de tirs ajoutés au banc P2-305, chaîne `pipeline.run` sous panoramique)
  Ballon arrêté sur l'eau dans la page 3D (`tracking3d.ball3d`). Défauts trouvés : (1) `_trailing_rest` n'acceptait
  qu'une période immobile à la FIN du segment sans possession : un tir arrêté sur l'eau devant le but puis ramassé hors
  du champ (ou suivi d'une seule fausse détection) faisait ajuster tout le segment comme UN vol — 3,5 s, 65 m,
  178 km/h, erreur 70 px — et le tir devenait une « perte » ; (2) l'image d'arrivée (ballon déjà posé) entrait dans
  l'ajustement : vol prolongé ~1 m au-delà du point d'arrivée (9,5 px), un tir retombé à 3,5 m du but devenait un tir
  « cadré » à 2,4 m. FAIT : `_trailing_rest` → `(arrivée, dernière image immobile)` de la PREMIÈRE période immobile
  après un mouvement ; ce qui suit devient un segment à part (jamais rattaché au vol) ; l'image d'arrivée est « libre »
  et le vol finit au dernier point en l'air (`extra["pose_sur_l_eau"]`) ; un vol posé sur l'eau avant le plan du but
  n'est jamais « cadré ». Mesuré (banc) : vols 0,4–0,6 px, positions en vol à quelques cm ; banc P2-315 inchangé
  (7/7). `tests/test_ball3d_rest_then_moves_p2_316.py` (4 tests ; 2 échouent sans le correctif, 1 garde-fou, 1 vérifie le rayon de 3 m de P2-315).
  Limite : le banc ne sait pas faire entrer le ballon dans le but (vol simulé arrêté à l'arrivée sur l'eau) : le tir
  « cadré » réel n'est mesuré que par tests unitaires.
- [x] **P2-315** (passage 197, piste du passage 195/196 « `tracking3d.pipeline.run` complet sur le banc avec ballon ») Chaîne
  complète de la page 3D (`pipeline.run`, `CameraTrack` vraie du banc P2-305 sous panoramique, ballon) mesurée de bout en
  bout : 7/7 vols trouvés, possession 112/112 images tenues dans la bonne équipe, lanceuses toutes justes. Défaut
  trouvé : un vol retombé sur l'eau (P2-312 : sans receveuse) restait un « vol » sans suite même quand une joueuse
  ramasse le ballon juste à côté → passe « mouillée » vers une coéquipière jamais comptée comme passe, ballon perdu
  ramassé par une adversaire jamais compté comme perte (banc : 5 pertes sur 7). FAIT : `reconstruct_ball` note la
  joueuse qui ramasse le ballon (`extra["ramasse_par"]`) si elle est à ≤ 3 m (`PICKUP_RADIUS_M`) du point d'arrivée ;
  `classify_flights` → coéquipière = « passe », adversaire = « perte/interception », « vers » = elle, nouveau champ
  `ramasse_sur_l_eau` (vrai seulement dans ce cas) ; un tir reste un tir (rebond), personne à côté = « vol ». Mesuré :
  pertes 5 → 7 sur 7, chaque « de » / « vers » juste (identités vérité terrain). `tests/test_tracking3d_wet_pass_p2_315.py`
  (2 tests, échouent sans le correctif). Limite : le seuil de 3 m n'est pas validé sur vraies vidéos.
- [x] **P2-314** (passage 196, lacune du passage 195 « le vol commence 1–2 images avant le lâcher ») Possession de la
  page 3D (`tracking3d.ball3d.compute_possession`) : la fenêtre de vitesse regarde 2 images en avant, donc la
  possession s'arrêtait 1 à 2 images AVANT le lâcher (et reprenait 1 image après la réception). Le vol ajusté par
  `reconstruct_ball` partait ballon encore en main : erreur de reprojection 13–28 px, point de lâcher ~0,8 m à côté et
  sous l'eau, vitesse des passes / tirs surestimée de 3–9 %. FAIT : chaque possession est prolongée sur les images
  « rapides » voisines tant que le ballon n'a pas bougé vite depuis l'image précédente (lâcher) / jusqu'à la suivante
  (réception) et reste au contact de la même joueuse. Mesuré (banc, caméra mobile, 7 vols) : vols partant de la bonne
  image 1/7 → 7/7, reprojection 13–28 → 0,3–1,6 px, erreur de vitesse médiane/max 4,2/9,3 % → 1,6/4,1 %, possession
  juste 0,92 → 1,00 des images tenues. `tests/test_tracking3d_release_frame_p2_314.py` (1 test, échoue sans le correctif).
- [x] **P2-313** (passage 196, piste du passage 195 « `classify_flights` non mesuré ») Classement des vols de la page 3D
  (`tracking3d.ball3d.classify_flights`) : tout vol se terminant à moins de 2,5 m du but attaqué, dans l'axe, était un
  « tir » — y compris la passe la plus courante du water-polo, de l'extérieur vers la pointe postée à ~2 m, RATTRAPÉE
  par une coéquipière (tirs gonflés, passes à la pointe perdues). FAIT : vol rattrapé par une joueuse de la même équipe
  = « passe », jamais un tir. `tests/test_tracking3d_centre_pass_p2_313.py` (2 tests ; le 1er échoue sans le correctif,
  le 2e vérifie que le tir capté par la gardienne adverse et le tir au fond restent des tirs).
- [x] **P2-312** (passage 195, mesuré sur le banc P2-310 avec ballon) Reconstruction 3D du ballon
  (`tracking3d.ball3d.reconstruct_ball`) : une passe retombée sur l'eau, immobile, puis ramassée par une joueuse était
  ajustée comme UN vol de la lanceuse jusqu'à cette joueuse, en passant par les images où le ballon flotte :
  trajectoire fausse de 10 à 20 m et passe « réussie » comptée. FAIT : `_trailing_rest` (fin du segment sans possession
  où toutes les positions au niveau de l'eau restent à moins de max(0,35 m, 2 px au sol) de leur médiane pendant
  ≥ 0,5 s, après un vrai mouvement) → images « libre » positionnées à hauteur de ballon, vol arrêté à l'arrivée sur
  l'eau, SANS receveuse. Mesuré (banc, caméra mobile, 7 vols) : erreur 3D en vol médiane/p90 0,46/9,4 → 0,35/0,72 m ;
  ballon sur l'eau 18/26 m → 0,03/0,47 m. `tests/test_ball3d_landed_pass_p2_312.py` (2 tests ; le 1er échoue sans le
  correctif, le 2e vérifie qu'une passe directe garde sa receveuse). Limite : sans receveuse, la profondeur du vol est
  peu contrainte (vitesse le long du rayon) — 0,54 m d'erreur médiane sur le test.
- [x] **P2-311** (passage 195, mesuré sur le banc P2-310, P0-14 caméra mobile) Possession du ballon de la page 3D
  FAUSSE avec une caméra qui panoramique : `tracking3d/pipeline.py` suit le ballon dans la caméra virtuelle fixe
  (`_to_virtual`), mais `compute_possession` comparait ses pixels à ceux des joueuses (`pix`) dans l'image COURANTE →
  possession reconnue sur 0–3 % des images où le ballon est tenu (donc passes, interceptions et tirs presque jamais
  attribués). FAIT : `_players_in_virtual(players, cams, vcam)` (copie, `pix` ramenés dans la caméra virtuelle ; les
  `pix` d'origine restent pour l'incrustation vidéo) utilisée pour la possession. Mesuré : 0,03 → 0,92 des images
  tenues attribuées à la bonne joueuse. `tests/test_tracking3d_possession_mobile_p2_311.py` (1 test, vérifie aussi le
  défaut sans conversion). Caméra fixe : inchangée.
- [x] **P2-310** (passage 195, piste du passage 194 « ballon sur le banc ») Détection du ballon de la page 3D
  (`tracking3d.detect.Detector`) mesurée sur le banc P2-305 : `render(ball=)` + `ball_trajectory()` (ballon jaune tenu
  à 0,45 m, passes en cloche ~2,5 m, posé sur l'eau ; vérité par image). Mesuré AVANT : rappel tenu 1,00 / eau 1,00 /
  vol 0,86, mais **~1,5 faux ballon par image**, tous des morceaux de la ligne d'eau jaune du bord opposé (trait fin
  morcelé par la compression, chaque morceau a la taille d'un ballon lointain) ; la carte des objets jaunes fixes
  (`warmup` / `filter_static`) était tenue en pixels de l'image COURANTE → inopérante dès que la caméra panoramique.
  FAIT : (1) morceaux recollés (dilatation 3×3) : un morceau d'un trait long et fin (> 4 diamètres, aspect < 0,35)
  n'est pas un ballon ; (2) `Detector.use_static_reference(vcam)` + `warmup(frames, cams)` : carte des objets fixes
  tenue dans les pixels de la caméra virtuelle fixe (même centre), branchée dans `tracking3d/pipeline.py` pour la
  caméra mobile. Mesuré APRÈS : faux ballons 1,46 → 0,10 par image, rappels inchangés, ballon tenu 0,02 m.
  `tests/test_tracking3d_ball_bench_p2_310.py` (2 tests, échouent sans le correctif). ESSAYÉ ET ANNULÉ : accepter un
  ballon rétroprojeté hors du bassin en essayant des hauteurs 1–4 m (vols hauts du côté opposé : rappel vol 0,86 →
  0,99) — faux ballons 0,10 → 2,06 par image (décor jaune au-dessus du bord opposé) : la justesse prime. Limites
  connues : ballon sur l'eau positionné à ~1,2 m par le détecteur seul (rétroprojeté à hauteur de main, 0,45 m ; corrigé en
  aval par `reconstruct_ball`, état « libre ») ; reconstruction 3D mesurée : P2-311 / P2-312.
- [x] **P2-303** (passage 189, parcours réel 2 fichiers vidéo + suivi) Page résultat : l'étape 3 « Suivi vidéo » restait
  « Calibration automatique du bassin, puis suivi. » (classe `todo`) après un suivi terminé, en cours ou en échec. FAIT :
  `analysis_result_clean_v2._tracking_state` → « Suivi terminé … (à vérifier) » (étape `done`), « Suivi en cours (n %) »,
  « Dernier suivi en échec : <raison> », tâche bloquée > 3 h (`tracking_routes._stale`) = « suivi interrompu ».
  `tests/test_result_tracking_state_p2_303.py` (échoue sans le correctif).
- [x] **P2-302** (passage 189, lacune du passage 188) Rapport statistique sans aucun événement codé : « Dynamique par
  période » montrait une ligne « P1 » de tirets (période inventée, la vidéo peut ne couvrir que la Q2). FAIT :
  `analytics/report.py` → « Aucune action codée (non mesuré). » quand `types_codes == []`.
  `tests/test_report_no_coding_periods_p2_302.py` (2 tests, le 1er échoue sans le correctif).
- [x] **P2-301** (passage 189, parcours réel 2 fichiers vidéo synthétiques sans lignes de bassin) Suivi en échec sur
  toutes les parties : la même raison (~250 caractères) répétée par partie, puis coupée à 500 caractères au milieu d'un
  mot (« Choisis »). FAIT : `services/tracking_setup.parts_failure_message` (raison commune écrite une fois :
  « parties 1 et 2 : … ») + `clip_message` (coupe sur un mot, « … ») dans `tracking_routes`.
  `tests/test_tracking_parts_failure_message_p2_301.py` (3 tests).
- [x] **P2-309** (passage 194, limite de P2-306 « tangage de la verticale mal contraint ») Calibration automatique :
  le BORD PROCHE du bassin (y = 0) fixe désormais le tangage quand il est visible. `autocalib._near_edge_pixels`
  (dernier pixel d'eau de chaque colonne suivi d'une bande franche de non-eau, jamais le bas de l'image) ; droite
  ajustée par RANSAC (≥ 100 pixels, ≥ 50 % alignés, étendue ≥ 20°) ; `_pose_from_rope(near=)` exige chaque rayon dans le
  plan (C, bord proche), poids de la verticale 3 → 1 dans ce cas. Garde-fou : la pose avec bord proche n'est retenue
  que si le bord y est cohérent (écart médian < 0,12°) et la ligne d'eau toujours ajustée (< max(0,25°, 1,5 × sans)) ;
  sinon pose d'avant. `quality.bord_proche` + `methode` le disent. Mesuré (banc) : zoom ×1,5 côté caméra 0,42 → 0,10 m,
  hauteur caméra 7,2 → 7,1 m ; sans zoom 0,16 → 0,11 m (2 décors) ; bord opposé ≤ 0,15 m. Bandeau incrusté posé sur
  le bord proche : ignoré (résultat d'avant). `tests/test_autocalib_near_edge_p2_309.py` (3 tests) ; seuils resserrés
  (jamais relâchés) dans `test_autocalib_zoom_p2_306` (0,6 → 0,25 m) et `test_autocalib_synthetic_p2_305` (0,3 → 0,2 m).
  À confirmer sur vraie vidéo (P0-10 (e)) : bord proche souvent hors champ ou masqué (alors rien ne change) ; ligne
  d'eau proche, public au bord.
- [x] **P2-308** (passage 194, piste du passage 193 « rappel du détecteur `tracking3d` sur le banc ») Détecteur de la
  page 3D (`tracking3d.detect.Detector`, couleurs `bleu_fonce` / `blanc`, caméra du banc connue) : rappel 0,92 seulement,
  52 manqués sur 59 = bonnets BLANCS. Diagnostic : le blanc d'un petit bonnet entouré d'eau prend la teinte turquoise à
  la compression (teinte médiane ~90, saturation ~15-25, même à 6 px de rayon), teinte 63-95 exclue de la plage « blanc »
  (pour ne pas prendre les reflets turquoise de l'eau). FAIT (`tracking3d/colors.py`) : plage `[63, 0, 150, 95, 25, 255]`
  ajoutée (blanc quasi pur seulement ; le blanc teinté S > 25 reste exclu). Mesuré : rappel blancs 0,86 → 0,99, fausses
  détections 0,6 → 0,13 par image (c'étaient des morceaux de bonnets blancs), position médiane 0,03 m / p90 0,09 m,
  équipes 100 %. `tests/test_tracking3d_white_caps_p2_308.py` (2 tests, échouent sans le correctif). À confirmer sur
  vraie vidéo 1080p (P0-10 (e)) : écume / reflets très blancs dans la teinte turquoise (filtres de taille et de forme
  inchangés).
- [x] **P2-307** (passage 193, lacune des passages 191-192 « bonnets lointains rejetés ») Détection des têtes
  (`services/local_object_tracking.detect`, utilisée par `analytics.pipeline.run`) : sur le banc P2-305 avec joueuses,
  rappel 38 % seulement (0,38 sur 720 bonnets visibles). Diagnostic : ni la taille (≥ 12 px²) ni la forme, mais le
  test du visage — peau cherchée dans une fenêtre FIXE de 18 px (720p) : quelques px de visage d'une joueuse lointaine
  (bonnet 3-4 px de rayon) font < 4,5 % de la fenêtre → 1 100 rejets sur 1 115. FAIT : le visage est aussi cherché
  juste SOUS le bonnet, en proportion de sa taille (≥ 0,3 × aire du bonnet en px de peau dans [cx ± d] × [cy, cy + 2d],
  d = côté de la boîte) ; l'ancien critère reste valable (OU). Mesuré : rappel 0,38 → 0,98, fausses têtes 1,67 → 1,52
  par image ; chaîne calibration auto + suivi : 5,1 → 12,0 joueuses par image (12 réelles), 382 → 900 positions,
  médiane 0,22 m / p90 0,32 m (lointaines comprises), équipes 99,6 %. Une tache sombre ou un reflet isolés sur l'eau
  restent rejetés. `tests/test_small_caps_p2_307.py` ; seuils resserrés dans `test_tracking_chain_p1_342`.
  À confirmer sur vraie vidéo 1080p (P0-10 (e)) : flotteurs orange/rouges = teinte « peau », surveiller les fausses têtes.
- [x] **P2-306** (passage 191, P0-14 « trépied qui panoramique ET zoome ») Banc P2-305 avec zoom : `render(zoom=)` /
  `camera_at(zoom=)` (focale ×1 → ×(1+zoom), deux cycles en 30 s). Mesuré : focale retrouvée à ≤ 2,2 px près
  (760 → 1 140 px), bord opposé ~0,11 m, côté caméra 0,42 m (×1,5) / 0,22 m (×2). `_vertical_up` pondère désormais par
  la longueur ANGULAIRE (px / focale) : une image zoomée ne pèse plus plus lourd (côté caméra ×1,5 : 0,51 → 0,42 m ;
  sans zoom : identique). `tests/test_autocalib_zoom_p2_306.py`. **Limite trouvée** : le TANGAGE de la verticale
  n'est contraint que par l'étalement en azimut des verticaux (la ligne d'eau, droite, ne fixe pas la rotation autour
  d'elle-même) ; avec l'oracle des vrais verticaux l'erreur serait 0,01°, mais le bruit du décor l'emporte au score
  (0,4–0,5° → hauteur caméra ~0,2–0,3 m, côté caméra ~0,4 m). Piste (P2) : un repère du côté proche (bas des poteaux
  de buts à x = 0 / L, ou bord proche du bassin quand il est visible) pour fixer le tangage.
- [x] **P1-343** (passage 191, banc P2-305) Calibration automatique : biais de ~1° de lacet / ~0,7 m en x expliqué et
  corrigé. Diagnostic (vérité terrain du banc) : repères de la ligne d'eau justes à ~0,05 m, rotations relatives justes ;
  avec la VRAIE verticale, la pose tombe à ~0,1 m. Coupable = la verticale : le RANSAC par COMPTAGE
  (`_ransac_plane_normal`) préférait une verticale penchée de 0,2–0,35° (milliers de segments courts un peu obliques du
  décor, coins de motifs fusionnés par LSD : plus d'« inliers » que la vraie à tous les seuils ; perte robuste
  cauchy/soft_l1 ou seuils resserrés : sans effet). FAIT : `autocalib._vertical_up` (tirage, score MSAC et ajustement
  pondérés par longueur², puis ajustement resserré à seuil/2). Mesuré sur 3 décors (graines 5/7/11) : côté caméra max
  0,47/0,30/0,41 → 0,16/0,15/0,12 m ; bord opposé ~0,07 m ; lacet 1,09/0,53/0,64 → 0,18/0,04/0,01° ; centre x
  0,67/0,27/0,40 → 0,14/0,06/0,03 m. Seuils du banc resserrés (bord opposé < 0,2 m, côté caméra < 0,3 m) ;
  `tests/test_autocalib_vertical_p1_343.py` (verticaux longs contre bruit court cohérent avec une verticale penchée :
  le comptage se trompe, `_vertical_up` < 0,05°). La piste « buts comme repères proches » n'est plus nécessaire sur le
  banc ; elle reste utile si une vraie vidéo montre peu de verticales longues. À confirmer sur vraies vidéos (P0-10 (e)).
- [x] **P1-342** (passage 190, banc P2-305 avec joueuses) Suivi vidéo (`analytics.pipeline.run`) : la couleur du
  bonnet était lue sur une zone FIXE de 6 px (720p) autour de la tête ; pour un bonnet lointain de 3–4 px de rayon, la
  zone mêlait eau et visage → 13 % des joueuses vues dans la mauvaise équipe (séparation des couleurs 6). FAIT :
  `pipeline.cap_patch_radius` = 0,4 × côté de la boîte du bonnet détecté, jamais plus grand qu'avant (sans boîte :
  comportement d'avant). Mesuré sur la chaîne complète calibration auto + suivi sous panoramique : équipes 87 → 99 %,
  séparation 6 → 21 ; positions médiane 0,41 m / p90 0,53 m (bonnets rendus à 0,2 m, correction par défaut 0,12 m).
  `tests/test_tracking_chain_p1_342.py` (1 test ~40 s, échoue sans le correctif) : PREMIER test de la chaîne P0-10
  réelle (aucune simulation). Lacunes : 5 joueuses vues sur 12 par image en moyenne (bonnets lointains < 12 px² rejetés
  par `local_object_tracking.detect`), d'où 2 pistes longues sur 12. `tracking3d` (module Tracking 3D) classe les
  bonnets par masques de couleur de blob (`autocolors`), pas par zone fixe : non concerné.
- [x] **P1-341** (passage 190, banc P2-305) Calibration automatique : `autocalib._dense_run` rendait les extrémités
  des segments rouge / jaune de la ligne d'eau arrondies aux bords de cases de 0,25° (écart ~0,15° par repère) ; la
  ligne d'eau étant une droite, la pose de caméra est mal conditionnée et ce biais devenait ~1,1° de lacet et ~0,7 m.
  FAIT : bornes = angles mesurés extrêmes à l'intérieur du bloc retenu (pixels isolés toujours ignorés). Mesuré sur le
  banc : lacet 1,1° → 0,9°, côté caméra max 0,49 → 0,41 m, bord opposé ~0,1 m. Banc corrigé : sol et fond gris
  (le sol coloré du bord opposé et un fond couleur peau créaient de faux repères / fausses têtes propres au rendu).
  Test `test_dense_run_bounds_are_the_samples_not_bin_edges` (échoue sans le correctif), seuils du banc resserrés
  (bord opposé < 0,3 m, côté caméra < 0,6 m). Reste ~0,9° de lacet : piste (2) de P2-305 (buts comme repères proches).
- [x] **P1-340** (passage 190, mesuré sur le banc P2-305) Précision affichée de la calibration automatique trompeuse :
  les repères sont PROJETÉS depuis la caméra trouvée, donc l'écart de leur homographie (`erreur_m`,
  `calibration_error_m`, `erreur_calibration_m` de la qualité, « erreur 0.00 m » par partie) valait ~0 et s'affichait
  « écart moyen 0,00 m » sur la page Suivi vidéo ; le banc mesure jusqu'à ~0,8 m côté caméra. FAIT :
  `tracking_routes._auto_calibration` prend l'écart d'ajustement de la ligne d'eau du bord opposé
  (`erreur_m_approx`, seule mesure réelle), `erreur_mesurable` = faux ; résultat du suivi (une vidéo / par partie)
  réécrit avec cet écart ; `quality.precision_calibration` = `tracking_setup.AUTO_CALIBRATION_NOTE` (« côté caméra non
  contrôlé… ~1 m près ») visible dans la qualité du rapport ; page Suivi : « écart ~0,23 m sur la ligne d'eau du bord
  opposé ; côté caméra non contrôlé » ; `local_match_report.html` : « ± x m bord opposé » ; message de fin de
  `autocalib`. `tests/test_auto_calibration_error_p1_340.py` (2 tests, échouent sans le correctif).
- [x] **P2-305** (passage 190, piste du passage 189) Banc d'essai de la calibration AUTOMATIQUE sans simulation :
  `tests/synthetic_autocalib_video.py` (trépied qui panoramique ±5 m, décor fixe texturé, panneaux à bords verticaux,
  ligne d'eau rouge/jaune/verte du bord opposé, buts ; joueuses optionnelles `players=` à 0,2 m au-dessus de l'eau ;
  vérité : `camera_at(t)`). Avant, TOUS les tests remplaçaient `auto_calibrate_long` par un faux.
  `tests/test_autocalib_synthetic_p2_305.py` (1 test, ~25 s) : `auto_points` réel retrouve la caméra (< 2 m), bord
  opposé < 0,6 m, côté caméra < 1,2 m. **Mesures (pour P0-10 (e))** : focale exacte (760 ± 1), rotations relatives
  justes, mais biais absolu constant ~1,1–1,3° en lacet + centre décalé de ~0,7–0,9 m en x → bord opposé ~0,3 m,
  côté caméra jusqu'à ~0,8 m, alors que `erreur_m_approx` annonce 0,14 m. `_rope_pixels` ramasse beaucoup de pixels
  colorés du décor sur les côtés du bassin (filtre de pente du haut de l'eau essayé : sans effet, annulé). Avec la
  caméra VRAIE + `hauteur_tete_m` = hauteur réelle, `analytics.pipeline.run` sous panoramique donne ~0,05 m (la
  compensation de caméra est juste) ; avec la calibration auto : médiane 0,73 m, p90 6 m, équipes 79 %, 2 pistes
  longues sur 12, et 2 à 12 joueuses vues sur 12 par image (bonnets lointains de 3–5 px mal détectés). Pistes :
  (1) chercher le biais de lacet (extrémités `_dense_run` des segments rouge/jaune, poids de la verticale) avec ce banc ;
  (2) ajouter les buts (poteaux blancs à x = 0 et x = L) comme repères du côté proche ; (3) détection des petits bonnets.
- [x] **P2-304** (passage 190, lacune du passage 189) Rapport statistique `/statistiques` : un suivi vidéo lancé mais
  absent du rapport (en cours, en échec avec sa raison, interrompu > 3 h, terminé mais fichier résultat illisible) était
  tu — seules les sections manquaient. `match_stats_routes._tracking_state_note` (réutilise
  `analysis_result_clean_v2._tracking_state`, P2-303) l'écrit dans le bandeau de tête ; rien si aucun suivi lancé.
  `tests/test_stats_tracking_state_p2_304.py` (1 test).
- [x] **P2-300** (passage 187, vidéo ffmpeg avec but au tableau 3-2 → 4-2) Le but lu au tableau s'affichait
  « Goal candidate home » dans la chronologie unifiée et les candidats (types `goal_candidate_home/away`,
  `score_change_window_*` absents de `CANDIDATE_LABELS`) ; résumé « entre 39.9s et 53.2s … ralenti/replay; ».
  Libellés français (côté = chiffre de gauche / droite du bandeau, équipe à confirmer) et instants « 39,9 s ».
  `tests/test_score_candidate_labels_p2_300.py` (2).
- [x] **P2-297** (passage 185, mesuré) Export .zip d'une vidéo importée : il découpait DANS la requête tous les extraits manquants (réglages 72 clips / 72 cibles d'images / 48 triples, alors que l'analyse n'en prépare que 48 clips) — 40 buts vérifiés ajoutés après l'analyse = **122 s** avant le premier octet (risque d'expiration chez l'hébergeur, double clic = double découpe). FAIT : `deep_analysis_sequences.pending_local_media` (compte ce que `materialize_deep_sequence_pack` découperait, mêmes conditions, fichiers disparus compris) ; `analysis_product_routes.export_complete_analysis` : ≤ `EXPORT_INLINE_MEDIA` (6) manquants = découpés tout de suite comme avant, au-delà = `_start_export_media` (fil de fond, un seul par match) et le .zip part immédiatement avec `05_evidence/EXTRAITS_EN_PREPARATION.txt` (« n extraits… en préparation : retélécharger dans quelques minutes ; statistiques, rapport et données complets »). Mesuré : 122 s → 3,0 s ; fond terminé en 116 s ; .zip suivant complet (174 Mo), sans la note. `tests/test_export_media_background_p2_297.py` (2 tests). Non fait : la page résultat n'affiche pas « extraits en préparation » pendant ce fond (la galerie montre les extraits au fur et à mesure).
- [x] **P2-298** (passage 186) « Max séquences » (`POST /matches/{id}/analysis/evidence-pack`, bouton de la bibliothèque d'analyses) découpait DANS la requête jusqu'à ~230 extraits / images (32 événements + 24 candidats × clip+image, puis 48 clips / 72 cibles d'images) : plusieurs minutes, coupure du proxy. FAIT : `services/analysis_product.pending_exact_evidence` (compte sans écrire, mêmes conditions que `build_exact_evidence_pack`) + `pending_local_media` ; > `EXPORT_INLINE_MEDIA` (6) = `_start_media_job` (fil de fond générique, partagé avec l'export P2-297, un seul par match), sinon découpe immédiate comme avant ; vidéo non importée inchangée. Page résultat (`analysis_result_clean_v2`, section #sequences) : « Extraits vidéo et images en cours de préparation sur le serveur : rechargez… » tant qu'un fond tourne pour ce match (`media_in_preparation`, par processus) — couvre aussi le fond de l'export .zip. `tests/test_evidence_pack_background_p2_298.py` (3 tests).
- [x] **P2-299** (passage 186) Galerie du rapport (`deep_analysis_sequences.sequence_gallery`) : elle ne lisait que `analysis_deep_*` ; au-delà de son quota (48 extraits pour 72 cibles), l'extrait « preuve exacte » découpé pour ce MÊME instant (événement vérifié / candidat, P3-92) restait caché → « Extrait vidéo non disponible ». FAIT : repli sur un média `analysis_exact*` à ≤ 0,55 s (fichier présent ; même événement d'abord), extrait et/ou 1 image ; jamais un média d'un autre instant. `tests/test_gallery_exact_fallback_p2_299.py` (1 test, échoue sans le correctif).
- [x] **P2-296** (passage 185) Extraits / images d'analyse dont la fiche est en base mais le fichier disparu (dossier de preuves effacé — hébergement temporaire, disque nettoyé — base conservée, ex. Postgres + disque éphémère) : `deep_analysis_sequences._artifact_exists` ne regardait que la base → ni « relancer l'analyse » ni l'export .zip ne les recréaient ; galerie sans extrait (fichiers absents déjà filtrés). FAIT : `_drop_missing_local_media` (fiches `analysis_deep_*` clip / image sans fichier retirées puis recréées depuis la vidéo importée, sans doublon ; autres sources jamais touchées). Vérifié sur la vidéo de 4 min : 28 extraits + 84 images recréés, mêmes nombres qu'à l'origine. `tests/test_missing_evidence_regenerated_p2_296.py` (échoue sans le correctif). Mesure annexe : la 1ʳᵉ préparation des extraits d'une vidéo importée prend ~89 s (4 min de vidéo, 28 clips + 84 images ffmpeg), la lecture vidéo + score ~73 s dont 53 s de `VideoCapture.set` (vidéo à GOP de 10 s) — en tâche de fond, gardé.
- [x] **P2-295** (passage 185, performance mesurée sur une vidéo importée RÉELLEMENT analysée : 4 min 1280×720, 78 Mo) « Télécharger le dossier complet (.zip) » : **59 s** à chaque téléchargement (89 Mo d'extraits). Cause : `StreamingResponse(BytesIO)` lit le fichier LIGNE par ligne (octet 0x0A) → ~350 000 morceaux traversant `BaseHTTPMiddleware` et GZip ; construire le zip ne prend que 2,4 s. FAIT : `analysis_product_routes.zip_chunks` (blocs de 1 Mio, repart du début) + `Content-Length`. Mesuré : 59 s → 2,3–2,6 s, octets identiques. `tests/test_zip_export_chunks_p2_295.py` (2 tests, échouent sans le correctif : blocs, taille annoncée, nombre de messages ASGI). Autres pages du même match (résultat, statistiques, codage, suivi, rapport HTML) : 0,01–0,26 s, rien à faire.
- [x] **P2-294** (passage 184, performance) Fiche équipe (`/teams/{id}` : cumul de saison P2-270 + effectif codé P2-265, jusqu'à 30 matchs), fiches joueuses et tableurs recalculaient `events.compute` de chaque match à chaque affichage : 1,3 s pour 30 matchs ordinaires, 4,6 s pour 10 codages de 2 900 lignes. FAIT : `match_stats_routes.computed_stats` mis en cache par contenu (SHA-256 du texte source + catégorie, bassin, durées, noms ; 128 entrées, verrou, copie profonde). 2ᵉ affichage : 1,3 → 0,25 s et 4,6 → 0,11 s. Le 1ᵉʳ affichage reste lent sur de gros codages (lecture + contrôles de cohérence par match). `tests/test_computed_stats_cache_p2_294.py` (cache, copie, invalidation par un import « Ajouter »).
- [x] **P2-293** (passage 184, performance) « Vos matchs » et le tableau de bord recalculaient le résumé complet du codage (lecture, contrôles de cohérence, couverture) de CHAQUE match codé à chaque affichage : 0,4 s par match de 2 900 lignes, 4,1 s pour une liste de 10 matchs (mesuré TestClient). FAIT : `analytics/app_bridge.coding_summary` mis en cache par contenu (empreinte SHA-256 du texte codé + noms + durées + lectures du tableau + bassin ; 32 entrées, verrou, copie profonde rendue car les appelants complètent le dictionnaire) ; calcul réel dans `_coding_summary`. Liste de 10 matchs : 4,1 s → 1,5 s (1er affichage) → 0,07 s ensuite. Une modification du codage ou d'un réglage change la clé (jamais de résumé périmé). `tests/test_coding_summary_perf_p2_293.py` (2 tests cache).
- [x] **P2-292** (passage 183) Rapport statistique : prolongation codée (période 5+, hors tirs au but) sans durée réglée = comptée comme une période réglementaire de 8 min (« sur 48:00 de périodes codées », temps en tête, plus longue période sans marquer) ; seule la ligne « Définitions » le laissait deviner. `match_stats_routes` ajoute au bandeau « Prolongations comptées comme des périodes de 8 min : leur durée n'est pas réglée… la régler dans « Coder le match » » (jamais devinée depuis les chronos). `tests/test_overtime_length_notice_p2_292.py` (3 tests).
- [x] **P2-291** (passage 183) Page résultat : « 22 événements codés » / « Codage : 22 événements » à côté d'une « Chronologie codée (26 événements) » quand une séance de tirs au but est codée (ses tirs sont hors statistiques du match mais listés). `coding_summary` renvoie `shootout_events` ; page résultat et rapport portable écrivent « 22 événements codés + 4 tirs au but » ; « Qualité des données » du rapport statistique : « 22 (hors séance de tirs au but) ». `tests/test_shootout_event_count_p2_291.py` (2 tests).
- [x] **P2-290** (passage 183) Import : ligne « Penalty » SANS issue toujours rejetée (P2-130 : concédé ? obtenu ? tir ?), même quand le tir de penalty est codé au même instant (feuille de club : une ligne pour la faute, une pour le tir) → penalty concédé absent du tableau des fautes, « fautes probablement non codées » en contrôle. `app_bridge._resolve_bare_penalties` : exactement UN tir de penalty (hors tirs au but) au même instant dans les fichiers importés tranche — tiré par l'autre équipe = penalty concédé (joueuse = fautive), par la même équipe = penalty obtenu (provocatrice) ; faute déjà codée au même instant complétée, jamais doublée ; lecture signalée « à vérifier » ; aucun / plusieurs tirs = rejet d'origine + raison (« aucun tir de penalty au même instant… »), ordre des rejets conservé. `tests/test_bare_penalty_context_p2_290.py` (7 tests) ; P2-130 inchangé et vert.
- [x] **P2-289** (passage 182) Liste des matchs : deux équipes du même nom (ex. « Club A » femmes / hommes, P1-334) étaient indiscernables. `main.matches_page` calcule les homonymes ; `matches.html` écrit « · Féminin / Masculin » à côté du nom, seulement dans ce cas. Test ajouté à `tests/test_team_category_same_name_p1_334.py`.
- [x] **P2-288** (passage 182) Transition défensive : une perte suivie d'une nouvelle possession de la MÊME équipe (possession adverse non codée) sortait du dénominateur « l'adversaire marque sur x/y possessions » sans le dire. `advanced.transitions` compte `pertes_sans_possession_adverse_codee` ; le point clé l'ajoute entre parenthèses (« non comptée »). `tests/test_analytics_loss_gap_p2_288.py` (3 tests, 2 échouent sans le correctif).
- [x] **P2-220** (passage 160, plusieurs liens YouTube) Page « Coder le match » : dans une partie dont les parties précédentes n'ont jamais été ouvertes (durées inconnues, instant de chronologie NaN), les boutons « −5 s / +5 s » et les flèches ← → ne faisaient RIEN (NaN + 5 ignoré par le lecteur) — constaté dans Chromium avec un lecteur YouTube simulé. `v.seekBy(d)` (`templates/match_coding.html`) se déplace dans la partie ; l'instant de chronologie reste non enregistré (jamais deviné). Partie calée : comportement inchangé. `tests/test_coding_seek_uncalibrated_part_p2_220.py` (2, Chromium réel, ignorés si Playwright absent).
- [x] **P2-219** (passage 159, fichiers de stats + lien YouTube) Formulaire « Nouvelle analyse » : lien YouTube (et autres parties) saisi puis « Créer le match depuis les statistiques » → `/stats/import/new` ignorait le lien en silence (match `video_source=none`, pas de lecteur YouTube dans « Coder le match », pas de « ▶ » sur les actions). Le lien est normalisé, validé (lien invalide, liste de parties refusée ou parties sans lien principal = 400, rien n'est créé) et enregistré AVANT l'import (`video_source=youtube`, statut `source_link_saved`, parties `MatchYoutubeParts`, supprimées aussi si l'import échoue) pour que la colonne « partie » soit lue (P1-317). Note du panneau mise à jour dans `templates/match_new.html`. Suite : bouton du lien (« Analyser sur ordinateur » / « Enregistrer le lien ») avec des fichiers de stats choisis = fichiers jamais envoyés (formulaire url-encodé), en silence → `static/analysis-input-mobile.js` demande confirmation et envoie au bouton des statistiques (lien gardé) ; Annuler = lien seul, fichiers retirés (requestSubmit différé : pendant « submit » le navigateur l'ignore). `tests/test_stats_import_with_youtube_p2_219.py` (5, dont 2 dans Chromium réel, ignorés si Playwright absent).
- [x] **P2-218** (passage 158, fichier(s) de stats) `/matches/{id}/report.json` et `/api/matches/{id}/performance` d'un match importé depuis des fichiers de stats : « Score tagué —–— », `event_count` 0 et un `statboard` de zéros, sans aucune mention du codage (le HTML a le bandeau P1-308). Clé `coded_stats` ajoutée (`services/coded_stats_notice.coded_stats_json` : nombre d'actions, score codé — inconnu = null —, buts / tirs par équipe et par situation, lien `/statistiques`) ; null sans codage. `tests/test_report_json_coded_stats_p2_218.py` (3).
- [x] **P2-217** (passage 156, fichier(s) de stats sans vidéo) Page résultat d'un match créé depuis des fichiers de stats (aucune vidéo, aucun lien) : le bloc « Analyse vidéo automatique » affichait « La fin du traitement ne signifie pas… », « reconnaissance des actions non activée », « 0 lecture du score », les mesures physiques et l'analyse tactique vide alors qu'aucun traitement vidéo n'avait eu lieu ; l'étape 3 proposait « une analyse Tracking 3D / Gemini du lien YouTube » sans lien. `templates/analysis_result_clean_v2.html` : sans vidéo ni lien ni donnée automatique, une phrase (`id="noVideoAnalysis"`) remplace ces blocs ; proposition Tracking 3D seulement avec un lien. `tests/test_result_page_no_video_p2_217.py` (2).
- [x] **P2-216** (passage 156, lien YouTube / match sans codage) Rapport statistique `/statistiques` d'un match sans codage NI événement vérifié : le bandeau disait « rapport construit à partir des événements vérifiés de l'appli (chronologie approximée par tranches…) » pour un rapport vide. `match_stats_routes._stats_source` : bandeau « Aucun codage statistique ni événement vérifié… toutes les statistiques sont non mesurées (« – ») » + comment les obtenir ; bandeau inchangé dès qu'au moins un événement vérifié existe. `tests/test_stats_page_empty_p2_216.py` (1).
- [x] **P2-204** (passage 143) Ordre des parties vidéo : l'import principal triait déjà les parties en ordre naturel (Q1, Q2 … Q10), mais le suivi 3D multi-fichiers (`tracking3d_routes._new_match_from_uploads`), le logiciel local (`local_start_routes.start_local`, liste `find_videos`) et le regroupement d'analyses (`group_existing`) triaient en ordre LEXICAL : « Q10 » avant « Q2 » → sur un match découpé en ≥ 10 parties, quart-temps / instants assemblés dans le mauvais ordre. Clé commune `services/natural_order.natural_key` (aussi utilisée par `premium_ingest_routes`, import et ajout de parties : doublon retiré). `tests/test_natural_order_p2_204.py` (2 tests : clé pure locale ; route suivi 3D → CI).
- [x] **P2-203** (passage 143) Logiciel local (`local_start_routes`, entrée multi-fichiers « les 4 quart-temps ») : les vidéos de caméscope (.mts / .m2ts de carte SD, .ts, .mpg, .3gp, .wmv…) n'apparaissaient pas dans la liste des vidéos trouvées et un chemin collé était refusé (« mp4, mov, m4v, webm, mkv, avi ») alors que l'import du site les accepte (P2-119 / P2-197) ; un enregistrement d'écran sans durée était refusé (P2-200) au lieu d'être réparé. `LOCAL_VIDEO_EXT` = `VIDEO_EXT | CONVERT_EXTENSIONS` (recherche + saisie) ; `_prepare_video` : lien/copie dans le dossier de l'analyse, conversion .mp4 (remux sans perte si possible) puis `ensure_known_duration` — le fichier d'origine n'est jamais modifié (remplacement de l'entrée du dossier d'analyse seulement). Échec de conversion = message en français, dossier nettoyé (P2-198). `tests/test_local_camcorder_formats_p2_203.py` (3 tests, fastapi → CI ; logique de conversion vérifiée localement : .MTS → video.mp4 remux 6,0 s, original identique octet pour octet).
- [~] **P2-202** (passage 143) Lecture des numéros de bonnet (`services/cap_number_vision.py`, non branchée) — **évaluée, NE PAS BRANCHER en l'état**. (a) FAIT : `sample_cap_numbers` lisait 56 images régulières (une toutes les ~45 s sur un match de 40 min), toujours au-delà de la fenêtre de continuité de 8 s de `_compatible` : aucune lecture répétée possible, donc aucun numéro jamais retenu → lecture par paires rapprochées (`BURST_GAP_S` = 2 s, même budget d'images). `tests/test_cap_number_bursts_p2_202.py` (2 tests, le 1er échoue sans le correctif ; lecture isolée toujours rejetée, `identity_status` = `player_indeterminate`). (b) BLOQUÉ : essai sur image synthétique 1280×720 (eau bleue bruitée, 3 bonnets blancs « 7 », « 12 », « 3 » de ~32 px) : **23 s de calcul par image** (Tesseract psm 11 sur l'image entière agrandie ×3), **0 numéro sur 3 lu, 2 faux numéros** (« 4 », « 17 ») sur le bruit de l'eau avec confiance 0,70–0,82. Brancher cette brique fabriquerait des bonnets. Piste : détecter d'abord les bonnets (blobs/YOLO des joueuses), OCR seulement sur de petites vignettes autour de la tête, exiger ≥ 3 lectures concordantes ; évaluer sur vraies vidéos 1080p avant tout affichage (même condition que P0-10 (e)).
- [x] **P2-201** (passage 142) Suivi 3D — `tracking3d/autocolors.infer_colors`, `calib_check.correct_track`, `autocalib.auto_calibrate` / `auto_calibrate_long` lisaient le nombre d'images OpenCV sans garde (lacune du passage 141) : enregistrement sans durée → durée négative, plage vide, échec muet. Nouveau `tracking3d/videoinfo.frame_count` / `duration_s` (négatif / non fini / > 24 h = inconnu) ; nombre d'images inconnu → lecture jusqu'à la fin réelle (ou `end_s`) ; durée inconnue sans fin demandée → `AutoCalibError` « Durée de la vidéo illisible : préciser la fin de la plage ». Paquet `tracking3d` autonome (logiciel local) : pas d'import de `services/`. `tests/test_tracking3d_frame_count_p2_201.py` (2 tests).

- [x] **P2-196** (passage 138) Plusieurs fichiers vidéo dont un sans piste son (enregistrement d'écran, caméra muette) : le réencodage supprimait le son de TOUT le match (« vidéo seule »), et la copie de flux (même encodage) le perdait aussi quand la 1ʳᵉ partie était muette → plus aucun sifflet détectable. `services/video_parts` : son gardé dès qu'une partie en a, silence aligné (`anullsrc`, durée de la partie) pour les parties muettes, y compris à l'insertion d'une partie ; présence du son dans la signature de copie ; manifeste `parts[].audio` (inconnu laissé absent pour les anciens manifestes, jamais inventé) ; `_has_audio` sans ffprobe (ffmpeg d'imageio) lit l'en-tête au lieu de répondre toujours « non ». Rapport (`analysis_result_clean_v2.html`, vidéo assemblée) : colonne « Son », « sans son » + « non mesuré, pas « aucun sifflet » ». `tests/test_video_parts_mute_p2_196.py` (5) ; `test_video_parts_audio.py` : test « partie muette → vidéo seule » remplacé par l'exigence plus forte (son gardé, durée, drapeaux) + cas « aucune partie avec son → vidéo seule ».
- [x] **P2-197** (passage 141) Suivi 3D (`/tracking-3d/new`, un ou plusieurs fichiers) : les vidéos de caméscope (.mts / .m2ts), .ts, .mpg, .3gp, .wmv, .flv étaient refusées (« Format vidéo non pris en charge ») alors que l'import principal les accepte (P2-119) ; le champ `accept="video/*"` masquait même les .MTS sous Windows. `tracking3d_routes._store_video` : mêmes extensions que l'import principal, conversion `services/video_convert.convert_to_mp4` (remux sans perte si H.264/HEVC, son seul réencodé) dans un fil séparé AVANT la lecture OpenCV (un flux MPEG-TS lu directement n'a qu'un nombre d'images estimé → durée et instants faux) ; échec = 400 « Vidéo non convertible : … » et dossier nettoyé. Logiciel local (`local_start_routes`, lecture directe des fichiers du PC) inchangé. `tests/test_tracking3d_upload_convert_p2_197.py` (3 tests).
- [x] **P2-198** (passage 141) Suivi 3D, logiciel local, plusieurs fichiers (ex. 4 quart-temps) : un fichier illisible ou d'un format refusé au milieu de la sélection laissait les analyses des fichiers PRÉCÉDENTS (« uploaded », sans match) dans la liste, vidéos sur le disque, et l'erreur ne nommait pas le fichier. `tracking3d_routes._new_match_from_uploads` : formats vérifiés avant tout enregistrement ; échec d'un fichier = analyses déjà créées et leurs dossiers supprimés (tout ou rien), message « <fichier> : <raison> ». Test ajouté à `tests/test_tracking3d_upload_convert_p2_197.py`.
- [x] **P2-199** (passage 141) Suivi 3D : un enregistrement de navigateur / d'écran (WebM de MediaRecorder, écrit « en direct », sans durée ni index) donnait à OpenCV un nombre d'images NÉGATIF (≈ −2,3·10¹⁷) → `duration_s` ≈ −9·10¹⁵ s enregistrée, choix du segment à analyser cassé (`end` négatif). Nouveau `services/video_duration` : `plausible_duration` (non fini, ≤ 0, > 24 h = inconnue) ; `ensure_known_duration` réécrit la COPIE importée par copie de flux ffmpeg (`-c copy`, sans perte, quelques secondes) qui restaure durée et index, fichier laissé intact en cas d'échec. `tracking3d_routes._store_video` l'appelle (fil séparé) ; durée encore inconnue = 0 (traité comme « inconnue » partout), jamais négative ; logiciel local (`local_start_routes._probe`, fichiers originaux du PC jamais réécrits) : même garde, durée 0 si inconnue. `tests/test_video_duration_p2_199.py` (3, locaux) + 1 test de route.
- [x] **P2-200** (passage 141) Logiciel local : une vidéo sans durée ni index lue directement (WebM d'enregistrement d'écran) donnait à `tracking3d.pipeline.run` un nombre d'images négatif → 0 image lue, analyse VIDE présentée comme terminée. Refus explicite (« Nombre d'images de la vidéo illisible (enregistrement sans durée…) : réenregistrer en .mp4, ou l'importer sur le site qui la répare ») — les fichiers originaux du PC ne sont jamais réécrits. `tests/test_tracking3d_no_duration_p2_200.py` (échoue sans le correctif).
- [x] **P2-194** (passage 114) Tableau « Fautes personnelles par joueuse et par période » : la colonne de l'exclusion
  définitive ne lisait que la 3e faute ; une brutalité ou une exclusion avec remplacement laissait « – ». Colonne
  renommée « Exclusion définitive », remplie aussi pour ces fautes (`events.fouls_by_player_period` via
  `definitive_foul`), légende complétée. Test : `…_p1_239.py::test_brutality_fills_the_definitive_exclusion_column_p2_194`.

- [x] **P2-195** (passage 115) Séance de tirs au but : le détail marquait ✗ tout tir manqué, sans distinguer un arrêt
  de la gardienne d'un tir hors cadre / poteau / contré, et les arrêts de la séance (exclus à juste titre des
  statistiques du match) n'apparaissaient nulle part. `events.shootout_summary` ajoute `gardiennes` (arrêts, tirs cadrés
  subis, détail par gardienne quand la colonne « gardienne » est codée) ; `report._shootout_detail` affiche
  « Gardiennes pendant la séance : … » (`#tirsAuButGardiennes`). Statistiques du match inchangées. Test :
  `tests/test_analytics_shootout_goalkeepers_p2_195.py` (4 tests, 2 échouent sans le correctif).

- [x] **P2-68** (passage 41) Feuille de totaux avec une colonne combinée « buts/tirs » (« G/Sh », « Goals/Shots »,
  « Buts / Tirs »…, cellules « 2/5 » ou « 2 - 5 ») : la feuille n'était pas reconnue (aucune colonne « buts »). Lue et
  séparée en buts + tirs (`box_score.GOALS_SHOTS`) ; « - » = non renseigné (jamais 0/0) ; cellule illisible ou buts > tirs =
  ligne rejetée et listée ; colonnes séparées présentes = elles priment. Aide de `/codage` complétée.
  `test_combined_goals_shots_column_is_split_not_guessed`, `test_separate_goals_and_shots_columns_win_over_combined_one`.

- [x] **P2-84** (passage 51) Feuille de totaux : temps de jeu impossibles acceptés sans un mot (40 min sur un match de
  4 × 8 min, secondes saisies comme des minutes « 1475 »). `box_score.minutes_checks` (durée max = 4 périodes + 2
  prolongations, réglages de durée du match ; total d'équipe > 7 joueuses × durée) -> liste `#boxMinutesCheck`
  « à vérifier » dans la section de la feuille ; valeurs gardées telles qu'importées.
  `test_impossible_playing_time_is_flagged_not_corrected`.

- [x] **P2-83** (passage 51) Écarts feuille de totaux ↔ codage quand le codage ne couvre pas toutes les périodes : la
  liste d'écarts laissait croire à des erreurs d'attribution alors que la feuille couvre le match entier. Section
  « Feuille de match importée » : `#boxPartialCoding` nomme les périodes sans événement codé et dit que le codage incomplet
  peut expliquer une partie des écarts (affiché seulement s'il y a des écarts ; rien n'est corrigé).
  `box_score.render_html(missing_periods=…)`, `test_discrepancies_with_partial_coding_are_explained`.

- [x] **P2-82** (passage 51) Feuille de totaux en plusieurs fichiers (buts dans un fichier, exclusions / arrêts dans un
  autre) : la même joueuse dans le 2e fichier était rejetée (« déjà présente ») -> colonnes du 2e fichier perdues ; et un
  import « Ajouter » d'une feuille REMPLAÇAIT la feuille déjà enregistrée. Maintenant `box_score.parse_files` réunit les
  colonnes complémentaires d'une même joueuse venant de fichiers différents ; même colonne avec valeur différente = ligne
  refusée et listée (« valeurs différentes : buts 2 / 3 »), buts > tirs après réunion = refus ; doublon dans le même
  fichier = refus comme avant. `match_stats_routes` (mode « ajouter ») relit d'abord la feuille enregistrée. Une feuille
  SANS colonne buts (fichier des seules exclusions / arrêts) est désormais reconnue comme feuille de totaux
  (`_is_box_header` : toute colonne de statistique comptée, temps de jeu seul exclu).
  `test_same_player_in_two_files_*`, `test_import_box_score_add_mode_completes_existing_sheet`.

- [x] **P2-81** (passage 51) Feuille de totaux SANS colonne equipe (feuille d'une seule équipe, ou feuille officielle en un
  bloc par équipe avec le nom de l'équipe en titre) était refusée en entier (« colonne equipe absente »). Maintenant l'équipe
  vient d'une ligne de titre d'une seule cellule qui la nomme EXACTEMENT (« A », « Équipe B », nom saisi), avant l'en-tête ou
  entre deux blocs (en-tête répété ignoré), sinon du nom du fichier / de la feuille Excel (« A.csv », « Granville.csv »).
  Aucun nom exact = refus comme avant (message enrichi) ; lignes avant tout titre reconnu = rejetées et listées.
  `box_score._label_team/_cells_team/_name_team`, aide `/codage`. 3 tests `test_sheet_without_team_column_*`.

- [x] **P2-69** (passage 41) Feuille de totaux : temps de jeu écrit « 24:35 » (min:s, feuilles officielles) faisait rejeter
  la ligne entière de la joueuse (« minutes doit être un entier ≥ 0 ») ; lu en minutes décimales (24,58), secondes ≥ 60 =
  rejet expliqué. `test_playing_time_written_min_sec_is_read_not_rejected`.

- [x] **P2-70** (passage 41) Import : situations écrites « 6x5 / 5x6 / 6x6 » et doubles exclusions (« 6c4 », « 5v4 » =
  supériorité ; « 4c6 », « 4v5 » = infériorité ; « 5c5 » = égalité numérique → jeu placé) rejetées comme inconnues ;
  traduites (`app_bridge.SITUATION_SYNONYMS`). Le libellé du rapport reste « Supériorité (6c5) » (catégorie, pas le nombre
  exact). Toute autre écriture (« 7c3 ») reste rejetée. `test_numeric_situation_spellings_and_double_exclusions_are_translated`.
- [x] **P2-71** (passage 43) Sifflets (`services/audio_whistle.py`, analyse rapide avec audio) : la fusion des fenêtres
  mesurait l'écart depuis la MEILLEURE fenêtre du coup de sifflet, pas la dernière → un long sifflet d'exclusion (~1 s)
  dont le pic est au début donnait 2 candidats. Écart mesuré depuis la dernière fenêtre. `tests/test_audio_whistle_merge.py`.
- [x] **P2-72** (passage 43) Multi-fichiers (`services/video_parts.py`) : le réencodage (parties d'encodages différents,
  et toute insertion d'une partie oubliée) produisait une vidéo SANS SON (`concat … a=0`) → aucun sifflet détectable sur
  ces matchs. Son gardé (AAC 48 kHz stéréo) quand toutes les parties en ont, nouvel essai vidéo seule si ce réencodage
  échoue ; une partie muette = vidéo seule comme avant. `tests/test_video_parts_audio.py`.
- [x] **P2-74** (passage 44) Tableaux joueuses : `video_session_routes._player_rows` lisait `row["statboard"]` alors que
  `player_deep_metrics` renvoie un dict plat (filtre/tri sur « ballons touchés » sans effet) et ajoutait une ligne vide
  pour une joueuse n'ayant que des candidats ; idem workspace détaillé. Attribution « X sur Y » (workspace, API
  `/api/v122/matches/{id}/player-metrics`) calculée sur les événements confirmés (+ `unconfirmed_excluded`).
  `tests/test_player_rows_candidates_only.py`.
- [x] **P2-73** (passage 43) Multi-fichiers : le réencodage ramenait TOUT en 1280×720 (perte de définition pour le suivi
  1080p de P0-10, les numéros de bonnet et le ballon). Cadre commun 1920×1080 dès qu'une partie a ≥ 1000 lignes, sinon
  1280×720 comme avant ; 25 i/s inchangé. `test_full_hd_parts_are_not_downscaled_to_720p`.

- [x] **P2-1** Fusion multi-fichiers de stats : doublons exacts normalisés ignorés ; recouvrements partiels entre fichiers
  (même période/chrono/équipe/type, détails différents) conservés et listés « à vérifier » (`merge_csv_files(conflicts=)`,
  bandeau d'import de `/statistiques`, clé JSON `conflits`).
- [x] **P2-2** Rapport principal : résumé du codage (score codé, tirs, périodes) + couverture des 12 familles
  (`analytics/app_bridge.coding_summary`, `analysis_result_clean_v2._stats_summary`, bloc `#codingSummary`).

- [x] **P2-3** Rapport portable (`/analysis/report.html`) : résumé du codage + couverture des 12 familles + table des
  parties vidéo assemblées.
- [x] **P2-4** Chronologie codée dans la page résultat (`#codedTimeline`, 600 premiers événements) avec lien
  `/matches/{id}#t=<video_s>` quand l'instant vidéo est codé.
- [x] **P2-6** Chronologie unifiée (`services/unified_timeline.py`, pur Python ; `#unifiedTimeline` page résultat) :
  codé + vérifié + candidats auto + actions IA vidéo, triés par instant vidéo, source étiquetée, aucune fusion automatique.
- [x] **P2-7** Import de classeurs Excel `.xlsx` (première feuille) mêlés aux CSV : `analytics/xlsx_import.py` (stdlib
  zipfile+XML, aucune dépendance), heures Excel converties (chrono « 07:00 » lu 7 h → 7 min ; impossible = rejeté).
- [x] **P2-8** Rapport portable : chronologie unifiée (`#unifiedTimeline`) avec les mêmes étiquettes de source.
- [x] **P2-9** Import : colonne `equipe` contenant le nom d'une équipe (export d'un autre outil) traduite en A/B quand
  le nom correspond exactement (accents/casse/tirets ignorés) à l'équipe du match ou aux noms saisis ; sinon rejet listé.
- [x] **P2-10** Import : vocabulaire d'autres outils traduit (accents/casse, anglais : shot/goal/saved/6v5…, « but » en type
  → tir réussi) via `TYPE/ISSUE/SITUATION_SYNONYMS` (`analytics/app_bridge.py`) ; valeurs ambiguës (« raté ») rejetées.
- [x] **P2-5** Score codé vs dernier score relu au tableau (OCR) : `analytics/app_bridge.score_check` (paire non
  ordonnée, statut concordant / partiel / écart, jamais de correction automatique), `#scoreCheck` page résultat + portable.

- [x] **P2-11** Import : `video_s` accepté en « m:ss », « h:mm:ss » ou décimal à virgule (`app_bridge._video_seconds`) ;
  valeur incohérente (1:75) rejetée.

- [x] **P2-12** Import multi-fichiers aligné sur une vidéo en plusieurs parties : colonne facultative `partie` (1, 2…) →
  `video_s` relatif à la partie, recalé avec le décalage du manifeste (`app_bridge._apply_part_offset`,
  `match_stats_routes._part_offsets`) ; partie inconnue/illisible = ligne rejetée et listée.

- [x] **P1-6** Contrôles de cohérence du codage (`analytics/consistency.py`, règles World Aquatics) : actions après la
  3e faute personnelle, bonnets hors 1–14, buts doublés au même instant, possessions « but » ≠ tirs « but », tirs hors
  bassin ; colonne « F. perso » (⛔ à 3) ; affichés dans le rapport stats (`#coherence`), la page résultat et le portable
  (`#codingCoherence`) ; + équipe identifiée à la fois par numéros et par noms. Signalés seulement, jamais corrigés.

- [x] **P2-13** Rapport statistique : « Liste des buts » (`report.goals_table`, `#listeButs`) — instant, buteuse, passeuse,
  situation, score cumulé et lien ▶ vers l'instant vidéo codé (`meta.video_link` = `/matches/{id}#t=`).

- [x] **P2-14** Import d'une feuille de match en totaux par joueuse (feuille officielle / tableur : Team, Cap, Goals, Shots,
  EF, Saves… ou equipe, joueur, buts, tirs…) : détectée à l'en-tête dans le même formulaire d'import, enregistrée à part
  (`MatchBoxScore`, `analytics/box_score.py`), jamais transformée en événements datés ; section `#feuilleTotaux` du rapport
  statistique (totaux par équipe, colonnes absentes ≠ zéro) + écarts buts/exclusions avec le codage ; `#boxScoreSummary`
  sur la page résultat. Doublons de joueuse, buts > tirs, équipe inconnue = lignes rejetées et listées.

- [x] **P1-7** Rapport statistique sans codage (événements vérifiés) : les périodes viennent des fenêtres détectées au tableau
  quand elles sont complètes et ordonnées (`app_bridge.usable_period_bounds/_clock_from_bounds`,
  `match_stats_routes._detected_period_bounds`) au lieu de tranches fixes de 8 min de vidéo (une vidéo de 65 min plaçait
  tout en P4 0:00). Bandeau explicite sur la méthode ; repli sur 8 min sinon.

- [x] **P2-25** Analyse tactique Tracking 3D rattachée à un match : table `match_tactics_links` (`MatchTacticsLink`, sans clé
  étrangère vers `tracking3d_jobs`, propriétaire revérifié à chaque lecture) ; carte `#tactique` de `/suivi` (tâches terminées
  du compte ayant `resultats/tactique.json`), `POST /matches/{id}/tactique/lier` (vide = détacher ; tâche d'un autre compte
  ou non terminée = 404) ; `services/tactics_link.py` (pur : observations, systèmes défensifs, situations d'attaque,
  couverture ; absent = « non mesuré ») → section `#tactique` du rapport statistique « à vérifier » + lien vers le rapport
  tactique complet ; export `09_tactique/` (tactique.json, rapport_tactique.html) ou absence écrite dans le README.
  RESTE : rattachement automatique (tâche lancée depuis un match), alignement temporel tactique ↔ codage.

- [x] **P2-26** Analyse Tracking 3D rattachée (P2-25) étendue aux tâches « lien YouTube » lues par Gemini et aux actions du
  suivi : fusion `tracking3d_routes._fusion_for` → section `#actionsAuto` du rapport statistique (200 premières, instant,
  action, équipe, bonnet, source, confiance « non renseignée » si absente) et `09_tactique/actions_detectees.csv` ;
  toujours « candidats à vérifier », jamais comptés dans les statistiques codées. C'est le chemin YouTube SANS partage
  d'onglet (Gemini lit la vidéo publique, aucun téléchargement par AquaMetric) — si la clé Gemini est configurée.
  RESTE : afficher ces candidats dans la chronologie unifiée de la page résultat (`services/unified_timeline.py`) ;
  noms d'équipes de la tâche (Blancs/Bleus) ≠ équipes du match : correspondance à proposer.

- [x] **P2-27** Actions de l'analyse Tracking 3D / Gemini rattachée dans la chronologie unifiée de la page résultat (et du
  rapport portable) : `services/tactics_link.py` (`parse_offset`, `timeline_alignment`, `timeline_rows`, purs),
  `unified_timeline(auto_actions=…)`, colonne `match_tactics_links.offset_s` (ajoutée aux bases existantes par
  `tracking_routes._ensure_tactics_offset_column`), champ « Décalage (s) » dans `/suivi#tactique`. Placement : décalage
  saisi (instant match = temps YouTube de l'action, sinon temps fichier, + décalage), sinon même vidéo YouTube que le
  match, sinon **non aligné** (ligne sans instant, instant de la tâche écrit — jamais deviné). Toujours « candidat à
  vérifier ». Match en plusieurs liens YouTube : la vidéo de la tâche est reconnue parmi les parties (`MatchYoutubeParts`)
  et placée au début connu de sa partie ; début non calé = non aligné, écrit.

- [x] **P2-28** Correspondance des équipes de l'analyse Tracking 3D (A/B, « Blancs/Bleus ») avec celles du match :
  colonne `team_a_is` ("A"/"B"/vide), sélecteur dans `/suivi#tactique`, `tactics_link.team_map` ; noms du match (codage
  s'il existe) dans la chronologie unifiée et la section `#actionsAuto` ; non précisé = nom d'origine suivi de
  « (nom Tracking 3D) ». Le CSV d'export garde les noms bruts de l'analyse.

- [x] **P2-29** Analyse Tracking 3D / Gemini lancée DEPUIS un match : `/tracking-3d?match_id=` (match du compte, 404 sinon)
  reprend le lien YouTube du match (mode YouTube coché si Gemini est prêt) et les noms des équipes ; `POST /tracking-3d/new`
  (`match_id`, vérifié avant toute création ; > 1 fichier = 400) → `tracking3d_routes._link_job_to_match` : rattachement
  remplacé, décalage vide (jamais deviné), `team_a_is` seulement si le nom saisi est exactement celui d'une équipe du match.
  `/suivi#tactique` : lien « Lancer une analyse… » + analyse rattachée en cours signalée (`#tactiqueEnCours`) et conservée
  au réenregistrement (`tracking_routes._pending_linked_job`) ; page résultat étape 3 (`#trackingFromMatch`) ; page de la
  tâche : lien retour (`#t3dLinkedMatch`).
- [x] **P2-30** Page de codage : « Candidats à vérifier » (`#reviewCandidates`, `services/unified_timeline.review_candidates`,
  `match_stats_routes._review_candidates`) — candidats auto, actions IA vidéo et actions Tracking 3D/Gemini rattachées AYANT un
  instant sur la vidéo du match ; « Revoir » = vidéo 3 s avant + équipe/bonnet présélectionnés seulement s'ils sont sûrs ;
  rien n'est ajouté au codage automatiquement (la personne code ce qu'elle confirme à l'image).
- [x] **P2-31** Page d'une tâche Tracking 3D : rattachement à un match du compte (`#t3dLinkMatch`,
  `POST /tracking-3d/jobs/{id}/match`, même tâche en cours), match d'un autre compte = 404.

- [x] **P2-32** Logiciel local : plusieurs fichiers vidéo lancés depuis un match du site (`/tracking-3d?match_id=`) — avant
  400 — créent le match local (chaîne des fichiers) ET le rattachent au match : colonne `match_tactics_links.local_match_id`
  (ajoutée aux bases existantes par `_ensure_tactics_offset_column`), `tracking_routes._local_match/_local_match_tactics`
  (tactique de la chaîne `local_start_routes.chain_dir`, actions de `evenements.csv` au temps de jeu filmé cumulé, lien
  vers `/analyser/match/{id}`) ; chaîne absente = rien affiché ; `#tactiqueMatchLocal` dans `/suivi` ; choisir une autre
  tâche remplace le match local. En ligne : toujours un seul fichier (400). Décalage jamais deviné.
- [x] **P2-33** Rapport statistique : déroulé du score (`events.score_flow`, `#derouleScore` dans `#score`) — changements
  d'équipe en tête, égalisations, plus grand écart par équipe, temps de jeu en tête/à égalité sur les bornes réglées
  (non mesuré si bornes inconnues), buts dans la dernière minute de chaque période ; séance de tirs au but exclue.
- [x] **P2-34** Rapport statistique : suite des temps morts (`events.after_timeouts`, `#apresTempsMort` dans `#situations`) —
  1er tir de l'équipe demandeuse dans les 35 s de la même période (tir / but) ; aucun temps mort codé = section absente.

- [x] **P2-35** Rapport statistique : « Tirs par joueuse et par situation » (`events.shots_by_player_situation`,
  `S['tirs_joueuse_situation']`, `report.player_situations_table`, `#tirsJoueuseSituation` dans `#joueuses`) — buts/tirs
  par situation codée + cadrés ; tireuse non codée = non attribuée ; tirs au but exclus. Export CSV joueuses :
  colonnes `buts_<situation>`/`tirs_<situation>` ajoutées EN FIN de ligne (imports existants inchangés).
- [x] **P2-36** Rapport statistique : « Moment du tir dans la possession » (`advanced.shot_timing`, `#momentTir` dans
  `#possessions`) — tranches 0-10 / 10-20 / 20+ s depuis la dernière possession codée de l'équipe (même période,
  penalties exclus) ; écart > 35 s ou aucune possession avant = « non rattaché » (compté à part, jamais placé) ;
  aucune possession codée = section absente (non mesuré). Constat « Points clés » quand ≥ 6 tirs rattachés : part des
  tirs pris après 20 s de possession et leur réussite.
- [x] **P2-37** Rapport statistique, « Dynamique par période » : colonne « Sup. » (buts en supériorité / occasions de la
  période, même règle que le total : possessions 6c5 codées, sinon exclusions adverses, jamais moins que les buts)
  (`advanced._powerplay`, `per_period`).
- [x] **P2-38** Rapport statistique : « Tirs localisés par joueuse et par zone » (`events.shots_by_player_zone`,
  `report.player_zones_table`, `#tirsJoueuseZone` dans `#joueuses`) — tir sans coordonnées ou sans tireuse non classé.
- [x] **P2-39** Tableau « Par gardienne » : colonne « Arrêts / cadrés par situation » (`S['gardiennes_situation']`) ;
  seuls les tirs cadrés où la gardienne est codée.
- [x] **P2-40** Rapport statistique : « Fautes personnelles par joueuse et par période » (`events.fouls_by_player_period`,
  `report.player_fouls_table`, `#fautesJoueusePeriode` dans la section défense) — exclusions + penalties concédés par
  période, total (⛔ à 3) et instant de la 3e faute ; fautive non codée = non attribuée. Export CSV joueuses :
  colonnes `fautes_perso_p<n>` en fin de ligne.

- [x] **P2-41** Déroulé du score : plus longue série de buts sans réponse par équipe (`serie_max`) et plus longue période
  sans marquer en temps de jeu (`disette_max`, seulement si les bornes des périodes sont connues, sinon absente)
  (`events.score_flow`, `report.score_flow_html`).

- [x] **P2-42** « Dynamique par période » : colonne « Arrêts » (arrêts de la gardienne / tirs cadrés adverses de la période)
  (`advanced.per_period`, `report.per_table`).

- [x] **P2-43** Section « Supériorité, infériorité » : suite de chaque exclusion — but marqué / encaissé (hors penalty)
  dans les 20 s de jeu suivantes de la même période, par équipe bénéficiaire ; fait chronologique, indépendant de la
  colonne « situation », libellé « ne prouve pas que le surnombre durait encore » ; rien si aucune exclusion codée
  (`events.after_exclusions`, `report.after_exclusions_html`, `test_analytics_after_exclusions.py`) ; ligne ajoutée
  aux « Points clés ».

- [x] **P2-44** « Par gardienne » : arrêts / tirs cadrés subis par zone de tir (tirs localisés hors penalty, gardienne
  codée) ; rien sans tir cadré localisé (`events.compute` → `S['gardiennes_zone']`, `report.goalkeepers_zone_table`,
  `test_analytics_goalkeeper_zones.py`).

- [x] **P2-45** Export tableur « Dynamique par période » : `/matches/{id}/statistiques_periodes.csv` (une ligne par équipe
  et par période ; vide = non mesuré), lien « Tableur par période » sur la page résultat, fichier ajouté au ZIP
  `07_statistiques/` (`stats_export.periods_csv`, `match_stats_routes.py`, `test_analytics_periods_csv.py`, assertions
  ajoutées dans `test_match_stats.py` et `test_agent_import_pipeline.py`).

- [x] **P2-46** Import : libellés de période d'autres outils traduits (`app_bridge._period_label`) — « Q1 », « P2 »,
  « Period 4 », « 3rd », « 4e », « 1er » → numéro ; « OT » / « Prolongation » / « Prol. 2 » → 5, 6. Avant : ligne
  rejetée (« periode » non entière). « 1re/2e mi-temps » volontairement NON traduit (une mi-temps ≠ une période) :
  rejet listé. `test_analytics_import_headers.py`.

- [x] **P2-47** Import : chrono « 7'30 », « 7'30'' », « 6 min 15 », « 5m02s » traduit en m:ss (`app_bridge._clock_label`).
  Justesse : « 7.30 » / « 7,30 » était lu 7,3 secondes restantes SANS le dire → ligne rejetée et listée (« ambigu,
  écrire m:ss »). `test_analytics_import_headers.py`.
- [x] **P2-48** Import : fichiers séparés par tabulations (copier-coller de tableur, `.tsv`) et Excel « Texte Unicode »
  (UTF-16) lus — avant : une seule colonne, refus « colonnes obligatoires absentes ». `app_bridge.sniff_delimiter`
  (`;` `,` tabulation, égalité = `,` comme avant) partagé avec `box_score` ; `_decode` reconnaît UTF-16 (BOM ou NUL
  alternés) ; champs `accept` + import client de la page de codage. `test_analytics_import_encodings.py`.
- [x] **P2-49** Import : lignes de titre avant l'en-tête (« Feuille de match », équipes, date, ligne vide) sautées
  (`app_bridge._header_line` : 1re des 10 premières lignes contenant periode/chrono/equipe/type) ; numéros de ligne des
  rejets = vraies lignes du fichier ; aucun en-tête trouvé = même erreur qu'avant. Étendu aux feuilles de totaux
  (`box_score._header_index`, un journal d'événements titré n'est jamais pris pour une feuille de totaux) et aux
  classeurs Excel (`xlsx_import._header_row` : la conversion des heures suit la vraie ligne d'en-tête et reconnaît
  les synonymes, ex. « Clock » au format heure — avant, seule une colonne nommée exactement « chrono » était convertie).
- [x] **P2-50** Import : vocabulaire élargi sans ambiguïté (`app_bridge.TYPE_SYNONYMS/ISSUE_SYNONYMS`) — type « Goal »
  (= tir réussi, avant rejeté), pluriels d'export (Shots, Steals…), ejection, faute ordinaire, Sub in/out → entrée/sortie,
  crossbar/transversale → poteau, fins de possession anglaises (exclusion drawn, shot clock violation, end of period…).
  « raté » reste rejeté (hors cadre ou arrêté ?). `test_analytics_import_headers.py`.
- [x] **P2-51** Import : fichier / feuille par période SANS colonne `periode` — la période vient du nom s'il est sans
  ambiguïté (`app_bridge.period_from_name` : « Q2.csv », « x.xlsx › 2nd », « Période 3 », « OT ») ; « 2.csv », « Feuil1 »,
  « match_q2 » restent refusés ; une colonne période présente prime. Aide de la page de codage mise à jour (séparateurs,
  toutes les feuilles, titres). `test_analytics_xlsx_sheets.py`.
- [x] **P2-52** Import : colonne de temps ÉCOULÉ dans la période (Elapsed, Time elapsed, Temps écoulé) convertie en chrono
  restant avec la durée de période réglée pour le match (`app_bridge._elapsed_to_clock`, prolongations comprises) ;
  hors période / « 1.30 » ambigu / illisible = ligne rejetée et listée ; une vraie colonne chrono prime ; heures Excel
  converties aussi. « time » seul reste refusé. `test_analytics_import_headers.py`.
- [x] **P2-53** Import : fichier / feuille par équipe SANS colonne `equipe` — l'équipe vient du nom s'il est EXACTEMENT celui
  d'une des deux équipes (accents/casse ignorés) ou « A » / « B » (`app_bridge.team_from_name`) ; « Nice » pour « CN Nice »
  reste refusé ; une colonne equipe présente prime. `test_analytics_xlsx_sheets.py`.
- [x] **P2-54** Types composés : « Man up goal » / « Power play goal » (but en supériorité), « Penalty goal », « Counter attack
  goal », « Post », « Saved shot », « Shot off target », « Tir hors cadre »… → type + issue (+ situation) ; appliqués seulement
  si l'issue / la situation de la ligne sont vides ou identiques, sinon la ligne est rejetée (contradiction listée). « Kick out »
  = exclusion, « Lost ball » = perte. Non traduits volontairement (ambigus) : Save/Arrêt comme type (équipe de la gardienne ?),
  Penalty seul, Offensive foul, Brutality/Red card, Exclusion drawn comme type. `test_analytics_import_composite_types.py`.
- [x] **P2-55** `.xls` / `.ods` / `.numbers` : refus avec la marche à suivre (enregistrer en .xlsx ou CSV).
  `test_import_old_excel_explains_how_to_convert`.
- [x] **P2-56** Lien YouTube collé sans https://, entouré de texte (« Q1 : youtu.be/… », numéroté) ou music.youtube.com :
  extrait et normalisé (`services.video.normalize_video_url` / `youtube_links`, création d'analyse et liste de parties) ;
  champs « Lien du match » passés en type texte (inputmode url conservé) pour ne plus être bloqués par le navigateur ; hôtes
  sosies toujours refusés. `test_analytics_youtube_links.py`, `test_youtube_link_pasted_without_scheme_is_accepted`.

- [x] **P2-60** « Actions défensives (interc. + contres + duels gagnés) » : affichée quand les contres viennent seulement des tirs
  d'issue « contre » (avant « – » alors que la ligne « Contres » affichait le total) ; rien de défensif codé = « – »
  (`report.nc`). `test_defensive_actions_shown_when_blocks_come_only_from_shots`.

- [x] **P2-61** Rapport portable (`/analysis/report.html`) : résumé de la feuille de totaux importée (joueuses, buts) et son
  contrôle contre le tableau (P1-61) — avant, absents du rapport téléchargé alors que la page résultat les affichait.

- [x] **P2-63** Rapport `/statistiques` : score codé (sinon buts de la feuille de totaux, absents ≠ zéro) comparé au dernier
  score relu au tableau par la vidéo (`match_stats_routes._scoreboard_check_html`, `#scoreBoardCheck` dans l'en-tête, mêmes
  statuts que la page résultat via `app_bridge.score_check`) ; aussi dans l'export `.zip` (même `build_stats_report`).
  `test_stats_report_checks_score_against_scoreboard_reading`.
- [x] **P2-64** Multi-fichiers vidéo : partie oubliée insérée AVANT une partie existante (ex. Q2 importée après Q1 + Q3).
  `POST /matches/{id}/video/append` champ `position` (« fin » par défaut, ou n° de la partie avant laquelle insérer ; hors
  1..n = 400) ; `services/video_parts.insert_parts` (réencodage unique, coupe EXACTE à la frontière par `trim`, durée
  contrôlée, ancienne vidéo intacte jusqu'au succès ; `insert_rows` recalcule les décalages) ; instants déjà codés après la
  coupe décalés de la durée insérée (`shift_video_seconds` sur le codage, `Event.second`, décalage saisi d'une analyse
  Tracking 3D rattachée s'il tombe après la coupe) dans
  `video_action_routes._shift_after_insertion` ; sélecteur `#appendPosition` sur la page résultat.
  `tests/test_video_parts_insert.py` (ffmpeg réel : couleurs vérifiées de part et d'autre de la coupe),
  `test_missing_part_inserted_before_existing_video_shifts_coded_instants`.
- [x] **P1-62** Actions vidéo (moteur Gemini) détectées sur une version antérieure de la vidéo importée (avant ajout/insertion
  de parties) : avertissement `#staleVideoActions` (`video_action_report.stale_source_message`) — couverture et instants non
  présentés comme ceux de la vidéo actuelle ; relance demandée. `tests/test_video_actions_stale_source.py`.

- [x] **P2-62** Multi-fichiers vidéo : ajouter des parties À LA FIN d'une vidéo déjà importée (ex. Q1–Q2 importées, Q3–Q4
  plus tard) — avant, impossible (« attach » refusait 409, seul recours : recréer le match et perdre le codage).
  `POST /matches/{id}/video/append` (premium_ingest_routes) → `video_action_routes.append_parts_background` →
  `services/video_parts.append_parts` (assemblage dans un NOUVEAU fichier, ancienne vidéo supprimée seulement après succès ;
  manifeste fusionné `merge_appended_rows` : parties d'origine gardées, nouvelles parties décalées après), puis analyse
  relancée ; formulaire `#appendMatchVideo` replié sous « Lancer / relancer ». Refus : pas de vidéo importée 409, analyse en
  cours 409, > 12 parties 400, non propriétaire 404. `tests/test_video_parts_append.py`,
  `test_parts_can_be_appended_to_an_imported_video`. Un suivi vidéo déjà calculé (ancienne vidéo seule) repasse à « calibré »
  avec le message « relancer le suivi » : jamais présenté comme celui du match entier.

- [x] **P2-65** Import des timelines XML d'outils de découpage vidéo (Hudl Sportscode, Nacsport et compatibles) :
  `analytics/timeline_xml.py` (`is_timeline_xml`, `timeline_to_csv`) — chaque `<instance>` devient une ligne (groupes de
  libellés = colonnes, synonymes d'en-têtes/vocabulaire habituels, `video_s` = `start`, `code` = type sauf si un groupe
  donne le type → équipe, sinon note) ; deux valeurs dans un groupe utile = action rejetée et listée ; DOCTYPE/ENTITY
  refusés (aucune résolution d'entité) ; période et chrono JAMAIS déduits du temps vidéo : sans groupes Period/Clock (ou
  fichier `Q1.xml`), refus expliqué. `.xml` accepté par `/codage/import`, `/stats/import/new` et les 4 formulaires.
  `tests/test_analytics_timeline_xml.py`, `test_import_accepts_sportscode_timeline_xml`.

- [x] **P2-66** Fichier d'événements daté par le SEUL temps vidéo (timeline Sportscode/Nacsport sans Clock, CSV `video_s`
  sans chrono) : période et chrono LUS au tableau par l'analyse vidéo du match (`analytics/scoreboard_clock.py` :
  lectures OCR fiables qui encadrent l'instant à ≤ 8 s, même période, chrono arrêté ou qui tourne au rythme de la vidéo ;
  sinon ligne rejetée avec la raison — jamais de règle de trois sur la durée). Période donnée par le fichier ≠ tableau =
  rejet. Note « période/chrono lus au tableau (vidéo) » sur chaque ligne. `match_stats_routes._scoreboard_readings`
  (observations du snapshot, déjà décalées par partie pour les liens YouTube multiples). Sans analyse : refus expliqué.
  `tests/test_analytics_scoreboard_clock.py`, `test_import_video_timed_file_reads_clock_on_scoreboard`.
  Lectures ignorées pendant une analyse vidéo en cours (`workflow_active` : parties ajoutées/insérées, lectures de
  l'ancienne vidéo) → refus expliqué « une fois l'analyse terminée ». Aide de `/codage` complétée.

- [x] **P2-67** Page de codage : période et chrono LUS au tableau à l'instant vidéo courant quand l'analyse vidéo a des
  lectures fiables qui l'encadrent (`match_stats_routes._board_for_coding` → `const BOARD`, `boardAt` JS = même règle que
  `scoreboard_clock.clock_at`, testée sous node), au lieu du chrono qui défile depuis la synchronisation manuelle (faux dès
  que le chrono s'arrête) ; champs toujours modifiables, repli sur la synchronisation sinon, et désactivé si l'utilisateur
  charge un fichier local (autre vidéo). `test_coding_page_gets_scoreboard_readings_for_live_clock`.
- [x] **P2-75** (passage 45) Mode invité `/guest` : champ `type="url"` (navigateur refusait « youtu.be/… » sans https://)
  et pas de normalisation serveur, contrairement au formulaire d'import (P2-56). `main.guest_analyze` passe par
  `normalize_video_url`, champ texte `inputmode="url"`. `tests/test_guest_link_normalized.py`.
- [x] **P2-85** (passage 52) Liens YouTube `/v/ID` (ancien lecteur) et `/watch/ID` (liens d'applications) refusés
  comme « lien non YouTube » (pas de lecteur intégré, pas de codage synchronisé). `services/video.youtube_embed` les
  reconnaît, `timestamped_video_url` les convertit en `watch?v=ID&t=…`, `benchmark_matches.youtube_video_id` se replie
  sur la même reconnaissance (live/shorts/embed aussi), `tracking3d/youtube` accepte `/watch/ID`, ainsi que la page de
  capture navigateur (`browser_capture*.html`, `youtubeId`).
  `tests/test_analytics_youtube_links.py`.
- [x] **P2-86** (passage 52) Feuille officielle aux deux équipes CÔTE À CÔTE (deux tableaux sur les mêmes lignes) :
  avant, la 2e colonne « Buts » écrasait la 1re → les valeurs de l'équipe de droite prêtées aux joueuses de gauche
  (faux silencieux). `analytics/box_score._block_ranges/_split_side_by_side` : découpe aux colonnes vides, sinon au
  retour de la colonne bonnet quand les tableaux ont les mêmes colonnes ; titres découpés pareil (« Granville;;;;Nantes »),
  le nom du fichier ne donne pas l'équipe des deux tableaux (message dédié). En-tête non découpable avec une
  statistique en double = refus explicite. Fuzz 20 000 feuilles sans plantage. `tests/test_analytics_box_score.py`.
- [x] **P2-87** (passage 53) Import CSV d'événements : chrono « h:mm:ss » d'un tableur (Google Sheets, CSV enregistré depuis
  Excel) — « 00:07:30 » = 7:30, « 6:15:00 » = « 6:15 » tapé m:ss lu comme 6 h 15 (même règle que l'import .xlsx) ; vraie
  durée en heures refusée. Chrono illisible (« 7,5 », « 1:02:03 ») : message « écrire m:ss (ex. 7:30) ou des secondes » au
  lieu de « could not convert string to float » (`events.parse_clock`). Colonne « Time » / « Temps » sans chrono : refus
  inchangé (ambigu) mais l'erreur dit comment la renommer (chrono / temps_ecoule / video_s).
  `tests/test_analytics_import_headers.py`.
- [x] **P2-88** (passage 53) Import CSV : type « Penalty » / « Penalty shot » / « 5m » + issue de tir (Goal, Saved, Missed…)
  = tir de penalty (situation penalty) ; avant, ligne rejetée « type inconnu » (export anglais courant). « Penalty » sans
  issue de tir reste refusé (concédé ou obtenu : ambigu). « Brutality » reste refusé (exclusion + penalty : pas
  traduisible en une ligne sans inventer). `test_penalty_event_with_shot_result_is_a_penalty_shot`.
- [x] **P2-89** (passage 53) Vocabulaire de feuilles de club françaises : issues « Dehors », « À côté » (hors cadre),
  « Sur le poteau », « Barre » (poteau) ; types « Exclusion 20s » (exclusion), « Nage d'engagement » / « Engagement »
  (sprint). Restent refusés car ambigus : « Raté », « Manqué », « Cadré », « Faute grave » (exclusion ou penalty),
  « Récupération » (interception ?), « Penalty provoqué / obtenu » en type (équipe à inverser), « Arrêt » / « Parade » en
  type (tireuse inconnue), « Remplacement » (entrée ou sortie ?). `test_french_club_sheet_vocabulary_…`.
- [x] **P2-90** (passage 54) Colonne equipe « Home / Away » (Domicile / Extérieur, Recevant / Visiteur(s), Local /
  Visitante…) : champ « Notre équipe » (`notre_equipe` = domicile / exterieur) sur les 3 formulaires d'import (nouvelle analyse
  depuis stats, page résultat `#venueSelect`, codage `#venue` + dépôt JS) → `app_bridge.parse_venue` + `team_aliases(…, venue)`
  (journal d'événements ET feuille de totaux). Sans ce champ, la ligne est rejetée avec l'explication (`venue_hint`), jamais
  devinée ; un nom d'équipe exact et les lettres A/B gardent la priorité ; valeur de champ inconnue = 400.
  `tests/test_analytics_import_venue.py`, `test_import_home_away_column_needs_and_uses_our_venue`.
- [x] **P2-91** (passage 54) Faute OBTENUE codée comme type (« Penalty obtenu / provoqué », « Exclusion obtenue / provoquée /
  subie », « Exclusion drawn », « Penalty earned »…) : `app_bridge.EARNED_TYPES` → faute (exclusion / penalty_concede) de
  l'AUTRE équipe, joueuse de la ligne en joueur2 (« provoquée par »), fautive inconnue (joueur vide). Réécrit seulement si
  équipe A/B (après alias), joueur2 et issue vides ; sinon ligne rejetée et listée. `tests/test_analytics_import_earned_fouls.py`.
- [x] **P2-92** (passage 54) « Brutality » / « Brutalité » (règle World Aquatics : exclusion pour le reste du match + penalty)
  = deux événements de la même équipe au même instant : exclusion et penalty concédé, note « brutalité » ; avec une issue =
  rejet listé. `app_bridge.BRUTALITY_TYPES`, `tests/test_analytics_import_brutality.py`.
- [x] **P2-93** (passage 54) Colonne equipe en couleur de bonnet (« Blanc / Bleu », « White / Dark », « Noirs »…) : même champ
  « Notre équipe » (options `blanc` / `fonce`) ; sans réglage, rejet avec l'explication ; le réglage domicile / extérieur ne
  traduit jamais les couleurs (aucune convention de bonnet supposée). `test_cap_colour_team_column_follows_our_cap_setting`.
- [x] **P2-94** (passage 55) Arrêt codé comme type sur la ligne de la GARDIENNE (« Save », « Arrêt », « Parade ») : tir ARRÊTÉ de
  l'autre équipe, tireuse inconnue, gardienne = bonnet de la ligne (`app_bridge.SAVE_TYPES`, `_merge_saves`). Si le même fichier
  a déjà ce tir arrêté au même instant (sans gardienne ou même gardienne), la gardienne y est ajoutée, pas de 2e tir ; autre
  gardienne déjà codée = ligne listée « à vérifier ». Supériorité / infériorité sur une ligne d'arrêt = rejet expliqué (vue de
  qui ? jamais deviné). Limite : le rapprochement est fait dans un même fichier ; entre deux fichiers, le contrôle
  « même instant, détails différents » le signale. `tests/test_analytics_import_saves.py`.
- [x] **P2-95** (passage 55) Situation entre parenthèses dans le type (« Goal (6x5) », « Tir [CA] », « Exclusion (power play) ») →
  type + situation, seulement si la parenthèse est une situation connue et non contredite par la colonne situation.
  `app_bridge._type_situation`, `tests/test_analytics_import_type_situation.py`.
- [x] **P2-96** (passage 55) JUSTESSE : une colonne « Phase » (6v5, Even…) était ignorée SANS le dire (tous les tirs en jeu
  placé) → lue comme situation (aussi « Phase de jeu », « Strength », « Game state »…) ; en-têtes « Q » / « Per » / « Qtr »
  (période), « # » / « No » / « Numéro » (bonnet, prioritaire sur « Player » comme « Cap »), « Goalie » / « Keeper »
  (gardienne) ; « 5m penalty » = tir de penalty, « Hit post » = poteau. `tests/test_analytics_import_export_headers.py`.
- [x] **P2-97** (passage 55) Minutes et secondes en deux colonnes : refus expliqué (restant ou écoulé ? jamais deviné).
- [x] **P2-98** (passage 56) « Offensive foul » / « Turnover foul » / « Faute offensive » (refusés jusqu'ici comme ambigus) =
  perte de balle de l'équipe de la ligne (règles World Aquatics : faute ordinaire de l'attaquante, ballon à la défense ;
  colonne « TF » des feuilles). Seule la perte est comptée, jamais une faute ordinaire en plus (minimum sûr) ; la
  provocatrice éventuelle (joueur2) passe dans la note. « Offensive exclusion » = exclusion de l'équipe de la ligne. Issue
  renseignée = ligne rejetée. `tests/test_analytics_import_offensive_foul.py`.
- [x] **P2-99** (passage 56) Écritures anglaises d'exports : « Penalty conceded / committed », « Penalty won » /
  « Exclusion won » (obtenus → faute de l'autre équipe), « Ball lost », « Shot clock violation » (perte), « Sprint won »,
  « Swim off lost » (sprint gagné par l'autre équipe, gagnante inconnue), « Shot on goal » (tir, issue en colonne issue),
  issue « Saved by GK » (arrêt). « On target » (but ou arrêt ?) reste refusé. Même fichier de test que P1-139.
- [x] **P2-100** (passage 56) « Goal » + situation écrite dans la colonne issue (« Penalty », « Man up », « 6x5 ») = but dans
  cette situation (avant : type inconnu « but », ligne rejetée) ; situation de la colonne situation contradictoire = rejet.
- [x] **P2-101** (passage 56) Passe décisive codée sur sa propre ligne (« Assist », « Passe décisive ») : rattachée comme
  passeuse (joueur2) au but de la même équipe au même instant dans le même fichier ; déjà portée = ignorée (pas de double
  compte) ; aucun but, plusieurs buts libres, but sur penalty, autre passeuse ou même joueuse = rejet expliqué.
  Limite levée par P2-105 — l'assist et le but doivent être dans le même fichier (pas de rattachement entre fichiers).
- [x] **P2-102** (passage 56) En-têtes : « N° » / « Player # » / « Shirt » (bonnet, prioritaire sur le nom comme P1-54) et
  « Assisted by » / « Assists » / « Passe décisive » (passeuse) étaient IGNORÉS sans le dire (joueuses et passes décisives
  perdues) ; « Remaining » / « Time left » (chrono restant), « Event result » (issue), « Stat » / « Action type » (type)
  faisaient rejeter le fichier. « Club » volontairement non repris (peut côtoyer « Team »).
- [x] **P2-103** (passage 56) Colonnes non lues listées : une colonne dont aucune statistique n'est tirée (« Match ID »,
  « Zone », « Player » quand « Cap » l'emporte…) était ignorée sans le dire ; maintenant `merge_csv_files` la signale
  (préfixe `IGNORED_PREFIX` dans `conflicts`), la route la sort des recouvrements (`colonnes_non_lues` en JSON,
  `#ignoredColumns` sur la page stats, jamais comptée comme ligne rejetée). Tests `test_unread_columns_are_reported_p2_103`,
  `test_import_lists_columns_it_does_not_read` (CI).
- [x] **P2-104** (passage 56) « Exclusion (20 sec) » / « Exclusion [20s] » : durée réglementaire entre parenthèses retirée
  (avant : type inconnu). Seul « 20 » (s, sec…) est reconnu ; toute autre parenthèse suit P2-95.

- [x] **P2-105** (passage 57) Passe décisive d'un fichier rattachée au but d'un AUTRE fichier importé (ex. `buts.csv` +
  `passes.csv`, dans n'importe quel ordre) : `app_bridge._orphan_assist` met de côté la passe sans but dans son fichier,
  `_attach_orphan_assists` la rattache après lecture de tous les fichiers (même équipe, même instant au dixième), mêmes
  règles que P2-101 (déjà portée = ignorée ; un seul but libre hors penalty et autre joueuse ; sinon rejet expliqué
  « … dans les fichiers importés »). `test_assist_rows_attach_to_a_goal_in_another_file_p2_105`.
- [x] **P2-106** (passage 57) Colonne « Club » (« Club name », « Nom du club ») lue comme équipe SEULEMENT quand le fichier
  n'a aucune autre colonne d'équipe (`app_bridge._CLUB_HEADERS`, traitée en dernier par `_header_map`) ; avant, un export
  avec seulement « Club » était refusé (colonne équipe manquante). À côté de « Team », « Club » reste listé comme non lu.
  `test_club_column_is_the_team_only_without_another_team_column_p2_106`.
- [x] **P2-107** (passage 57) « Goal against » / « But encaissé » / « Goal conceded » (type inconnu, ligne rejetée) = but de
  l'AUTRE équipe, joueuse de la ligne en gardienne (`app_bridge.GOAL_AGAINST_TYPES`) ; fusionné avec le but déjà codé au
  même instant, même fichier ou autre fichier (mécanique des arrêts P2-94 / P1-140 généralisée à l'issue), jamais un second
  but ; situation 6c5 / 5c6 sur la ligne = rejet expliqué (vue de qui ?) ; contrôle P1-142 étendu aux buts.
  `test_goal_against_rows_are_goals_of_the_other_team_p2_107`.
- [x] **P2-119** (passage 67) Import vidéo .mkv / .avi / .mts / .m2ts / .mpg / .wmv / .flv / .3gp / .ts accepté
  (fichier unique, plusieurs parties, ajout / insertion de parties) puis converti en .mp4 avant l'analyse
  (`services/video_convert.py` : remux sans perte si H.264/HEVC/VP9/AV1 + AAC/MP3/Opus, sinon H.264 veryfast ;
  original supprimé seulement après durée vérifiée ; échec = job « failed » « Import impossible : … » en français).
  Branché dans `video_action_routes._convert_stored_video` / `_convert_parts`. Tests `test_video_convert.py`,
  `test_mkv_and_avi_uploads_are_converted_to_mp4_before_analysis_p2_119`, `test_corrupt_mkv_upload_fails_with_french_message_p2_119`.
- [x] **P2-120** (passage 67) Passes décisives : sous la liste des buts, part des buts (hors penalties / tirs au but)
  portant une passe décisive codée, par équipe mesurée, et « N sans passeuse (passe non codée ou action individuelle :
  indiscernable) » — lacune P1-162 rendue explicite au lieu d'un « 0 » lu comme un fait (`report.assist_coverage_note`).
  `tests/test_analytics_assist_coverage.py`.
- [x] **P2-121** (passage 68) Vidéo illisible dans le navigateur (HEVC/H.265 d'iPhone en .mov/.mp4 sur Firefox ou Chrome
  sans décodage matériel, fichier absent) : message français sous le lecteur au lieu d'un cadre noir muet, pour toute
  balise `<video>` du site (`static/app.js::videoPlaybackNotice`, écoute `error` en capture + vérification initiale de
  `video.error` car app.js est `defer`). Décision : pas de réencodage HEVC→H.264 systématique sur Render (coût CPU
  d'un match entier) ; les clips de preuve sont déjà réencodés H.264. Cache app.js invalidé (`r=20261206`).
  `tests/test_video_playback_notice_p2_121.py` (+ `tests/js/video_playback_notice_check.js` exécuté si node présent).
- [x] **P2-122** (passage 68) Prolongations affichées « Prol. 1 », « Prol. 2 » (comme les feuilles officielles) au lieu
  de « P5 », « P6 » dans tout le rapport stats et les contrôles de cohérence (`events.period_label`, `report`,
  `consistency`). Les exports CSV gardent le numéro (réimport). `tests/test_analytics_overtime_labels.py`.
- [x] **P2-123** (passage 68) Conversion .mkv / .avi en tâche de fond : pourcentage affiché dans le message du job pendant
  un réencodage H.264 (`-progress pipe:1`, au plus toutes les 2 s ; un rappel en échec ne casse jamais la conversion)
  (`services/video_convert._run`, `video_action_routes._convert_stored_video`) ; parties multiples / ajout : « Conversion
  de la partie i/n (.avi) en .mp4 : x % » (`_convert_parts(parts, db, job)`, `tests/test_convert_parts_progress_p2_123.py`). Tests `test_reencode_reports_progress_p2_123`, `test_failing_progress_callback…`.
- [x] **P2-124** (passage 69) Feuilles importées : « Bloqué », « Tir bloqué », « Parade », « Arrêté par la gardienne »,
  « Arrêt du gardien », « Tir hors cadre », « Tir marqué » refusés comme issues de tir → lus (`ISSUE_SYNONYMS`) ;
  « Raté », « Sauvé » restent refusés (ambigus, décision P2-118) ; message d'erreur « issue de tir inconnue » liste
  désormais les issues attendues (`events.load_events`). `test_french_shot_outcome_phrases_are_read`.
- [x] **P2-125** (passage 69) Durée de période probablement mal réglée (match jeunes 4 × 7 min codé avec le défaut 8 min) :
  aucun signal, et temps en tête / temps de jeu / durées de possession comptés sur 8 min → contrôle de cohérence quand
  aucun événement n'est codé au-delà de « durée − 1 min » dans aucune période (≥ 3 périodes de ≥ 5 événements) :
  « périodes de 7 min (jeunes) ? Régler la durée d'une période » ; jamais corrigé d'office (`consistency.checks`, 0a).
  `test_period_length_probably_too_long_is_flagged_p2_125`. (Durée des prolongations : déjà réglable dans la page de
  codage, `#otLen` / `duree_prolongation` — lacune du passage 68 close.)
- [x] **P2-126** (passage 70) Individuels : colonne « Contres » à « – » alors que l'équipe a des contres lus sur les tirs
  adverses (issue « contré ») sans contreuse codée — se lisait comme une contradiction. Note `#contreuseNonCodee` :
  « contres comptés pour l'équipe mais contreuse non codée » (`report`).
  `test_blocks_read_from_shots_explain_missing_blocker_p2_126`.

- [x] **P2-127** (passage 71) Suite des exclusions : une exclusion à moins de 20 s de la fin d'une période était
  comptée comme « non suivie d'un but » alors que la fenêtre d'observation était tronquée. Comptée, mais signalée
  (`events.after_exclusions` → `fenetre_incomplete`, paragraphe `#apresExclusion` et point clé ; tableau des exclusions :
  « non (fin de période) », note « durée maximale »).
  `test_exclusion_in_last_20s_of_period_flagged_incomplete_p2_127`.
- [x] **P2-128** (passage 71) Suite des temps morts : un temps mort sans tir à moins de 35 s de la fin d'une période
  (fréquent en fin de période) comptait comme « non suivi d'un tir » sans nuance. Signalé « fenêtre incomplète »
  (`events.after_timeouts` → `sans_tir_fin_periode`, paragraphe `#apresTempsMort`).
  `test_timeout_near_end_of_period_without_shot_flagged_p2_128`.
- [x] **P2-213** (passage 154, parcours réel d'un match « Men ») Le rapport statistique d'un match masculin affichait
  « Liste des buts … Buteuse », « Arrêts gardienne », « Survoler un point pour la buteuse », « Toutes les joueuses »
  (tout `analytics/` est rédigé au féminin). FAIT : `analytics/wording.py::masculinize_html` (texte visible + attributs
  `title`/`aria-label` seulement ; balises, identifiants, scripts, styles et noms de colonnes cités « gardienne » intacts ;
  accords article/adjectif : « de la joueuse » → « du joueur », « une joueuse exclue » → « un joueur exclu », « la tireuse
  est codée » → « le tireur est codé »), appliqué dans `analytics/cli.generate_report` quand `categorie == 'hommes'`
  (rapport + messages d'import). Rapport féminin inchangé. Reste (P3) : libellés de l'interface hors rapport
  (« Tableur joueuses », menus, page résultat) toujours au féminin ; quelques accords éloignés (« elle ») non traités.
  `tests/test_report_wording_men_p2_213.py` (4).
- [x] **P2-214** (passage 154, parcours réel vidéo importée) Page résultat, « Toutes les statistiques du match » : clés
  internes affichées brutes (« readiness SPARSE », « components », « player attribution pct », « event count »,
  « located pct », « shot speed kmh avg », « mode terminal-action proxy », « tone warning », « rating band UNRATED »…).
  FAIT : `services/measurement_report.LABELS` complété (toutes les clés de `observed_report` + `build_detailed_evaluation`,
  dimensions reprises de `rating_labels`) ; valeurs internes traduites via `valeur:<clé>:<valeur>` dans
  `templates/measurement_tables.html` (niveaux de couverture, méthode des possessions, tonalité, confiance, appréciation ;
  `priority_gaps[].key` → libellé de l'information). Exports CSV/JSON inchangés (clés stables).
  `tests/test_measurement_labels_p2_214.py` (2 : aucune clé sans libellé ; aucun terme brut dans le tableau rendu).
- [x] **P2-277** (passage 178) Rapport portable (`/analysis/report.html`, ZIP) d'un match à feuille de totaux seule : tableau « Statistiques confirmées » entièrement « Non mesuré » juste au-dessus de « Feuille de totaux importée : buts 3 – 1 ». FAIT : même message que P2-243 (aucun événement confirmé), lien vers `#boxScoreSummary`. `tests/test_portable_box_only_p2_277.py`.
- [x] **P2-276** (passage 178) Page principale du rapport (`/matches/{id}/analysis/result`) d'un match à feuille de totaux seule : aucun score dans l'en-tête et étape 2 « Code le match… ou importe un fichier de stats » (à faire) comme si rien n'était importé. FAIT : `_box_score_summary` → `goals_complete` (buts donnés pour chaque joueuse des deux équipes) ; en-tête « 3 – 1 feuille de totaux importée (somme des lignes de joueuses) » (`#heroScoreBox`) ; étape 2 faite, « Feuille de totaux importée (n joueuses). Pour la chronologie…, code le match ou importe le journal des actions » (`#stepStatsBox`). `tests/test_result_box_only_hero_p2_276.py` (2).
- [x] **P2-275** (passage 178) Rapport statistique d'un match à feuille de totaux seule : l'en-tête affichait « – – – » alors que le bandeau et les listes donnent « 3 – 1 » (somme de la feuille). FAIT : `match_stats_routes._box_only_score` (aucune action dans la source, buts donnés pour CHAQUE joueuse des deux équipes, sinon rien) → `meta["score_feuille"]` → `report.build` affiche « 3 – 1 feuille de totaux » (`#scoreFeuille`) ; une équipe absente de la feuille garde « – – – ». `tests/test_box_only_header_score_p2_275.py` (2).
- [x] **P2-274** (passage 178) Fiche équipe, « Joueuses à ajouter à l'effectif » (P2-265) : les joueuses lues seulement dans une feuille de totaux seule (ex. gardienne absente du codage) n'étaient jamais proposées. FAIT : `team_coded_roster` lit aussi les feuilles de totaux des matchs sans action codée (côté de l'équipe, bonnet + nom lus) ; texte « lus dans n matchs codés ou importés ». Rien n'est ajouté sans confirmation. `tests/test_team_roster_box_score_p2_274.py`.
- [x] **P2-273** (passage 178) Fiche équipe : le cumul (P2-270) ignorait les matchs à feuille de totaux seule. FAIT : `team_season_stats._box_only_matches` / `_box_values` (côté de l'équipe par `_side`) : somme des lignes de joueuses telle qu'importée, seulement pour les colonnes données à TOUTES les joueuses de l'équipe (sinon non mesuré pour ce match) ; réussite au tir recalculée ; cadrés, possessions, supériorités jouées non mesurés ; un match codé garde le codage. Page : « Dont n match à feuille de totaux seule… ». `tests/test_team_season_box_score_p2_273.py` (2).
- [x] **P2-272** (passage 178) Fiche joueuse / cumul par joueuse : un match au codage partiel (période réglementaire sans aucune action codée) était compté dans les totaux sans être signalé (comptes sous-estimés), contrairement au cumul d'équipe (P2-270). FAIT : `player_coded_history` lit `S["qualite"]["periodes_non_codees"]` (ligne `partial_periods`), la ligne dit « Codage partiel : périodes 2, 3, 4 sans action codée, hors total », le total dit « (hors n match au codage partiel) » ; `team_roster_totals` : « (n au codage partiel, hors total) ». `tests/test_player_partial_coding_p2_272.py` ; fixtures de P2-264/268/269/271 complétées à 4 périodes (actions adverses seulement : intention et force des assertions inchangées).
- [x] **P3-82** (passage 177, vu dans Chromium) Fiche équipe : quand tous les matchs codés sont partiels (période sans action codée), la section « Cumul » (P2-270) disparaissait sans explication. FAIT : section affichée avec « Aucun match codé jusqu’au bout : pas de cumul » + nombre de matchs partiels. Test `test_only_partial_matches_explained`.
- [x] **P3-83** (passage 179) Rapport portable : phrase générique « Aucun score final ou taux d’efficacité global ne peut être déduit sans couverture complète » sous un score de feuille de totaux (P2-277) ou d'un codage des 4 périodes. FAIT : `#scoreBasis` nomme la source (« Score final 3 – 1 : celui de la feuille de totaux importée… » / « Score 4 – 0 : celui du codage… juste dans la mesure où toutes les actions ont été saisies »), écart avec le tableau rappelé ; codage partiel ou d'une seule équipe = phrase d'origine. `tests/test_portable_score_basis_p3_83.py` (2).
- [x] **P2-278** (passage 179, vu dans Chromium sur un match YouTube sans données) « Toutes les statistiques du match » sans aucun événement confirmé : deux tableaux de ~30 lignes « — · non mesuré » (ouverts dans le rapport portable), « 0 événement non confirmé exclu », note « Les nombres décrivent… » et section individuelle vide. FAIT (`templates/analysis_all_measurements.html`, page résultat + rapport portable) : une phrase `#noConfirmedMeasurements` ; feuille publique / tactique conservées ; tableaux de retour dès un événement confirmé. `tests/test_measurements_empty_p2_278.py` (2).
- [x] **P3-84** (passage 179) Définitions du rapport statistique : code brut « superiorite » présenté comme libellé. FAIT : « possessions codées en supériorité — valeur « superiorite » du fichier — » (`analytics/report.py`).
- [x] **P3-85** (passage 179, vu dans le rapport portable d'un match à journal seul) Chronologie unifiée sans aucun instant vidéo : colonne « Vidéo » entièrement « — » et note « Triée par instant vidéo ». FAIT (page résultat + rapport portable) : colonne retirée quand aucune ligne n'a d'instant, note « Aucune ligne n’a d’instant vidéo : ordre du match (période, chrono) » (`#unifiedTimelineOrder`). `tests/test_unified_timeline_novideo_p3_85.py` (2).
- [x] **P2-280** (passage 180, lacune du passage 179) Couverture : une équipe codée par ses seuls buts (ou feuille de buteuses) ET tirs sans position — les règles P1-250 / P1-251 ne s'appliquaient qu'à une famille encore « Mesuré » : « Tirs… ◐ Partiel » ne parlait que de la position, et les arrêts inconnus face à l'équipe « buts seuls » n'étaient pas dits. FAIT (`analytics/advanced.coverage`) : « Tirs manqués des deux équipes… ; … position » et « — manque : arrêts face à l'équipe dont seuls les buts sont codés ». `tests/test_coverage_goals_only_need_p2_280.py` (2).
- [x] **P2-281** (passage 181, lacune du passage 180) Couverture : une famille finalement « Non mesuré » gardait « — manque : … » hérité de l'étape « Partiel » (gardiennes d'une feuille de buteuses : « Non mesuré » + « manque : relances »). FAIT (`analytics/advanced.coverage`) : exigence de base rétablie pour toute famille « Non mesuré ». `tests/test_coverage_unmeasured_no_missing_p2_281.py` (3, dont 2 échouaient avant).
- [x] **P2-282** (passage 181, relecture d'un match codé complet avec x/y et video_s) Analyse tactique : la table « Phase de jeu » affichait « Supériorité (6c5) : 0 — Aucune séquence codée explicitement » juste sous « Lecture du codage par situation » qui comptait 11 possessions 6c5 — contradiction apparente. FAIT (`templates/tactical_summary.html`) : colonne renommée « Séquences vérifiées (vidéo) » ; sans séquence vérifiée, une phase dont la situation est codée (supériorité, infériorité, contre-attaque, jeu placé) renvoie au codage (« n possessions codées, m buts »). `tests/test_tactical_phase_coded_p2_282.py` (2).
- [x] **P2-283** (passage 181, relecture Chromium 390 px) Rapport statistique `/matches/{id}/statistiques` : page large de 671 px sur mobile (tableaux « Par période » dans `.grid2` dont les colonnes ne rétrécissaient pas, tableau de couverture non défilant), nav collante de 4 lignes, menu « Exporter » hors écran. FAIT (`analytics/report.CSS`, `match_stats_routes` menu) : sous 820 px, tableaux de section défilants dans leur cadre, `min-width:0` sur les colonnes de grille, nav sur une ligne défilante, menu borné à l'écran. Vérifié Chromium : `scrollWidth` 390. `tests/test_report_mobile_overflow_p2_283.py` (2).
- [x] **P2-284** (passage 181, relecture Chromium 390 px du parcours) Liste des matchs `/matches` (tableau 8 colonnes non enveloppé : page de 804 px) et « Coder le match » (`.wrap` en `1fr` sous 980 px : 428 px) débordaient sur mobile. FAIT : `table-wrap` défilant (`templates/matches.html`), `minmax(0,1fr)` (`templates/match_coding.html`). Vérifié Chromium : aucun élément hors écran. `tests/test_mobile_overflow_matches_coding_p2_284.py` (2). Restent hors parcours (P3-87) : `/player-intelligence` 415 px, `/national-teams` 768, `/scouting` 414, `/transfer-watch` 719, `/analysis/video-session-elite` 766.
- [x] **P2-285** (passage 181) Couverture : « Choix de tir, alternatives, 3D ◐ Partiel » (tirs localisés sans suivi vidéo) ne nommait pas la composante absente. FAIT (`analytics/advanced.coverage`) : « — manque : suivi vidéo calibré (positions des joueuses au moment du tir) pour les alternatives et la 3D ; choix de tir par zone déjà mesuré ». Rapport portable vérifié à 390 px (aucun débordement). `tests/test_coverage_alternatives_missing_p2_285.py` (2).
- [x] **P2-286** (passage 181, parcours réel : fichier vidéo importé puis analysé, Chromium 390 px) Page résultat large de 814 px sur mobile : `.report-shell` (grille sans colonne déclarée) prenait la largeur min-content de ses sections — tableaux `.aq-table` (min-width 720 px) pourtant dans des `aq-table-wrap` défilants. Invisible sur un match sans vidéo (390 px) : seules les sections de l'analyse vidéo ont ces tableaux. FAIT (`templates/analysis_result_clean_v2.html`) : `grid-template-columns:minmax(0,1fr)` + `min-width:0` sur les enfants de `.report-shell` / `.report-grid`. Vérifié Chromium : 390 px. `tests/test_result_page_mobile_grid_p2_286.py` (1).
- [x] **P2-287** (passage 181, parcours réel fichier vidéo dans Chromium) « Suivi vidéo » d'une vidéo courte : instant par défaut 60 s → `/suivi/image?t=60` en 404 « Image illisible », cadre de calibrage vide (idem `t=inf`). FAIT (`tracking_routes.tracking_frame`, `templates/match_tracking.html`) : instant borné à la dernière image lisible (repli sur la 1re), défaut = min(60 s, mi-durée). `tests/test_tracking_frame_beyond_end_p2_287.py` (2, échouaient avant). Constaté aussi (normal) : `/analysis/browser-capture` d'un match à fichier importé = 400.
- [x] **P2-279** (passage 180) Couverture des 12 familles : une famille « Partiel » répétait l'exigence générique (« Tirs arrêtés et relances », « Interceptions, contres, duels », « Situation des possessions / tirs ») sans dire laquelle de ses composantes manquait. FAIT (`analytics/advanced.coverage`) : « — manque : relances de la gardienne non codées », « duels non codés », « aucune exclusion codée », « contre-attaques non codées… », « occasions de supériorité non relevées… », « lignes « possession » (seules des pertes sont codées…) ». Statuts inchangés. `tests/test_coverage_missing_named_p2_279.py` (2).
- [x] **P2-271** (passage 177) Fiche équipe : aucun cumul par joueuse (il fallait ouvrir chaque fiche joueuse). FAIT : `player_coded_stats.team_roster_totals` (réutilise `player_coded_history` avec un cache par requête : un seul `computed_stats` par match pour tout l'effectif) ; section `#rosterTotals` « Cumul par joueuse de l'effectif » (buts, tirs, passes déc., exclusions provoquées / commises, arrêts ; « (k / n) » si partiellement mesuré ; « (n à vérifier) » = matchs sous un autre bonnet, hors total) ; joueuse jamais lue omise. `tests/test_team_roster_totals_p2_271.py` (2).
- [x] **P2-270** (passage 177) Fiche équipe (`/teams/{id}`) : seul le bilan V/N/D était donné, aucun cumul des statistiques codées / importées. FAIT : `services/team_season_stats.team_season_stats` (mêmes règles que `stats_export.teams_csv` de chaque match : vide = non mesuré, plancher « ≥ » non sommé) ; section `#teamSeason` « Cumul sur n matchs » : total + moyenne par match sur les k matchs où l'indicateur est mesuré (« k / n »), pourcentages recalculés sur les sommes (buts/tirs, arrêts/cadrés adverses, buts en sup./occasions ; arrondis à l'unité comme le rapport), durée de possession pondérée ; codage partiel (période manquante) hors cumul et dit ; indicateurs jamais mesurés non affichés ; feuilles de totaux seules non comptées (dit). `tests/test_team_season_stats_p2_270.py` (2).
- [x] **P2-269** (passage 177) Fiche joueuse : un match où la joueuse portait un autre bonnet (bonnet de l'effectif absent du match, nom lu identique) n'apparaissait pas. FAIT : `player_coded_stats._match_row` propose la ligne au nom unique (« nom_autre_bonnet ») quand le bonnet de l'effectif est absent du match ; la fiche dit « Bonnet 8 dans ce match (n° 3 dans l’effectif), rapproché par le nom : à vérifier, hors total » et le total l'exclut (« hors 1 match à vérifier »). Bonnet trouvé = prioritaire ; deux lignes au même nom = rien proposé. Jamais fusionné tout seul. `tests/test_player_other_cap_p2_269.py` (2).
- [x] **P2-268** (passage 176) Fiche joueuse : les matchs dont la seule donnée est une feuille de totaux par joueuse importée (aucune action codée) apparaissent dans « Match par match », marqués « feuille de totaux importée » (valeurs telles qu'importées, colonne absente = « – »). Un match codé garde le codage. `services/player_coded_stats._box_only_rows`, `templates/player_detail.html`. `tests/test_player_box_score_history_p2_268.py`.

- [x] **P2-328** (passage 216) Exports serbes (cyrillique), russes et grecs : `NFKD + encode('ascii','ignore')` EFFAÇAIT
  toute lettre cyrillique/grecque → en-têtes vides (« colonnes obligatoires absentes »), « type inconnu '' », et deux noms
  cyrilliques différents (« Петровић », « Јокић ») normalisés tous deux en « » donc comparés ÉGAUX (conflit de nom sur un
  même bonnet jamais signalé — défaut de justesse). FAIT : `analytics/translit.py::fold_ascii` (translittération lettre
  par lettre, serbe = latin de Gaj replié : « Шут » = « Šut » = sut) utilisé par `app_bridge._norm_name` et
  `box_score._norm` ; vocabulaire russe/grec `_P2_328_*` (setdefault, rien remplacé). Restent refusés : penalty
  (Пенальти), « Время » / « Χρόνος » (consigne « ne dit pas lequel »). Tests : `tests/test_cyrillic_greek_exports_p2_328.py` (7).
- [x] **P2-332** (passage 218) Liens YouTube à hôte en MAJUSCULES : « Youtube.com/watch?v=… » (majuscule ajoutée
  par le clavier d'un téléphone), « Youtu.be/… », « HTTPS://WWW.YOUTUBE.COM/… », « www.YouTube.com/embed/… » refusés
  « n'est pas un lien YouTube » (regex de `youtube_embed` sensibles à la casse). Aussi : « v=ID%26t=3 » (lien mal
  encodé) donnait l'identifiant « ID&t=3 » au registre de référence et un lien « revoir à t » vers une vidéo
  introuvable. FAIT (`services/video.py::normalize_video_url` met schéma + hôte en minuscules, chemin intact ;
  `youtube_embed` compare l'hôte en minuscules ; `timestamped_video_url` réécrit v= avec l'identifiant reconnu ;
  `services/benchmark_matches.youtube_video_id` valide 11 caractères). Tests : 3 dans
  `tests/test_analytics_youtube_links.py`, 1 parcours route `/analysis/url/create` dans `test_agent_import_pipeline.py`.
- [x] **P2-333** (passage 219) Points clés : « zone la plus utilisée : 0-2 m (1 tir) » alors que « 2-5 m axe » comptait
  aussi 1 tir (première zone du dictionnaire choisie au hasard de l'ordre). Trouvé par un match de vérité construit à la
  main (14 événements, toutes les valeurs du rapport recalculées à la main : score, cadrage, arrêts par gardienne et par
  situation, temps en tête, séries, supériorités, possessions/durées, tirs au but et prolongations — tout juste sauf ce
  point). FAIT : `analytics/report.insights` cite toutes les zones ex æquo (« zones les plus utilisées, à égalité : 0-2 m
  et 2-5 m axe (1 tir chacune) ») ; zone unique inchangée. `tests/test_analytics_zone_tie_p2_333.py` (échoue sans le correctif).
- [x] **P2-335** (passage 220) Import de statistiques : classeurs LibreOffice / OpenOffice (`.ods`, aussi « Télécharger
  en .ods » de Google Sheets) et Excel avec macros (`.xlsm`, même format que .xlsx) refusés (« enregistre-le en .xlsx »).
  FAIT : `analytics/xlsx_import.ods_sheets` (lecture pure Python de `content.xml` : feuilles nommées, lignes/colonnes
  répétées développées seulement si remplies — LibreOffice écrit une ligne vide répétée ~1 million de fois —, heures en
  durée ISO « PT00H05M30S » converties dans l'unité Excel puis relues par le même `_table_to_csv` ; « 06:00 » affiché
  pour PT06H00M = h:mm saisi pour m:ss, comme les formats h:mm d'Excel) ; `xlsx_sheets`/`xlsx_to_csv` aiguillent un .ods
  (entrée `mimetype`), donc fusion d'événements, feuilles de totaux et classeurs multi-feuilles marchent sans autre
  changement. Route `coding_import` : `.ods`/`.xlsm` acceptés, faux .ods (fichier renommé) = marche à suivre ;
  `.xls`/`.xlsb`/`.numbers` toujours refusés avec la marche à suivre. Formulaires (`match_new`, `match_coding`, page
  résultat) : `accept` + textes. Vérifié avec un vrai .ods produit par LibreOffice (même CSV que le .xlsx source).
  `tests/test_ods_xlsm_import_p2_335.py` (6).
- [x] **P2-334** (passage 219) Réseau de passes : en-tête « Liaison la plus utilisée » au-dessus d'un tableau listant
  jusqu'à 8 liaisons. FAIT : pluriel dès 2 liaisons (`report.pass_block`). Test dans le même fichier.
- [x] **P2-331** (passage 217) Colonne combinée « buts/tirs » des feuilles de totaux dans les langues de P2-329
  (« Tore/Würfe », « Gól/Lövés », « Golovi/Šutevi », « Goles/Tiros », « Reti/Tiri », « Голы/Броски », « Γκολ/Σουτ ») :
  feuille entière non reconnue. FAIT (`analytics/box_score._GOALS_SHOTS_KEYS`). Tests : 9 cas paramétrés dans
  `tests/test_multilang_box_score_p2_329.py`.
- [x] **P2-330** (passage 217) Libellés de PÉRIODE multilingues (« 1. Viertel », « Viertel 2 », « 2. negyed »,
  « 3. četvrtina », « 2de kwart », « 1er cuarto », « 4° tempo », « Primo tempo », « 1-я четверть », « 1η περίοδος »,
  « Verlängerung ») : lignes rejetées « période invalide », segments de période de timeline XML et fichiers nommés
  « 2. Viertel.csv » non datés (sonde du passage 217). FAIT (`analytics/app_bridge.py::_period_label`,
  `_FOREIGN_PERIOD_*`) : toujours avec le NOM de la période (rang seul « Cuarto » / « Quarto » rejeté : quart ou
  quatrième ?), mi-temps (« Halbzeit », « parte ») jamais traduites ; prolongations (Verlängerung, hosszabbítás,
  produžetak, verlenging, prórroga, supplementari, овертайм, παράταση) = 5, 6. Tests :
  `tests/test_multilang_periods_p2_330.py` (31).
- [x] **P2-329** (passage 217) Feuilles de TOTAUX (box score) allemandes, hongroises, croates/serbes (latin et
  cyrillique), néerlandaises, espagnoles, italiennes, russes, grecques : refusées en bloc (aucune colonne « buts »
  reconnue ; lacune notée au passage 216). FAIT (`analytics/box_score.py`, `_P2_329_SYNONYMS` par setdefault, aucune
  entrée existante remplacée) : équipe, joueuse, numéro de bonnet (ajouté à `_CAP_KEYS` : « Nr » + « Spieler » → le
  numéro donne la joueuse, Spieler le nom), nom, buts, tirs, exclusions, arrêts, pertes, passes décisives, minutes ;
  lignes de totaux (Gesamt, Összesen, Ukupno, Totaal, Totale, Итого, Σύνολο) jamais lues comme une joueuse. Restent non
  lus (ambigus) : « Tor » seul, « Passes/Pässe/Передачи », penalty, « Zeit/Время ». Tests :
  `tests/test_multilang_box_score_p2_329.py` (11).
- [x] **P2-327** (passage 215) Exports d'outils/clubs allemands, hongrois, croates/serbes, néerlandais (pays majeurs du
  water-polo) : en-têtes et valeurs entièrement refusés (« colonnes obligatoires absentes », « type inconnu 'schuss' »).
  FAIT (`analytics/app_bridge.py`, `_P2_327_*`, ajoutés par `setdefault` : aucune entrée existante remplacée) : en-têtes
  (Mannschaft/Csapat/Ekipa/Ploeg, Spieler/Játékos/Igrač/Speler, Viertel/Negyed/Četvrtina/Kwart, Aktion/Esemény/Akcija/Actie,
  Ergebnis/Eredmény/Ishod/Resultaat, gardiennes, « temps restant ») ; bonnet espagnol/italien (Gorro, Dorsal, Calottina) ;
  types (Schuss, Tor, Hinausstellung, Lövés, Kiállítás, Šut, Isključenje, Schot, Doelpunt, Uitsluiting, pertes, passes,
  temps morts, interception es/it/nl) ; issues (gehalten, daneben, Pfosten, Védés, Kapufa, Obrana, Stativa, Redding,
  Naast, Paal…). Restent refusés (ambigus, comme P2-137) : penalty (Strafwurf, Ötméteres, Peterac, Strafworp, Penalti,
  Rigore), « ballon gagné » (Ballgewinn, Palla recuperata), colonnes de temps non qualifiées (Zeit, Idő, Vrijeme, Tijd,
  Minuto : consigne « ne dit pas lequel » désormais affichée). Tests : `tests/test_multilang_exports_p2_327.py` (6).
- [x] **P2-326** (passage 214) Fichier de stats d'une seule équipe SANS colonne equipe ni titre / nom de fichier qui la
  nomme (« feuille.xlsx », « export.csv ») : refusé, il fallait renommer le fichier (constaté en parcours réel Chromium).
  FAIT : champ facultatif `equipe_fichiers` (A = notre équipe / B = adversaire) sur `/matches/{id}/codage/import` et
  `/stats/import/new` (sélecteurs dans `match_coding.html`, `match_new.html`, `analysis_result_clean_v2.html`) ;
  `merge_csv_files(file_team=)` et `box_score.parse_files(file_team=)` ne l'utilisent qu'en DERNIER recours (colonne
  equipe, titre de bloc, nom de fichier priment), jamais pour deux tableaux côte à côte ; sans déclaration le refus reste
  (consigne enrichie : « choisir l'équipe de ces fichiers à l'import ») ; valeur autre que A/B → 400.
  Tests : `tests/test_file_team_declared_p2_326.py` (6).

- [x] **P2-336** (passage 225) Multi-fichiers : chapitres GoPro assemblés dans le désordre. Une GoPro découpe un
- [x] **P2-337** (passage 229) **Double clic sur un bouton d'envoi de « Nouvelle analyse »** (`templates/match_new.html`, `static/analysis-input-mobile.js`) : aucun garde-fou ; deux clics espacés de 120 ms (page encore affichée pendant le téléversement / la création) envoyaient deux formulaires → **deux matchs identiques** (et, pour un import vidéo, deux analyses). Constaté dans Chromium : 2 clics → 2 POST `/analysis/url/create`, 3 clics → 3 POST `/stats/import/new`. FAIT : un seul envoi par chargement de page (`dataset.sending`, posé seulement quand l'envoi part réellement : après validation HTML5 et après les renvois `requestSubmit` de P2-219), bouton « Envoi en cours… » (`aria-busy`), remis à zéro au `pageshow` (retour arrière). Le bouton n'est pas désactivé (un bouton désactivé sortirait des données envoyées). `tests/test_new_analysis_double_submit_p2_337.py` (2 tests Chromium, échouent sans le correctif).
  enregistrement long en fichiers de ~4 Go (quelques minutes en 4K) et met le n° de CHAPITRE avant le n° d'enregistrement
  (`GX010042`, `GX020042`, `GX010043` ; ancien schéma `GOPR0042`, `GP010042`) : l'ordre naturel plaçait tous les premiers
  chapitres avant les seconds → parties, périodes et instants faux sur un match filmé en plusieurs prises.
  FAIT (`services/natural_order.py::_gopro_key`, nom exact seulement, clé (enregistrement, chapitre) comparable aux
  autres clés ; sert aux 3 imports multi-fichiers + dossier local + tracking 3D).
  Tests : `tests/test_natural_order_gopro_p2_336.py` (3).

- [x] **P2-338** (passage 230) **Double envoi des autres formulaires de création** (club, équipe, joueuse, séance… ; suite de P2-337) : deux clics sur « Créer » (équipe) ou « Ajouter » (joueuse) créaient deux équipes / deux fiches de la même joueuse (statistiques codées ensuite partagées entre deux fiches). FAIT : (1) serveur (`main.py::create_team`, `add_player`) : pas de doublon exact (même propriétaire + club + nom + catégorie → redirection vers l'équipe existante ; même équipe + nom + bonnet, ou sans bonnet → rien ajouté) — deux joueuses de même nom et bonnets différents restent possibles ; (2) `static/app.js` : un seul envoi par chargement de page de tout formulaire POST classique (écouteur sur `window`, donc après les gestionnaires des formulaires gérés en JavaScript : `defaultPrevented` = ignoré ; formulaires `target` ou `data-allow-resubmit` exclus ; libéré au `pageshow` et après 15 s, pour un formulaire qui télécharge un fichier), `aria-busy` ; cache `app.js` relevé (`r=20261213`, test P2-121 rendu tolérant à toute date ≥ 20261206). `tests/test_create_forms_double_submit_p2_338.py` (5 tests dont 2 Chromium ; 4 échouent sans le correctif).
- [x] **P2-339** (passage 231) **Aucun moyen de supprimer un match** (mauvais fichier importé, essai, doublon) : il
  restait pour toujours dans « Vos matchs » et sa vidéo sur le disque. Ajout : `POST /matches/{id}/supprimer`
  (`match_stats_routes.match_delete`, propriétaire seulement, `confirmation=supprimer` exigé, 409 pendant une analyse
  vidéo — `video_action_routes.workflow_active`) + bouton « Supprimer » avec boîte de confirmation dans la liste
  (`templates/matches.html`, texte dans `data-confirm` : noms avec apostrophes/guillemets sûrs) + bandeau « Match
  supprimé ». `services/match_deletion.delete_match` : lignes retrouvées par le graphe des clés étrangères
  (`Base.metadata`, second rang compris : contextes d'événements, candidats autonomes, images vision — 21 tables
  aujourd'hui, toute table future couverte) ; fichiers effacés seulement s'ils sont dans `UPLOAD_DIR` / `EVIDENCE_DIR`
  ET non référencés par un autre match (vidéo, parties `u…_t…_m{id}_parts*`, preuves, sessions de capture
  `.browser_capture_sessions/u{uid}_m{id}_*`), après le commit. Vérifié dans Chromium (390 px : annuler = rien,
  confirmer = supprimé). `tests/test_match_delete_p2_339.py` (4). Limites connues : une capture navigateur / un suivi
  3D en cours (hors `workflow_active`) n'empêche pas la suppression (le fil écrit alors dans un match disparu et
  s'arrête en erreur dans les journaux) ; tâches Tracking 3D liées : seul le lien est retiré, la tâche reste dans
  « Tracking 3D » (elle a sa propre suppression).
- [x] **P2-340** (passage 231) **Aucun moyen de corriger un match après sa création** (faute de frappe dans
  l'adversaire, compétition ou date oubliées) : restait à vie dans la liste, le rapport et les exports. Ajout :
  `GET/POST /matches/{id}/modifier` (`match_stats_routes.match_edit_page` / `match_edit_save`, propriétaire seulement)
  + `templates/match_edit.html` + lien « Modifier » dans « Vos matchs » + bandeau « Match modifié ». Adversaire
  obligatoire (160 car.), date AAAA-MM-JJ ou vide (« 31/02/2026 » refusée, 400) ; une date d'un autre format déjà
  enregistrée (import) est affichée et GARDÉE si le champ reste vide. Équipe non modifiable (elle fixe la catégorie
  et le bassin du codage). Les noms d'équipes du codage (`team_a` / `team_b`) restent ceux du codage. Vérifié dans
  Chromium (390 px). `tests/test_match_edit_p2_340.py` (4).
- [x] **P2-341** (passage 232) **Aucun moyen de corriger une joueuse** (nom, numéro de bonnet) **ni de la retirer de
  l'effectif**. Or le bonnet de l'effectif sert au rapprochement des statistiques codées / importées
  (`services/player_coded_stats`) : une faute de bonnet attribuait à vie les actions d'une autre joueuse. Ajout
  (`main.py`) : `GET/POST /players/{id}/modifier` (`player_edit_page` / `player_edit_save`, propriétaire seulement,
  bonnet 0–99 ou vide, bonnet déjà porté par une autre joueuse de l'équipe = 409 motivé) + `POST /players/{id}/supprimer`
  (`confirmation=supprimer` exigé ; 409 si des lignes pointent sur la joueuse — `_player_references` parcourt toutes les
  clés étrangères `players.id` : actions saisies, évaluations) + `templates/player_edit.html` + lien « Modifier » par
  joueuse dans la page équipe + bandeaux. Au passage : bonnet n° 0 affiché « #0 » (et non « — ») dans l'effectif.
  `tests/test_player_edit_p2_341.py` (5).
- [x] **P2-342** (passage 232) **Aucun moyen de renommer ni de supprimer une équipe** (faute de frappe, équipe créée en
  double avant P2-338). Ajout (`main.py`) : `GET/POST /teams/{id}/modifier` (nom seulement : la catégorie fixe le bassin
  des matchs déjà analysés ; même nom qu'une autre équipe du même club et de la même catégorie = 409, comparaison
  `casefold` en Python car `lower()` SQLite ignore « É ») + `POST /teams/{id}/supprimer` (confirmation exigée ; 409 tant
  qu'un match, une séance, une saison… — toute clé étrangère `teams.id` hors effectif — ou une action d'une de ses
  joueuses s'y rattache ; sinon équipe + effectif supprimés) + `templates/team_edit.html` + lien « Modifier l'équipe »
  + bandeaux. Avertissement dans le formulaire : le bilan / cumul de saison rapproche les noms d'équipes codés par le
  nom. `tests/test_team_edit_p2_342.py` (4).
  Lacune notée : les garde-fous de doublon de `create_team` / `add_player` (P2-338) comparaient avec `func.lower` SQLite
  → « ÉQUIPE » et « équipe » non reconnus identiques en SQLite → P3-105.
- [x] **P2-346** (passage 234, suite de P2-345) Autres tâches de fond qui écrivent dans un match sans bloquer sa suppression : actions vidéo IA lancées à la main (`video_action_routes.start_actions`), régénération des extraits de capture (`priority_analysis_routes.regenerate_capture_clips`), référence distante à la création par lien (`premium_ingest_routes`, `_run_remote_reference`), découpe des extraits pour l'export (`analysis_product_routes._start_media_job`, fil séparé). FAIT : toutes passent par `services/match_activity` (`tracked` / `hold`) ; découpe jamais lancée pendant une suppression. `tests/test_match_delete_background_tasks_p2_346.py` (3, échouent sans le correctif). Déjà couverts avant : analyse vidéo (`workflow_active`), suivi (`tracking_active`).
- [x] **P2-357** (passage 235, entrées 1/2 « fichier(s) de stats ») Colonne de temps nommée seulement « Temps » / « Time » / « Tiempo » / « Zeit »… (exports anglais, espagnols, allemands courants) : fichier ENTIER refusé (« colonnes obligatoires absentes : chrono », P2-87) et seule issue = renommer la colonne dans un tableur. Le sens (restant, écoulé, vidéo) n'est toujours jamais deviné, mais il peut maintenant être DÉCLARÉ à l'import (même principe que P2-326) : sélecteur `colonne_temps` sur « Nouvelle analyse » (`match_new.html`), page résultat (`analysis_result_clean_v2.html`) et codage (`match_coding.html`, formulaire + envoi JS) ; `analytics/app_bridge.normalize_time_column` (valeur inconnue = 400, rien créé) / `_declared_time` (une SEULE colonne ambiguë et aucune colonne chrono / temps écoulé explicite, sinon rien ne change) ; passé par `coding_import`, `create_match_from_stats_files`, `premium_create_match` (P1-356) → `merge_csv_files(time_column=…)` ; Excel / .ods : la case heure de la colonne déclarée est convertie comme un chrono (avant : nombre décimal) ; détection de l'en-tête après lignes de titre aussi pour un fichier en temps écoulé seul. « Minute » / « Heure » exclues (minutes entières lues comme secondes, heure du jour) : toujours refusées, sans proposer le choix. Avertissement « nombres entiers = minutes probables » (P1-265) étendu aux temps ÉCOULÉS (avant : seulement les chronos restants ; « 5 » écoulé = 5 s sans rien dire). Message du refus : mentionne le choix à l'import. Vérifié Chromium 390 px (3 pages, pas de débordement). `tests/test_declared_time_column_p2_357.py` (14, échouent sans le correctif ; JSON compris).
- [x] **P2-97 bis** (passage 236, entrées 1/2 « fichier(s) de stats ») Minutes et secondes en deux colonnes (« Min » + « Sec », « Minutes » / « Seconds », « Minuto » / « Segundo »…) : même avec le sens du temps DÉCLARÉ à l'import (P2-357), fichier entier refusé. Maintenant `analytics/app_bridge._min_sec_columns` / `_merge_min_sec` les réunissent en m:ss du sens déclaré (chrono restant, temps écoulé ou vidéo), seulement si exactement UNE colonne de chaque et aucune colonne de temps explicite ; valeurs non entières ou secondes ≥ 60 = fichier refusé avec « rien n'est arrondi » ; « 7.0 » (case Excel) accepté ; en-tête après lignes de titre trouvé ; colonnes Min/Sec plus listées « non lues ». Sans déclaration : toujours refusé (message propose le choix à l'import). Libellé des 3 sélecteurs : « Colonne « Temps » / « Time » (ou « Min » + « Sec ») ». `tests/test_min_sec_columns_p2_97_bis.py` (9, 7 échouent sans le correctif).
- [x] **P2-360** (passage 239, entrées 1/2 « fichier(s) de stats ») « Own goal » / « But contre son camp » / « OG » / « CSC », « Corner », « Neutral throw » / « Entre-deux », « Goal throw », « Challenge » / « Video review » : rejetés « type inconnu » sans explication (le but contre son camp manquait au score sans que l'utilisateur sache comment le coder). FAIT : entrées de `analytics/app_bridge.UNCOUNTED_TYPES` (CSV, Excel, JSON, même chemin) avec la raison et la marche à suivre. Le but contre son camp n'est JAMAIS attribué : selon les exports, l'équipe de la ligne est celle de la joueuse qui marque contre son camp OU celle qui en bénéficie (deviner faux = score faussé de deux buts) ; consigne : « but » pour l'équipe bénéficiaire, joueuse vide, note « contre son camp » (vérifié accepté). Remises en jeu : coder la possession qui suit ; challenge : coder la décision finale. `tests/test_analytics_import_own_goal_restarts_p2_360.py` (3, 2 échouent sans le correctif).
- [x] **P2-361** (passage 239, entrées 1/2 « fichier(s) de stats », suite de P2-360) Repères de timeline (« Start of period », « Fin de période », « Half time », « Mi-temps », « Start » / « End », « Fin du match »…), remplacement sans sens (« Substitution », « Remplacement », « Goalkeeper change »), arrêts de jeu (« Injury », « Lost cap », « Shot clock reset ») et séance de tirs au but codée comme TYPE (« Penalty shootout », « Tirs au but ») : « type inconnu » sans explication. FAIT : raisons + marche à suivre dans `UNCOUNTED_TYPES` (remplacement toujours jamais deviné, P2-113 ; TAB → colonne période). « 6 on 5 » / « 5 on 6 » / « 6x5 » en TYPE = tir dans cette situation (issue obligatoire, comme « 6v5 »). `tests/test_analytics_import_timeline_markers_p2_361.py` (4, échouent sans le correctif).
- [x] **P2-362** (passage 239, entrées 1/2 « fichier(s) de stats ») Tir et issue dans la MÊME case de type, séparés par « - », « – », « : », « / », « | », « > », « . » ou entre parenthèses (« Shot - Goal », « Shot (Saved) », « Tir : arrêt », « Penalty - Missed ») : « type inconnu 'shot_goal' », ligne perdue (but en moins au score). FAIT : `analytics/app_bridge._type_with_issue` (après `_type_situation`, donc « Shot - Goal (6x5) » lu aussi) — seulement si la 1ʳᵉ partie est un tir (ou un penalty → tir de penalty, P2-88) et la 2ᵉ une issue de tir connue ; colonne issue contradictoire, 2ᵉ partie inconnue (« Shot - Man up ») ou 1ʳᵉ partie non-tir (« Pass - Goal ») = jamais tranché (rejet listé) ; types déjà compris (`_known_type_word` : vocabulaire appli + tous les `*_TYPES`) jamais redécoupés. CSV, Excel, JSON (même chemin). `tests/test_analytics_import_type_issue_cell_p2_362.py` (5, 3 échouent sans le correctif).
- [x] **P2-363** (passage 239, entrées 1/2 « fichier(s) de stats », exports italiens) « Rete » / « Reti » (but : vocabulaire italien du water-polo) en type ou issue, « Traversa » (barre = poteau) : « type inconnu » / « issue inconnue ». FAIT : synonymes ajoutés (P2-137). « Recupero », « Recuperación », « Ballgewinn », « Labdaszerzés » (interception ou rebond ?) restent refusés (P2-137, P2-327) mais avec la raison de « ballon récupéré » (P2-239) au lieu de « type inconnu » ; assertion de `test_multilang_exports_p2_327.py` complétée (Ballgewinn : refus + raison). `tests/test_analytics_import_italian_goal_recovery_p2_363.py` (2).
- [x] **P2-364** (passage 239, suite de P2-362) La case de type peut aussi dire la SITUATION du tir (« Shot - Man up » + issue « Goal », « Shot - Goal - Counter », « Tir / 6c5 / but », « Shot - Counter - Saved ») : lue par `_type_with_issue` / `_issue_situation_words` (issue, situation, ou les deux dans un ordre ou l'autre). Colonne situation ou issue contradictoire = jamais tranché ; situation seule sans issue de tir = refus ; « Penalty - Man up » refusé (P2-88). Cas « Shot - Man up » du test P2-362 remplacé par « Shot - Dupont » (toujours refusé) : il est désormais lu, testé dans `tests/test_analytics_import_type_situation_cell_p2_364.py` (2).
- [x] **P2-365** (passage 239, suite de P2-364) Issue ET situation dans la case ISSUE (« Goal - 6x5 », « Goal / Counter », « Saved (man up) ») : « issue de tir inconnue 'goal_6x5' », tir perdu. FAIT : `analytics/app_bridge._issue_with_situation` (types tir, tir qualifié, penalty), seulement si issue ET situation reconnues et colonne situation vide ou identique ; contradiction (« man down », « Man up shot » + « Counter ») ou partie inconnue (« Saved - Corner ») : refus listé. `tests/test_analytics_import_issue_situation_cell_p2_365.py` (2, le 1er échoue sans le correctif). Restent refusés (non faits, piste) : « Saved by 1 » / « Saved (GK 1) » (gardienne dans l'issue), « Goal (assist 5) » (passeuse dans l'issue), « Blocked by 7 ».
- [x] **P2-366** (passage 239, piste de P2-365) Bonnet de la gardienne (« Saved by 1 », « Saved (GK 13) », « Arrêt par 1 », « Saved by GK 7 ») ou de la passeuse (« Goal (assist 5) », « But (passe décisive 9) ») dans la case issue : « issue inconnue ». FAIT : `analytics/app_bridge._issue_with_cap` — seulement si la colonne gardienne / passeuse est vide ou dit le même bonnet ; « Saved by 7 » SANS mot « GK / gardienne » et bonnet hors 1 / 13 / 15 (`GOALKEEPER_CAPS`) : gardienne ou défenseuse qui contre ? refus ; passeuse = tireuse : refus. « Blocked by 7 » toujours refusé (non fait). `tests/test_analytics_import_issue_cap_p2_366.py` (2, le 1er échoue sans le correctif).
- [x] **P2-367** (passage 239, entrées 1/2 « fichier(s) de stats ») Colonne équipe VIDE et nom d'équipe du match écrit dans la case de type (« Lille Goal », « Shot - Nice », « Nice: Turnover », « Lille Shot - Goal ») : « type inconnu 'lille_goal' ». FAIT : `analytics/app_bridge._team_in_type` (même règle que les boutons de timeline XML, P2-135 : début ou fin de la case = EXACTEMENT un nom d'équipe du match / mot de domicile déclaré, lecture unique) ; « A » / « B » seuls non lus (« A shot » = article ?), équipe déjà en colonne ou deux noms d'équipe : rien n'est réécrit. P2-367 bis (même passage) : fichier SANS colonne équipe dont au moins la moitié des actions portent le nom d'une équipe du match dans la case de type → lu ligne par ligne (les autres refusées, jamais attribuées) ; sinon le refus d'en-tête « colonnes obligatoires absentes : equipe » (déclarer l'équipe, P2-326) reste. `tests/test_analytics_import_team_in_type_p2_367.py` (2, le 1er échoue sans le correctif).
  Complément (vérifié de bout en bout, « Nouvelle analyse » depuis un CSV mêlant P2-360…367 : score 3 – 1 attendu, 5 retenus, 2 refus expliqués) : « Shot - Man up » + issue « Goal (assist 4) » / « Saved by 1 » était refusé — `_issue_head` lit l'issue en tête de la case issue pour `_type_with_issue` ; test ajouté dans `test_analytics_import_issue_cap_p2_366.py`.
- [x] **P2-370** (passage 240, fichier(s) de stats étrangers) « Penalti cometido / provocado », « Rigore commesso / procurato », « Strafwurf verursacht / herausgeholt », « Expulsión cometida / provocada », « Espulsione guadagnata », « Isključenje izboreno » : « type inconnu » (faute perdue). FAIT (`_P2_370_*`, `setdefault`) : « commis » = faute de l'équipe de la ligne (comme « Penalty conceded ») ; « provoqué » = rangé dans `EARNED_TYPES` comme « Penalty / Exclusion drawn » (faute à l'adversaire, joueuse en joueur2). « recibido » (es) et « subito » (it) — faute subie OU sanction reçue selon les feuilles — ne sont JAMAIS lus. `tests/test_analytics_import_foreign_fouls_p2_370.py` (13 cas, 10 échouent sans le correctif).
- [x] **P2-371** (passage 241, fichier(s) de stats) Connecteur entre le type et les effectifs / la situation : « Tir à 6 contre 5 », « Tir en 6 contre 5 », « But en 6c5 », « Goal in 6x5 », « Tir (en supériorité) » : « type inconnu 'tir_a' » (tir perdu). FAIT (`_type_situation` : petit mot à / a / en / in / at / during / pendant retiré en fin de type ou en tête de parenthèse, le reste doit être une situation connue) ; situation contradictoire ou « Tir à » seul toujours rejetés. `tests/test_stats_import_connectors_p2_371.py`.
- [x] **P2-372** (passage 241) « Penalty » / « Tir 5m » / « Tir de penalty » + « Raté » / « Cadré » / « Off » : refus avec le motif trompeur « tir de penalty, penalty concédé ou obtenu ? » alors que l'issue ne qualifie qu'un tir. FAIT : refus conservé (issue ambiguë, jamais devinée) mais avec la bonne raison « tir de penalty, issue « rate » ambiguë (arrêté ou hors cadre ?) ». « Penalty » sans issue inchangé. Même fichier de tests (2 tests échouent sans le correctif).
- [x] **P2-373** (passage 242, fichier(s) de stats) Bonnet de la défenseuse dans l'issue du tir : « Blocked by 7 », « Bloqué par le n°4 », « Contré par le 12 », « Blocked (7) » : « issue de tir inconnue » (tir perdu ; lacune laissée aux passages 239–241). FAIT (`app_bridge._issue_with_blocker_or_technique`) : issue « contre », bonnet gardé dans la note « contré par le bonnet 7 adverse », jamais attribué à une joueuse (aucune colonne de contreuse). « Blocked by GK 1 » (arrêt ou contre ?), bonnet à 3 chiffres : toujours refusés. `tests/test_stats_import_blocker_zone_p2_373.py`.
- [x] **P2-374** (passage 242) Issue + technique dans la même case : « But (lob) », « Saved - backhand », « Goal (skip shot) » : refusées. FAIT (même fonction) : issue + technique dans la note, seulement avec les mots de `SHOT_TECHNIQUE_TYPES` et une lecture unique ; « But - skip » (skip seul, P2-188), « Raté (lob) », « Sauvé (lob) » (issues ambiguës) toujours refusés. Même fichier de tests.
- [x] **P2-375** (passage 242) Poste de tir codé comme type : « Tir de l'aile », « Tir pointe », « Tir de loin », « Wing shot », « Tir à 2 m » : « type inconnu » (tirs et buts perdus). FAIT (`SHOT_ZONE_TYPES`) : tir + zone déclarée (« aile », « pointe », « extérieur », « 2 m ») comptée dans le tableau « Zone codée (fichier) » du rapport (P2-231) ; sans issue de tir ou zone de la ligne contradictoire : refus avec la raison. Lacunes laissées (P3, sens non standard) : « Tir en extension », « Bras roulé », « Rollout ». Même fichier de tests (5 tests sur 7 échouent sans le correctif).
- [x] **P2-369** (passage 240, fichier(s) de stats étrangers) « Gol de penalti », « Penalti - Gol », « Rigore parato », « Gol su rigore », « Strafwurf Tor », « Ötös gól », « Peterac gol », « Strafworp doelpunt » : « type inconnu » (tir de penalty perdu). FAIT (`analytics/app_bridge.py`, `_P2_369_PENALTY`, `setdefault`) : penalti / penal / rigore / Strafwurf / ötös / ötméteres / peterac / strafworp lus EXACTEMENT comme « penalty » (type et situation) ; « Tiro de penalti » / « Tiro di rigore » = tir de penalty ; période « Penaltis » / « Rigori » = séance de tirs au but (comme « Penalties », P2-117). Seul et sans issue, le mot reste REFUSÉ (tir, faute concédée ou obtenue ? P2-137/P2-327 tenus), désormais avec la raison « sans issue… » au lieu de « type inconnu » (même règle que « penalty », P2-290 compris) ; assertions de `test_multilang_exports_p2_327.py` et `test_cyrillic_greek_exports_p2_328.py` complétées (toujours refusé, raison vérifiée). `tests/test_analytics_import_penalty_words_p2_369.py` (17 cas, tous échouent sans le correctif).
- [x] **P2-368** (passage 239, exports espagnols / italiens) Mots de liaison dans la case de type (« Gol en superioridad », « Rete in superiorità », « Tiro al palo », « Tiro en superioridad » + « Gol ») et BUT + situation (« Goal - Counter », « Gol contraataque ») : « type inconnu ». FAIT : `_TYPE_LINK_WORDS` retirés après le mot de tir ; tête « but » acceptée seulement avec une situation (issue autre que but = refus). « Gol en contra » (but encaissé en espagnol), « Goal - Saved » : jamais lus. P2-368 bis (même passage) : situations « Überzahl » / « Unterzahl » / « Konter(angriff) », « Emberelőny » / « Emberhátrány », « Igrač više / manje », « Kontranapad » ajoutées (`setdefault`, jamais à la place d'une entrée). Non fait : « Gol de penalti » (« penalti » refusé seul, P2-137). `tests/test_analytics_import_link_words_p2_368.py` (2, le 1er échoue sans le correctif).
- [x] **P2-345** (passage 234, reste de P2-343) Suppression d'un match PENDANT la fin d'une capture navigateur : `/browser-capture/finish` publie le rapport dans la requête puis met en file vérification, actions IA et enrichissement (plusieurs minutes d'écritures dans les lignes du match) ; « Supprimer » restait accepté → lignes orphelines, et en SQLite (déploiement Render) l'identifiant du dernier match supprimé est réattribué au match suivant. FAIT : registre `services/match_activity` (`hold` / `release` / `tracked` / `deleting`, vérification + blocage d'un seul tenant, travail perdu oublié après 2 h) ; `capture_turbo_routes_v16.turbo_finish_capture` tient le match pendant la requête et ses 3 tâches de fond (`tracked`, compté dès la mise en file) ; `match_delete` répond 409 motivé ; fin de capture arrivant pendant une suppression = 404. `tests/test_match_delete_during_capture_finish_p2_345.py` (3, 2 échouent sans le correctif).
- [x] **P2-344** (passage 234) Suppression d'un match (P2-339) : fichiers DÉRIVÉS laissés sur le disque — images / extraits de preuve (`MediaArtifact.file_path`, nom simple rangé dans EVIDENCE_DIR) cherchés dans UPLOAD_DIR donc jamais effacés ; planche contact (`VisionAnalysis.contact_sheet_file`), résultat du suivi (`MatchTracking.result_path` = `UPLOAD_DIR/.tracking/match_{id}.json`) et copie normalisée de la vidéo (`EVIDENCE_DIR/_normalized_video/<nom>`) jamais effacés (images tirées de la vidéo de l'utilisateur gardées après « Supprimer » ; disque Render /tmp). FAIT : `services/match_deletion` (`_evidence_names`, `_resolve_evidence`, `_normalized_dirs` seulement pour une vidéo effacée) ; fichier de preuve encore référencé par un autre match gardé. `tests/test_match_delete_derived_files_p2_344.py` (2, échouent sans le correctif).
- [x] **P2-343** (passage 232) Suites de P2-339 (lacunes du passage 231) : (1) un **suivi vidéo en cours** (fil de fond
  `tracking_routes.run_tracking`, qui écrit dans `match_trackings` et son fichier résultat) n'empêchait pas la suppression
  du match → `tracking_routes.tracking_active` (fil en cours dans ce processus, ou ligne `queued`/`running` non périmée) ;
  `match_delete` répond 409 motivé ; (2) **modifier / supprimer depuis la page du match** (`analysis_result_clean_v2.html`,
  menu « Match ▾ » à côté d'« Exporter ▾ », même confirmation que la liste). Tests ajoutés à
  `tests/test_match_delete_p2_339.py` (2). Reste : une capture navigateur en cours ne bloque pas la suppression ; les
  fragments suivants (`capture_turbo_routes.turbo_append_chunk`, `_owned_match`) reçoivent 404, mais un `/finish` déjà
  en cours (analyse synchrone dans la requête) écrirait dans un match disparu — non testé ; P3 si constaté.
- [x] **P3-106** (passage 232) En-tête de la page résultat sur téléphone (390 px) : le score codé « 1–0 » se coupait en
  « 1– » / « 0 » (flex qui rétrécit le `<b>`) et le bandeau « partiel : périodes … » (classe `notice`, marges de bloc)
  chevauchait « score codé » ; le menu « Match ▾ » ajouté par P2-343 sortait de l'écran (d'abord à droite, puis de
  20 px à gauche une fois aligné à droite). Corrigé dans `analysis_result_clean_v2.html` (règles locales : score
  `nowrap`, en-tête `flex-wrap`, bandeau compact ; menu « Match » dans le flux sous son bouton sous 700 px). Attention :
  `{#` dans un `<style>` de gabarit ouvre un commentaire Jinja (page cassée) → écrire `{ #id`.
  `tests/test_result_header_mobile_p3_106.py` (Chromium, échoue sans le correctif).
- [x] **P3-105** (passage 232) Garde-fous de doublon P2-338 (`main.py::create_team`, `add_player`) : comparaison
  `casefold` en Python au lieu de `func.lower` (ASCII seul en SQLite : « ÉQUIPE X » / « équipe x », « ÉLODIE » /
  « Élodie » faisaient deux fiches). Test ajouté à `tests/test_create_forms_double_submit_p2_338.py` (échoue sans).

- [x] **P2-376** (passage 243) Colonne d'instant VIDÉO d'un export non lue. Sonde lien YouTube + fichier de stats
  anglais (« Video » = 0:45, 1:05:10…) : colonne listée « non lue », aucun lien ▶ vers l'instant de la vidéo YouTube
  dans la liste des buts. Corrigé (`analytics/app_bridge.py` : synonymes sans ambiguïté « Timecode », « Video TC »,
  « Temps de la vidéo »… -> `video_s` ; `_video_time_column` : « Video » / « Vidéo » seule lue seulement si TOUTES ses
  valeurs sont au format h:mm:ss / m:ss — numéro de partie « 1 », nom de fichier, URL jamais pris pour des secondes,
  colonne toujours listée non lue). Test : `tests/test_video_time_column_p2_376.py` (9 tests, 6 échouent sans le correctif).

- [x] **P2-416** (passage 269, entrées 1/2 « fichier(s) de stats ») CSV enregistré par **Excel pour Mac** (format
  « Valeurs séparées par des virgules » = encodage **Mac Roman**, jamais sondé) : `_decode` essayait UTF-8 puis
  Windows-1252 puis Latin-1 → « arrêt » lu « arrt », « à côté » « ct » (tirs REJETÉS « issue de tir inconnue » :
  3 actions sur 5 perdues sur l'échantillon) et « 7 Léa Hébert » lu « 7 La Hbert » (bonnet non séparé du nom).
  Corrigé (`analytics/app_bridge.py::_decode` + `_accent_score`) : hors UTF-8, les décodages Windows-1252 et Mac Roman
  sont comparés par plausibilité (lettre accentuée de casse cohérente au milieu d'un mot ; symbole / contrôle /
  majuscule au milieu d'un mot en minuscules = −1 ; ponctuation typographique neutre) ; égalité = Windows-1252
  (comportement d'avant). (b) Format « CSV Macintosh » (fins de ligne **CR seules**) : TOUT le fichier refusé avec
  le message anglais de Python « new-line character seen in unquoted field… », et une feuille de totaux par joueuse
  levait une exception (`box_score.parse_files`) → CR seuls ramenés à LF dans `_decode` (octets et texte) et dans
  `box_score.parse_files`. Test : `tests/test_import_mac_roman_p2_416.py` (20 tests dont un par la route
  `/codage/import` + `/statistiques` ; 9 échouent sans le correctif : français, capitales accentuées, allemand,
  espagnol, scandinave dans les deux encodages ; + CR seuls).
  Non retenu : XML de timeline sans déclaration d'encodage et non UTF-8 (les exports Sportscode / Nacsport sont UTF-8) ;
  vidéo HDR HLG d'iPhone (HEVC 10 bits BT.2020) lue par OpenCV sans conversion : teintes conservées (écart ≤ 1),
  saturation / luminosité −25 à −30 % mais toujours dans les masques d'eau (S ≥ 30–60, V ≥ 40–60) → pas de défaut
  démontré ; à revoir sur vraie vidéo HDR si les détections de bonnets blancs (V 190 au lieu de 255) faiblissent.

- [x] **P2-417** (passage 269, entrées 1/2 « fichier(s) de stats ») CSV d'Excel en **croate / serbe / hongrois /
  polonais** (encodage Windows-1250 ; en-têtes croates gérés depuis P2-327) : lu en Windows-1252, « Momčad » /
  « Igrač » / « Četvrtina » devenaient « Momèad » / « Igraè » / « Èetvrtina » → « colonnes obligatoires absentes :
  periode, equipe », fichier ENTIER refusé ; noms « Đorđević » → « Ðorðeviæ », « Szőke » → « Szõke ».
  Corrigé (`analytics/app_bridge.py::_central_european`) : vote sur les octets (ć đ ł ą ő ű ľ et capitales = Europe
  centrale ; à ù ê ñ ã å = Ouest ; « č » compté quand il précède une voyelle ou finit un mot — « è » français précède
  toujours une consonne) ; Windows-1250 retenu seulement si le vote l'indique ET que son décodage est au moins aussi
  plausible (`_accent_score`) que Windows-1252 et Mac Roman. Test : `tests/test_import_cp1250_p2_417.py` (16 textes ×
  3 encodages + import croate complet ; français, allemand, espagnol, italien, portugais, danois jamais pris pour du
  Windows-1250). Limite connue : tchèque en Windows-1250 (« ř » = octet de « ø » danois) reste lu en Windows-1252
  (noms approchés ; aucun mot-clé tchèque reconnu de toute façon).

- [x] **P2-418** (passage 269, entrées 1/2 « fichier(s) de stats ») CSV d'Excel en **russe / serbe cyrillique /
  bulgare** (Windows-1251) ou en **grec** (Windows-1253) : en-têtes lus depuis P2-328 mais seulement en UTF-8 ; lu en
  Windows-1252, « Команда » devenait « Êîìàíäà » → fichier entier refusé. Corrigé
  (`analytics/app_bridge.py::_cyrillic_or_greek`) : quand le décodage Windows-1252 n'est qu'une « soupe » (≥ 60 % des
  lettres accentuées dans des mots de ≥ 3 lettres sans aucune lettre ASCII — impossible en langue d'Europe de
  l'Ouest), Windows-1251 / 1253 essayés ; retenu celui dont ≥ 90 % des lettres sont dans l'alphabet et la proportion
  de voyelles la plus naturelle. Test : `tests/test_import_cyrillic_greek_p2_418.py` (10 tests, 6 échouent sans le
  correctif ; import russe / serbe identique à l'UTF-8 ; français, allemand, scandinave jamais touchés).
- [x] **P2-419** (passage 269) En-tête grec « Χρόνος που απομένει » / « Υπόλοιπος χρόνος » (temps RESTANT, sans
  ambiguïté) non reconnu comme `chrono` : fichier grec refusé. Ajouté aux synonymes de P2-328 ; « Χρόνος » seul reste
  refusé comme ambigu. Tests : 5 dans `tests/test_import_cyrillic_greek_p2_418.py`.
- [x] **P2-420** (passage 270, entrées 1/2 « fichier(s) de stats ») Classeur **Excel 97-2003 (.xls, BIFF)** : refusé
  depuis P2-55 (« enregistre-le en .xlsx ou CSV ») alors que feuilles de table de marque, de fédération et vieux
  modèles de club sont souvent en .xls. Lu maintenant (`analytics/xlsx_import.py::xls_sheets`, dépendance `xlrd`
  ajoutée à `requirements.txt`, pure Python) : toutes les feuilles visibles, feuilles masquées signalées (P1-391),
  cases au format heure converties comme en .xlsx (h:mm = chrono m:ss, P1-111), ligne de titre sautée, conversion
  par le même `_table_to_csv` ; `is_workbook` (= .xlsx / .ods / .xls) remplace `is_xlsx` aux deux aiguillages
  (`app_bridge.workbook_parts`, `match_stats_routes._split_box_scores` : feuilles de totaux .xls lues aussi) ;
  `period_from_name` reconnaît « Q3.xls ». Route : « .xls » texte (export tabulé d'un site) lu comme CSV ; page HTML,
  « Classeur XML 2003 » ou binaire tronqué renommés .xls = 400 avec la marche à suivre ; OLE endommagé = « illisible »,
  .xlsx chiffré (conteneur OLE « EncryptedPackage ») = « protégé par mot de passe ». Formulaires : `accept` + texte.
  `.xlsb` / `.numbers` toujours refusés avec la marche à suivre. Test : `tests/test_import_xls_p2_420.py` (14 tests ;
  fichiers BIFF8 écrits par xlwt dans `tests/data_xls/`, relus aussi après passage par LibreOffice : identiques).
- [x] **P2-421** (passage 270) « Exporter vers Excel » de nombreux sites (outils de stats en ligne, extranets) écrit
  une **page HTML nommée .xls** : refusée. Lue maintenant tableau par tableau comme les feuilles d'un classeur
  (`analytics/xlsx_import.py::is_html_table` / `html_sheets`, BeautifulSoup déjà dépendance) : jeu de caractères
  déclaré (`<meta charset>`) sinon détection d'octets `_decode`, colspan recopié, tableau de mise en page lu une
  seule fois (niveau le plus interne), `<caption>` = nom de feuille, retours à la ligne dans une case = espace.
  Détection stricte (commence par « < » ET `<table…<tr`) : un CSV avec « <table> » dans une note n'est jamais pris
  pour du HTML. Page sans tableau (session expirée) = 400 avec la marche à suivre.
  Test : `tests/test_import_html_xls_p2_421.py` (6 tests).
- [x] **P2-422** (passage 270) **« Classeur XML 2003 » d'Excel (SpreadsheetML)** — « Enregistrer sous › Feuille de
  calcul XML 2003 » (extension .xml) ou renommé .xls par des exports .NET : en .xml refusé comme timeline illisible,
  en .xls refusé. Lu maintenant (`analytics/xlsx_import.py::is_spreadsheetml` / `spreadsheetml_sheets`) : feuilles
  visibles, feuille masquée signalée (`x:Visible SheetHidden`), `ss:Index` de ligne / de case (lignes et cases
  sautées : numéros de ligne conservés), `MergeAcross`, `DateTime` → fraction de jour puis même conversion d'heure
  que .xlsx (« Short Time » = h:mm → m:ss saisi, P1-111) ; DOCTYPE / ENTITY refusés comme `timeline_xml`. Les
  timelines Sportscode / Nacsport restent détectées AVANT (aucun changement). Test :
  `tests/test_import_spreadsheetml_p2_422.py` (5 tests).
- [x] **P2-426** (passage 272, entrées 1/2 « fichier(s) de stats » — langue jamais sondée) Exports **portugais**
  (Brésil, Portugal : « Quarto / Equipa / Jogador / Ação / Resultado / Situação », « Remate », « Chute », « Golo »,
  « Defesa », « Fora », « Trave », « Perda de bola », « Exclusão », « Superioridade », « Penalidade ») : fichier ENTIER
  refusé (« colonnes obligatoires absentes : periode, equipe, type »). FAIT : `analytics/app_bridge._P2_426_*` (mêmes
  règles que P2-327 : `setdefault`, jamais à la place d'une entrée existante ; « Touca » = colonne bonnet ;
  « Exclusão provocada » = exclusion de l'autre équipe obtenue par la joueuse). Non lus : « Time » (équipe au Brésil mais
  « temps » en anglais), « sofrido » (faute subie ou sanction reçue ?, comme « recibido »). Test :
  `tests/test_portuguese_exports_p2_426.py` (5).
- [x] **P2-427** (passage 272, entrées 1/2) Exports **tchèques / slovaques** (« Čtvrtina / Družstvo / Hráč / Akce /
  Výsledek », « Střela », « Branka », « Zákrok », « Vedle », « Tyč », « Vyloučení », « Přesilovka », « Oslabení ») :
  fichier entier refusé ; en Windows-1250 (Excel tchèque), noms abîmés (« ř » lu « ø », « ě » lu « ì », limite connue
  de P2-417). FAIT : en-têtes / actions / issues / situations ajoutés (mêmes règles) ; « Čas » = colonne de temps
  ambiguë (refus avec la consigne, comme « Zeit ») ; `_central_european` vote aussi tchèque pour « ř » suivi de
  í / á / é (« při », « Jiří », « Dvořák » — jamais en danois / norvégien) et « ě » au milieu d'un mot (« ì » italien
  toujours en fin de mot). Test : `tests/test_czech_exports_p2_427.py` (4 ; danois, norvégien, italien jamais pris pour du
  Windows-1250 ; P2-417 inchangé).
- [x] **P2-428** (passage 272, entrées 1/2) Colonne du **nom de la joueuse dans les autres langues** lues (« Nombre »,
  « Nome », « Név », « Ime », « Naam », « Jméno », « Имя », « Όνομα », et « Jugador » / « Giocatrice » / « Spieler » /
  « Jogadora » à côté d'une colonne bonnet) : « colonne non lue », nom perdu (rapport limité à « #7 ») ; « Broj » /
  « Sapka » / « Číslo » (bonnet en croate / hongrois / tchèque) non lus → le NOM devenait la joueuse. FAIT :
  `NAME_HEADERS` et `_CAP_HEADERS` complétés (même règle que « Player » P1-54 / P2-230 : à côté du bonnet = nom ; seule
  = identifie la joueuse). Test : `tests/test_foreign_name_headers_p2_428.py` (14).
- [x] **P2-429** (passage 272, entrées 1/2) Exports **roumains** (« Sfert / Echipă / Jucător / Cască / Nume / Acțiune /
  Rezultat / Situație », « Aruncare », « Apărat », « Pe lângă », « Bară », « Eliminare », « Superioritate »,
  « Contraatac ») : fichier entier refusé. FAIT : mêmes règles que P2-327 ; « Timp » = colonne de temps ambiguë (refus
  avec la consigne). Test : `tests/test_romanian_exports_p2_429.py` (2). Limite : roumain en Windows-1250 (« ă » =
  octet du « ã » portugais, « ş » / « ţ » = « º » / « þ ») non détecté — exports UTF-8 seulement.
- [x] **P3-425** (passage 272, lacune notée au passage 271) « Importer » de la barre du journal de codage
  (`<label><input type=file hidden><u>`) inaccessible au clavier → vrai `<button type="button" id="impBtn">` qui ouvre
  le sélecteur de fichiers (champ nommé par `aria-label`). Test : `tests/test_coding_import_button_p3_425.py`.
- [x] **P2-424** (passage 271, fuseau horaire — jamais sondé) Heures enregistrées par le serveur (UTC, colonnes
  `DateTime` sans fuseau) affichées SANS fuseau : historique des analyses (`analysis_history.html`), jetons de la station
  locale (`station.html`), liste du Tracking 3D (`tracking3d_index.html`), choix d'une tâche Tracking 3D
  (`match_tracking.html`) → « 18:40 » lu comme l'heure de Paris (19:40 en hiver, 20:40 en été ; date du lendemain
  après 22 h / 23 h UTC). Corrigé : `services/rating_labels.heure_fr` (naïf = UTC → Europe/Paris, heure d'été comprise ;
  sans base de fuseaux sur le serveur : « … UTC » écrit, jamais une heure fausse sans le dire), global Jinja de tous
  les environnements concernés (`install_rating_labels` + `station_routes`, `tracking3d_routes`, `tracking_routes`) ;
  `dashboard.html` (« … UTC ») passé aussi à l'heure de Paris pour la cohérence. Restent en UTC ÉCRIT : « généré le … UTC »
  du rapport. Test : `tests/test_heure_paris_p2_424.py` (3 tests).

### P3 — nettoyage / optimisation

- [x] **P3-423** (passage 271, accessibilité — jamais sondée) Champs de formulaire SANS nom accessible (lecteur d'écran :
  « zone de texte » sans plus) : page de codage `/codage` ×9 (vidéo locale, liens YouTube, période, temps restant, noms
  des équipes A / B, catégorie, fichiers de stats, mode d'import), `/simulation` ×2 (joueuse absente),
  `/player-intelligence` (recherche), `/analysis-library` + `/static/elite-video-atlas.html` (filtres),
  `/analysis/video-session-elite` (choix du match) ; graphiques SVG du rapport statistique sans nom (évolution du score,
  occupation du bassin, réseau de passes) ; bassin cliquable du codage ; libellé anglais de `tactical_chess.html`.
  Corrigé par `aria-label` (aucun changement visuel : `label{display:grid}` global de `style.css` aurait cassé les
  lignes « Période … Restant … »). Test : `tests/test_form_labels_p3_423.py` (balaye TOUTES les pages HTML GET sans
  paramètre ou avec l'identifiant du match — routeurs inclus via `original_router` — : chaque champ visible a un
  label / aria-label / title, chaque image un alt, `lang="fr"` ; graphiques nommés). Le 1er test échoue sans le correctif.
- [x] **P3-93** (passage 187) Décimaux affichés avec un point (« 0.0–6.1 s · moment repéré à 2.0 s » dans les
  extraits du rapport HTML, vitesses / erreurs de calibration / temps du suivi 3D, « buts par match » des
  compétitions, début des séquences tactiques) au milieu d'un rapport en virgules : `|replace('.', ',')` sur 11
  affichages de 7 gabarits (les ancres `#t=` des liens gardent le point). `tests/test_templates_decimal_comma.py` (2).
- [x] **P3-91** (passage 186, mesuré) `vision_baseline.scan_local_video` : un `VideoCapture.set(POS_MSEC)` par échantillon redécodait depuis l'image clé (GOP 10 s) = 93 % du temps (vidéo 4 min 1280×720, 120 échantillons : 17,0 s). FAIT : `_ForwardFrameReader` — cible à ≤ `SEQUENTIAL_MAX_GAP_S` (4 s) devant la dernière image décodée : `grab()` jusqu'à la première image d'horodatage ≥ cible puis `retrieve()` (même règle que la recherche OpenCV) ; sinon / en cas d'échec : `read_frame_at` comme avant. Images IDENTIQUES vérifiées (65/65 sur la vraie vidéo, test sur vidéo synthétique avec retours en arrière). Mesuré 17,0 → 6,9 s. Matchs longs (échantillon toutes les ~13 s) : inchangé (recherche). `tests/test_forward_frame_reader_p3_91.py` (2 tests).
- [x] **P3-92** (passage 186, mesuré) Vidéo importée : chaque candidat automatique / événement vérifié avait DEUX extraits et DEUX images du même instant — « preuve exacte » (`build_exact_evidence_pack`, fin de `run_complete_analysis`) puis galerie profonde (`materialize_deep_sequence_pack`, seule affichée par le rapport, `sequence_gallery` ne lit que `analysis_deep_*`) ; doublons aussi dans le .zip. FAIT : `analysis_product._deep_covers` (extrait / image `_focus` de la galerie à ≤ 0,55 s, fichier présent) → la preuve exacte n'est plus découpée ; ordre inversé : galerie PUIS preuves exactes dans `video_action_routes._upload_analysis` (réglages `complete_analysis_runner.EXACT_EVIDENCE`, étape facultative : son échec ne fait plus échouer l'analyse) et dans « Max séquences » (P2-298) ; `pending_exact_evidence` en tient compte. Mesuré (vidéo 2 min) : 96 → 76 médias, 20 doublons en moins, analyse complète 69,9 → 54,2 s ; tous les instants restent couverts (vérifié). `tests/test_exact_evidence_dedup_p3_92.py` (2 tests).
- [x] **P3-91** (passage 206) ZIP complet : le sommaire `00_README.txt` ne décrivait pas `07_rosters`, `08_official_context`, `08_suivi_video`, `09_tactique` (dossiers écrits par d'autres modules). Lignes ajoutées (dossiers conditionnels décrits comme tels, candidats à vérifier) dans `services/analysis_product.build_analysis_zip`. Renommage des préfixes en double (07/08) NON fait : chemins lus par des tests et peut-être par des utilisateurs. `tests/test_export_readme_folders_p3_91.py` (1, échoue sans le correctif).
- [x] **P3-99** (passage 221) Modules « v2 » morts : `analysis_library_routes_v2` (routes `/analysis-library` et `/analysis-library/{id}` jamais servies — appel réel tracé : `premium_product_routes` répond, avant ET après — ; seul `_quarter_review` utilisé) et `analysis_input_routes_v2` (seuls `_category` / `_free_team`, importés par v3). FAIT : `_quarter_review` déplacé tel quel dans `services/quarter_review.py` (`quarter_review`, alias gardé) pour `analysis_library_product_routes` et `rapid_analysis_routes` ; `_category` / `_free_team` déplacés dans `analysis_input_routes_v3` ; inclusion retirée de `evidence_coverage_routes` ; les deux fichiers supprimés. Tests : `tests/test_dead_v2_modules_p3_99.py` (4 : modules absents, relecture par période, adresses toujours servies par appel réel, helpers v3) ; listes de modules de `test_real_analysis_product` (module autorisé retiré = contrôle plus strict) et `test_pct_global_p3_37` (fichier supprimé) mises à jour. Reste : `templates/analysis_library_detail.html` n'est plus rendu par aucun code (lu seulement par des tests source) — gardé.
- [x] **P3-100** (passage 221 → DÉCIDÉ passage 222) Bibliothèque `/analysis-library` (+ `/{id}`) : trois enregistrements masqués depuis toujours (premium inclus en 1er par `security.install_security`, dans toute version de FastAPI) — `priority_analysis_routes` (×2), `analysis_product_routes.router.include_router(analysis_library_product_router)` (×2), `rapid_analysis_routes.operational_*` (×2, délégations vers « ultimate »). DÉCISION : garder la page premium (celle que voient les utilisateurs, porte P1-317 « – » au lieu de 0, libellés de couverture en français du passage 175, requête bornée à 24 matchs avec comptes groupés ; « ultimate » recalculait un `analysis_snapshot` par match sans limite ; ses 3 vidéos codées en dur dans le gabarit viennent déjà de `services/club_data` via `video_url`). Les 6 enregistrements masqués sont retirés ; `test_real_analysis_product::test_ultimate_library_precedes_legacy_library` (faux en réalité) remplacé par `test_library_served_by_single_premium_implementation` (résolution réelle + aucun enregistrement « ultimate »/« operational » restant). Aucun changement visible. NÉCESSITÉ DOCUMENTÉE (workflow CI, pas de déploiement) : l'étape « Smoke test V12.2 » de `.github/workflows/v12-ci.yml` vérifiait `'/analysis-library' in paths` sur la liste plate `app.routes`, satisfait UNIQUEMENT par l'enregistrement masqué retiré → remplacé par `served_module(app, 'GET', '/analysis-library') == 'premium_product_routes'` (plus strict). Suite : P3-102.
- [x] **P3-103** (passage 226) Déclencheurs de `live-browser-capture-e2e.yml` : après les fusions de P3-1, `paths` citait 4 fichiers supprimés (V11, V12, V13, V15) et omettait les couches encore servies `capture_turbo_routes.py` (base) et V7 : une modification de V7 (couche vivante : pages, sessions, morceaux, normalisation) ne relançait pas le contrôle de bout en bout. Nécessité documentée pour toucher le workflow : couverture de contrôle perdue ; changement limité à la liste `paths` (aucune étape, aucun secret, aucun déploiement modifié). FAIT : 4 entrées mortes retirées, base + V7 ajoutées. `tests/test_capture_e2e_workflow_paths_p3_103.py` (2 tests, échouent sans le correctif : chaque chemin listé existe, chaque `capture_turbo_routes*.py` est listé).
- [x] **P3-104** (passage 227) Assemblage multi-fichiers en échec : ponctuation doublée sur la page résultat (« … aucune piste vidéo décodable. : importe-les de nouveau ci-dessous. »). FAIT : point final du message retiré puis « . Importe-les de nouveau ci-dessous. » (`analysis_result_clean_v2.html`) ; assertion ajoutée à `tests/test_unreadable_video_failure_p1_344.py`.
- [x] **P3-102** (passage 222) `analysis_library_product_routes.py` n'est plus importé par le code de production (seuls des tests lisent sa source), ni `templates/analysis_library.html` / `analysis_library_ultimate_detail.html` rendus. Les supprimer demande de déplacer les assertions de `test_coach_film_room_match_library_v2::test_embeddable_library_matches_stay_inside_the_site`, `test_real_analysis_product::test_library_template_exposes_real_results_and_embedded_replays` vers la page premium RENDUE (vidéos des éléments semés par `club_data`, par appel réel), et de retirer ces noms des listes de `test_i18n_agreement`, `test_library_percent_french_p3_36`, `test_pct_global_p3_37` (fichiers absents). Critère : modules/gabarits supprimés, mêmes garanties vérifiées sur la page servie. Constat passage 222 : la page premium RENDUE intègre bien pIJu8tQT7-I et bF-Am10VtF4 (depuis `club_data.video_url`), mais PAS TnZjH0VeCsQ : la finale U20 USA–ESP (`WA-U20W-2025-F-USA-ESP`) a pour `video_url` une page worldaquatics.com, et cet identifiant YouTube n'existe que codé en dur dans les gabarits non servis (non vérifié : ne pas le reporter dans `club_data` sans contrôle humain que la vidéo correspond bien à ce match). Décider avant de migrer l'assertion.
  FAIT passage 223 — décision : l'identifiant TnZjH0VeCsQ n'est PAS reporté dans `club_data` (correspondance non vérifiée) ; il disparaît avec les gabarits non servis. Supprimés : `analysis_library_product_routes.py`, `templates/analysis_library.html`, `analysis_library_ultimate_detail.html` et `analysis_library_detail.html` (orphelin, rendu par AUCUNE route, porteur de chiffres tactiques codés en dur non sourcés, ex. « USA convertit 7/12 en supériorité »). Tests migrés vers les pages RENDUES (`/analysis-library`, `/analysis-library/{id}` par appel réel) : replays pIJu8tQT7-I / bF-Am10VtF4 intégrés sur la liste ET la fiche, TnZjH0VeCsQ absent, chaque match de référence semé a sa fiche servie (équipes + score publié), « % tir » français vérifié sur la cellule de la fiche premium. Ajout : la fiche premium relie chaque buteuse à `/intelligence/player?name=` (garantie que `test_v12_1` vérifiait sur le gabarit orphelin, désormais vraie pour l'utilisateur). Retirés (sans objet pour l'utilisateur) : « ARRÊTS SUR IMAGE PÉDAGOGIQUES » / « PLAN DE SÉANCE » / `set review_title=` du gabarit orphelin — contenu pédagogique non sourcé jamais affiché.
- [x] **P3-98** (passage 207) Rapport statistique sans aucune action de joueuse (feuille de totaux seule) : tableau « Statistiques individuelles » à 19 colonnes sans aucune ligne + alerte « Temps de jeu indisponibles ». Remplacé par une phrase (`id="joueusesNonCodees"`, non mesuré, pas zéro) dans `analytics/report.py`. Test dans `tests/test_coverage_box_sheet_p1_348.py`.
- [x] **P3-90** (passage 184, performance) `analytics/advanced.shot_timing` cherchait un tir adverse intermédiaire dans TOUS les événements pour chaque tir (1 million d'évaluations sur un codage de 2 900 lignes) : tirs adverses filtrés une fois. Rapport complet 0,85 → 0,6 s (profil). Test d'équivalence aléatoire (150 codages) contre la formule d'origine dans `tests/test_coding_summary_perf_p2_293.py`. Reste (non fait, 0,09 s) : `_in_possession` balaie tout le codage pour chaque possession.
- [x] **P3-89** (passage 184, performance) `analytics/consistency._excl_covers` rebalayait tout le codage pour chaque couple exclusion × possession « supériorité / infériorité » (O(n³) : 0,26 s sur 0,39 s du résumé d'un codage de 2 900 lignes). Fin de fenêtre calculée une fois par possession (`_poss_end`, `_covered`) : résumé 0,39 → 0,14 s, résultat identique (test d'équivalence aléatoire contre l'ancienne formule, 200 codages, brutalités comprises). Tests dans `tests/test_coding_summary_perf_p2_293.py` (2).
- [x] **P3-88** (passage 183) Code mort : `analysis_match_routes._ensure_workspace_team` (+ `_canonical_catalog_name`, `_find_catalog_meta`, imports `func`, `Player`, `ScoutingPlayer`) n'avait plus aucun appelant depuis le retrait de `universal_create_match` (recherche d'équipe par nom seul, P1-334). Supprimé. `_url_team` / `_analysis_team` gardés : leurs routes `POST /analysis/url/create` sont masquées par `analysis_input_routes_v3`, mais `tests/test_url_reference_mode_v12_2.py` lit le source de `create_real_url_analysis` (ne pas affaiblir ce test). Suite complète verte.
- [x] **P3-87** (passage 181 ; FAIT passage 182 : bloc mobile en fin de `static/simple.css` — tableaux défilants sans min-width propre, grilles `minmax(0,1fr)`, badges `roster-state` repliables ; 5 pages à 390 px dans Chromium, aucun débordement ; `tests/test_mobile_overflow_other_pages_p3_87.py`) Pages hors parcours d'analyse qui débordent horizontalement à 390 px : `/player-intelligence` (415 px), `/national-teams` (768), `/scouting` (414), `/transfer-watch` (719), `/analysis/video-session-elite` (766). Critère : `document.documentElement.scrollWidth` ≤ 392 dans Chromium 390×844 (script : lister les éléments dont `right` > 392 hors parent `overflow-x:auto`), tableaux dans un conteneur défilant.
- [x] **P3-63** (passage 153) Chronologie unifiée de la page résultat : candidats automatiques affichés « confiance LOW » (code brut anglais) → `services/unified_timeline` passe par `confidence_label_fr` (« Confiance faible ») ; encadré des lectures du score : « 0 changements … 0 événements confirmés » → accord (singulier sous 2). `tests/test_timeline_confidence_french_p3_63.py` (2).
- [x] **P3-64** (passage 154, suite de P2-213) Pages d'un match masculin (tactique, résultat, rapport coach, export `report.html`…) : « la gardienne », « les joueuses », « la rentrée de l'exclue ». FAIT : middleware ASGI `services/match_wording_middleware.py` (installé dans `main.py` juste après `install_security`, donc SOUS GZip) : réponses 200 `text/html` de `GET /matches/{id}/…` réécrites par `analytics.wording.masculinize_html` quand la catégorie du match est masculine (`match_stats_routes._default_category` : codage « hommes », sinon équipe « Men ») ; navigation `<aside>` commune au site inchangée ; en cas d'erreur la page part telle quelle. Apostrophe échappée par Jinja (`l&#39;exclue`) gérée (correctif livré avec P2-214). Reste : pages hors `/matches/{id}` (fiches joueuses, tableau de bord) — globales, laissées au féminin. `tests/test_match_pages_wording_men_p3_64.py` (3).
- [x] **P3-65** (passage 154, parcours réel vidéo importée) Codes internes bruts : page du match « vision_peak · screenshot », « · analysis_deep_automatic_focus », statut « rapid_analysis_complete — … », titres « Candidat · Unclassified Action Candidate » ; analyse tactique : badge « power_play » / « penalty_kill » à côté du libellé. FAIT : `services/rating_labels.media_kind_label` / `media_source_label` (+ statuts ajoutés à `RUN_STATUS_LABELS`), globales Jinja de `main.templates` utilisées par `match_detail.html` ; badge de code retiré de `tactics.html` (le libellé français reste) ; `deep_analysis_sequences._label` passe par `event_labels.event_label` / `phase_label`, sans préfixe « Candidat · » redondant quand le libellé dit déjà « à vérifier » (titres des NOUVEAUX extraits ; les extraits déjà créés gardent leur titre stocké). Valeur inconnue = lisible, jamais inventée. `tests/test_media_and_phase_labels_p3_65.py` (4).
- [x] **P3-66** (passage 155, parcours réel d'un match en 2 parties vidéo Q1+Q2, sans simulation) Page du match : notes d'extraits « · Confiance LOW. » (code brut écrit par `analysis_product`), badge « rating-v2 » alors que le moteur est rating-v3 (FAUX), « rating-v3 », « rapid-autonomy-v1 » (page interprétation), « RATING-V3 » (fiche joueuse), « rapid-visual-v1 » (espace d'analyse) ; accords « 0 lectures du tableau de score, 0 moments candidats », « 0 événements confirmés », « 0 vérifiées · 0 candidats », « 0 événements observés ». FAIT : `rating_labels.media_note_label` (traduit aussi les notes DÉJÀ stockées à l'affichage) + écriture en français ; badges → « Notes sur 100 » / retirés ; `accords.nb`/`pl` dans les messages de fin d'analyse rapide/accélérée, la chronologie unifiée, la couverture des preuves (résultat + rapport portable), `ultimate_analytics`. Tests mis à jour sans affaiblissement (libellé attendu remplacé + absence du code brut vérifiée) : `test_flow.py`, `test_agent_import_pipeline.py` l. 378, `test_progress_messages_french_p3_42.py`. `tests/test_raw_codes_and_counts_p3_66.py` (5). Parcours multi-parties : correspondance des parties (Q1 00:00–00:12, Q2 00:12–00:24), doublon identique refusé (400), aucun jeton `snake_case` visible.
- [x] **P2-215** (passage 155) Pages historiques d'un match codé/importé (rapport coach, analyse approfondie, tactique, page du match) : le bandeau P1-308 donnait seulement « N actions codées · score » → il donne maintenant buts / tirs (efficacité) codés par équipe et par situation hors jeu placé, depuis `analytics.app_bridge.coding_summary` (aucun recalcul dupliqué ; inconnu = « ? » : équipe non codée, feuille de buteuses sans tirs manqués → pas d'efficacité). `services/coded_stats_notice.py`, `templates/_coded_stats_notice.html`. `tests/test_coded_notice_indicators_p2_215.py` (2). Reste (P2) : calculer les indicateurs propres de ces pages (notes, phases) depuis le codage.
- [x] **P3-58** (passage 139) Détection des sifflets (`services/audio_whistle`) : seul le `ffmpeg` du PATH était cherché ; sur une installation locale sans ffmpeg système (seulement `imageio-ffmpeg`), aucun sifflet n'était jamais cherché alors que l'assemblage multi-fichiers trouvait ffmpeg → `_ffmpeg_exe()` (PATH puis imageio, comme `video_parts._ffmpeg`). Sans effet en Docker. `tests/test_audio_whistle_ffmpeg_p3_58.py` (2 tests).
- [x] **P3-59** (passage 141) Lien YouTube, réponse Gemini : une « action » qui n'est pas un objet faisait planter `tracking3d/youtube.relativize_seconds` (AttributeError → code « processing ») ; elle est laissée à la validation stricte (« invalid_response », séquence à reprendre) ; un booléen n'est plus pris pour un instant.
- [x] **P3-60** (passage 141) `normalize_youtube_url` : « youtube.com/watch/?v=… » (barre finale) et hôte « youtube.com. » acceptés ; « /watchlater » et faux domaines toujours refusés. `tests/test_youtube_link_p3_59_60.py` (3 tests locaux).
- [x] **P3-52** (passage 108) Section tactique du suivi vidéo (`tracking3d/tactics._observations`, `tactics_viz`) : les
  parts de systèmes défensifs sont des parts d'IMAGES (temps), supériorités comprises, mais étaient dites « % des
  attaques placées adverses » -> « % du temps d'attaque placée adverse analysé, supériorités comprises ». Tableau
  « Présence et activité » : « V. max » expliquée (98e centile des vitesses suivies). Test ajouté dans
  `tests/test_tracking3d_observations_p1_217.py`.
- [x] **P3-51** (passage 108) Rapport consolidé du match local (`match_report.consolidate`, export CSV de
  `local_start_routes`) : deux pistes du même numéro dans une même partie listaient la partie deux fois (« Q1 Q1 Q2 ») ;
  dédoublonné comme `match_chain`. Test `tests/test_match_report_quarts_dedup_p3_51.py`.

- [x] **P3-27** (passage 82) Accords / français des autres pages : intelligence de match (« goal(s) · shot(s) · pass tags »
  → « 2 buts · 1 tir · 3 passes taguées »), formulaire nouvelle analyse (« un fichier vidéo ou plusieurs »), données et
  mesures joueuse (« matchs »), scouting (JS + détail), fusion Tracking 3D / Gemini (contradictions), statut de capture
  (segments), observation tactique « attaquantes extérieures » (seuil ≥ 1,5 donc toujours pluriel). Journaux techniques
  (`calib_check`, `pipeline`) laissés tels quels.
- [x] **P3-26** (passage 82) Accords des gabarits du rapport : événements non confirmés exclus (toutes les mesures),
  joueuses de la feuille de totaux (rapport portable), extraits disponibles / observations OCR / séquences indexées
  (rapport principal), détections retenues / observations écartées (actions vidéo), messages JS de la page de codage
  (« 1 événement importé », « 2 lignes rejetées », lignes à corriger). Gabarits analysés par Jinja, JS vérifié `node --check`.
- [x] **P3-25** (passage 82) Accords du résumé d'import de fichiers de stats (« 2 fichiers, 1 événement retenu, 0 ligne ou
  fichier rejeté, 1 doublon entre fichiers ignoré », recouvrements, « … et N autres »), des messages de recalage
  (instants dans une vidéo retirée, périodes approximées, chrono lu au tableau), des notes de l'export ZIP, du tableau de
  couverture de `performance_routes` (périodes, fenêtres, signaux, tirs, passes, pertes…), de `app_bridge` (partie
  inconnue, lignes de la colonne score) et de la CLI. Test `test_analytics_accords.py` ; assertions adaptées (la
  négative « recouvrement » vérifie désormais les deux formes).
- [x] **P3-24** (passage 82) Accords des messages des parcours import / multi-fichiers / YouTube : « Ajout de 1 partie »,
  « Insertion à … : 3 instants déjà codés … décalés », agrégat « 1 partie YouTube capturée », « 1 candidat automatique à
  vérifier », couverture des familles, lignes sans instant, joueuses de la feuille de totaux, « N actions proposées » /
  « … et N autres » (tactique), séquences hors jeu, résultat URL, parties non mesurées du suivi. Helper
  `services/accords.py` (0 et 1 au singulier). Assertions de tests adaptées à la phrase accordée.
- [x] **P3-23** (passage 81) Accords restants de `report.py` / `box_score.py` : « P2 non codée » / « P2, P3 non codées »
  (déroulé du score, temps de jeu), « Score partiel : période 3 » / « périodes 3, 4 », « Périodes 2, 3, 4 sans événement
  codé » (feuille de totaux), « 1 et 2 buts sans tir », finition « +1.5 but » / « +2.3 buts ». Aussi les templates
  du rapport principal / portable (« partiel : période 3 non codée » / « périodes 3, 4 non codées ») et l'écart tableau /
  codage de `app_bridge` (tests applicatifs adaptés, vérifiés en CI). Reste : `match_stats_routes` (périodes suivantes
  approximées), `performance_routes` (périodes inférées), « joueuse(s) » du rapport portable.
- [x] **P3-22** (passage 81) Accords dans `consistency.py` (premier lot) : fautes « obtenues » codées commises, actions codées
  deux fois (deux formes), actions après la 3e faute, actions pendant l'exclusion — « 1 action peut-être codée », « 2 actions
  … comptées ». Deuxième lot : tirs « but » / possessions terminées par un but, tirs et possessions
  « en supériorité / infériorité » sans exclusion (assertions de tests adaptées au texte accordé, négatives comprises : elles
  cherchent la phrase entière, jamais vides de sens). Troisième lot : actions en prolongation, buts sur penalty avec passeuse, sorties sans
  entrée, entrées en double, entrées ou sorties sans bonnet, actions hors de l'eau, instants vidéo qui reculent, « … et N
  autres points ». Helper `consistency._pl`. Quatrième lot : tous les messages restants (séance de tirs au but, possessions / lignes de faute, buts en
  supériorité par période, jeu placé après exclusion, penalties, passeuse = tireuse, tirs hors possession / situation, temps
  morts, tirs / penalties localisés) — plus aucun « (s) » dans `consistency.py` (test dédié). Reste hors item : `box_score.py`
  (4) et `report.py` (6). `tests/test_analytics_consistency_agreement_p3_22.py`.
- [x] **P3-13** (passage 68) Déroulé du score : « plus grand écart : +0 pour B » → « B jamais en tête »
  (`report.score_flow_html`). `tests/test_analytics_score_flow.py`.
- [x] **P3-11** (passage 66) Messages d'erreur visibles encore en anglais : 400 des modes de capture / analyse par lien
  (`analysis_product_routes`, `analysis_match_routes`, `capture_turbo_routes(_v4/_v5/_v7)`, `url_analysis_routes`,
  `premium_ingest_routes`) et 26 messages des routes historiques de `main.py` (clubs, joueuses, preuves, médias)
  traduits. Aucun test, gabarit ni script ne citait ces textes (vérifié par grep), SAUF « … does not belong … » (joueuse d'une
  autre équipe, action liée d'un autre match) attendu par `test_extended::test_event_rejects_player_from_another_team` :
  laissé en anglais (ne pas modifier le test sans décision humaine). Reste « Login required » (401 jamais
  affiché : redirigé vers la connexion) et « Invalid credentials. » / pages login / register en anglais.
- [x] **P3-10** (passage 66) 404 « Match not found » / « Library match not found » → « Match introuvable. » /
  « Match de la bibliothèque introuvable. » (`player_metrics_routes`, `premium_product_routes`, `analysis_product_routes`,
  `video_session_routes`, bibliothèque). `test_extended.py::test_missing_match_errors_are_in_french`.
- [x] **P3-9** (passage 65) Capture YouTube (partage d'onglet) : erreurs affichées en anglais (« Capture session expired
  or not found. », « Capture too short… », « Capture video is missing… », « The shared-tab capture is not recognized… »)
  traduites dans toute la chaîne v4→v13, `analysis_product_routes`, `services/capture_chunks.py`, avec la marche à suivre.
  `test_capture_errors_shown_to_the_user_are_in_french`. Reste en anglais : routes historiques de `main.py` (clubs,
  joueuses, preuves) et `player_metrics_routes` (« Login required », « Match not found »).
- [x] **P3-8** (passage 65) Messages d'import vidéo en anglais (« Unsupported video format », « Video exceeds … MB »,
  « Uploaded video is empty ») sur un site français : traduits, formats acceptés listés. Lacune notée : .mkv / .avi
  refusés (lecture HTML5 des extraits non garantie — non ajoutés sans test sur vraie vidéo).
  `test_video_upload_refusals_are_in_french`.
- [x] **P2-23** Enchaînement des captures YouTube par partie : `youtube_parts.next_capture_step` → bloc `#nextPartCapture` de
  la page résultat (« Capturer la partie n » si début calé, sinon explication) ; fin de capture d'une partie → redirection
  `/analysis/result#youtubeParts` (`capture_turbo_routes_v16._publish_report_first`).
- [x] **P2-24** Rapport statistique : « Exclusions et penalties » (`report.fouls_table`, `#listeExclusions`, `S['fautes_graves']`) —
  instant, fautive, provoquée par, but adverse dans les 20 s de la même période (calculé du codage), lien vidéo.


- [x] **P2-15** Plusieurs liens YouTube pour un même match : table `match_youtube_parts` (`MatchYoutubeParts`, JSON),
  `services/youtube_parts.py` (pur : parsing, décalages = durées relevées par le lecteur, jamais devinées),
  `POST /matches/{id}/youtube/parts` (formulaire dans `/codage`), `POST /api/matches/{id}/youtube/parts/{n}/duration`
  (envoyé par le lecteur), page de codage qui enchaîne les parties (video_s global ; partie précédente jamais ouverte =
  instant non enregistré), import CSV `partie` recalé sur les décalages YouTube connus.
- [x] **P2-17** Liens « revoir à t » d'un match en plusieurs liens YouTube : `GET /matches/{id}/video/at?t=` redirige
  vers la bonne partie au bon instant (`video_link_prefix`, rapport stats + page résultat) ; bloc `#youtubeParts` sur la
  page résultat (début de chaque partie, ou « non calé »).
- [x] **P2-18** (a + b faits passages 8–9 ; b2 = `services/youtube_parts.aggregate_captures` + `analysis_product._youtube_parts_aggregate` : si la DERNIÈRE analyse du match vient d'une capture de partie, le snapshot agrège la dernière capture de chaque partie — instants décalés, étiquette `partie`, durées/échantillons additionnés, limites « Partie n : … », parties non capturées nommées ; une capture classique plus récente reste prioritaire ; colonne `partie` dans `auto_candidates.csv`) Analyse vidéo automatique d'un match en plusieurs liens YouTube : la capture d'onglet ne traite
  qu'une vidéo ; piste = enchaîner les captures partie par partie avec le décalage connu (`youtube_parts.offsets`).
  Étude passage 6 : `capture_turbo_routes_v16` passe déjà un décalage (`source_start_second` mosaïque /
  `time_offset_seconds` rapide → `services/rapid_match_analysis.run_rapid_analysis`) ; mais chaque capture crée une
  nouvelle `VisionAnalysis` et le rapport lit la plus récente → une 2e capture REMPLACERAIT la 1re. Étapes : (a) page de
  capture `?partie=n` qui charge le lien n et ajoute `offsets[n-1]` au décalage (refus si non calé) ; (b) rapport qui
  agrège les `VisionAnalysis` de toutes les parties (marquées `partie` dans le résumé) au lieu de la dernière seule.
  Passage 7 : (b) touche aussi `AutonomousAnalysis`/candidats (`services/analysis_product.analysis_snapshot` lit le
  dernier de chaque) — gros chantier. En attendant, la page résultat dit honnêtement (`#youtubePartsCapture`) que la
  capture ne couvre qu'une partie à la fois et qu'une nouvelle capture remplace la précédente.
  Plan détaillé (passage 8) — rendu : `capture_turbo_routes.turbo_browser_capture_page` → `browser_capture.html`
  (`const rawVideoUrl = {{ match.video_url|tojson }}`, lien `#openReplay`), enveloppé v14→v15→v16 par remplacements de
  chaînes ; création de session = `v14.turbo_create_session` (Form). Étapes :
  FAIT passage 8 (a, sans lien visible tant que (b) manque) : `capture_turbo_routes_v16._youtube_part_choice/_patch_youtube_part`
  — `?partie=n` charge le lien n, bandeau `#youtubePartCapture`, 404/409 ; la session note `youtube_part`,
  `youtube_part_offset_s`, `youtube_part_url` dans son état (progress.json) au lieu d'une table (a1 inutile).
  FAIT passage 8 (b-partiel) : table `match_capture_parts` (`MatchCapturePart` : session, partie, décalage, ids des
  dernières Vision/AutonomousAnalysis créées APRÈS l'ouverture de la session — ids notés à la création, jamais hérités
  d'une autre partie) remplie après publication et après enrichissement (`_record_part_analyses`) ; page résultat :
  lien « Capturer cette partie » (si début calé) et, par partie, durée lue + candidats recalés sur la chronologie du
  match (`youtube_parts.shift_candidates`, liens `/video/at`), toujours « candidat à vérifier ». Le rapport principal
  montre encore la dernière capture seule (dit sur la page). (a3) fait : 2e capture de partie refusée (409) tant qu’un enrichissement du match tourne (< 2 h). RESTE : (b2).
  (a1) table `MatchCapturePart(match_id, session_id unique, part, offset_s, created_at)` (create_all) ;
  (a2) v16 `turbo_browser_capture_page` lit `?partie=n` : n hors liste → 404, décalage inconnu (`youtube_parts.offsets`)
       → 409 explicite ; remplace `rawVideoUrl` et `#openReplay` par l'URL de la partie ; ajoute
       `f.append('youtube_part',n)` au 1er `FormData` de création de session ;
  (a3) v16 enveloppe `turbo_create_session` (Form `youtube_part`) → enregistre `MatchCapturePart` ; refuse une capture
       si une autre session du match a `enrichment_status=running` (évite l'attribution croisée) ;
  (b1) fin de `_verify_after_publish` : marquer les `VisionAnalysis`/`AutonomousAnalysis` créées depuis la session
       (table de liaison `capture_part_analyses`, pas de champ détourné) ;
  (b2) `analysis_snapshot` : si ≥ 2 parties marquées, dernière analyse de CHAQUE partie, secondes décalées de
       `offset_s` (chronologie globale), durées/échantillons additionnés, limites réunies et étiquetées « partie n » ;
       liens « revoir » via `/matches/{id}/video/at?t=` (P2-17) et non `match.video_url`.
- [x] **P2-20** Durée de période paramétrable : table `match_stat_settings` (`MatchStatSettings`, create_all), sélecteurs
  « Durée d'une période » (8/7/6/5 min) et « prolongation » dans `/codage` (envoyés avec l'enregistrement, 400 si hors
  2–15 min) ; `events.load_events(period_s, overtime_s)` → `t`, `fin_periode_t`, chrono au-delà de la période rejeté ;
  temps de jeu, durées de possession et frise du score (`S['bornes_periodes']`) sur les vraies bornes ; bandeau du
  rapport `/statistiques` ; rapport sans codage : chrono des événements vérifiés borné à la durée choisie. CLI `--duree-periode`.
- [x] **P2-19** Page `/matches/{id}` (main.py) : bloc `#youtubeParts` (parties, début dans la chronologie, lien « ouvrir au
  début » via `/video/at`) quand le match a plusieurs liens YouTube.
- [x] **P2-16** Arrêts par gardienne : colonne facultative `gardienne` (ou goalkeeper/gardien) sur les tirs → tableau
  « Par gardienne » (`report.goalkeepers_table`, `#gardiennes`) ; absente = « non mesuré » (jamais zéro) ; refusée hors tir.
- [x] **P2-22** Import : en-têtes d'autres outils/langues traduits (`app_bridge.HEADER_SYNONYMS/_header_map` : Quarter,
  Clock, Team, Cap/Player, Action/Event, Result/Outcome, Assist, accents « Période/Équipe »…) ; « time »/« temps » refusés
  (temps écoulé ou restant : ambigu) ; une colonne native présente n'est jamais écrasée par un synonyme.
- [x] **P2-21** Export complet (`/analysis/export.zip`) : dossier `07_statistiques/` (rapport statistique complet,
  `evenements_codes.csv` réimportable, `feuille_totaux.csv`, README qui écrit les absences) via
  `match_stats_routes.append_statistics_to_zip` / `build_stats_report` ; avant, un match analysé depuis des fichiers de
  stats exportait un dossier sans aucune de ses données.
- [x] **P3-6** (passage 35) Points clés : passes codées sans passeuse -> « jeu articulé autour de la #? ». La plaque
  tournante n'est citée que si une passeuse est codée (`report.insights`).
- [x] **P3-7** (passage 38) Timeline XML avec un groupe « Note » : le nom du bouton (quand type et équipe viennent de
  groupes) et les libellés sans groupe étaient perdus. Ajoutés à la colonne du groupe Note (`timeline_xml`).
  `test_note_group_keeps_button_name_and_ungrouped_labels`.
- [x] **P3-6** (noté passage 43, FAIT passage 44 : porte `verified_events` ajoutée dans `player_deep_metrics`,
  `build_player_premium_metrics`, `player_match_breakdown`, `team_performance_report` et `_measurement_matrix` ; les notes
  (`build_detailed_evaluation`) et `ultimate_event_report` l'avaient déjà ; restent hors porte des usages non statistiques
  — correspondance événement→joueuse des séquences, signets `main.py:699`. `test_player_surfaces_evidence_gate.py`) Porte de preuve unique : `performance_intelligence.team_performance_report`,
  `performance_routes._measurement_matrix`, `premium_product_routes._deep_workspace_players`, `player_metrics_routes`,
  `video_session_routes` lisent `match.events` sans `event_evidence.verified_events`. Sans effet aujourd'hui (tout `Event`
  créé — saisie manuelle, revue d'URL — est CONFIRMED ; aucune écriture d'une autre confiance trouvée par grep), mais à
  aligner si un import moins sûr crée un jour des `Event`. Critère : grep `match.events` hors porte = 0 dans les calculs.
- [x] **P3-12** (passage 67) Pages connexion / inscription et leurs erreurs en français (« Adresse e-mail ou mot de
  passe incorrect. », « Saisis une adresse e-mail valide. », « au moins 8 caractères », « déjà un compte ») ; lien
  croisé connexion ↔ inscription ; `autocomplete` pour les gestionnaires de mots de passe. Assertions de
  `test_registration_server_validation` traduites (même force) ; `test_login_and_register_pages_are_in_french_p3_12`.
- [x] **P3-15** (passage 71) Point clé « bilan des exclusions » : « chaque exclusion offre 20 s à 6 contre 5 » → « jusqu'à
  20 s » (fin anticipée sur but ou récupération du ballon). `test_exclusion_balance_says_up_to_20s_p3_15`.
- [x] **P3-17** (passage 74) Résumé des issues de tir sous la carte : « 1 contrés », « 4 poteau » → accord singulier /
  pluriel (« 1 contré », « 4 poteaux ») ; « Choix de tir : 1 buts pour 2.2 attendus » → « 1 but » (trouvé par balayage de
  60 rapports synthétiques, aucun plantage). `tests/test_analytics_shot_issue_plural_p3_17.py`.
- [x] **P3-18** (passage 75) Points clés : « zone la plus utilisée : 2-5 m aile (1 tirs) » et « (0 perte(s) sur 1 possessions) »
  → « (1 tir) », « sur 1 possession » (balayage de 120 rapports synthétiques, aucun plantage).
  `tests/test_analytics_single_count_plural_p3_18.py`.
- [x] **P3-19** (passage 76) Rapport : « 0 changement(s) », « 1 temps mort(s), suivi(s) », « 1 exclusion(s) adverse(s),
  suivie(s) », « 1 but(s) non localisé(s) », « 2 penalty(s) », « 1 contre-attaque(s), 1 but(s) », « 1 perte(s) »,
  infobulles « n passe(s) » → accords réels (`report.nb`, 0 et 1 au singulier). Les messages de `consistency.py` gardent
  leurs « (s) » (tolérés). Chaînes attendues de 7 tests mises à jour (mêmes nombres, assertion négative P1-84 conservée).
  `tests/test_analytics_report_plural_p3_19.py`.
- [x] **P3-20** (passage 80) Écarts feuille de totaux / codage (`box_score.compare_with_coding`) : « 1 but(s) », « 2 tir(s) »,
  « 1 buts de l'équipe codé(s) sans joueuse » -> « 1 but », « 2 tirs », « 1 exclusion de l'équipe codée sans joueuse »
  (`box_score._nb`). Assertions de `test_analytics_box_score.py` mises au texte exact ; les assertions négatives
  (« pas d'écart de tirs en supériorité ») couvrent singulier ET pluriel (regex), pour ne pas être affaiblies.
  Reste : `consistency.py` (≈ 37 formes « (s) »).
- [x] **P3-21** (passage 80) Rapport : « (1 but(s), …) » des tirs tardifs, « 2 but(s) … pour 0 possession(s) »,
  « 1 occasion(s) de supériorité », « 1 infériorité(s) … elle(s) compte(nt) comme défendue(s) », « tir(s) sans adversaire »
  accordés via `report.nb`. Restent volontairement « période(s) non codée(s) » (listes de périodes) et la finition signée
  décimale (« +1,5 but(s) »).
- [x] **P2-205** (passage 144, lacune du passage 143) Suivi 3D / logiciel local : `.ogv` / `.ogg` acceptés à l'import du site mais refusés au suivi 3D (`tracking3d_routes.VIDEO_EXT`, repris par `local_start_routes.LOCAL_VIDEO_EXT`). Ajoutés (OpenCV lit le Theora avec le bon nombre d'images, vérifié). `tests/test_tracking3d_ogv_p2_205.py` : tout format direct du site est accepté par le suivi 3D (comparaison des ensembles) + lecture OpenCV d'un .ogv de 20 images.
- [x] **P2-206** (passage 145, trouvé par parcours de bout en bout réel) Chronologies du rapport : valeurs internes affichées — « unclassified_action_candidate », « goal » (chronologie unifiée), « arret », « hors_cadre », « tir », « temps_mort » (chronologie codée et détail de la chronologie unifiée, page de revue des candidats du codage). Ajout de libellés (`analytics/events.TYPE_LABEL`, `ISSUE_LABEL`, `coded_label`) et de champs ADDITIONNELS `type_label` / `issue_label` / `situation_label` (`coding_summary().timeline`) et `action_label` (`services/unified_timeline`) ; les valeurs d'origine restent inchangées (exports, tests existants). Gabarits : `analysis_result_clean_v2.html`, `analysis_report_portable.html`, `match_coding.html`. `tests/test_unified_timeline_labels_p2_206.py` (4).
- [x] **P2-207** (passage 145) Section « Analyse tactique et limites de couverture » du rapport : dictionnaire brut rendu par la macro générique (« tone neutral », « requires tracking for », « Catégorie power_play », « INSUFFICIENT DATA »). Nouveau gabarit `templates/tactical_summary.html` (confiance en français, indicateurs, remarques avec preuve, tableau des phases : séquences, lecture, principes/schémas repliés, « à mesurer par suivi vidéo », limites). Quand un codage existe, note explicite : la lecture tactique repose sur les événements vérifiés de la vidéo et ne recompte pas le codage, dont l'analyse par situation est dans le rapport statistique (lien). `tests/test_tactical_summary_p2_207.py` (4).
- [x] **P2-208** (passage 145, lacune) La lecture tactique (`services/tactical_engine.analyze_match_tactics`) n'utilise que les événements vérifiés (VideoEvent) : un match analysé uniquement par fichier de stats/codage obtient « Données insuffisantes » alors que le codage contient situations et issues. Piste : construire des séquences de phase depuis les lignes codées (`situation` superiorite/inferiorite/contre_attaque) via `analytics`, étiquetées « codé », sans fusion avec les événements vérifiés. Critère : codage avec 3 tirs en supériorité → phase Supériorité avec 3 séquences « codées ». — **FAIT passage 146** : `coding_summary` renvoie `situations` (buts / tirs / possessions codés par situation et par équipe, mêmes règles d'inconnu que le score : équipe non codée → « non codée », feuille de buteuses → tirs « ? ») et `situations_coded` ; `tactical_summary.html` affiche « Lecture du codage par situation » (hors vidéo, jamais fusionné avec les événements vérifiés), avec alerte si la colonne situation n'est jamais codée. Choix : pas de séquences fabriquées dans `analyze_match_tactics` (pas d'accès base, et une séquence de 35 s n'a pas de sens pour des lignes codées sans possession) — tableau par situation à la place. `tests/test_tactical_coded_situations_p2_208.py` (6, dont parcours réel lien YouTube + import CSV → page résultat).
- [x] **P1-297** (passage 146, parcours réel) Points clés du rapport statistique : « Granville perd le ballon sur 100 % de ses possessions codées (1 perte sur 1 possession) » alors que l'unique possession codée finit par un BUT (perte codée plus tard, hors possession). Le garde-fou ne comparait les pertes qu'au nombre total de possessions. FAIT : `analytics/events.py` — pertes comparées aux possessions pouvant finir par une perte (issue « perte » ou vide) ; au-delà, `pct_pertes` = None et `pertes_possessions_incoherent` = (pertes, possessions possibles) ; `report.insights` explique l'écart (« possessions incomplètement codées, % de pertes non mesuré »). `tests/test_analytics_loss_ratio_p1_297.py` (3).
- [x] **P1-298** (passage 146, parcours réel) Possessions codées pour une seule équipe : l'autre affichait « 0 » possession (comparatif « Possessions 1 – 0 », colonne Possessions par période, tuile, tableau d'issues vide). Une équipe qui a tiré a forcément eu le ballon. FAIT : `S['possessions_inconnues']` (`analytics/events.py`, même logique que P1-280 pour les fautes) ; `report.build` affiche « – » / « – (non codées) » et « Aucune possession codée pour cette équipe (non mesuré, pas zéro) » ; pertes de cette équipe aussi « – » si elle n'a aucune ligne « perte » (`S['pertes_inconnues']`, comparatif + colonne par période). `tests/test_analytics_possessions_one_team_p1_298.py` (4).
- [x] **P1-299** (passage 147, parcours réel, codages variés) Passes codées pour une seule équipe : les joueuses de l'autre affichaient « 0 » passe et « 0 » reçue (tableau individuel + `joueuses.csv`) alors que le bloc « Passes et réseau » disait « Aucune passe codée ». FAIT : `S['passes_inconnues']` (`analytics/events.py`) ; `player_stat_measured` renvoie non mesuré pour `('passe',)` (données et reçues) de cette équipe → « – ». Exploré sans changement (0 plausible, décision P1-103 maintenue) : interceptions / contres / penalties / sprints codés d'un seul côté, temps de jeu d'une seule équipe (B « – »), temps morts. `tests/test_analytics_passes_one_team_p1_299.py` (4).
- [x] **P1-300** (passage 147, parcours réel) Duels / relances de la gardienne codés pour une seule équipe : l'autre affichait « Duels gagnés 0/0 (–) », « Relances 0/0 (–) », « Duels + » = 0 par joueuse, et une somme « Actions défensives » présentée comme complète. Un duel est disputé à deux ; chaque gardienne relance. FAIT : `S['inconnus_un_cote']` = {passe, duel, relance} (`analytics/events.py`, `passes_inconnues` conservé) ; `player_stat_measured` généralisé ; `report.build` (`side_nc`, `defense_sum(value, team)` → « hors …, duels : non codés »). `tests/test_analytics_duels_relances_one_team_p1_300.py` (3). Changement de comportement assumé : 2 assertions existantes encodaient l'ancien « 0/0 » de l'équipe sans duel codé (`test_analytics_defense_not_coded::test_coded_duels_keep_their_values` → « – » ; `test_analytics_self_assist::test_defensive_actions_sum_is_plain…` → duel ajouté pour B afin de garder l'intention « toutes les parties codées »).
- [x] **P1-301** (passage 147, parcours réel) Codage d'une seule équipe où l'adversaire n'apparaît que par ses fautes commises (exclusions / penalties obtenus par l'équipe codée, fautes) ou ses temps morts : l'adversaire était compté « codé » (P1-245 exigeait zéro ligne) → score « 4 – 0 », « 0 tir », « Équipe B jamais en tête », temps en tête. FAIT : `events.OPPONENT_LOGGED_TYPES` ; `S['equipes_non_codees']` ignore ces lignes ; `S['equipes_non_codees_fautes']` → bandeau « seules les fautes / temps morts de Nice le sont » ; même règle dans `app_bridge` (résumé de la page résultat `coding_summary` et contrôle du tableau d'affichage, drapeau `_jeu`). Limite assumée : la colonne défense de cette équipe reste entièrement « – » (fautes codées masquées, comme P1-245) — piste P2 : réafficher ses exclusions commises. `tests/test_analytics_one_team_fouls_only_p1_301.py` (4).
- [x] **P2-209** (passage 146, décision) Possession terminée par « fin_30s » (temps de possession écoulé) non comptée comme perte de balle (`analytics/events.py`, `losses`) alors que les feuilles World Aquatics la classent en « turnover ». Ne pas changer sans vérifier la définition retenue par le staff (impact sur % de pertes, transitions, P1-297). Critère : décision documentée ; si adoptée, `fin_30s` compté dans les pertes (max par période, jamais la somme) avec test. — **DÉCIDÉ passage 148 : NON ADOPTÉE telle quelle.** Une « perte de balle » reste un ballon perdu en jeu (ligne `perte` et/ou issue de possession `perte`, max par période) : y ajouter la 30 s changerait silencieusement % de pertes, transitions et garde-fous P1-297, et un staff qui code aussi une ligne `perte` sur la 30 s la compterait deux fois. À la place : `fins_30s` par équipe (`analytics/events.py`), ligne « Fins des 30 s (hors pertes) » dans le comparatif dès qu'une 30 s est codée (« – » si possessions de l'équipe non codées, P1-298), phrase des points clés « … hors N fins des 30 s comptées à part ». Un total « pertes + 30 s » façon feuille World Aquatics reste lisible par addition des deux lignes. `tests/test_analytics_shot_clock_p2_209.py` (4).
- [x] **P1-302** (passage 148) Exports CSV (`equipes.csv`, `periodes.csv`, ZIP) : P1-298 n'était appliqué qu'au rapport HTML — possessions codées pour une seule équipe → l'autre exportait « Possessions 0 », « Pertes de balle 0 », possessions / pertes 0 par période (alors que le rapport affiche « – »). FAIT : `analytics/stats_export._misses_unknown` (clés `POSSESSION_KEYS` + `pertes` si `pertes_inconnues`) → cellule vide ; ligne « Fins des 30 s (hors pertes) » ajoutée à `equipes.csv` (P2-209). `tests/test_stats_export_possessions_one_team_p1_302.py` (4).
- [x] **P1-303** (passage 148, symétrique de P2-210) Codage d'une seule équipe dont l'adversaire n'a que ses fautes codées (P1-301) : « Exclusions commises 1 » chez l'adversaire mais « Exclusions obtenues – » chez l'équipe codée (comparatif, tableau par période, `equipes.csv`, `periodes.csv`) — c'est la même donnée, codée. FAIT : `report.build` (`excl_obtained_known`) et `stats_export._depends_on_uncoded`. Adversaire sans AUCUNE ligne : inchangé (« – »). `tests/test_analytics_excl_obtained_one_team_p1_303.py` (2).
- [x] **P2-211** (passage 148, lacune de P1-303) Même cas : « Supériorités (occasions) » / « Supériorité % » de l'équipe codée restent « – » alors que les occasions = exclusions adverses codées et que ses buts en supériorité sont codés (situation). Vérifier `sup_occasions` / `sup_buts` sur ce codage avant de réafficher (règle P1-245 : ne pas réactiver ce qui dépend de tirs adverses). FAIT passage 148 : valeurs vérifiées justes (1 exclusion adverse codée + 1 but codé « superiorite » → 1/1, 100 %) ; `report.snc/sup_cell(sup_team=…)` (comparatif « Supériorité % », tuile supériorité, colonne « Sup. » par période) et `stats_export.OWN_SUP_KEYS`. Infériorité / buts encaissés en infériorité (buts adverses) restent « – ». Test `test_p2_211_coded_team_superiority_shown`.
- [x] **P1-304** (passage 148) Couverture des 12 familles (`analytics/advanced.coverage`) en retard sur P1-298…P1-301 : adversaire présent seulement par ses fautes / temps morts = compté codé (« Possessions ● Mesuré », « Fautes ● Mesuré » au-dessus de colonnes « – ») ; possessions / passes / duels / relances codés pour une seule équipe = « Mesuré » alors que l'autre affiche « – ». FAIT : `uncoded` avec `OPPONENT_LOGGED_TYPES` (même règle que `S['equipes_non_codees']`), `one_side` par type → « Partiel » + « codés pour une seule équipe (l'autre : non mesuré) ». Changement de comportement assumé : 3 tests existants encodaient « Mesuré » avec un type codé d'un seul côté — `test_match_stats::test_passes_duels_relances_and_coverage` (passes de A seulement → « Partiel », « Mesuré » vérifié une fois une passe de B ajoutée), `test_analytics_coverage_partial_p1_250::test_full_shots_unchanged` et `test_analytics_penalty_measured::…p1_170` (ligne de l'autre équipe ajoutée pour garder l'intention « toutes composantes codées »). `tests/test_analytics_coverage_one_side_p1_304.py` (3).
- [x] **P2-212** (passage 148) Points clés : « Équipe A perd le ballon sur 0 % de ses possessions codées (0 perte sur 2 possessions) » à côté de « Pertes de balle 1 » au comparatif — la perte est codée dans une période sans possession codée (périmètre du %, P1-176). FAIT : la phrase ajoute « ; 1 autre perte codée dans des périodes sans possession codée, hors de ce % ». Test `test_p2_212_losses_outside_possession_periods_explained` (`tests/test_analytics_shot_clock_p2_209.py`). Assertion existante `test_analytics_per_period_max::test_ratios_per_possession…` complétée (phrase plus longue, contrôle renforcé).
- [x] **P1-305** (passage 148) Pertes codées pour une seule équipe (lignes « perte » + possessions de A seulement) : joueuses de B à « 0 » perte (tableau individuel, `joueuses.csv`) alors que la perte d'équipe de B est « – » (P1-298). FAIT : `events.player_stat_measured` → non mesuré pour `('perte',)` si l'équipe est dans `pertes_inconnues`. Si B a des possessions codées : inchangé (0). `tests/test_analytics_player_losses_unknown_p1_305.py` (2).
- [x] **P1-306** (passage 149, lacune du passage 148) Lignes « perte » codées pour une seule équipe SANS aucune possession codée de l'autre : l'autre affichait « Pertes de balle 2 – 0 » (comparatif), 0 perte par période, `equipes.csv` « 0 » (fichier d'une seule équipe : ses ballons perdus ne sont simplement pas codés). FAIT : `analytics/events.py` — `S['pertes_inconnues']` = équipe sans ligne « possession » ni « perte » alors que l'autre en a (même règle que les fautes ordinaires P1-280 ; équipe à possessions codées : pertes mesurées par leurs issues, 0 possible, inchangé) ; `report.build` met « – » sur la ligne « Pertes de balle » hors du cas P1-298. Exports, colonne par période et tableau individuel suivent via `pertes_inconnues` (P1-302 / P1-305) ; couverture déjà « Partiel » (P1-85). `tests/test_analytics_losses_one_team_p1_306.py` (5, 2 échouent sans le correctif).
- [x] **P1-307** (passage 150, multi-fichiers) Parties vidéo nommées par des ordinaux en toutes lettres (« Première période.mp4 », « Deuxième période.mp4 », « first / second / third / fourth quarter ») : le tri naturel (P2-204) les rangeait par ordre alphabétique → « Deuxième, Première, Quatrième, Troisième » et « first, fourth, second, third » : vidéo assemblée dans le désordre, périodes et instants faux. FAIT : `services/natural_order.natural_key` (accents retirés, ordinaux 1–10 FR/EN en mot entier lus comme leur numéro ; sert aussi au suivi 3D et au logiciel local) ; import CSV : `app_bridge._period_label` lit « Deuxième période », « second quarter », « Troisième » (1–4 seulement, « Première mi-temps » toujours rejeté) → `period_from_name` donne la période d'un fichier « Première période.csv » sans colonne periode (avant : lignes rejetées). `tests/test_natural_order_ordinals_p1_307.py` (4, échouent sans le correctif).
- [x] **P2-210** (passage 147) Équipe considérée « non codée » (P1-245 / P1-301) alors que ses fautes commises sont codées : défense (« Exclusions commises », « Penalties concédés »), `equipes.csv` et tableau des fautes de l'équipe en « – ». Réafficher ces seules lignes (elles sont mesurées) sans réactiver score, supériorités ni arrêts. Critère : test sur le codage de P1-301 → « Exclusions commises » de B = 1. FAIT (passage 147) : `report.build` (`fouls_kept`) et `stats_export._depends_on_uncoded` ; test `test_p2_210_fouls_committed_still_shown`.
- [x] **P3-101** (passage 222) Tests d'ordre de routes qui lisaient `app.routes` (ne voient pas les `_IncludedRouter` de FastAPI ≥ 0.16x, essayés pourtant à leur place) → aide `tests/route_resolution.py` (`served_route` / `served_module` : rejoue la résolution Starlette dans `app.router.routes`, en descendant dans `original_router`), validée contre de vrais appels (`tests/test_route_resolution_p3_101.py` : enveloppe ASGI qui lit `scope["endpoint"]`, 6 adresses, + mini-application où un routeur inclus masque une route directe ajoutée après). Réécrits par résolution réelle : `test_real_analysis_product` (×2), `test_clean_analysis_report_v6::test_clean_report_route_has_priority`, et les tests de présence `test_url_analysis_parity`, `test_tactical_study_pack_v125`, `test_v12`, `test_v12_2_performance` (adresse réellement servie, méthode juste). **À utiliser pour tout nouveau test « telle route sert telle adresse ».**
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
- [x] **P3-62** (passage 152) Lien YouTube « time_continue=45 » (bouton « Regarder sur YouTube » d'un lecteur intégré) :
  `services/video.timestamped_video_url` le traitait déjà comme un instant, mais `analysis_product_routes._source_start_second`
  le lisait 0 (départ de portée manuelle / lecteur incohérents) → clé `time_continue` lue après `t` / `start`.
  `tests/test_youtube_time_continue_p3_62.py` (2 tests, le premier échoue sans le correctif).
- [x] **P3-61** (passage 151) Liens YouTube : `music.youtube.com/watch?v=…` déjà enregistré (avant la normalisation P2-56, ou
  appelé sans elle) traité en lien générique (pas de lecteur au codage, pas d'identifiant) → hôte accepté par
  `services/video.youtube_embed` / `timestamped_video_url` ; instant de départ « t=1:02:03 » / « t=12:34 » copié à la main
  lu 0 et « t=inf » lu comme un départ infini → `analysis_product_routes._parse_time_token` (chrono h:mm:ss, valeur non
  finie = 0). `tests/test_youtube_music_and_clock_start_p3_61.py` (3 tests, 2 échouent sans le correctif).
- [x] **P3-57** (passage 138) Insertion d'une partie vidéo oubliée : les instants `video_s` du codage décalés étaient réécrits avec `:g` (6 chiffres significatifs : 12345,678 + 487,2 → « 12832.9 », jusqu'à ~50 ms perdues sur une longue vidéo, plus d'une image) → millième de seconde comme les événements (`services/video_parts.shift_video_seconds`). Test `test_shifted_video_seconds_keep_millisecond_precision` (échoue sans le correctif).
- [x] **P3-55** (passage 135) Feuille de totaux importée : temps de jeu « 24:35 » affiché « 24.58 » (minutes décimales, point anglais) dans le tableau « Feuille de match importée » → `box_score.fmt_minutes` (« 24:35 », « 12.5 » → « 12:30 », en-tête « Min (min:s) », total d'équipe idem, vide = « – ») ; message des minutes impossibles fractionnaires en min:s. Valeurs stockées et contrôles inchangés. `tests/test_analytics_box_minutes_p3_55.py` (3 tests, échouent sans le correctif).
- [x] **P3-56** (passage 136) Import Excel : attribut de style malformé (`s="x"`, `s="1.5"`, `numFmtId="abc"`, générateurs tiers) faisait refuser tout le classeur avec le message Python anglais « invalid literal for int() » → `xlsx_import._int_attr` : style illisible = pas de format heure, case lue telle quelle. `tests/test_analytics_xlsx_bad_style_p3_56.py` (2, échouent sans le correctif).
- [x] **P3-54** (passage 129) Tableau « Exclusions et penalties » : la légende disait seulement « les buts sur penalty sont exclus », contredite par le « oui » d'une ligne penalty concédé suivie du penalty converti (comportement voulu, P1-136) ; légende complétée (« pour un penalty concédé, tout but adverse de la fenêtre compte »). `tests/test_analytics_penalty_row_legend_p3_54.py`.
- [x] **P3-53** (passage 127) Import de fichiers de stats : rejets identiques d'un même fichier (ex. « Home » sans « Notre équipe » sur chaque ligne) regroupés à l'affichage — « m.csv, 12 lignes (2, 3, 4, 5…) : motif » — par `app_bridge.group_rejections` (≥ 3 occurrences ; compte « lignes rejetées » = `len(errors)` inchangé) ; troncature d'affichage 160 → 260 caractères (le motif Home/Away perdait « — jamais deviné »). `match_stats_routes.coding_import`. `tests/test_analytics_group_rejections_p3_53.py` (2 tests).
- [x] **P3-50** (passage 104) `templates/vision.html` : `{% set video_types %}` inutilisé depuis P3-46 (global
  `video_type_label()`) retiré (lacune du passage 103). Gabarit vérifié par `jinja2.Environment.parse`.
- [x] **P3-49** (passage 103) Limites en français aussi sur la page « analyse automatique » (`main.autonomy_page`, `autonomy.html`) et l'espace d'analyse (`rapid_analysis_routes`, `auto_limitations`) via `limitations_fr`. Test `test_secondary_pages_translate_limitations`.
- [x] **P3-48** (passage 103) Espace d'analyse `/match-analysis/{id}` (`rapid_analysis_routes.py`, `match_analysis_workspace.html`) : confiance des périodes observées et des évaluations brutes (« MODERATE », « PRELIMINARY ») → `confidence_label_fr` ; `install_rating_labels` ajouté à l'environnement de la route. Test `test_workspace_confidence_french`.
- [x] **P3-47** (passage 103) Rapport portable (`/analysis/report.html`) : instants des actions confirmées et des candidats bruts (« 432.5 s »), confiance brute « (0.425) », parties « %.1f » → `dec()` (« 432,5 s », « (0,43) ») ; fiche match : confiance d'action brute « CONFIRMED » / « AUTOMATIC » → `confidence_label_fr` (« Confirmé », nouveau libellé « Automatique, à vérifier »). Test `test_portable_candidates_and_event_confidence_french`.
- [x] **P3-46** (passage 103) Type de vidéo et confiance de la vision affichés en anglais : fiche match (« Partial Or Full Match Candidate · confiance MODERATE »), références (`benchmarks.html`), rapport principal (« confiance LOW »). Global `video_type_label()` (`services/rating_labels.VIDEO_TYPE_LABELS`, repris du laboratoire vision) + `confidence_label_fr()` (« Confiance modérée »). `tests/test_video_type_label_p3_46.py` (2 tests).
- [x] **P3-45** (passage 103) Rapport portable : « sur 2712.48 secondes » (durée Vision brute) → « 2712,5 » ; actions vidéo : « 41.7 % de durée traitée » → « 41,7 % ». Test `test_portable_duration_and_coverage_french` (`tests/test_dec_global_p3_40.py`).
- [x] **P3-44** (passage 103) Tableau « Toutes les statistiques du match » du rapport principal / portable / export et page mesures joueuse (macro `templates/measurement_tables.html`) : les décimaux s'affichaient bruts (« 0.30000000000000004 », moyennes « 12.346 ») → arrondi à 3 décimales, virgule, entier si rond (« 40 ») ; entiers, Oui/Non, « non mesuré » et textes inchangés ; format inline (gabarit rendu sans globals). Le CSV `statistiques.csv` garde le point (machine). `tests/test_measurement_table_decimals_p3_44.py` (3 tests, 2 échouent sans le correctif ; listes de décimaux comprises).
- [x] **P3-43** (passage 103) Limites des analyses automatiques (« Limites : » du rapport principal, rapport portable, ancien rapport) enregistrées en anglais par les moteurs historiques : traduites à l'affichage par `services/limitation_labels.limitations_fr` (18 limites connues, texte inconnu inchangé, doublons après traduction retirés) dans `analysis_product._vision_payload/_automatic_payload` — couvre aussi les analyses déjà enregistrées. `tests/test_limitations_french_p3_43.py` (4 tests : toute limite anglaise littérale des moteurs a sa traduction, les traductions gardent « candidat » / « non mesuré »).
- [x] **P3-42** (passage 103) Messages de progression des moteurs d'analyse en anglais (« Fast sparse scan started », « Visual sparse scan complete: … 12.3 source min », « Turbo analysis complete », « Focused OCR complete », « Fast finalization from … », « Live-frame visual pass complete », « Targeted OCR verification complete ») → français, minutes à la virgule, « moments candidats à vérifier » (`services/rapid_match_analysis.py`, `mosaic_match_analysis.py`, `live_frame_match_analysis.py`). `tests/test_progress_messages_french_p3_42.py` (2 tests, échouent sans le correctif).
- [x] **P3-41** (passage 103) Résumés de candidats du rapport principal : « Dense vision refinement: focus=12.5s from 3 sampled frames inside the OCR bracket. » (anglais, point) → « Instant affiné par la vision : 12,5 s (3 images échantillonnées entre les deux lectures du score), à vérifier. » (`services/complete_analysis_runner._refine_score_change_focus`, ancien suffixe retiré à la relance, jamais doublé) ; séquences visuelles `deep_analysis_sequences` : « action 0,80, activité… », « estimée sur 6,5 s ». `tests/test_candidate_summary_french_p3_41.py` (3 tests, échouent sans le correctif ; vérifiés localement avec bouchons sqlalchemy/models).
- [x] **P3-40** (passage 103) Global Jinja `dec(value, decimals=1)` (`services/rating_labels`) : décimales visibles à la française, moitié vers le haut, « — » si absent. Appliqué au rapport principal (`analysis_video_actions.html` « 12,5 s sur 30,3 s », `analysis_scoreboard_evidence.html`, périodes / séquences / confiance / durée vision de `analysis_result_clean_v2.html`), à `vision.html`, et à l'export HTML (`services/analysis_product._html_report` : environnement Jinja équipé de `install_rating_labels`, lectures du score). Les instants des liens `#t=` gardent le point (format d'URL). Les fragments `analysis_scoreboard_evidence.html` / `analysis_video_actions.html` sont aussi rendus par des environnements Jinja nus (test `test_analysis_measurement_recovery`) : format inline `('%.1f'|format(x))|replace('.', ',')` au lieu de `dec()` (1ʳᵉ CI rouge « 'dec' is undefined », corrigée). `tests/test_dec_global_p3_40.py` (5 tests, échouent sans le correctif).
- [x] **P3-39** (passage 102) `pct()` aussi dans `analysis_result.html` (ancien rapport, masqué mais rendu par `analysis_product_routes`), `analysis_library_ultimate_detail.html`, et motif « {{x if x is not none else '—'}}{% if x is not none %}%{% endif %} » → `pct(x)` (lien URL, session vidéo, bibliothèques premium). Restent volontairement : largeurs CSS `width:{{x}}%`, barres de progression entières (`job.progress`), `local_match_report.html` (déjà « 62 % » avec espace). Test : `test_conditional_percent_suffix_replaced`.
- [x] **P3-38** (passage 102) `pct()` étendu à `url_analysis.html` (parcours lien), `scouting_detail.html`, `match_simulation.html`, `player_intelligence(_detail).html`, `unified_player_profile.html`, `prospect_detail.html`, `video_session_elite.html` ; `(x*100)|round|int}}%` (arrondi au pair) → `pct(x * 100, 0)` (moitié vers le haut). `install_rating_labels` ajouté aux environnements de `url_analysis_routes.py` et `evidence_coverage_routes.py`.
- [x] **P3-37** (passage 102) Global Jinja `pct(value, decimals=None)` dans `services/rating_labels.install_rating_labels` : « 13 % », « 33,3 % », « — » si absent/NaN (plus « —% » ni « 33.3% »), moitié vers le haut. Appliqué à `analysis_library.html`, `_analysis_scoring_patterns.html`, `premium_analysis_library(_detail).html`, `premium_national_teams.html` ; `install_rating_labels` ajouté aux environnements de `analysis_library_product_routes.py`, `analysis_library_routes_v2.py`, `premium_product_routes.py`. `tests/test_pct_global_p3_37.py` (formats, installation, gabarits sans `}}%` hors largeurs CSS, environnements des routes).
- [x] **P3-36** (passage 101) Bibliothèque de matchs (`analysis_library_detail.html`, `analysis_library_ultimate_detail.html`, colonne « % tir ») et page vision (signaux de scène) : « 33.3% » à point et sans espace → « 33,3 % » comme le rapport (P3-34). Format inline `'%.1f'|format(...)|replace('.', ',')` (gabarits rendus par plusieurs environnements Jinja, sans filtre commun). `tests/test_library_percent_french_p3_36.py` (2 tests, échouent sans le correctif).
- [x] **P3-35** (passage 101) Pages secondaires : pourcentages entiers arrondis au pair par `round()` (profil joueuse : « 62 % » pour 5/8 tirs du même côté ; scouting : efficacité 1/8 = « 12 % », couverture ; analyse publique : couverture). Nouveau module pur `analytics/rounding.half_up` (moitié vers le haut, comme P2-192) utilisé par `report.r0`, `services/advanced_metrics` (préférences de tir), `services/scouting_player_resources` (côté, efficacité, couverture), `services/premium_public_analysis` (couverture). Les pourcentages à 1 décimale et les indices de confiance flottants (templates `|round|int`) restent inchangés : sans effet sur des cas réels. `tests/test_percent_rounding_pages_p3_35.py` (3 tests, 2 échouent sans le correctif).
- [x] **P3-34** (passage 100) Rapport statistique en français mais nombres décimaux à point (« distance moyenne 6.3 m »,
  « +0.3 but », « 7.7 attendus », minutes « 32.0 », bloc / vitesses / 3D du tir). `analytics/report.dec` écrit la virgule ;
  `f1`, `signed1` (« ±0,0 ») et les formats décimaux visibles passent par lui (coordonnées SVG et `data-v` de tri inchangés).
  Test `test_analytics_signed_zero_p3_16.py` : attentes mises à la virgule, mêmes cas et même exigence (pas d'affaiblissement) ;
  `tests/test_analytics_percent_rounding.py` +1.
- [x] **P3-33** (passage 97) Import inutilisé `event_metric_summary` retiré de `main.py` (lacune du passage 95). La
  fonction reste dans `services/advanced_metrics.py` : elle est couverte par `tests/test_v10.py` (pas de code mort strict).
- [x] **P3-32** (passage 94) Titres des médias générés par l'analyse (`services/analysis_product._title` : extraits,
  images, signets YouTube, candidats) en anglais pseudo-capitalisé (« Shot Blocked », « Candidat · Goal Candidate »).
  Désormais `event_label` (« Tir bloqué », « But candidat (à vérifier) », sans préfixe redondant). Les médias déjà
  créés gardent leur ancien titre. Test `tests/test_media_titles_french.py`.
- [x] **P3-31** (passage 91) Gabarit mort `templates/national_teams.html` supprimé (sa route `main.national_teams_page`
  avait été retirée en P3-2 ; `/national-teams` = `premium_national_teams.html`). Garde-fou
  `tests/test_templates_referenced.py` : tout gabarit de `templates/` doit être nommé par du code, un autre gabarit, un
  script ou un workflow (échoue si le fichier supprimé est restauré).
- [x] **P3-5** (FAIT passage 30 : `analysis_product.cached_snapshot` — un instantané par session SQLAlchemy, ignoré si la
  session a des changements non écrits, vidé sur flush/commit/rollback ; utilisé par les 4 lecteurs de `match_stats_routes`,
  lecture seule. `test_stats_report_computes_the_analysis_snapshot_once_per_request`, `test_snapshot_cache_is_dropped_after_a_write`)
  Performance : `/statistiques` calcule jusqu'à 4 fois `analysis_snapshot` par requête (`_detected_period_bounds`,
  `_scoreboard_readings`, `_scoreboard_check_html`, `_clock_check_html`), chacun refaisant rapport, tactique et actions.
  Piste : cache par session (`db.info`) vidé sur flush/commit/rollback et ignoré si `db.new/dirty/deleted` ; prudence :
  le snapshot contient des valeurs non JSON (export en `default=str`) et des appelants le modifient → copier ou ne
  passer que les lectures nécessaires. Non fait passage 29 (intégration non testable localement).
- [x] **P3-3** FAIT passage 26 : `main.create_match`, `main.save_video_upload` et `analysis_match_routes.universal_create_match`
  (POST /matches masqués par `premium_create_match`, upload sans le contrôle premium) retirés ;
  `test_masked_historic_post_matches_handlers_are_removed` (absence + POST /matches .txt = 400 par l'import premium). Historique :
  (passage 5 : délégation jugée risquée — `UPLOAD_DIR`/`MAX_UPLOAD_*` propres à chaque module et
  potentiellement patchés par les tests ; `analysis_match_routes.py:304` appelle aussi `core.save_video_upload`) Uploads : `main.save_video_upload` et `analysis_input_routes_v2._save_upload` (routes masquées)
  → déléguer à `premium_ingest_routes._save_upload` ou supprimer avec leurs routes.
- [x] **P3-4** Enregistrement masqué `POST /matches` → `analysis_input_routes_v2.create_flexible_uploaded_match` retiré de
  `priority_analysis_routes`. Élucidé passage 18 (dump des routes en CI, processus neuf) : avec la version récente de
  FastAPI, chaque `include_router` devient UNE entrée `fastapi.routing._IncludedRouter` (path None) dans
  `app.router.routes` ; celles de `install_security` (indices 0–11) précèdent les routes ajoutées par
  `install_extensions` (15+) puis celles de `main.py` (70+). La carte du code est donc juste (premium gagne), mais
  **une introspection `r.path == …` ne voit pas les routes des routeurs inclus** : tester par le comportement.
  `main.create_match` et `analysis_match_routes.universal_create_match` restent masquées (P3-2/P3-3).
- [x] **P3-5** Points clés : « plus longue série : 1 buts consécutifs » → « jamais deux buts de suite sans réponse
  adverse » quand la meilleure série vaut 1 (`report._serie`, `test_analytics_insights.py`).
- [x] **P3-2** `main.py` (1239 lignes) : routes historiques masquées à retirer progressivement (FAIT passage 26 : plus aucune
  route de main.py masquée par un chemin identique, paramètres normalisés ; les routes restantes sont servies).
  Passage 26 : retirées les 7 pages de main.py masquées par une route identique (même méthode + chemin) d'un routeur inclus
  par `install_security`/`install_extensions` (toujours enregistrées AVANT les `@app` de main.py, aucun réordonnancement) :
  GET /matches/new, POST /matches/{id}/analysis/start, GET /competitions, /scouting/{id}, /national-teams,
  /analysis-library, /analysis-library/{id} (+ POST /matches en P3-3). `test_masked_historic_main_pages_removed_and_still_served`.
  Méthode (rapide) : pour chaque `@app.<m>("<chemin>")` de main.py, `grep -rlF '@router.<m>("<chemin>"'` hors main/tests,
  puis vérifier que le module est inclus sans condition. GET / reste (local_start_routes n'est inclus qu'en mode local).

- [x] **P2-179** (passage 89) Dossier entraîneur `/coach-intelligence/{id}` entièrement en anglais côté serveur
  (« COACH DOSSIER », « Evidence status », « What is actually supported », dimensions « Tactical identity »…, statut brut
  « historical confirmed ») → français ; statuts / niveaux de source via `evidence_label` (3 statuts ajoutés), compteurs
  accordés. Badges de `knowledge.html` (« Create the catch », « Special teams », « Game IQ ») traduits.
  `test_coach_dossier_page_in_french` (rendu Jinja réel du gabarit).
- [x] **P3-30** (passage 90) Surtitres et pages rendus en anglais côté serveur : « COACH INTELLIGENCE » + en-tête de
  l'annuaire des entraîneurs, page invité (`guest.html` + message de `main.py`), page des matchs de référence
  (`benchmarks.html` : titre, indicateurs, sections, accord « N match(s) de référence »), surtitres de
  `match_analysis_workspace.html`, des bibliothèques (`analysis_library*`, `premium_analysis_library*`), de
  `premium_national_teams.html` et de `player_data.html` traduits. Conservés volontairement (assertions de tests de
  compatibilité, jargon) : « Player stats », « Tactical notes », « FILM ROOM », « COACH ROOM », « ULTIMATE MATCH ANALYSIS »
  (gabarit historique `analysis_result.html`). `national_teams.html` non rendu (route = `premium_national_teams.html`).
  `test_english_section_eyebrows_translated_p3_30` ; `test_operational_analysis_library`, `test_v8` au texte français.
- [x] **P3-29** (passage 89) Retour en français après une autre langue : le texte serveur était restauré par
  `textContent` (lien / gras internes perdus). `i18nSet` (5 scripts `static/i18n*.js`) mémorise aussi `innerHTML`
  (`data-i18n-srv-html`, seulement s'il diffère du texte) et le restaure. `test_switching_back_to_french_restores_server_markup`
  (DOM minimal avec `textContent`/`innerHTML` liés ; échoue sans le correctif).
- [x] **P3-28** (passage 89) Accords des compteurs restants dans les pages : « N séquence(s) » (séance vidéo),
  « match(s) vidéo analysé(s)/taggé(s) » (dossier prospect), « 1 buts / 1 match(s) » (équipes nationales), « segment(s) »
  (capture navigateur, JS), « absence(s) » (simulateur, JS), « événement(s) codé(s) » (station). `nb`/`pl` exposés dans
  `install_rating_labels`, installé sur les environnements de `prospect_routes`, `premium_national_routes`,
  `video_session_routes`. `test_template_counts_are_agreed_in_french_p3_28` ; `test_station_routes` au texte accordé.
  Restent volontairement : journaux techniques (`tracking3d/pipeline.py`, `calib_check.py`), libellés « Fichier(s) » des
  champs d'import (choix multiple, pas un compte), `published` de `public_match_ratings` (non affiché).
- [x] **P3-16** (passage 73) « Finition de Lyon : -0.0 but(s) » / « (+0.0 ; …) » : écart arrondi nul affiché « ±0.0 »
  (`report.signed1`, points clés et « Choix de tir »). `tests/test_analytics_signed_zero_p3_16.py`.
- [x] **P3-14** (passage 69) Infobulles des cartes de tirs : issues en français (« hors cadre », « arrêt », « contré »)
  au lieu des codes bruts (`report.SHOT_ISSUE_LABEL`). `test_shot_map_tooltips_use_french_issue_labels_p3_14`.

- [x] **P3-80** (passage 176) Tableau de bord « Reprendre une analyse » : mention « feuille de totaux (N joueuses) » comme la liste « Vos matchs ». `main.dashboard`, `templates/dashboard.html`, `tests/test_dashboard_box_score_p3_80.py`.

- [x] **P3-81** (passage 176) Score d'un codage d'une seule équipe (P1-318) marqué « <adversaire> : aucune action codée, score non mesuré » dans « Vos matchs », la fiche équipe et le tableau de bord (`data-silent-team`). `tests/test_silent_team_mark_p3_81.py`.
- [x] **P3-86** (passage 180) .zip d'un match sans vidéo (fichiers de stats seuls) : ~15 fichiers vidéo (`02_kpis/automatic_*`, `03_events`, `04_sequences`…) ne contenant que leurs en-têtes, sans explication (lisibles comme « 0 action »). FAIT (`services/analysis_product.build_analysis_zip`) : paragraphe « MATCH SANS VIDÉO » du `00_README.txt` (« en-têtes seuls = non mesuré, pas « aucune action » », statistiques dans 07_statistiques) ; même condition que le rapport portable (P1-326) ; absent dès qu'un lien ou une vidéo existe. 2 tests ajoutés à `tests/test_portable_report_no_video_p1_326.py`.

- [x] **P3-94** (passage 188) Décimaux à la virgule dans le rapport statistique (vu sur un parcours réel 2 CSV :
  « x=9.2 m, y=2.1 m » dans la qualité des données) : `analytics/report.g` par défaut de `cmp_row` / cellules joueuses,
  `box_score` (feuille importée), `consistency._g`, `_fr` dans `scoreboard_clock`, `timeline_xml`, `head_height`,
  `pipeline`. `tests/test_french_decimals_analytics_p3_94.py` (4 tests).

- [x] **P3-95** (passage 188) Dates à la française : `services/rating_labels.date_fr` (« 2026-12-05 » -> « 05/12/2026 »,
  texte libre gardé) dans la page résultat, l'export HTML (« Export du 11/12/2026 07:46 UTC »), la page du match, la
  liste des matchs, le tableau de bord, l'historique, puis (2ᵉ commit) calendrier, Mon équipe, fiches joueuses, scouting,
  séances vidéo, intelligence, bibliothèques (tous rendus par des environnements où `install_rating_labels` est appelé).
  `tests/test_date_fr_p3_95.py` (3 tests, dont 7 pages vérifiées sans « 2026-12-05 »).

- [x] **P1-344** (passage 192, fichier vidéo importé) Vidéo importée dont aucune image ne se décode (fichier corrompu,
  export incomplet, autre format renommé en .mp4 — accepté à l'import, échec en tâche de fond) : la tâche gardait le
  texte anglais brut « Video metadata is present but frames cannot be decoded… » (ou « relance l'analyse », inutile)
  et la page résultat affichait « Analyse automatique pas encore faite … aucun traitement vidéo n'a encore eu lieu »,
  bloc replié sous « pas encore de données (importe ou capture la vidéo) » alors que la vidéo était importée. FAIT :
  `services/analysis_failure.unreadable_video_message` (« Fichier vidéo illisible … Réexporte en MP4 (H.264) puis
  importe-la de nouveau ») dans `rapid_match_analysis`, `live_frame_match_analysis`, `mosaic_match_analysis` et
  `video_action_routes._upload_analysis` (autres erreurs : message inchangé) ; `analysis_scoreboard_evidence.html` :
  tâche en échec = « L'analyse automatique a échoué » + message (page résultat ET rapport exporté) ; bloc ouvert avec
  « échec de l'analyse de la vidéo importée ». `tests/test_unreadable_video_failure_p1_344.py` (2, le 2e échoue sans).
- [x] **P1-345** (passage 192, multi-fichiers vidéo) 2 fichiers importés dont un illisible : l'assemblage échoue avec un
  message précis (« Partie 2 (q2.mp4) illisible : aucune piste vidéo décodable ») que la page résultat n'affichait
  JAMAIS (« n'ont pas pu être assemblés (voir le message de l'analyse) »), puis « Aucune vidéo pour ce match ». FAIT :
  `analysis_result_clean_v2.html` écrit le message de la tâche en échec à l'étape 1, et « Fichiers vidéo non assemblés
  (étape 1) » au lieu de « Aucune vidéo ». `tests/test_unreadable_video_failure_p1_344.py::test_failed_assembly_names_the_unreadable_part`.
- [x] **P3-96** (passage 192, fichiers de stats ; trouvé par un fuzzing de l'import) Fichier séparé par « | » (export de
  base de données, tableau copié d'un wiki) : lu comme une seule colonne, refusé « colonnes obligatoires absentes ».
  FAIT : `app_bridge.sniff_delimiter` retient « | » s'il sépare ≥ 3 colonnes ET domine strictement « , » « ; » tab
  (un « | » dans un libellé ne change rien). `tests/test_pipe_separator_period_length_p3_96.py`.
- [x] **P3-97** (passage 192) Durée de période « 8 min » / « 7 minutes » / « 6 mn » / « 5' » / « 480 sec » refusée avec
  « chrono '8 min' illisible » (renvoyait à la colonne chrono). Formulaires = listes déroulantes, mais CLI, logiciel
  local (`station_routes`) et API acceptent du texte. FAIT : `events.parse_period_length` lit ces unités ; illisible =
  « durée de période illisible « huit » : écrire des minutes (ex. 8 ou 8 min) ou m:ss ». Même fichier de tests.

- [x] **P3-107** (passage 233) Balayage Chromium 390 px de ~50 pages (match codé importé, match vidéo en 2 parties,
  tâche Tracking 3D, équipe, joueuse, pages produit) : 2 pages débordaient encore. `/match-analysis/{id}` (« Workspace
  détaillé » de la bibliothèque) faisait **1 467 px** de large (pistes de grille `auto` élargies par le tableau
  `min-width:1200px` → `minmax(0,1fr)` + `min-width:0` sur les enfants de grille, titre `overflow-wrap:anywhere`) ;
  `/matches/{id}/codage` faisait 407 px (liste « Fichiers sans colonne équipe… » → `select,input{max-width:100%}`).
  `tests/test_mobile_overflow_workspace_coding_p3_107.py` (Chromium, 2 cas, échouent sans le correctif). Aucune erreur
  JS de page ni erreur 500 sur les pages balayées.

- [x] **P3-377** (passage 244) Instant vidéo au-delà d'une heure affiché « 65:10 » au lieu de « 1:05:10 » (lacune du passage
  243) : page résultat (chronologie codée/unifiée, candidats, séquences, parties), rapport portable, espace d'analyse,
  liens « ▶ » du rapport statistique (`analytics/report._vclock`), chronologie unifiée (`unified_timeline.video_clock`),
  tableau tactique (`tactics_link._clock`). Gabarits : fonction globale `vclock` posée par `install_rating_labels`
  (même environnement que les pages réelles). `tests/test_video_clock_hours_p3_377.py` (5 tests) ;
  `test_video_parts_mute_p2_196` rend désormais avec l'environnement réel.

- [x] **P3-379** (passage 245) Fichier de stats donnant seulement le NOM de la joueuse (colonne joueur = « Dupont ») : le
  rapport statistique affichait « Granville #Dupont », comme un numéro de bonnet. FAIT : `analytics/report._hash` — « # »
  seulement devant un bonnet numérique (ou « ? ») dans tous les tableaux, infobulles et cartes du rapport.
  `tests/test_player_name_without_cap_p3_379.py` (2 tests, échouent sans le correctif). Reste (non fait, mineur) : mêmes
  « #nom » dans les messages de contrôle (`analytics/consistency.py`, `box_score.py`, `app_bridge.py` l. ~2716).
  → FAIT en P3-380.

- [x] **P3-380** (passage 246) Reste de P3-379 : « #Dupont » dans les messages de contrôle du codage
  (`analytics/consistency.py`), de la feuille de match (`box_score.py` : doublons, écarts feuille/codage, minutes,
  meilleures marqueuses, tableau) et du penalty reconstitué (`app_bridge.py`). FAIT : `analytics/events.cap_ref`
  (« #7 », « #? », sinon le nom tel quel). `tests/test_player_name_in_checks_p3_380.py` (3 tests).

- [x] **P3-381** (passage 246) Pré-analyse d'une vidéo figée notée « Extrait court (probable) · Confiance modérée » (lacune
  du passage 245). FAIT : `vision_baseline._classify_video_type` reçoit le mouvement moyen ; sous `MIN_MOTION_FOR_MOMENT`
  → type `still_video_candidate` « Vidéo figée (aucun mouvement mesurable) », confiance faible, + limite « vérifier que le
  bon fichier a été importé ». Vidéo animée inchangée. `tests/test_still_video_type_p3_381.py` (3 tests).
- [x] **P3-382** (passage 247) Fichier de stats avec une colonne « Temps » ambiguë ET une colonne « Video » (sans analyse
  du tableau) : le refus ne parlait que du temps vidéo (« une fois l'analyse terminée… ») et taisait la piste directe
  (choisir à l'import le sens de « Temps »). FAIT : `app_bridge` (colonnes obligatoires absentes) ajoute l'indication
  « Temps » au message vidéo ; messages « vidéo seule » et « Temps seul » inchangés. Vérifié par l'API : avec
  `colonne_temps=chrono` le même fichier est importé (Lyon 1 – 0 Nice). `tests/test_ambiguous_time_beside_video_p3_382.py`
  (3 tests, 1 échoue sans le correctif).

## Journal

### 2026-12-02 (passage 1)
- Audit initial, création de ce backlog.

### 2026-12-02 01:57–02:25 UTC (passage 2)
- Reprise : les branches `agent/p0-6-desktop` et `agent/p1-4-active` du passage 1 étaient vertes en CI mais non
  fusionnées (passage interrompu) → avance rapide de main. (La suppression des branches `agent/*` distantes a été
  refusée par l'environnement : les laisser, elles sont toutes fusionnées.)
- Faits : P2-4 (chronologie codée + liens vidéo), P2-5 (score codé vs score OCR), P0-5 (attache d'un fichier vidéo à un match enregistré par lien YouTube), P2-2 (résumé codage + 12 familles
  dans la page résultat), P2-1 (recouvrements partiels entre CSV signalés), P2-3 (rapport portable), P1-2 clos.
- Tests : CI GitHub verte sur chaque branche avant push (6 runs success) ; tests purs locaux OK.
- Nouvelles lacunes : P2-6 (vue unique codage + vidéo).
- Avancement estimé : fichier unique ~82 % · multi-fichiers (vidéos + CSV) ~78 % · YouTube ~67 % (capture onglet
  sur ordinateur, ou lien + fichier importé ; pas de téléchargement serveur, volontaire).
- Prochaines priorités : P2-6, puis P3-1/P3-3.

### 2026-12-02 ~03:00–03:45 UTC (passage 3)
- Faits : P2-6 (chronologie unifiée codé/vérifié/candidat, page résultat), P2-7 (import Excel .xlsx sans dépendance),
  P2-8 (chronologie unifiée dans le rapport portable), P1-4b (liens YouTube /live/ et nocookie), P2-9 (noms d'équipe
  dans la colonne equipe), P2-10 (vocabulaire d'autres outils), aide du formulaire d'import mise à jour.
- Tests : tests purs locaux 18 OK (+ nouveaux `test_analytics_unified_timeline/xlsx_import/youtube_links`) ; CI GitHub
  (v12-ci) verte sur chaque branche avant avance rapide de main.
- Lacunes découvertes : aucune bloquante. Pistes P2 : import d'un PDF/feuille officielle World Aquatics (non structuré,
  à étudier). P2-11 (video_s mm:ss) découvert et fait dans ce passage.
- Avancement estimé : fichier unique ~85 % · multi-fichiers ~83 % · YouTube ~70 %.
- Prochaines priorités : P3-3 (uploads masqués), P3-2 ; étudier l'import de feuilles de match officielles.

### 2026-12-02 ~04:00–04:20 UTC (passage 4)
- Faits : P1-5 (tirs au but hors score, TAB à l'import et dans la page de codage), P2-12 (colonne `partie` → video_s
  recalé sur la vidéo assemblée), P1-6 (contrôles de cohérence : 3e faute personnelle, bonnets, doublons, possessions/tirs,
  hors bassin, numéros+noms mêlés), P0-7 (codage sur le lecteur YouTube d'un match enregistré par lien), P2-13 (liste
  des buts avec lien vidéo), P2-14 (feuille de totaux par joueuse importée à part et comparée au codage), P1-7 (périodes
  des événements vérifiés depuis les fenêtres détectées), repère « élite 38 % » non sourcé retiré.
- Tests : tests purs locaux 39 OK ; CI GitHub (v12-ci) verte sur chaque branche avant avance rapide de main.
- Lacunes découvertes : P2-15 (plusieurs liens YouTube par match), P2-16 (arrêts par gardienne).
- Avancement estimé : fichier unique ~88 % · multi-fichiers ~87 % · YouTube ~80 % (codage complet possible sur le
  lecteur YouTube ; analyse vidéo automatique toujours via partage d'onglet ou fichier attaché).
- P2-16 fait en fin de passage.
- Page de codage : champs « gardienne en jeu » A/B, reportés sur les tirs cadrés (vide = non mesuré).
- Prochaines priorités : P2-15, puis P3-3/P3-1.

### 2026-12-02 ~05:00–05:45 UTC (passage 5)
- Faits : P2-15 (plusieurs liens YouTube par match, chronologie concaténée calée sur les durées du lecteur), P0-8
  (nouvelle analyse depuis fichier(s) de stats sans vidéo), P2-17 (liens « revoir » vers la bonne partie YouTube +
  liste des parties sur la page résultat), message d'erreur `partie` inconnue clarifié.
- Tests : tests purs locaux 44 OK (+ `test_analytics_youtube_parts.py`) ; CI GitHub (v12-ci, suite complète) verte sur
  chaque branche avant avance rapide de main ; test d'intégration app complète ajouté (`test_agent_import_pipeline`).
- Lacunes découvertes : P2-18 (analyse auto multi-liens YouTube), P2-19 (page match multi-liens).
- Avancement estimé : fichier unique ~91 % (vidéo OU stats seules) · multi-fichiers ~89 % · YouTube ~84 %.
- Prochaines priorités : P2-19, P2-18 (étude), puis P3-1/P3-3.

### 2026-12-02 ~05:57–06:50 UTC (passage 6)
- Faits : P2-19 (page `/matches/{id}` : parties YouTube d'un match en plusieurs liens), P1-8 (supériorité/infériorité :
  occasions ≥ buts marqués en supériorité, plus de taux > 100 % ni de défense négative ; écart signalé en cohérence).
- Étude P2-18 consignée (décalage déjà supporté par la capture ; il faut agréger les `VisionAnalysis` par partie).
- Tests : tests purs locaux 46 OK (+ `test_analytics_powerplay.py`) ; CI GitHub (v12-ci, suite complète) verte sur chaque
  branche avant avance rapide de main (la suite complète prend maintenant ~8–10 min : prévoir l'attente).
- Lacunes découvertes : P2-20 (périodes ≠ 8 min → temps de jeu faux).
- Avancement estimé : fichier unique ~92 % · multi-fichiers ~90 % · YouTube ~85 %.
- Prochaines priorités : P2-18 (a) puis (b), P2-20, puis P3-3/P3-1.

### 2026-12-02 ~07:00–07:45 UTC (passage 7)
- Faits : P2-20 (durée de période paramétrable : jeunes 4×7/4×6, prolongations ; temps de jeu, possessions, frise et
  chrono du rapport sans codage justes), avertissement honnête P2-18 sur la page résultat (capture = une partie à la fois).
- Tests : tests purs locaux 53 OK (+ `test_analytics_period_length.py`) ; test route ajouté dans `test_match_stats.py` ;
  CI GitHub (v12-ci, suite complète) verte avant avance rapide de main.
- Lacunes découvertes : aucune nouvelle bloquante.
- Avancement estimé : fichier unique ~93 % · multi-fichiers ~90 % · YouTube ~85 %.
- Prochaines priorités : P2-18 (a)+(b) en étapes (agrégation par partie dans `analysis_snapshot`), puis P3-3/P3-1.

### 2026-12-02 ~07:58–08:30 UTC (passage 8)
- Faits : P2-21 (export complet `.zip` avec rapport statistique, codage CSV et feuille de totaux — un match « stats
  seules » exportait un dossier vide de ses données), P1-9 (cohérence : penalty sans faute de penalty adverse codée,
  > 2 temps morts en temps réglementaire), P2-22 (en-têtes d'import anglais/accentués ; « time » refusé car ambigu),
  P1-10 (« meilleure période » sans choix arbitraire en cas d'égalité), P2-18 (a) capture d'une partie YouTube précise
  + (b partiel) analyses gardées par partie et candidats recalés sur la chronologie du match + (a3) pas de capture de
  partie concurrente à un enrichissement.
- Tests : tests purs locaux 61 OK (+ `test_analytics_import_headers.py`, `test_analytics_insights.py`) ; CI GitHub
  (v12-ci, suite complète) verte avant chaque avance rapide de main (2 runs rouges sur P2-18 (a) corrigés avant push :
  le gabarit réel est `browser_capture_v4.html`, `const rawVideoUrl=` sans espaces). La suite complète prend ~10 min.
- Lacunes découvertes : aucune bloquante. Reste P2-18 (b2) (agrégation des parties dans le rapport principal).
- Avancement estimé : fichier unique ~94 % · multi-fichiers ~92 % · YouTube ~88 % (chaque partie YouTube peut être
  capturée et garde ses candidats ; le rapport automatique principal n'agrège pas encore les parties).
- Prochaines priorités : P2-18 (b2) en étapes (snapshot agrégé derrière un test, d'abord vision + candidats), puis
  P3-3/P3-1.

### 2026-12-02 ~08:58–09:45 UTC (passage 9)
- Faits : P2-18 (b2) — le rapport automatique principal (page résultat, portable, export) agrège la dernière capture de
  chaque partie YouTube sur la chronologie du match (candidats étiquetés « Partie n » avec lien « revoir » vers la bonne
  partie, parties non capturées nommées « non mesurées, pas zéro ») ; P0-9 — plusieurs liens YouTube dès la nouvelle
  analyse, captures enchaînées partie par partie (durée lue par la capture) ; P1-11 (sprints) ; P1-12 (prolongation sans
  égalité).
- Tests : tests purs locaux 66 OK ; CI GitHub (v12-ci, suite complète) verte sur chaque branche avant avance rapide de main.
- Lacunes découvertes : aucune bloquante. Piste : bouton « capturer la partie suivante » en fin de capture d'une partie
  (aujourd'hui depuis la page résultat).
- Avancement estimé : fichier unique ~94 % · multi-fichiers ~93 % · YouTube ~92 % (un ou plusieurs liens : capture
  d'onglet par partie, agrégée ; codage complet sur le lecteur ; aucun téléchargement, volontaire).
- Prochaines priorités : enchaînement automatique vers la partie suivante en fin de capture, puis P3-3/P3-1.

### 2026-12-02 ~09:58–10:20 UTC (passage 10)
- Faits : P2-23 (enchaînement des captures YouTube : « Capturer la partie suivante » + retour sur la liste des parties en fin
  de capture), P2-24 (liste des exclusions/penalties avec but adverse ≤ 20 s et lien vidéo), P1-13 (passeuse = tireuse),
  P1-14 (plus de 7 en jeu / sortie sans entrée), P1-15 (feuille de totaux : colonne absente ≠ 0, tirs comparés), P1-16
  (part des buts < 5 m sur buts localisés), P1-17 (libellé possession neutre, filtre 40 s écrit), P1-18 (tir en
  supériorité sans exclusion adverse récente).
- Tests : tests purs locaux 73 OK ; CI GitHub (v12-ci, suite complète, ~3–5 min aujourd'hui) verte sur chaque branche avant
  avance rapide de main (1 run rouge sur un test de redirection mal simulé, corrigé avant push).
- Lacunes découvertes : aucune bloquante. P3 restant (P3-1/2/3, risqués, à faire derrière tests).
- Avancement estimé : fichier unique ~95 % · multi-fichiers ~94 % · YouTube ~93 %.
- Prochaines priorités : P3-3 (uploads masqués) avec tests de non-régression, puis P3-1/P3-2 ; revue de justesse des
  sections vidéo automatiques (libellés « candidat à vérifier »).

### 2026-12-02 ~11:00–11:45 UTC (passage 11)
- Faits : P1-19 (chrono 1:75 refusé), P1-20 (action d'une joueuse hors de l'eau signalée), P1-21 (pertes jamais à 0 quand
  codées en issue de possession), P1-22/22b/22c (non codé ≠ 0 dans tout le rapport statistique), P1-23 et P1-24 (durée de
  période réglée appliquée au résumé, à l'enregistrement du codage, à l'import CSV et à la feuille de totaux), P1-25 (vérif.),
  P1-26 (listes tronquées signalées sur la page résultat).
- Tests : tests purs locaux 81 OK ; CI GitHub (v12-ci, suite complète) verte sur chaque branche avant avance rapide de main
  (plusieurs runs en parallèle : ~10–15 min chacun ; les branches sont empilées, pousser la pointe verte suffit).
- Lacunes découvertes : aucune bloquante.
- Avancement estimé : fichier unique ~96 % · multi-fichiers ~95 % · YouTube ~93 %.
- Prochaines priorités : revue des « 0 » restants dans la page résultat/portable, puis P3-3/P3-1.

### 2026-12-03 (session utilisateur, hors agent horaire)
- Faits : P0-14 partiel (calibration automatique caméra mobile, moteur à caméra par image, section tactique avec 3D et
  cartographies). Branche `agent/calibration-auto-tactique`.
- Tests : tests purs locaux (`test_tracking3d_tactics.py`, `test_tracking_pipeline_synthetic.py`,
  `test_tracking3d_fusion.py`) 21 OK ; CI GitHub lancée sur la branche.
- Lacunes découvertes : détection des bonnets inadaptée à la vidéo réelle de Granville (peau = gardienne).

### 2026-12-03 ~23:40 UTC (passage 12)
- Faits : P0-10 (g) export `.zip` avec résumé du suivi vidéo (`08_suivi_video/`), P0-10 (f) suivi vidéo par partie pour
  un match importé en plusieurs fichiers (calibration propre à chaque fichier, partie non calibrable écrite), P1-27
  (confiance absente ≠ 0 dans la page résultat).
- Tests : tests purs locaux OK (+ `test_analytics_tracking_export.py`, tests de `test_tracking_setup.py`, gabarit) ;
  tests de route ajoutés dans `test_tracking_routes.py` (multi-parties) ; CI GitHub (v12-ci) verte avant avance rapide.
- Lacunes découvertes : P1-28 (longueur du bassin : règle World Aquatics 2025 = 25 m pour tous). Les travaux du
  2026-12-03 (sessions utilisateur : Tracking 3D, logiciel local, calibration auto, tactique) touchent
  `tracking3d*`, `local_start_routes.py` : éviter ces fichiers tant qu'ils bougent. Les tâches Tracking 3D ne sont
  toujours pas liées aux matchs du site (rapport tactique absent du rapport du match en ligne).
- Avancement estimé : fichier unique ~96 % · multi-fichiers ~96 % · YouTube ~93 %.
- Prochaines priorités : P1-28, puis lier une tâche Tracking 3D à un match (section tactique dans le rapport), P3.

### 2026-12-04 ~00:40–01:25 UTC (passage 13)
- Faits : P1-28 (longueur du terrain réglable par match : codage, rapport, suivi vidéo, export ; terrain utilisé écrit),
  P1-29 (station locale → en ligne : durée des périodes et longueur du terrain transmises), P2-25 (analyse tactique
  Tracking 3D rattachée à un match : rapport statistique + export 09_tactique), P1-30 (réglages durée/terrain dès la
  création depuis fichiers de stats), P2-26 (actions détectées par Tracking 3D / Gemini sur lien YouTube listées comme
  candidates dans le rapport et l'export ; étape 3 de la page résultat le propose pour un match YouTube seul).
- Tests : tests purs locaux OK (+ `test_analytics_pool_length.py`, `test_analytics_tactics_link.py`) ; tests de route
  ajoutés (`test_match_stats.py`, `test_station_routes.py`, `test_tactics_link_routes.py`, export) ; CI v12-ci verte
  (614 passés, 3 ignorés) avant chaque avance rapide de main. Un run annulé : miroir apt très lent, pas un test bloqué.
- Lacunes découvertes : P1-31 (CI Mobile Regression rouge avant ce passage, menu trop court pour défiler) ; candidats
  Tracking 3D/Gemini pas encore dans la chronologie unifiée (alignement temporel avec la vidéo du match à définir) ;
  noms d'équipes des tâches Tracking 3D ≠ équipes du match.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~96 % · YouTube ~94 % (Gemini sur lien public rattachable
  au match, en plus de la capture d'onglet).
- Prochaines priorités : P1-31 (décision sur le test de défilement), alignement des actions Tracking 3D/Gemini sur la
  chronologie du match (décalage saisi ou estimé depuis le codage), puis P3.

### 2026-12-04 ~01:40–02:15 UTC (passage 14)
- Faits : P2-27 (actions Tracking 3D/Gemini dans la chronologie unifiée, alignement par même vidéo YouTube ou décalage
  saisi, sinon non aligné), P2-28 (correspondance des équipes Tracking 3D ↔ match).
- P1-31 : modification de l'assertion du test mobile refusée par le garde-fou de l'agent → décision humaine requise
  (détail dans l'item). Rien poussé sur ce point.
- Tests : tests purs locaux OK (98) ; CI v12-ci verte (617 passés, 3 ignorés après P2-27) avant chaque avance rapide de main.
- Aussi : alignement automatique sur les parties YouTube d'un match en plusieurs liens (début de partie connu).
- Lacunes découvertes : rattachement automatique tâche ↔ match toujours manuel ; CI v12-ci parfois bloquée sans étape
  (run annulé et relancé).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~96 % · YouTube ~95 %.
- Prochaines priorités : P1-31 (attente décision humaine), proposer le rattachement depuis la page Tracking 3D (choisir
  le match à la création de la tâche), P0-14 (b–d) nécessitent des vidéos réelles 1080p (hors portée de la session cloud), puis P3.

### 2026-12-04 ~02:40–03:15 UTC (passage 15)
- Faits : P2-29 (analyse Tracking 3D / Gemini lancée depuis un match, rattachée automatiquement), P2-30 (candidats vidéo/IA
  placés listés dans la page de codage pour être revus et codés à la main), P2-31 (rattachement depuis la page de la tâche).
- Tests : tests purs locaux OK (+ `test_analytics_review_candidates.py`) ; tests de route ajoutés dans
  `test_tactics_link_routes.py` ; CI v12-ci verte sur chaque branche avant avance rapide de main.
- Lacunes découvertes : logiciel local, plusieurs fichiers + match du site (`match_id`) refusé (400) — un match local
  multi-fichiers crée sa propre analyse (`local_start_routes.launch_match`), pas de rattachement à un match du site.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~96 % · YouTube ~96 % (lien YouTube du match → Gemini en un clic,
  candidats revus pendant le codage sur le lecteur YouTube).
- Prochaines priorités : P1-31 (décision humaine), rattachement d'une analyse locale multi-fichiers à un match du site, P3.

### 2026-12-04 ~03:40–04:20 UTC (passage 16)
- Faits : P2-32 (logiciel local : match en plusieurs fichiers rattaché en entier à un match du site — lacune du passage 15),
  P2-33 (déroulé du score + buts de la dernière minute), P2-34 (suite des temps morts).
- Tests : tests purs locaux 108 OK (+ `test_analytics_score_flow.py`) ; test de route ajouté dans
  `test_tactics_link_routes.py` ; CI v12-ci verte sur chaque branche avant avance rapide de main.
- Lacunes découvertes : aucune bloquante. Restent P1-31 (décision humaine sur le test mobile), P0-14 (b–d) et P0-10 (e)
  (vraies vidéos 1080p nécessaires), P3-1/2/3 (nettoyage risqué : routes masquées encore importées).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P3 derrière tests de non-régression (retirer l'enregistrement masqué
  `POST /matches` de `priority_analysis_routes` après preuve que `install_security` passe toujours avant).

### 2026-12-04 ~04:40–05:10 UTC (passage 17)
- Faits : P2-38 (tirs localisés par joueuse et par zone), P2-39 (gardiennes : arrêts par situation),
  P2-35 (tirs par joueuse et par situation, rapport + export CSV), P1-32 (sprint « perdu » rejeté au lieu d'être
  compté gagné), P2-36 (moment du tir dans la possession + constat « Points clés »), P1-33 (cohérence : tir après une
  possession adverse codée), P2-37 (supériorité par période).
- Tests : tests purs locaux 120 OK (+ `test_analytics_player_situations.py`, `test_analytics_shot_timing.py`) ; CI v12-ci
  verte sur chaque branche avant avance rapide de main.
- Constat outillage : la suppression des branches `agent/*` est refusée par le proxy (git push --delete et API) — les
  branches restent sur le dépôt, sans effet sur main.
- Lacunes découvertes : aucune bloquante. Piste P2 restante : exclusions par joueuse et par période.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d)/P0-10 (e) sur vraies vidéos 1080p, pistes P2 ci-dessus, P3.

### 2026-12-04 ~05:40–06:25 UTC (passage 18)
- Faits : P2-40 (fautes personnelles par joueuse et par période, rapport + export CSV), P1-34 (situation de jeu inconnue
  rejetée ; « égalité » = jeu placé), P1-35 (issue de possession inconnue rejetée), P1-37 (cohérence : instants vidéo qui
  reculent), P3-4 (enregistrement masqué POST /matches retiré, après élucidation de l'ordre réel des routes).
- Annulé : P1-36 (entrée/sortie sans bonnet) — casse une donnée de test existante ; décision humaine notée dans l'item.
- Tests : tests purs locaux 130 OK (+ `test_analytics_player_fouls.py`) ; CI v12-ci verte avant chaque avance rapide de
  main (runs rouges corrigés ou annulés avant push : introspection de routes fausse, P1-36). Branche jetable
  `agent/routes-dump` (test qui échoue volontairement) : NE JAMAIS FUSIONNER.
- Découverte outillage : FastAPI récent → routeurs inclus = entrées `_IncludedRouter` sans `path` ; pour vérifier quelle
  route sert une URL, tester par le comportement (TestClient), pas par `app.router.routes`.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 %.
- Prochaines priorités : P1-31 / P1-36 (décisions humaines), P0-14 (b–d) / P0-10 (e) sur vraies vidéos 1080p, P3-2/P3-3
  (routes masquées de `main.py` / `analysis_match_routes`, vérifiées par comportement).

### 2026-12-04 ~06:40–07:20 UTC (passage 19)
- Faits : P1-36 (entrées/sorties sans bonnet signalées en cohérence, sans changer de test), P2-41 (séries de buts sans
  réponse + plus longue disette), P1-38 (section défense / tuiles situations / colonne F. perso : non codé = « – » au lieu
  de 0 ou 0/0), P1-39 (temps mort demandé sans le ballon, exempté après un but), P2-42 (arrêts par période), P1-40
  (penalty localisé loin des 5 m).
- Tests : tests purs locaux 140 OK (+ `test_analytics_defense_not_coded.py`) ; CI v12-ci verte sur chaque branche empilée
  avant avance rapide de main.
- Lacunes découvertes : « Buts encaissés en infériorité » et tuiles supériorité affichent 0/0 quand aucune situation n'est
  codée (cohérent avec l'export CSV qui les juge mesurées dès qu'un tir est codé) — à revoir ensemble si l'on veut un
  « non mesuré » basé sur les situations codées (`S['situations_codees']` à créer).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d) / P0-10 (e) sur vraies vidéos 1080p, situations non codées
  ≠ 0 (ci-dessus), P3-2/P3-3 vérifiées par comportement.

### 2026-12-04 ~07:41–08:10 UTC (passage 20)
- Faits : P1-41 (supériorité / infériorité sans exclusion ni situation codée = « – » / vide au lieu de 0/0 — lacune du
  passage 19 ; rapport, comparatif, export CSV, note explicative), P2-43 (buts marqués / encaissés dans les 20 s suivant
  une exclusion, section + Points clés), P2-44 (arrêts par gardienne et par zone de tir), P2-45 (tableur par période :
  CSV, lien page résultat, ZIP), P1-42 (cohérence : tir en infériorité sans exclusion propre codée).
- Tests : tests purs locaux 155 OK (+ `test_analytics_situations_not_coded.py`, `test_analytics_after_exclusions.py`,
  `test_analytics_goalkeeper_zones.py`, `test_analytics_periods_csv.py`) ; CI v12-ci verte sur chaque commit empilé
  avant avance rapide de main (le run du 1er commit 6ff5d5f est resté bloqué « in_progress » : runs suivants, qui le
  contiennent, verts).
- Lacunes découvertes : aucune bloquante. Rapport statistique désormais très complet ; les gains restants sont côté vidéo
  (P0-10 e / P0-14 b–d, vraies vidéos 1080p nécessaires) et nettoyage P3 (routes masquées, vérifiées par comportement).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d) / P0-10 (e), P3-2/P3-3 derrière tests de comportement.

### 2026-12-04 ~08:40–09:00 UTC (passage 21)
- Faits : P1-43 (entrée d'une joueuse déjà en jeu signalée), P1-44 (couverture « Supériorité… » alignée sur
  `situations_codees`), P1-45 (contre-attaques « – » quand aucune possession ne porte de situation), P1-46 (contres
  d'équipe = max(lignes « contre », tirs adverses contrés)), P1-47 (possession « exclusion/penalty obtenu » sans faute
  adverse codée signalée), P2-46 (libellés de période Q1/3rd/OT traduits), P2-47 (chrono 7'30 traduit ; « 7.30 »
  ambigu rejeté au lieu d'être lu 7,3 s), P3-5 (formulation « série de 1 but »).
- Tests : tests purs locaux 167 OK (+ `test_analytics_counterattack_not_coded.py`, `test_analytics_blocks_from_shots.py`) ;
  CI v12-ci verte sur chaque branche empilée avant avance rapide de main. Suppression des branches `agent/*` distantes
  refusée (HTTP 403) : branches laissées en place (inoffensives, toutes fusionnées).
- Lacunes découvertes : exclusions obtenues comptées seulement sur les lignes « exclusion » (choix assumé, signalé par
  P1-47) ; « Actions défensives » reste « – » si seuls des tirs contrés sont codés (prudence : somme partielle).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d) / P0-10 (e) sur vraies vidéos 1080p, P3-2/P3-3 derrière
  tests de comportement.

### 2026-12-04 ~09:40–10:05 UTC (passage 22)
- Faits (tous sur l'import de fichiers de stats, entrée 1 et 2) : P2-48 (fichiers à tabulations et Excel « Texte
  Unicode » UTF-16), P1-48 (TOUTES les feuilles d'un classeur Excel lues — avant, seule la 1re, le reste du match perdu
  sans le dire ; feuilles de totaux d'un classeur reconnues), P2-49 (lignes de titre avant l'en-tête, événements, feuilles
  de totaux et Excel ; heure Excel d'une colonne « Clock » convertie), P2-50 (vocabulaire : Goal, Sub in/out, crossbar,
  shot clock…), P2-51 (période déduite du nom « Q2 » sans colonne période), P1-49 (cohérence : période vide entre deux
  périodes codées), P1-50 (bonnets « #4 »/« 04 »/« N°4 » = « 4 »), P2-52 (colonne de temps écoulé → chrono restant),
  P2-53 (équipe déduite du nom exact du fichier/feuille).
- Tests : tests purs locaux 188 OK (+ `test_analytics_import_encodings.py`, `test_analytics_xlsx_sheets.py` — classeur écrit
  à la main car openpyxl est absent de la CI) ; test de route `test_import_workbook_reads_every_sheet` ; CI v12-ci verte sur
  chaque branche empilée avant avance rapide de main.
- Lacunes découvertes : l'import client « Importer » de la page de codage (JS) n'a ni synonymes ni Excel (l'import serveur
  juste en dessous les a) ; signaler un codage arrêté avant P4 casserait des tests existants (non fait, choix noté P1-49).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d) / P0-10 (e) sur vraies vidéos 1080p, aligner l'import client
  JS de la page de codage sur l'import serveur (ou le retirer au profit de celui-ci), P3-2/P3-3 derrière tests de comportement.

### 2026-12-04 ~10:40–11:05 UTC (passage 23)
- Faits : P1-51 (.tsv accepté par le serveur), P1-52 (« Importer » de la page de codage = import serveur, multi-fichiers),
  P2-54 (types composés Man up goal / Post / Saved shot…, Kick out), P2-55 (.xls/.ods : marche à suivre), P1-53 (colonne
  score d'un export contrôlée contre les buts codés), P1-54 (Cap prime sur Player, événements et feuille de totaux), P2-56
  (lien YouTube sans https:// / entouré de texte).
- Tests : tests purs locaux 201 OK ; CI v12-ci sur chaque branche empilée avant avance rapide de main. Écart de méthode : P2-54
  a été poussé sur main (erreur de cible `HEAD~1`) avant la fin de sa CI — sa CI s'est terminée verte ensuite, aucun impact.
- Lacunes découvertes : aucune bloquante. Pistes : types ambigus (Save comme type, Exclusion drawn comme type avec inversion
  d'équipe) laissés rejetés exprès ; la colonne score pourrait aussi contrôler une feuille de totaux.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d) / P0-10 (e) sur vraies vidéos 1080p, P3-2/P3-3 derrière
  tests de comportement.

### 2026-12-04 ~11:40–12:10 UTC (passage 24)
- Faits : P1-55 (séance de tirs au but contrôlée : score du match non nul, alternance des tirs, séance à égalité), P1-56
  (action d'une joueuse pendant ses 20 s d'exclusion sans but ni changement de possession), P2-57 (détail des tirs au but
  tir par tir dans le rapport), P1-57 (deux buts de la même équipe à ≤ 3 s = doublon probable), P3-1 partiel
  (`analysis_input_routes_v2` réduit à `_free_team`, routes masquées retirées).
- Tests : tests purs locaux 213 OK (+ `test_analytics_shootout_checks.py`, `test_analytics_excluded_player_action.py`,
  `test_analytics_close_goals.py`) ; CI v12-ci verte sur chaque branche avant avance rapide de main.
- Lacunes découvertes : aucune bloquante. Le rapport statistique et ses contrôles sont saturés ; les gains restants sont
  côté vidéo réelle (P0-10 e / P0-14 b–d, vraies vidéos 1080p nécessaires) et nettoyage P3-2/P3-3.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d) / P0-10 (e) sur vraies vidéos, P3-2/P3-3 derrière tests de
  comportement.

### 2026-12-04 ~12:41–13:05 UTC (passage 25)
- Faits : P2-58 (feuille de totaux vs codage : passes décisives, arrêts, exclusions provoquées, penalties concédés, chacun
  seulement si le codage l'attribue), P1-59 (écart par joueuse expliqué par les actions codées sans joueuse), P2-59 (total
  d'équipe tirs/exclusions dans ce cas), P1-58 (périodes 1–4 sans événement codé : « score et statistiques partiels » sur la
  page résultat, le portable, le rapport statistique et sous le score de l'en-tête), P1-60 (écart score codé / tableau :
  cause probable « périodes non codées » nommée).
- Tests : tests purs locaux 219 OK ; CI v12-ci verte sur chaque branche avant avance rapide de main. P1-60 première version
  (statut « partiel ») rouge en CI : `test_coded_score_is_checked_against_scoreboard_reading` attend « ecart » — statut
  conservé, seul le message est enrichi (test non modifié).
- Lacunes découvertes : aucune bloquante. Le contrôle croisé feuille de totaux / codage est maintenant complet pour les
  colonnes que le codage sait attribuer.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d) / P0-10 (e) sur vraies vidéos, P3-2/P3-3 derrière tests de
  comportement.

### 2026-12-04 ~13:40–14:30 UTC (passage 26)
- Faits : P3-3 (POST /matches masqués de main.py / analysis_match_routes + `main.save_video_upload` retirés), P3-2 (7 pages
  masquées de main.py retirées ; plus aucune route masquée), P2-60 (« Actions défensives » affichée quand les contres viennent
  des tirs contrés), P1-61 (buts d'une feuille de totaux comparés au score relu au tableau), P2-61 (feuille de totaux et son
  contrôle dans le rapport portable), P2-62 (multi-fichiers : ajouter des parties à la fin d'une vidéo déjà importée,
  manifeste fusionné, ancienne vidéo remplacée après succès, suivi vidéo partiel retiré).
- Tests : tests purs locaux 223 OK (+ `test_video_parts_append.py`) ; CI v12-ci verte sur chaque branche empilée avant avance
  rapide de main (5 exécutions, 0 échec).
- Lacunes découvertes : aucune bloquante. Le rapport `/statistiques` ne compare pas au tableau relu (seule la page résultat le
  fait) ; l'ajout de parties ne gère pas l'insertion AU MILIEU (partie oubliée entre deux autres) — refaire l'import complet.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-14 (b–d) / P0-10 (e) sur vraies vidéos, P3-1 (chaîne capture_turbo,
  gros chantier).

### 2026-12-04 ~14:40–15:15 UTC (passage 27)
- Faits : P2-63 (rapport `/statistiques` contrôlé contre le tableau relu, codage ou feuille de totaux), P2-64 (partie vidéo
  oubliée insérée avant une partie, coupe exacte, instants codés décalés), P1-62 (actions Gemini d'une version antérieure de
  la vidéo signalées), P0-10 (e) partiel (homographies de caméra invraisemblables rejetées).
- Tests : tests purs locaux OK (analytics + vidéo ffmpeg réel + suivi synthétique) ; CI v12-ci verte sur chaque branche avant
  avance rapide de main. P2-64 première version rouge en CI (remplacement de chaîne tombé dans la mauvaise fonction,
  `NameError`) — corrigé avant tout push sur main.
- Lacunes découvertes : branches `agent/*` non supprimables depuis la session (403 du proxy) — à nettoyer à la main si
  besoin. Une analyse Tracking 3D rattachée SANS décalage saisi (alignée par YouTube) n'est pas concernée par l'insertion.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 (chaîne capture_turbo).

### 2026-12-04 ~15:40–16:15 UTC (passage 28)
- Faits : P2-65 (import des timelines XML Sportscode / Nacsport, DOCTYPE/ENTITY refusés), P2-66 (fichier daté par le seul
  temps vidéo : période/chrono LUS au tableau, jamais calculés ; ignoré pendant une analyse en cours), P1-63 (rapport sans
  codage : chrono des événements vérifiés lu au tableau quand possible, bandeau n/N), P1-64 (chrono/période codés
  contrôlés contre le tableau, décalage constant dit une fois), P2-67 (page de codage : période/chrono lus au tableau à
  l'instant vidéo, repli sur la synchronisation manuelle).
- Tests : tests purs locaux 241 OK (+ `test_analytics_timeline_xml.py`, `test_analytics_scoreboard_clock.py`, fonction JS
  `boardAt` vérifiée sous node) ; CI v12-ci verte sur chaque branche avant avance rapide de main (0 échec).
- Lacunes découvertes : les lectures du tableau (observations OCR) n'enregistrent pas la version de la vidéo analysée
  (pas de `source_path` sur `AutonomousAnalysis`) — seul garde-fou : analyse en cours. Les formats de découpage autres
  que l'XML « instances » (Dartfish, LongoMatch JSON) ne sont pas lus (export CSV possible).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, version de la vidéo
  sur `AutonomousAnalysis` (lectures périmées), P3-1 (chaîne capture_turbo).

### 2026-12-04 ~16:41–17:10 UTC (passage 29)
- Faits : P1-65 (lectures du tableau et périodes d'une analyse faite sur une version antérieure de la vidéo mises de côté :
  `AutonomousAnalysis.summary_json.source_video` posé par un écouteur `before_insert`, `#staleScoreboard`), P1-66 (extraits
  et images déjà découpés décalés après insertion d'une partie), P1-67 (pré-analyse Vision antérieure signalée), P1-68
  (page de codage : candidats d'une version antérieure non proposés à la revue).
- Tests : tests purs locaux 245 OK (+ `test_analysis_source_stale.py`) ; CI v12-ci verte sur chaque branche avant avance
  rapide de main (0 échec).
- Lacunes découvertes : P3-5 (snapshot recalculé plusieurs fois par requête). Les analyses enregistrées AVANT ce passage
  n'ont pas de nom de vidéo : pour elles, rien n'est affirmé (seul garde-fou : analyse en cours).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-5, P3-1.

### 2026-12-04 ~17:41–18:20 UTC (passage 30)
- Faits : P1-69 URGENT (opentelemetry-api 1.46.0, sorti vers 17 h 30 UTC, cassait fastapi 0.165 à chaque requête : CI
  entière rouge et site Render cassé au prochain déploiement → borne `<1.46` ; utilisateur notifié), P0-10 (e) partiel
  (décalage de la tête au-dessus de l'eau corrigé par la caméra retrouvée depuis l'homographie, refus motivé sinon,
  ligne `correction_hauteur_tete` dans la qualité du suivi), P3-5 (instantané d'analyse calculé une fois par requête).
- Tests : tests purs locaux 271 OK (+ `test_analytics_head_height.py`) ; CI v12-ci rouge sur les 2 premières branches à
  cause de opentelemetry (sans lien avec le code), puis verte sur la pile rebasée sur la borne (0 échec) avant avance
  rapide de main.
- Lacunes découvertes : une dépendance non bornée peut casser le site du jour au lendemain (requirements en `>=…,<majeure`) :
  envisager un fichier de contraintes figé pour Render (P3, décision humaine : touche au déploiement). La hauteur réelle
  du centre de la tête (0,12 m supposé) reste à mesurer sur vraie vidéo.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, retirer la borne
  opentelemetry quand fastapi sera compatible, P3-1 (chaîne capture_turbo).

### 2026-12-04 ~18:40–19:35 UTC (passage 31)
- Faits : P1-70 (moment du tir : possession adverse codée entre-temps = tir non rattaché), P1-71 (contre-attaques codées
  sur la seule ligne de tir comptées, plus de « 0 contre-attaque » à côté de buts en contre-attaque), P1-72 (penalties
  obtenus/concédés ≥ tirs de penalty codés), P1-73 (x sans y : ligne refusée au lieu d'un rapport qui plante).
- Tests : tests purs locaux 254 OK (+ `test_analytics_counter_attack_floor.py`, 2 tests moment du tir) ; CI v12-ci verte
  sur chaque branche avant avance rapide de main (0 échec).
- Lacunes découvertes : exclusions obtenues codées seulement par l'issue de possession « exclusion_obtenue » restent
  signalées (P1-47) sans plancher — choix conservé. Audit des agrégats d'`analytics/` à poursuivre (même famille de
  défauts : une même action codée sur une seule des deux lignes possibles).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, retirer la borne
  opentelemetry quand fastapi sera compatible, P3-1 (chaîne capture_turbo).

### 2026-12-04 ~19:40–20:15 UTC (passage 32)
- Faits (audit des agrégats d'`analytics/`, même famille de défauts : une action codée sur une seule des deux lignes
  possibles) : P1-74 (but adverse codé sur la seule ligne de tir après une perte), P1-75 (perte codée par la seule ligne
  « perte » pour la transition défensive), P1-76 (but en supériorité codé sur la seule possession 6c5 : équipe, période,
  infériorité adverse), P1-77 (tir sans situation pendant une possession 6c5 / 5c6 / contre-attaque : situation de la
  possession reprise et comptée dans « Qualité des données »), P1-78 (feuille officielle : penalties provoqués comparés à
  part des exclusions provoquées), P1-79 (suite des temps morts : tir après une possession adverse codée exclu),
  P2-80 (contrôle : situation du tir contredisant sa possession).
- Tests : tests purs locaux 263 OK (+ 9 tests) ; CI v12-ci verte sur chaque pile avant avance rapide de main (0 échec).
- Lacunes découvertes : aucune nouvelle bloquante. La situation héritée ne s'applique qu'au codage CSV/outil
  (`load_events`) ; les tirs déjà saisis avec une situation explicite « jeu_place » ne sont jamais modifiés, même dans
  une possession 6c5 : signalés par le contrôle de cohérence P2-80.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, retirer la borne
  opentelemetry quand fastapi sera compatible, P3-1 (chaîne capture_turbo).

### 2026-12-04 ~20:40–21:20 UTC (passage 33)
- Faits (audit « non mesuré / zéro inventé » d'`analytics/`) : P1-81 (penalties codés par le seul tir de penalty : plus
  de « – » à côté du penalty tiré, rapport + export tableur), P1-82 (couverture : penalties / contres codés sur la ligne de
  tir = familles mesurées), P1-83 (passes décisives non mesurées quand aucun but ne porte sa passeuse : « – » / vide au lieu
  de « 0 » partout), P1-84 (synthèse : contre-attaques codées sur les seuls tirs, plus de « 1 contre-attaque(s) » à côté
  d'un comparatif « non codé »), P1-85 (couverture : possessions « Partiel » avec pertes seules).
- Tests : tests purs locaux 271 OK (+ `test_analytics_penalty_measured.py`, `test_analytics_assists_measured.py`, 1 test
  contre-attaque) ; CI v12-ci verte sur chaque branche avant avance rapide de main (0 échec).
- Lacunes découvertes / choix : supériorité par période mélange possessions 6c5 et exclusions selon la période (le total
  d'équipe choisit une seule source pour tout le match) — laissé tel quel, aucune des deux règles n'est clairement plus
  juste. La suppression des branches `agent/*` distantes est refusée par le proxy (403) : ~180 branches restent, à nettoyer
  par un humain. Contre-attaques codées seulement sur les tirs : restent « non codé » au comparatif (choix conservé, un
  plancher = buts donnerait 100 % trompeur).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, retirer la borne
  opentelemetry quand fastapi sera compatible, P3-1 (chaîne capture_turbo).

### 2026-12-04 ~21:40–22:30 UTC (passage 34)
- Faits (audit des agrégats d'`analytics/`, suite) : P1-86 (action codée de deux façons : plus grand des comptes PÉRIODE
  par période puis somme — pertes, contres, penalties, buts en supériorité / contre-attaque ; le total d'équipe était
  inférieur à la somme de « Dynamique par période »), P1-87 (penalty codé par la seule issue de possession
  « penalty_obtenu » : mesuré et compté, jamais attribué à une fautive), P1-88 (ratios par possession limités aux
  périodes où les possessions sont codées : plus de 200 % de pertes ; % masqué si plus de pertes que de possessions).
- Tests : tests purs locaux 276 OK (+ `test_analytics_per_period_max.py`, 1 test penalty) ; CI v12-ci verte sur chaque
  branche avant avance rapide de main (0 échec).
- Lacunes découvertes : aucune bloquante. Les occasions de supériorité gardent un choix de source unique pour le match
  (possessions 6c5 OU exclusions), contrairement aux buts désormais comptés par période — cohérent avec le choix du
  passage 33.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, retirer la borne
  opentelemetry quand fastapi sera compatible, P3-1 (chaîne capture_turbo).

### 2026-12-04 ~22:40–23:00 UTC (passage 35)
- Faits : P1-89 (+/- mesuré à 0 pour toute joueuse entrée, au lieu de « – » quand aucun but pendant son temps de jeu),
  P1-90 (moment du tir : tir adverse codé entre le début de la possession et le tir = « non rattaché »), P3-6 (Points
  clés : plus de « jeu articulé autour de la #? » sans passeuse codée).
- Tests : tests purs locaux 281 OK (+ `test_analytics_opponent_shot_and_plusminus.py`) ; CI v12-ci verte sur chaque
  commit avant avance rapide de main (0 échec).
- Lacunes / décisions : la même règle « tir adverse = perte » n'est PAS appliquée à la suite des temps morts, car
  `test_after_timeouts_counts_first_shot_of_requesting_team` attend le contraire (décision humaine notée sous P1-90).
  Entrée en double sans sortie : déjà signalée par le contrôle P1-43, temps de jeu inchangé.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 et P1-90 (décisions humaines), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, retirer
  la borne opentelemetry quand fastapi sera compatible, P3-1 (chaîne capture_turbo).

### 2026-12-04 ~23:40–00:30 UTC (passage 36)
- Faits (audit des modules de suivi vidéo d'`analytics/` peu revus : `shot_context`, `spatial`, `tracking_export`) :
  P1-91 (3D du tir : un tir sans position codée n'est plus replacé sur la joueuse la plus avancée — supposition),
  P1-92 (bloc d'équipe mesuré sur les seules images à ≥ 3 joueuses de champ suivies), P1-93 (Points clés : plus de
  « 0 % de joueuses libres » sans adversaire suivie), P1-94 (vitesses vides, pas 0,00, pour une piste sans pas exploitable).
- Tests : tests purs locaux 293 OK (+ `test_analytics_shot_context.py`, `test_analytics_spatial_block.py`, 1 test export
  suivi) ; CI v12-ci verte sur chaque branche avant avance rapide de main (0 échec).
- Lacunes / remarques : `scoreboard_clock`, `box_score`, `timeline_xml`, `pipeline` relus sans défaut net. Le rapport somme
  les pistes ≥ 10 s, l'export toutes les pistes (libellés explicites, laissé). Les gardiennes sont incluses dans les
  distances d'équipe suivies (pistes sans drapeau gardienne) — à revoir avec P0-14 (c) sur vraies vidéos.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 et P1-90 (décisions humaines), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, retirer
  la borne opentelemetry quand fastapi sera compatible, P3-1 (chaîne capture_turbo).

### 2026-12-05 ~00:40–01:00 UTC (passage 37)
- Faits : P1-69 (borne opentelemetry retirée : CI verte avec opentelemetry-api 1.46.1 + fastapi 0.165.1, seule la 1.46.0
  exclue), P1-95 (import Excel : cellules sans référence `r` lues dans la bonne colonne), P1-96 (suivi vidéo : attribution
  A/B signalée NON FIABLE quand les couleurs de bonnet ne se séparent pas — qualité, message de fin, bandeau du rapport),
  P1-97 (Tracking 3D : changement de côté à la mi-temps pour zones / moitié offensive, champ « Mi-temps » ; inconnu = dit),
  P1-98 (Tracking 3D : possession par équipe avec sa base de temps mesurée), P1-99 (rapport du match local : vitesse max
  non mesurée « — »), P1-100 (Tracking 3D : détections du tracking marquées « à vérifier »).
- Tests : tests purs locaux OK (+ `test_analytics_xlsx_no_refs.py`, `test_tracking_team_split_note.py`,
  `test_tracking3d_halftime.py`, 1 test `test_local_match_report.py`) ; CI v12-ci verte sur chaque commit avant avance
  rapide de main (0 échec).
- Lacunes / pistes : pré-remplir l'instant de mi-temps du Tracking 3D depuis la lecture du tableau ; l'export `.zip` du
  suivi n'ajoute pas l'avertissement P1-96 pour les suivis calculés avant ce passage (la qualité brute y figure) ;
  timeline XML : un groupe nommé « Note » fait perdre le nom du bouton (mineur).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 et P1-90 (décisions humaines), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p,
  P3-1 (chaîne capture_turbo).

### 2026-12-05 ~01:40–02:20 UTC (passage 38)
- Faits : P1-101 (export du suivi : attribution des équipes NON FIABLE écrite aussi pour les suivis anciens), P1-102 (mi-temps
  du suivi vidéo déduite des 4 périodes lues au tableau, source écrite, à vérifier), P3-7 (timeline XML : groupe « Note »
  ne fait plus perdre le bouton).
- Tests : tests purs locaux OK (+ `test_tracking_halftime_periods.py`, 1 test export suivi, 1 test timeline XML) ; CI v12-ci
  verte sur chaque branche avant avance rapide de main (0 échec).
- Lacunes / remarques : `analytics/advanced.py` (per_period, transitions, discipline) relu, cohérent avec les totaux.
  Pré-remplissage de la mi-temps du Tracking 3D écarté (décalage vidéo tâche/match inconnu, voir P1-102).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 et P1-90 (décisions humaines), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p,
  P3-1 (chaîne capture_turbo).

### 2026-12-05 ~02:40–03:25 UTC (passage 39)
- Faits (suite) : P1-105 (passes décisives inconnues par équipe quand ses buts ne portent jamais la passeuse).
- Faits : P1-103 (statistiques individuelles : actions d'une équipe codées sans joueuse — interceptions, pertes, contres,
  exclusions commises, tirs… — et exclusions/penalties provoqués sans joueur2 = « – » / vide au lieu de 0 pour chaque
  joueuse, rapport + `statistiques_joueuses.csv`), P1-104 (passes reçues : même règle quand aucune receveuse n'est codée).
- Tests : tests purs locaux OK (297, + `tests/test_analytics_player_unattributed.py`) ; suite complète locale : mêmes 11
  échecs / 71 erreurs d'environnement (fastapi absent) avant et après ; CI v12-ci verte sur chaque branche avant avance
  rapide de main (0 échec). Suppression des branches distantes `agent/*` refusée (403) : à nettoyer à la main.
- Lacunes / remarques : `box_score.py`, `events.py` (temps de jeu, déroulé du score, suites des temps morts/exclusions),
  `stats_export.py`, `report.insights` relus : cohérents. Lien « revoir à t » YouTube multi-parties déjà en place.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 (chaîne
  capture_turbo).

### 2026-12-05 ~03:40–04:10 UTC (passage 40)
- Faits (audit du suivi vidéo `analytics/pipeline.py`, `camera_motion`, `head_height`, `pool`, `shot_context`) : P1-106
  (pistes coupées à la moindre image manquée au pas de 0,5 s de la page Suivi : tolérance = 2 pas), P1-107 (image de
  calibration illisible = `ValueError` → partie « non mesurée » au lieu d'un échec global du suivi multi-fichiers),
  P1-108 (gardienne = près de la ligne de but ET devant le but, plus les coins), P1-109 (3D du tir : plus de « libre de
  99 m » ni d'options inventées sans adversaire suivie).
- Tests : tests purs locaux OK (318, + 4 tests suivi / 3D du tir) ; CI v12-ci verte sur chaque commit avant avance rapide
  de main (0 échec).
- Lacunes / remarques : `link_tracks` élargit encore la porte depuis un pas fixe de 0,2 s (sans effet pratique : vitesse
  nageable 3 m/s) ; `tracking3d/ball3d._fill_short_gaps(max_gap=2)` est en images (dépend de `analysis_fps`) — à revoir
  avec de vraies vidéos. Surnombre 6 m = part de TOUT le temps suivi (libellé « du temps suivi », exact).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 (chaîne
  capture_turbo).

### 2026-12-05 ~04:40–05:20 UTC (passage 41)
- Faits (audit import fichiers de stats + sécurité) : P1-110 (temps écoulé au centième « 1:00.03 » → chrono « 6:60.0 »
  rejeté), P1-111 (Excel : chrono « 0:05 » affiché h:mm lu 5 min au lieu de 5 s), P2-68 (feuille de totaux : colonne
  combinée « G/Sh » / « Buts/Tirs » au format 2/5), P2-69 (feuille de totaux : temps de jeu « 24:35 »), P2-70 (situations
  « 6x5 », « 6c4 », « 4v5 », « 5c5 »), P1-112 (Tracking 3D : lissage de la possession en durée), P1-113 (cohérence : tir
  « jeu placé » pendant une exclusion adverse).
- Audit sécurité (sous-agent, toutes les routes avec identifiant) : propriété vérifiée partout (match, tâches 3D,
  sessions vidéo, jetons station), service de fichiers sans traversée de chemin (listes blanches / `Path.name`). Seule
  remarque : en mode local (`AQUAMETRIC_LOCAL=1`) tout visiteur non connecté devient l'utilisateur local — voulu, mais
  exposé à tout le réseau local avec `START_PHONE_LAN*` (à garder en tête ; pas modifié).
- Tests : tests purs locaux OK (306 analytics + 2 tracking3d) ; CI v12-ci verte sur chaque branche avant avance rapide de
  main (0 échec).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~96 %.
- Prochaines priorités : P1-31 et P1-90 (décisions humaines), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1
  (chaîne capture_turbo). Pistes import : `video_s` Excel affiché h:mm (ambigu, laissé), assists codés en lignes séparées
  (non reliables sans deviner).

### 2026-12-05 ~05:40–06:15 UTC (passage 42)
- Faits (audit des liens vidéo et de la galerie de séquences du rapport, `deep_analysis_sequences` peu audité) : P1-114
  (match en plusieurs liens YouTube : liens « replay source », lecteurs intégrés et signets ouverts dans la bonne partie à
  l'instant local, via le nouveau `services/video_moment.py` ; instant hors des parties calées = aucun lien), P1-115
  (galerie : événement non CONFIRMED/VERIFIED = « Candidat », jamais « Événement confirmé »).
- Tests : tests purs locaux OK (306 analytics + `tests/test_youtube_parts_window.py`) ; CI v12-ci : 1er essai P1-114 rouge
  (j'avais resserré `youtube_parts.locate`, contraire à la décision P2-17 testée par `test_video_links_open_the_right_youtube_part`
  → annulé, règle P2-17 conservée), puis verte sur chaque branche avant avance rapide de main.
- Lacunes / remarques : `test_tactical_study_pack_v125` inspecte le source (nom `timestamped_video_url` → `moment_url(match`,
  même exigence). `moment_url` fait une requête par appel (≤ 72 par page) : acceptable ; passer `parts=` si besoin.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~97 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 (chaîne
  capture_turbo).

### 2026-12-05 ~06:40–07:30 UTC (passage 43)
- Faits (audit des services non encore revus du parcours : `match_statistics` du « Workspace détaillé »,
  `audio_whistle`, `scoreboard_ocr`, `team_scoring_patterns`, `video_parts`) : P1-116 (workspace : candidats non
  confirmés jamais comptés, plus de repli « tous les événements » ; note 50.0 de compatibilité masquée), P1-117 (OCR :
  chrono à dixièmes « 0:45.3 » / « 45.3 » jamais lu comme score), P1-118 (habitudes de marque : porte `verified_events`),
  P2-71 (long sifflet = un seul candidat), P2-72 (multi-fichiers réencodés : le son est gardé → sifflets détectables),
  P2-73 (multi-fichiers réencodés : 1080p conservé au lieu de 720p).
- Tests : tests purs/ffmpeg locaux OK (nouveaux : `test_match_statistics_gate`, `test_scoreboard_tenths_clock`,
  `test_audio_whistle_merge`, `test_video_parts_audio`, `test_team_scoring_patterns_gate`) ; CI v12-ci : 1er essai P1-116
  rouge (mon test cherchait « <b>50.0</b> » alors que l'efficacité de tir légitime vaut 50.0 → test ciblé sur la carte de
  la joueuse), puis verte avant chaque avance rapide de main.
- Lacunes / remarques : P3-6 (autres lecteurs de `match.events` sans porte, sans effet aujourd'hui). OCR : le chrono des
  30 s dans le même rectangle que le score reste ambigu. `test_ocr_lazy_preprocessing` échoue localement faute de
  `rapidocr_onnxruntime` (environnement, vert en CI).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~97 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-6, P3-1.

### 2026-12-05 ~07:40–08:25 UTC (passage 44)
- Faits (porte de preuve unique, suite P3-6) : P3-6 (porte `verified_events` dans `player_deep_metrics`,
  `build_player_premium_metrics`, `player_match_breakdown`, `team_performance_report`, `_measurement_matrix`), P2-74
  (tableaux joueuses séance vidéo / workspace : lecture `statboard` erronée sur un dict plat, lignes vides pour candidats
  seuls, attribution « X sur Y » et API player-metrics sur événements confirmés), P1-119 (médias de preuve et signets
  automatiques : jamais titrés « événement confirmé » pour un candidat).
- Tests : suite locale identique avant/après (11 échecs + 72 erreurs de collecte préexistants = absence de fastapi/
  sqlalchemy/rapidocr en local) + nouveaux tests purs OK ; CI v12-ci verte sur chaque commit (cb7c386, 18e0982, f6acfdd,
  8ee6053) avant avance rapide de main. Un commit humain (`877335a`, CSS seul) est arrivé entre-temps : rebase sans conflit.
- Lacunes / remarques : `premium_product_routes` (fiche premium par joueuse) liste encore une joueuse n'ayant que des
  candidats (avec ses séquences libellées « Candidat ») — jugé acceptable (revue). Plus aucun calcul statistique ne lit
  `match.events` sans porte (restent : correspondance séquence→joueuse, signets).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~97 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 (chaîne
  capture_turbo).

### 2026-12-05 ~08:40–09:30 UTC (passage 45)
- Faits (audit des liens YouTube : construction des liens « revoir à t », formulaire multi-liens, mode invité) : P1-120
  (lien partagé « à l'instant » `&t=465s` : instant remplacé au lieu d'un `t` en double ignoré ; embed/shorts/live/nocookie
  convertis en `watch?v=…&t=` ; `/video/at?t=inf` = 500 corrigé), P1-121 (autres liens YouTube annotés « (partie 2) » /
  « Q2 : » refusés en 400 à cause d'un découpage à chaque espace), P2-75 (mode invité : lien sans https:// accepté).
- Tests : nouveaux tests purs locaux OK (`test_video_timestamp_links`, `test_youtube_parts_window`) ; CI v12-ci verte sur
  chaque commit (7104404, d2c0600, 6f61f9e, f5f2ddd) avant avance rapide de main. Suppression des branches `agent/*`
  refusée (403) : elles restent sur le dépôt, sans effet.
- Lacunes / remarques : changer la liste des parties YouTube après codage décale les instants des parties suivantes sans
  avertissement (à vérifier, cf. P1-65 pour les vidéos importées). P3-1 toujours trop risqué sans FastAPI local.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, vérifier le point
  « parties YouTube modifiées après codage », P3-1.

### 2026-12-05 ~09:40–10:10 UTC (passage 46)
- Faits (point ouvert du passage 45 « parties YouTube modifiées après codage », confirmé) : P1-122 (codage recalé sur la
  nouvelle liste, vidéo codée retirée refusée sauf force), P1-123 (événements manuels + décalage Tracking 3D rattaché),
  P1-124 (brouillon local d'une autre liste non restauré).
- Tests : tests purs locaux OK (310 analytics + `test_youtube_parts_remap`) ; CI v12-ci verte sur chaque branche
  (`agent/p1-122`, `agent/p1-123`, `agent/p1-124`) avant avance rapide de main.
- Lacunes / remarques : les `MediaArtifact` d'une capture navigateur d'un match multi-liens ne sont pas recalés (instants
  supposés locaux à leur capture, recalés à l'affichage par `aggregate_captures` — à vérifier sur un vrai match). Ajouter une
  vidéo AVANT une vidéo codée exige d'abord de relever sa durée : l'ordre conseillé (ajout en fin puis réordonnancement après
  ouverture des deux) est dit dans le message 409.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, vérification des
  `MediaArtifact` de captures multi-liens, P3-1.

### 2026-12-05 ~10:40–11:20 UTC (passage 47)
- Faits (point ouvert du passage 46 « captures multi-liens non recalées », confirmé) : P1-125 (captures d'onglet par
  partie recalées quand la liste des parties change ; vidéo retirée = capture détachée hors rapport ; ligne créée après un
  changement de liste suit la vidéo capturée), P1-126 (durée de partie notée = durée entière lue par le lecteur, plus la fin
  d'une portée manuelle ; capture de la partie n démarrée à l'instant de SON lien et non de celui de la partie 1).
- Tests : tests purs locaux OK (`test_youtube_parts_remap` 6, `test_analytics_youtube_parts`, `test_youtube_parts_window`) ;
  CI v12-ci verte sur `agent/p1-125` (08de2a1, 89817a7) et `agent/p1-126` (7d257b8) avant avance rapide de main.
- Lacunes / remarques : les instants des candidats d'une capture sont supposés absolus dans la vidéo de la partie (lecture
  depuis `sourceStart`) — à confirmer sur une vraie capture d'une partie démarrée à `&t=`. P3-1 toujours trop risqué sans
  FastAPI local.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~11:40–12:35 UTC (passage 48)
- Faits (audit de justesse des statistiques codées, par comparaison total du match ↔ « Dynamique par période » et
  fuzzing de `compute`/`generate_report`/`merge_csv_files`) : P1-127 (occasions de supériorité / infériorité et
  contre-attaques comptées période par période : 1/2 au total contre 0/2 + 1/3 par période), P1-128 (penalties exclus des
  zones de tir, de la distance moyenne et du constat « à moins de 5 m »), P1-129 (situation d'un tir héritée de sa
  possession seulement dans les 35 s et sans tir adverse entre les deux).
- Tests : 314 tests purs analytics OK localement ; suite locale complète = mêmes 11 échecs / 74 erreurs d'environnement
  (FastAPI absent) avant et après ; CI v12-ci verte sur `agent/p1-127`, `agent/p1-128`, `agent/p1-129` avant avance rapide.
- Fuzzing (6 000 journaux aléatoires valides) : aucun plantage du rapport ; invariants vérifiés après P1-127 — somme des
  périodes = total pour buts, buts/occasions en supériorité, pertes, possessions, arrêts ; % entre 0 et 100 ; contre-attaques
  du comparatif = celles des transitions. Fusion de fichiers par période (colonne `periode` ou nom Q1.csv) = fichier unique
  sur 2 000 cas. Scripts non versionnés (à refaire si besoin : générateur dans le journal du passage 48).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 ; poursuivre
  l'audit croisé des sections du rapport statistique (joueuses ↔ équipe, gardiennes ↔ arrêts d'équipe).

### 2026-12-05 ~12:40–13:20 UTC (passage 49)
- Faits (audit croisé joueuses ↔ équipe ↔ gardiennes, puis cohérence des sections quand une période manque au codage) :
  P1-130 (aucune passe décisive sur un but de penalty, saisie `/codage` sans question de passeuse sur penalty), P1-131
  (temps en tête / plus longue période sans marquer non mesurés à travers une période non codée), P1-132 (constats
  « chaque période codée » / séries partielles), P1-133 (période non codée grisée sur la courbe du score), P1-134 (colonne /
  ligne « non codée » dans les tableaux par période), P1-135 (temps de jeu et +/- non mesurés à travers une période non
  codée), P1-136 (exclusion suivie d'un but : penalties exclus dans la liste comme dans le résumé). Libellé « Issue non
  codée » pour une possession sans issue.
- Tests : 326 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-130`, `agent/p1-131`, `agent/p1-132`,
  `agent/p1-135` (contient 133-134), `agent/p1-136` avant avance rapide de main.
- Fuzzing (3 000 journaux aléatoires) : invariants joueuses ↔ équipe tenus (somme des buts / tirs / exclusions / pertes /
  contres des joueuses ≤ total d'équipe, arrêts des gardiennes ≤ arrêts d'équipe, passes décisives des joueuses = total
  d'équipe, provocations ≤ exclusions + penalties obtenus) ; aucun « None » / « nan » dans le HTML. Générateur : voir journal
  du passage 48 (colonnes + gardienne).
- Lacunes / remarques : double « entrée » sans sortie (titulaires recodés à chaque période) fait repartir le temps de jeu de
  la 2e entrée — signalé (P1-43) mais la valeur affichée reste une hypothèse ; à trancher (garder la 1re entrée ?) avec
  l'utilisateur. Rapport stats toujours construit depuis le CSV (clés de période entières) : si un jour il l'est depuis un
  instantané JSON, vérifier `per_table` (tri périodes int/str).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 ; audit de la page
  résultat (`analysis_result_clean_v2`) avec un codage partiel (périodes manquantes) pour la même cohérence.

### 2026-12-05 ~13:40–14:10 UTC (passage 50)
- Faits (audit de la page résultat avec un codage partiel, puis décision sur le point ouvert P1-43) : P1-137 (bandeau de
  tête « score codé » signalé partiel quand des périodes réglementaires ne sont pas codées), P1-138 (entrée en double : temps
  de jeu continu depuis la 1re entrée, cohérent avec le +/- ; toujours signalé « à vérifier »).
- Tests : 328 tests purs analytics OK localement (dont `test_analytics_double_entry.py`) ; CI v12-ci verte sur
  `agent/p1-137` (a89c412) et `agent/p1-138` (cc71f63) avant avance rapide de main.
- Lacunes / remarques : le reste de la page résultat avec codage partiel est cohérent (avertissement `#missingPeriods`,
  contrôle de score P1-60, rapport portable). Compteur interne `entrees` compte aussi les entrées en double (non affiché).
  Ordre but / remplacement au même chrono = ordre du fichier (ambigu, non tranché).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~14:40–15:10 UTC (passage 51)
- Faits (feuilles de totaux en plusieurs fichiers, entrée « multi-fichiers ») : P2-81 (feuille sans colonne equipe : équipe
  lue sur un titre de bloc qui la nomme exactement ou sur le nom du fichier / de la feuille — feuille officielle en un bloc
  par équipe), P2-82 (même joueuse dans deux fichiers : colonnes complémentaires réunies, valeurs différentes refusées et
  listées ; « Ajouter » complète la feuille enregistrée au lieu de la remplacer ; feuille sans colonne buts reconnue),
  P2-83 (écarts feuille ↔ codage expliqués quand des périodes ne sont pas codées), P2-84 (temps de jeu impossibles signalés).
- Tests : 335 tests purs analytics OK localement ; fuzzing `parse_files` (20 000 feuilles aléatoires, sans plantage,
  buts ≤ tirs tenu) ; CI v12-ci verte sur `agent/p2-81` (a504602), `agent/p2-82` (9855fc5, après un 1er échec corrigé :
  fichier d'exclusions seules non reconnu comme feuille de totaux) et `agent/p2-84` (43656cd) avant avance rapide de main.
- Remarque environnement : la suppression des branches distantes `agent/*` est refusée (403 du proxy) depuis ce passage ;
  les branches `agent/p2-81`, `agent/p2-82`, `agent/p2-84` restent (déjà fusionnées, sans risque).
- Lacunes : feuilles officielles où les deux équipes sont côte à côte (deux tableaux horizontaux) non lues ; lien
  YouTube `/watch/ID` ou `/v/ID` (formats rares) non reconnus.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~15:40–16:10 UTC (passage 52)
- Faits (lacunes notées au passage 51) : P2-85 (liens YouTube `/v/ID` et `/watch/ID` reconnus côté serveur, benchmark,
  Tracking 3D et page de capture navigateur ; lien horodaté standard `watch?v=ID&t=…`), P2-86 (feuille officielle aux deux
  équipes côte à côte découpée par tableau ; avant, la 2e colonne « Buts » écrasait silencieusement la 1re ; statistique en
  double non découpable = refus explicite).
- Tests : 339 tests purs analytics + `test_tracking3d_fusion` OK localement ; fuzz 20 000 feuilles sans plantage ;
  CI v12-ci verte sur `agent/p2-85` (9ff98a8) et `agent/p2-86` (22f5225 puis 8e36a70) avant avance rapide de main.
- Lacunes : Excel avec cellules fusionnées pour le titre d'équipe (valeur seulement dans la 1re cellule) fonctionne ;
  titre d'équipe centré au milieu du tableau (cellule non en 1re colonne) aussi, tant qu'il est seul dans sa plage.
  Rien de nouveau découvert hors vidéo réelle.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~16:40–17:15 UTC (passage 53)
- Faits (sondage de l'import CSV d'événements avec des exports réels anglais / tableurs / feuilles de club) : P2-87 (chrono
  « h:mm:ss » de Google Sheets / Excel lu, messages lisibles pour un chrono illisible et une colonne « Time » ambiguë),
  P2-88 (« Penalty » + issue de tir = tir de penalty), P2-89 (vocabulaire français : dehors, à côté, barre, sur le poteau,
  exclusion 20s, nage d'engagement ; mots ambigus toujours refusés et listés).
- Tests : 343 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-87` (702f545), `agent/p2-88` (f430804),
  `agent/p2-89` (f7e9481) avant avance rapide de main.
- Lacunes notées (non faites, ambiguës sans information supplémentaire) : colonne équipe « Home/Away » ou « Blanc/Bleu »
  (il faudrait savoir quelle équipe reçoit) ; « Brutality » (exclusion + penalty) ; « Penalty obtenu » en type (équipe à
  inverser) ; nom d'équipe avec préfixe de club (« CN Granville » vs « Granville ») refusé par conception.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 ; éventuellement
  champ « équipe à domicile » pour traduire Home/Away sans deviner.

### 2026-12-05 ~17:30–18:10 UTC (passage 54)
- Faits (lacunes d'import notées au passage 53) : P2-90 (colonne équipe « Home / Away » traduite grâce au nouveau champ
  « Notre équipe » sur les 3 formulaires d'import ; sans lui, rejet expliqué), P2-91 (fautes obtenues codées comme type →
  faute de l'autre équipe, joueuse en « provoquée par »), P2-92 (brutalité = exclusion + penalty concédé), P2-93 (colonne
  équipe en couleur de bonnet, même champ).
- Tests : 357 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-90` (baa6500 puis af14e4e, et commit P2-93)
  avant avance rapide de main. Test de route `test_import_home_away_column_needs_and_uses_our_venue` (CI).
- Lacunes : la colonne « score » d'un export (contrôle P1-53) pourrait utiliser le réglage domicile / extérieur pour fixer
  l'ordre (convention « domicile-extérieur » non garantie : laissé à l'heuristique actuelle, volontairement) ; nom d'équipe
  avec préfixe de club toujours refusé par conception.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~18:40–19:20 UTC (passage 55)
- Faits (sondage de l'import CSV avec des exports anglais / feuilles de club, suite) : P2-94 (arrêt codé sur la ligne de la
  gardienne, sans double compte), P2-95 (situation entre parenthèses dans le type), P2-96 (colonne « Phase » ignorée sans le
  dire → situation ; en-têtes « Q », « # », « Goalie » ; « 5m penalty », « Hit post »), P2-97 (minutes / secondes séparées
  expliquées).
- Tests : 369 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-94` (76eb60d, ea27fad, 769ec0b) avant avance rapide de main.
- Lacunes : « Offensive foul » (faute ordinaire de l'attaquante = perte ?) toujours refusé (ambigu) ; « Missed shot » en type
  refusé (arrêté ou hors cadre ?) alors que l'issue « Missed » = hors cadre (choix P2-50, à confirmer par l'utilisateur).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~19:40–20:30 UTC (passage 56)
- Audit : fuzzing du moteur de statistiques (`events.compute` + `report.build`, 10 000 matchs aléatoires : pourcentages
  0–100, buts ≤ cadrés ≤ tirs, supériorités, contre-attaques, passes décisives, somme par période = total, arrêts + buts
  adverses = cadrés adverses, chronologie = score) et de l'invariance multi-fichiers (même match découpé en un fichier par
  période, lignes mélangées, sans colonne période ou en « ; » = mêmes statistiques) : aucun écart trouvé. Puis sondage de
  l'import avec des exports anglais.
- Faits : P1-139 (faute d'issue « Drawn / Obtenue » comptée COMMISE par l'équipe de la ligne — inversée — corrigée, et
  contrôle de cohérence pour les codages déjà enregistrés), P2-98 (faute offensive = perte, exclusion offensive), P2-99
  (« Penalty conceded / won », « Ball lost », « Shot clock violation », « Sprint won », « Swim off lost », « Shot on goal »,
  « Saved by GK »), P2-100 (« Goal » + situation en colonne issue), P2-101 (lignes « Assist » rattachées au but), P2-102
  (en-têtes « N° », « Player # », « Assisted by », « Remaining », « Event result »… — les deux premiers étaient ignorés
  sans le dire), P2-103 (colonnes non lues listées après l'import), P2-104 (« Exclusion (20 sec) »).
- Tests : 382 tests purs analytics OK localement ; fuzz `merge_csv_files` (4 000 fichiers au vocabulaire mélangé) sans
  plantage ; CI v12-ci verte sur `agent/p2-98` (3b3d01a, c2913e1, 66cf451, 4360c25, 266a24a) avant avance rapide de main.
- Lacunes : passe décisive sur sa propre ligne rattachée seulement dans le même fichier ; « On target » / « Missed shot »
  en type toujours refusés (ambigus) ; « Club » non repris comme équipe.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~20:40–21:30 UTC (passage 57)
- Audit : fuzz cohérence export tableur (3 000 matchs : somme par joueuse ≤ total d'équipe pour buts, tirs, cadrés, passes
  décisives, exclusions, interceptions, sprints) sans écart ; puis recherche des actions codées « des deux côtés » (une
  feuille par équipe, ou une ligne par point de vue) : trois doubles comptes trouvés.
- Faits : P2-105 (passe décisive rattachée au but d'un autre fichier), P2-106 (« Club » = équipe en dernier recours),
  P1-140 (arrêt de gardienne d'un autre fichier = second tir compté), P1-141 (faute codée obtenue ET commise = deux
  exclusions/penalties, même dans un seul fichier), P1-142 (contrôle de cohérence pour les codages déjà enregistrés),
  P1-143 (sprint perdu + gagné = deux sprints), P2-107 (« Goal against » / « But encaissé » = but adverse fusionné).
- Tests : 389 tests purs analytics OK localement ; fuzz `merge_csv_files` multi-fichiers (3 000 imports) sans plantage ;
  CI v12-ci verte sur `agent/p2-105` (f49896c, 1ad0415, 2096e8f) avant chaque avance rapide de main.
- Lacunes : faute commise SANS fautive + même faute « obtenue » au même instant non fusionnée (prudence : double exclusion
  possible) — le contrôle 0c ne la signale pas non plus ; « G/A » d'une feuille de totaux lu buts/tentatives (convention
  des feuilles World Aquatics) alors que d'autres sports l'emploient pour buts/passes : à confirmer par l'utilisateur.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~21:40–22:30 UTC (passage 58)
- Audit : lacune du passage 57 (faute anonyme + faute « obtenue »), puis fuzz de la lecture des feuilles de totaux
  (`box_score.parse_files`, 4 000 feuilles aléatoires : aucun plantage) et sondage de cas réels (tirets, DNP, colonnes
  WA « TF », temps de jeu Excel) : trois défauts de justesse / lisibilité trouvés.
- Faits : P1-144 (contrôle 0d : faute commise anonyme + même faute obtenue au même instant signalée, jamais fusionnée),
  P1-145 (case « - » / « DNP » = non renseignée au lieu de rejeter toute la ligne ; plus de message Python brut ;
  « 2 of 5 » lu), P2-108 (colonnes non lues d'une feuille de totaux listées), P1-146 (temps de jeu Excel « 24:35 » au
  format heure lu 1,02 min → 24,58 min).
- Tests : 395 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-144` (32fe1ac, c972cf6, bf6f925, puis
  commit P1-146) avant chaque avance rapide de main.
- Lacunes : « TF » (turnover fouls) et « EX » des feuilles World Aquatics non traduits (sens à confirmer par
  l'utilisateur : TF = une partie des pertes ; EX = exclusions commises ?) ; case composée « 2/5 (1) » refusée.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~22:40–23:30 UTC (passage 59)
- Audit : feuilles de totaux au format World Aquatics — légende officielle vérifiée (waterpolo.sportresult.com, MUSA.pdf
  WCH2023) pour trancher la lacune « EX / TF » du passage 58 : EX = exclusion définitive S/N (pas un total), bloc
  « Personal Fouls » = types d'exclusion commises + P = faute de penalty, SP = « gagnés/disputés ».
- Faits : P1-147 (SP « 2/3 » rejetait toute la ligne de la joueuse), P2-109 (types d'exclusion additionnés, P = penalty
  concédé, EX/RB expliqués dans les colonnes non lues), P2-110 (PDF refusé avec la marche à suivre), P2-111 (buts/tirs en
  supériorité, penalty, contre-attaque lus).
- Tests : 401 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-147` avant chaque avance rapide de main.
- Lacunes : lecture directe des PDF officiels non tentée (pas de PDF de test, dépendance à ajouter) ; « TF » absent de la
  légende officielle (non traduit) ; buts en supériorité de la feuille non comparés au codage.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-05 ~23:40–00:10 UTC (passage 60)
- Audit : lacune du passage 59 (buts en supériorité de la feuille jamais rapprochés du codage).
- Faits : P2-112 (buts par situation — supériorité, penalty, contre-attaque — comparés au codage au total d'équipe ; tirs
  par situation aussi quand le codage contient des tirs non marqués ; jamais d'écart inventé si le codage ne saisit pas les
  situations ou si la feuille a des cases vides).
- Tests : 403 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-112` (57b07b7, 2df94a5) avant avance rapide de main.
- Lacunes : case composée « 2/5 (1) » toujours refusée (sens à confirmer) ; « TF » non traduit ; lecture directe des PDF
  officiels non tentée.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P1-31 (décision humaine), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~00:40–01:05 UTC (passage 61)
- Audit : fuzz cohérence par période (3 000 matchs : somme des périodes = total d'équipe pour buts, tirs, pertes,
  supériorités, exclusions obtenues) sans écart ; fuzz rapport complet `cli.generate_report` (1 500 matchs avec
  prolongations, tirs au but, positions, gardiennes) sans plantage ; puis fuzz des messages d'import (`merge_csv_files`,
  4 000 fichiers aléatoires) et sondage d'exports « à la française » : plusieurs lignes rejetées à tort ou messages bruts.
- Faits : P1-148 (x / y « 3,5 » rejetés avec message Python), P1-149 (période « 1.0 » rejetée ; messages période vide /
  illisible / colonne absente), P1-150 (chrono « 0:05,3 »), P1-151 (bonnet « 7.0 » ≠ « 7 » : joueuse dédoublée), P2-113
  (vocabulaire français non ambigu : tir non cadré, but marqué, bloc, exclusion définitive), P2-114 (en-têtes français longs
  des feuilles de totaux). P1-31 : correction trouvée dans la PR #111 (verte), en attente de fusion humaine.
- Tests : 429 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-148` avant chaque avance rapide de main.
- Lacunes : position « 3.5 m » (unité écrite) toujours rejetée (message clair) ; bonnet + nom dans une case (« 7 Dupont »)
  non fusionné avec « 7 » ; « Exclusions subies » / « exclusion subie » : sens ambigu (côté app_bridge, lu « obtenue »
  depuis P2-91 — à confirmer par l'utilisateur).
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~01:40–02:20 UTC (passage 62)
- Audit : lacunes du passage 61 (unité « 3.5 m », case « 7 Dupont ») puis sondage du vocabulaire d'exports anglais /
  World Aquatics (types, issues, périodes, en-têtes de feuilles de totaux) : plusieurs écritures non ambiguës rejetées.
- Faits : P1-152 (unité écrite m / s), P1-153 (bonnet + nom dans une case ; nom conservé dans la feuille de totaux),
  P2-115 (buts Action / Extra / 5m / Centre / Counter), P2-116 (en-têtes anglais longs des feuilles de totaux), P2-117
  (période « Penalties » / « Shoot-out »), P2-118 (issues « Scored », « Over », « Bar », « Block », « Keeper save »).
- Tests : 444 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-152` avant chaque avance rapide de main.
- Lacunes : « Kickouts » / « Ejections » seuls, « Blocked shots », issues « Off » / « On target » / « Sauvé » / « Raté »,
  types « Rebound » / « Contra foul » : sens à confirmer par l'utilisateur avant toute traduction. « Exclusion subie » toujours
  ambigu.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~02:40–03:20 UTC (passage 63)
- Audit : fuzz d'invariants du moteur (3 000 matchs aléatoires × plusieurs graines : buts par situation ≤ buts, somme des
  périodes = total pour buts / tirs / arrêts / pertes / possessions / exclusions / supériorités, symétrie exclusions et
  penalties, % dans [0, 100], minutes ≤ durée, gardiennes, passes) ; fuzz fusion multi-fichiers (fichier entier = deux
  moitiés = ordre inversé = fichier doublé) sans écart ; fuzz HTML du rapport complet (None / nan / % > 100 / accolades)
  sans défaut ; fuzz `validate_payload` (20 000 charges) sans plantage ; relecture du chemin « rapport sans codage ».
- Faits : P1-154 (buts en supériorité / contre-attaque / infériorité / après perte plafonnés par le score retenu, ~5 % des
  matchs aléatoires touchés), P1-155 (tirs hors du bassin exclus des zones, distances, cartes), P1-156 (vidéo longue sans
  fenêtres détectées : 4 périodes égales au lieu d'entasser en P4 à 0:00), P1-157 (2–3 fenêtres détectées : périodes
  suivantes approximées), P1-158 (feuille de totaux : buts par situation selon la même règle que le rapport).
- Tests : 456 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-154`, `agent/p1-155`, `agent/p1-156`,
  `agent/p1-157` avant chaque avance rapide de main (P1-158 : voir commit suivant). Suppression des branches `agent/*`
  impossible depuis cette session (push --delete coupé, API refusée) : elles s'accumulent, à nettoyer par l'utilisateur.
- Lacunes : prolongations détectées au tableau (5e/6e fenêtre) tronquées à 4 par `usable_period_bounds` (détecteur non
  vérifié au-delà de 4 : laissé) ; termes ambigus du passage 62 toujours en attente de l'utilisateur.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~03:40–04:15 UTC (passage 64)
- Audit : lecture « à l'œil » de deux rapports complets générés (match sans possessions ; match avec possessions, passes,
  entrées/sorties) pour chercher des chiffres illogiques plutôt que des plantages ; fuzz passes décisives (1 500 matchs :
  passes déc. d'équipe ≤ buts hors penalty, = buts portant une passeuse).
- Faits : P1-159 (passe décisive à soi-même jamais comptée), P1-160 (« Actions défensives » marquée partielle quand
  interceptions / duels ne sont pas codés), P1-161 (contrôle supériorité : message par période, plus de totaux trompeurs),
  P1-162 (passe décisive déduite de la passe codée vers la buteuse ≤ 5 s avant le but).
- Tests : 468 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-159` (a369b18) avant avance rapide de main ;
  P1-160 à P1-162 : CI sur a4f050e avant avance rapide (voir commits).
- Lacunes : équipe qui code ses passes, but sans passe codée juste avant = « 0 passe déc. » (indiscernable d'une action
  individuelle) ; termes ambigus du passage 62 et « exclusion subie » toujours en attente de l'utilisateur.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~04:40–05:05 UTC (passage 65)
- Audit : P0/P1 restants tous bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion humaine).
  Angle nouveau : sécurité et robustesse des fichiers téléchargés / importés plutôt que justesse des chiffres. Sondage
  injection de formules dans les CSV, fuzz binaire (4 000 classeurs .xlsx / XML / CSV UTF-16 altérés) sur
  `merge_csv_files`, fuzz texte (6 000 feuilles de totaux) sur `box_score.parse_files`, XSS des noms importés dans le
  rapport (échappés : OK), noms de fichiers d'export et chemins de session de capture (OK), messages d'erreur visibles.
- Faits : P1-163 (formules neutralisées dans les CSV joueuses / équipes / périodes, ZIP, suivi local, fusion IA),
  P1-164 (.xlsx endommagé / chiffré / compression exotique : message au lieu d'une erreur 500 — 12 plantages trouvés
  par le fuzz, 0 après), P3-8 (messages d'import vidéo en français), P3-9 (erreurs de capture YouTube en français).
- Tests : 474 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-163` (f7123be puis 349b3a3),
  `agent/p3-8` (903700d), `agent/p3-9` (b765402) avant chaque avance rapide de main.
- Lacunes : `/statistiques.csv` (codage brut réimportable) non neutralisé volontairement ; .mkv / .avi refusés à
  l'import vidéo ; après connexion, retour au tableau de bord et non à la page demandée (`next` ignoré) ; 404
  « Match not found » encore en anglais (4 routes) et routes historiques de `main.py` en anglais.
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, retour
  vers `next` après connexion, P3-1.

### 2026-12-06 ~05:40–06:10 UTC (passage 66)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111, fusion humaine). Reprise
  des lacunes notées au passage 65 (retour après connexion, messages en anglais).
- Faits : P1-165 (retour vers la page demandée après connexion, sans redirection ouverte), P3-10 (404 « Match
  introuvable. »), P3-11 (messages d'erreur visibles des routes de capture et de `main.py` en français).
- Tests : 477 tests purs analytics + `test_safe_redirect.py` OK localement ; CI v12-ci verte sur `agent/p1-165` (86598dd)
  et `agent/p3-10` avant avance rapide de main ; `agent/p3-11` : 1er essai ROUGE (un test attend « does not belong »,
  repéré trop tard par un grep tronqué) → message remis en anglais, CI verte sur 9ece89c avant avance rapide.
- Lacunes : pages connexion / inscription et « Invalid credentials. » en anglais (« valid email » attendu par un test) ;
  .mkv / .avi refusés (accepter demanderait une conversion ffmpeg en .mp4 pour la lecture dans le rapport : à faire
  proprement, pas seulement élargir la liste) ; passes décisives non distinguées « non codées » vs « action
  individuelle ».
- Avancement estimé : fichier unique ~97 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, import
  .mkv / .avi avec remux / conversion .mp4, P3-1.

### 2026-12-06 ~06:40–07:15 UTC (passage 67)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111, fusion humaine). Reprise
  des lacunes du passage 66 (.mkv / .avi refusés, pages de connexion en anglais, passes décisives « 0 » ambiguës).
- Faits : P2-119 (import .mkv / .avi / .mts / .mpg / .wmv… accepté et converti en .mp4 avant l'analyse : remux sans perte
  ou réencodage H.264, fichier unique / parties / ajout), P3-12 (connexion / inscription en français), P2-120 (part des
  buts avec passe décisive codée, buts sans passeuse signalés « indiscernables »).
- Tests : 494 tests purs (analytics + vidéo ffmpeg) OK localement ; CI v12-ci 1er essai ROUGE (2 tests passent un
  `SimpleNamespace` sans `video_path` à `_upload_analysis`) → helper rendu tolérant (`getattr`), CI relancée sur
  `agent/p2-120` avant avance rapide de main.
- Lacunes : .mov / .mp4 en HEVC (iPhone) acceptés tels quels — lecture navigateur non garantie partout (convertir
  demanderait un réencodage coûteux sur Render : à décider) ; conversion faite dans la tâche de fond sans progression
  chiffrée (message seul).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, HEVC, P3-1.

### 2026-12-06 ~07:40–08:10 UTC (passage 68)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle nouveau : relecture critique de rapports stats générés sur 3 matchs synthétiques (codage minimal ;
  possessions + entrées / sorties ; penalties, temps mort, prolongations, tirs au but) pour traquer les phrases
  affirmant plus que les données. Reprise des lacunes vidéo du passage 67 (HEVC, progression de conversion).
- Faits : P2-121 (message français sous tout lecteur vidéo illisible : HEVC, fichier absent), P1-166 (plaque tournante
  et « zone la plus rentable » plus citées sans base), P1-167 (« tirs forcés » après 20 s seulement s'ils réussissent
  moins que les tirs précoces), P1-168 (supériorité « – » quand seules des situations penalty / contre-attaque sont
  codées), P2-122 (« Prol. 1 / Prol. 2 »), P3-13 (« jamais en tête »), P2-123 (pourcentage de conversion vidéo,
  fichier unique et parties).
- Tests : 482 tests purs analytics + vidéo ffmpeg OK localement ; `test_convert_parts_progress_p2_123.py` vérifié
  localement par extraction des fonctions (fastapi absent) ; CI v12-ci verte sur `agent/p2-121` (84524b0, dfee751,
  4f74dd4, 3b3648f) avant chaque avance rapide de main.
- Lacunes : la durée par défaut d'une prolongation reste celle d'une période (8 min) — les règlements varient
  (souvent tirs au but directs, ou 2 × 3 min) : à paramétrer par compétition ; contrôles de cohérence ne signalent pas
  une possession « superiorite » sans exclusion adverse dans les 20 s (seulement les tirs) ; HEVC non réencodé (choix
  documenté P2-121).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, durée des
  prolongations par compétition, P3-1.

### 2026-12-06 ~08:40–09:30 UTC (passage 69)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111, fusion humaine). Angle :
  lacunes du passage 68 + relecture critique de deux rapports synthétiques (tirs + exclusions seuls, jeunes 4 × 7 min ;
  codage complet possessions / passes / entrées).
- Faits : P1-169 (possession 6c5 / 5c6 sans exclusion correspondante signalée), P2-124 (issues de tir françaises
  « bloqué », « parade », « arrêté par la gardienne »… ; liste attendue dans le message d'erreur), P1-170 (couverture
  « Partiel » quand interceptions / duels ou contre-attaques ne sont pas codés, comme le comparatif), P3-14 (infobulles
  des cartes de tirs en français), P1-171 (« zones à faible rendement » présentées comme référence générale), P2-125
  (durée de période probablement trop longue signalée). Durée des prolongations : déjà réglable (lacune 68 close).
- Tests : 489 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-169` (beb99b6, 258a641, 144632b,
  1f3310a, 635c273) avant chaque avance rapide de main.
- Lacunes : individuels « Contres – » alors que l'équipe a des contres lus sur les tirs (contreuse inconnue : normal,
  mais la légende « non codé » pourrait dire « contreuse non codée ») ; « Finition ±x buts » est à somme nulle entre les
  deux équipes (référence = le match lui-même) : à expliciter ou remplacer par une référence externe.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~09:40–10:05 UTC (passage 70)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacunes du passage 69 + relecture d'un rapport synthétique aléatoire (tirs localisés, exclusions,
  pertes, interceptions ; incohérences volontaires) — les contrôles de cohérence signalent bien les tirs « supériorité »
  sans exclusion, les actions après 3e faute et les « jeu placé » en surnombre probable.
- Faits : P1-172 (référence de finition dite « interne aux deux équipes », écart masqué sans tirs adverses localisés),
  P2-126 (« Contres – » expliqué : contreuse non codée).
- Tests : 491 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-172` (edcfdb4) avant avance rapide de main.
- Lacunes : « zone la plus rentable (≥ 4 tirs) » peut désigner une zone à 25 % (1/4) quand c'est la seule autre zone
  à ≥ 4 tirs — vrai mais peu informatif (envisager un seuil de réussite ou « n faible ») ; P3-1 toujours ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~10:40–11:20 UTC (passage 71)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacune du passage 70 (« zone la plus rentable ») + relecture d'un rapport synthétique aléatoire
  (tirs localisés, exclusions, pertes, interceptions) en cherchant les fenêtres temporelles tronquées en fin de période.
- Faits : P1-173 (zone « la plus rentable » doit dépasser les autres zones et la moyenne de l'équipe), P2-127
  (exclusions à moins de 20 s de la fin de période : fenêtre incomplète signalée, tableau « non (fin de période) »),
  P3-15 (« jusqu'à 20 s » de supériorité), P2-128 (temps mort sans tir en fin de période signalé).
- Tests : 496 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-173` (a4ec8cd, 3e03959, puis têtes
  suivantes) avant chaque avance rapide de main.
- Lacunes : la colonne « Supériorité » de l'équipe compte les exclusions adverses comme occasions même quand l'exclusion
  tombe à < 20 s de la fin de la période (dénominateur légèrement surévalué, non corrigé : à décider) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~11:40–12:10 UTC (passage 72)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacune du passage 71 (dénominateur « Supériorité » et exclusions en fin de période) + relecture d'un
  rapport synthétique aléatoire (seed 7 : tirs localisés, possessions partielles, exclusions).
- Faits : P1-174 (occasions de supériorité sur exclusion à < 20 s de la fin : gardées au dénominateur, convention des
  feuilles officielles, mais dénombrées et signalées), P1-175 (symétrique : infériorités « défendues » par la fin de
  période signalées), P1-176 (« buts / possession » masqué et expliqué quand les buts dépassent les possessions pouvant
  finir par un but — 0.75 affiché à côté de 4 possessions toutes perdues ; fin_30s / fin_periode inclus).
- Tests : 502 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-174` (08ead65) avant avance rapide de
  main, puis relancée sur la tête de branche avant la suite.
- Lacunes : « tirs / possession » garde son ratio quand les possessions sont incomplètes (un tir peut appartenir à une
  possession perdue après rebond : pas d'incohérence stricte, mais sous-estimation possible des possessions déjà signalée
  par le contrôle 4j) ; le contrôle « tirs but vs possessions but » (consistency §3) ne se déclenche que si au moins une
  possession « but » est codée (choix volontaire : P1-176 couvre l'affichage) ; P3-1 toujours ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~12:40–13:30 UTC (passage 73)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle nouveau : générateurs de matchs synthétiques plus réalistes (possession codée au début, tir à la fin,
  passes, entrées / sorties ; codage des seules possessions ; gardiennes / duels / relances / fautes sans exclusion) et
  relecture des contrôles de cohérence pour traquer les FAUX signalements.
- Faits : P1-177 (message penalties sans faute codée), P1-178 (possession adverse au même instant que le tir / temps mort :
  29 faux « possession non codée » sur un match complet), P1-179 (exclusion pendant une possession 6c5 / 5c6 acceptée),
  P3-16 (« ±0.0 » au lieu de « -0.0 »), P1-180 (codage des seules possessions : bandeau sous le score, « Tirs (non
  codé) », ratios par possession au minimum sûr), P1-181 (exclusions d'équipe depuis les possessions
  « exclusion_obtenue »), P1-182 (couverture des fautes « Partiel » sans exclusion).
- Tests : 513 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-177` (1c52712, 0bc2875, puis têtes
  suivantes) avant chaque avance rapide de main.
- Lacunes : codage des seules possessions — contre-attaques converties et buts en supériorité restent plafonnés aux buts
  des tirs (P1-154 : « 2 contre-attaques, 0 but » à côté de possessions « but » en contre-attaque ; le bandeau P1-180
  explique l'écart de score mais pas ce point) ; colonne « joueur » non numérique (« GB ») acceptée telle quelle à
  l'import (gardienne non reconnue comme bonnet 1/13) ; P3-1 toujours ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, lacunes
  ci-dessus, P3-1.

### 2026-12-06 ~13:40–14:25 UTC (passage 74)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacunes du passage 73 + balayage de 60 rapports synthétiques (deux générateurs : tirs / exclusions /
  relances ; possessions + passes + entrées / sorties) à la recherche de plantages et de phrases fausses.
- Faits : P1-183 (buts de situation des possessions écartés par le plafond P1-154 annoncés sous le score), P3-17 (accord
  « 1 contré », « 4 poteaux », « 1 but pour x attendus »), P2-129 (« GB » / « GK » signalé comme gardienne probable,
  jamais converti en 1 ou 13).
- Tests : 519 tests purs analytics OK localement ; aucun plantage sur 60 rapports synthétiques ; CI v12-ci verte sur
  `agent/p1-183` (5a7febc, puis têtes suivantes) avant chaque avance rapide de main.
- Lacunes : « 1/1 buts localisés », « 0/1 supériorités » (fraction + pluriel, toléré) ; aucune passe décisive déduite
  des passes codées juste avant un but (volontaire : la dernière passe n'est pas forcément décisive) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~14:40–15:05 UTC (passage 75)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Balayage de 150 rapports synthétiques (tirs, possessions, passes, duels, relances, exclusions, temps morts) :
  aucun plantage, aucun « None » / « nan » / pourcentage > 100 %, aucun score négatif.
- Fait : P3-18 (« (1 tir) », « sur 1 possession » au singulier dans les points clés).
- Tests : 521 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p3-18` (62f1bb6) avant avance rapide de main.
- Lacunes : formes « (s) » (« 1 temps mort(s) », « 0 perte(s) ») tolérées ; « 1/1 buts localisés » toléré ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~15:40–16:00 UTC (passage 76)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacune du passage 75 (formes « (s) » dans le rapport).
- Fait : P3-19 (accords réels via `report.nb` dans le déroulé du score, les suites de temps morts / exclusions, la
  couverture des passes décisives, la synthèse et les infobulles de passes).
- Tests : 523 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p3-19` (224c5a1) avant avance rapide de main.
- Lacunes : messages de `consistency.py` et `box_score.py` gardent « (s) » (tolérés, nombreux tests) ; « 1/1 buts
  localisés » toléré ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~16:40–17:15 UTC (passage 77)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : balayage d'exports CSV « anglais / autres outils » ligne par ligne (≈ 35 vocabulaires d'actions) à la
  recherche de lignes rejetées alors que leur sens est sûr, ou rejetées avec un message trompeur.
- Faits : P2-130 (« Penalty » concédé / obtenu lu ; « Penalty » seul et issues de tir ambiguës ou absentes expliquées au
  lieu de « type inconnu 'penalty' » / « issue de tir inconnue '' »), P2-131 (« 6 on 5 », « 5 vs 6 »… ; « Exclusion with
  substitution » / « EWS » ; issue « 20s » d'exclusion vidée), P2-132 (sprint « Lost / Perdu » = gagné par l'autre équipe),
  P2-133 (cartons / rebonds / inconduite : raison du refus dite).
- Tests : 537 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-130` (876de87, c0e1564, 71229a3, puis tête P2-133)
  avant chaque avance rapide de main.
- Lacunes : messages « (s) » de `consistency.py` / `box_score.py` ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~17:40–18:20 UTC (passage 78)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle nouveau : formes réelles des timelines XML Sportscode / Nacsport (bouton = équipe + action, bouton =
  bonnet, segments de période, clips avec avance) et exports espagnols / italiens.
- Faits : P2-134 (consigne d'erreur propre à la colonne manquante), P2-135 (boutons « Lyon Shot »), P2-136 (boutons =
  bonnets), P2-137 (exports espagnols / italiens), P1-184 (instant vidéo = début du clip, annoncé à vérifier), P2-138
  (type « Miss »), P2-139 (segments de période Q1… = périodes, plus des actions rejetées).
- Tests : 549 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-134` (16cee3e) avant avance rapide de
  main, puis relancée sur chaque tête de branche avant la suite.
- Lacunes : un libellé « Period » d'action qui contredit le segment de période englobant n'est pas signalé ; Dartfish /
  LongoMatch (JSON) toujours non lus ; messages « (s) » de `consistency.py` / `box_score.py` ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~18:40–19:25 UTC (passage 79)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacunes du passage 78 (période contradictoire dans les timelines XML, exports JSON non lus).
- Faits : P1-185 (libellé « Period » contredisant le segment de période signalé dans « à vérifier »), P2-140 (import des
  exports JSON : liste d'objets ou clé « events », `.json` accepté par la route et les trois formulaires), P2-141 (en-têtes
  camelCase « gameClock », « teamName », « eventType »… lus ; aller-retour du JSON de l'API de codage vérifié).
- Tests : 558 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-140` (4f9ab83, puis c458bf4) avant
  chaque avance rapide de main.
- Lacunes : projets LongoMatch / Dartfish natifs (formats propriétaires imbriqués) non lus faute de fichier réel ;
  booléens JSON lus « oui / non » (une colonne « powerPlay: true » n'est pas traduite en situation) ; messages « (s) » de
  `consistency.py` / `box_score.py` (≈ 80 assertions de tests à adapter) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~19:40–20:25 UTC (passage 80)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacunes du passage 79 (booléens JSON) et formes réelles des exports JSON / API.
- Faits : P2-142 (drapeaux booléens de situation powerPlay / counterAttack / manDown lus, contradictions rejetées),
  P2-143 (« penalty: true » lu sur les tirs seulement), P2-144 (durées ISO 8601 « PT5M32S » pour chrono, temps écoulé et
  instant vidéo), P2-145 (chrono OU temps écoulé selon la ligne d'un même fichier), P3-20 (accords des écarts feuille de
  totaux / codage), P3-21 (accords du rapport).
- Tests : 565 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-142` (a6b130e, puis têtes suivantes)
  avant chaque avance rapide de main.
- Lacunes : drapeaux imbriqués (« context: {powerPlay: true} ») non lus (listés ignorés) ; listes d'étiquettes libres
  (« tags: [Shot, Goal, 6v5] ») rejetées « plusieurs valeurs » (les classer serait deviner sans groupe) ; messages « (s) »
  de `consistency.py` ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~20:40–21:15 UTC (passage 81)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacunes du passage 80 (drapeaux JSON imbriqués, messages « (s) »).
- Faits : P2-146 (drapeaux de situation imbriqués « context: {powerPlay: true} » lus, mêmes refus en cas de contradiction),
  P3-22 (plus aucun « (s) » dans les messages de cohérence `consistency.py`, en 4 lots ; assertions de tests adaptées à la
  phrase accordée, négatives comprises), P3-23 (accords restants de `report.py` / `box_score.py`).
- Tests : 570 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p2-146` (dea5ca5, f01a492, puis têtes
  suivantes) avant chaque avance rapide de main.
- Lacunes : quelques « (s) » de routes (`match_stats_routes`, `performance_routes`, rapport portable) ; listes d'étiquettes libres
  (« tags: [Shot, Goal, 6v5] ») toujours rejetées ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~21:40–22:15 UTC (passage 82)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacunes du passage 81 (« (s) » des routes et gabarits ; listes d'étiquettes JSON).
- Faits : P3-24 (accords des messages import / parties / captures YouTube, helper `services/accords.py`), P3-25 (résumé
  d'import de stats, recalage, export ZIP, tableau de couverture, `app_bridge`, CLI), P3-26 (gabarits du rapport et page
  de codage), P3-27 (pages intelligence / joueuse / scouting / Tracking 3D, « goal(s) · shot(s) » traduit), P2-147
  (étiquettes libres JSON réparties type / issue / situation seulement si une seule répartition est possible).
- Tests : 575 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p3-24` (97c2db1, 6f50048, 22ad1bc, puis
  b6ffad0) avant chaque avance rapide de main ; rebase sur un commit CSS du bot (efca646) sans conflit.
- Lacunes : « (s) » restants dans des journaux techniques (`calib_check`, `pipeline`) et dans `public_match_ratings` /
  `ratings` (phrases anglaises) ; le rejet « [Goal, Saved] » est annoncé « type inconnu 'but' » par la lecture CSV
  (message peu clair : un but avec une issue contradictoire) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, message
  clair pour « but + issue contradictoire », P3-1.

### 2026-12-06 ~22:40–23:10 UTC (passage 83)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacune du passage 82 (« [Goal, Saved] » annoncé « type inconnu 'but' ») et colonnes en double.
- Faits : P1-186 (étiquettes JSON écrites dans la colonne « result » existante au lieu d'une 2ᵉ colonne « issue » qui
  faisait ignorer l'issue des autres actions), P2-148 (but + issue contradictoire ou inconnue : motif clair), P2-149
  (objets JSON aux clés différentes « type / action », « result / outcome », « period / quarter » alignés), P2-150 (CSV
  avec « Issue » ET « Result » : 2ᵉ colonne lue, contradictions rejetées).
- Tests : 579 tests purs analytics OK localement ; CI v12-ci verte sur `agent/p1-186` (5741337, puis 1094ae7) avant
  avance rapide de main.
- Lacunes : colonnes de situation en double (« Situation » + « Phase ») toujours lues une seule (l'autre listée non lue,
  volontaire : sens possiblement différent) ; « (s) » des journaux techniques ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-06 ~23:40–00:15 UTC (passage 84)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle nouveau : langue des pages du parcours hors rapport — la page du match (`/matches/{id}`) et la liste des
  matchs (entrée « Matchs » du menu principal) étaient en anglais, sans entrée dans le traducteur automatique (`i18n-auto.js`).
- Faits : P2-151 (page du match en français, accords), P2-152 (liste des matchs en français, source vidéo lisible, liste
  vide = lien vers une première analyse), P2-153 (types d'événements / phases en libellés français, `services/event_labels.py`).
- Tests : 579 tests purs analytics + `tests/test_event_labels.py` OK localement ; CI v12-ci verte sur `agent/p2-151`
  (3e659f1, 8d2c300, puis tête P2-153) avant chaque avance rapide de main. Deux assertions adaptées au libellé français
  (`test_flow.py`, `test_extended.py`), même exigence.
- Lacunes : pages joueuses (`players.html`, `player_detail.html`) encore en partie en anglais (en partie traduites côté
  navigateur par `i18n-auto.js`) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, pages
  joueuses en français, P3-1.

### 2026-12-07 ~00:41–01:20 UTC (passage 85)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacune du passage 84 (pages joueuses en anglais) étendue à tout ce qu'affichent les pages reliées au
  rapport : évaluation des joueuses, équipes, analyse approfondie, moteur tactique, rapport coach, interpréteur
  automatique, laboratoire vision, et libellés bruts (« Goal Candidate », « LOW ») du rapport principal.
- Faits : P2-154 (pages joueuses + `rating-v3` en français, `services/rating_labels.py` installé en globales Jinja),
  P2-155 (pages équipes, club existant signalé), P2-156 (analyse approfondie), P2-157 (API de performance : dimensions,
  préférence de tir, confiance), P2-158 (moteur tactique + `/tactics`), P2-159 (bibliothèque tactique), P2-160 (rapport
  coach), P2-161 (interpréteur automatique), P2-162 (rapport principal + rapport portable : candidats « (à vérifier) »,
  confiance traduite), P2-163 (laboratoire vision).
- Tests : 579 tests purs analytics + `tests/test_rating_labels.py` (12 tests) OK localement ; CI v12-ci verte sur
  `agent/p2-154` (c84b5c6, 9bbfadb, 7106836, d3ee6ae, puis tête P2-163) avant chaque avance rapide de main ; deux rebases
  sur un commit CSS du bot (« Integrate AquaMetric V12.2 performance media route », `v12.css`) sans conflit. Assertions
  adaptées au français (`test_extended`, `test_v4`, `test_vision`, `test_v12_2_performance`), même exigence ou plus stricte
  (clé ET libellé vérifiés).
  Échec CI intermédiaire (efc27cb) : `test_analytics_result_truncation.py` rendait la page avec un environnement Jinja nu
  (`event_label` indéfini) → le test installe désormais les mêmes libellés que la page réelle (assertions inchangées).
  Leçon : lancer TOUS les `tests/test_analytics_*.py` après chaque modification de gabarit.
- Lacunes : pages de scouting / intelligence joueuse (`player_intelligence_detail.html`, `evidence_coverage.html`,
  `transfer_watch.html`) encore en partie en anglais ; analyses automatiques déjà enregistrées gardent leurs textes anglais
  (JSON stocké) ; `analysis_result.html` (route `/analysis/result` de `analysis_product_routes`, a priori masquée par
  `analysis_result_clean_v2`) non vérifiée ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, pages
  scouting en français, P3-1.

### 2026-12-07 ~01:40–02:15 UTC (passage 86)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacunes du passage 85 (pages scouting / joueuses en anglais), puis balayage des gabarits rendus en
  anglais côté serveur (recherche `>texte anglais<`) et des valeurs par défaut inventées dans les gabarits.
- Faits : P2-164 (dossier joueuse, couverture des preuves, mercato ; libellés `metric_label`, `metric_group_label`,
  `zone_label`, `evidence_label`), P2-165 (historique des analyses, `run_status_label`), P2-166 (dossier de séance vidéo
  de l'analyse approfondie), P2-167 (profil joueuse unifié + lacunes de recherche de `player_biography`), P2-168
  (répertoire des joueuses, Équipe de France), P2-169 (page d'accueil : « Analyser un match », 3 entrées annoncées, note
  d'exemple signalée), P2-170 (calendrier), P1-187 / P2-171 (« Mon équipe » : bilan de saison inventé par défaut
  supprimé, page traduite). Vérifié : `analysis_result.html` masqué (gabarit mort, P3).
- Tests : 581 tests purs analytics + `test_event_labels.py` + `test_rating_labels.py` (18 tests, 7 nouveaux) OK
  localement. CI v12-ci : échec intermédiaire sur 6510ec6 (`test_v10.py` cherchait « Pool shot origin ») → assertions
  passées au français (même exigence) ; verte sur 93c5b12 (avance rapide de main), puis têtes suivantes avant avance
  rapide. Assertions adaptées au français : `test_v6`, `test_v7`, `test_v9`, `test_v10`, `test_core`,
  `test_team_evidence_coverage`, `test_public_player_evidence`, `test_audit_fixes` (mêmes exigences).
  Leçon : avant de traduire un gabarit, `grep` des chaînes anglaises dans TOUS les tests (pas seulement ceux du nom de page).
- Lacunes : `tactical_chess.html` / `knowledge.html` (pages pédagogiques, traduites côté navigateur seulement) ; les
  compteurs accordés côté serveur sont réécrits au pluriel fixe par `i18n-v122.js` quand le navigateur applique les clés
  `data-i18n` (accord perdu après chargement ; piste : retirer `data-i18n` des compteurs ou passer le nombre au
  dictionnaire) ; `published` de `public_match_ratings` (« goal(s) », non affiché) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p,
  accords perdus côté navigateur (`data-i18n` des compteurs), P3-1.

### 2026-12-07 ~02:40–03:20 UTC (passage 87)
- Audit : P0/P1 restants toujours bloqués (P0-10 / P0-14 : vraies vidéos ; P1-31 : PR #111 toujours ouverte, fusion
  humaine). Angle : lacune du passage 86 (accords perdus côté navigateur), puis comportement réel des scripts de
  traduction (exécutés dans Node) et messages renvoyés à l'utilisateur.
- Faits : P1-188 (clé brute affichée quand absente des dictionnaires), P2-172 (accords du serveur conservés),
  P2-173 (en français le texte serveur fait foi ; menu `base.html` et tablette tactique rendus en français côté
  serveur), P2-174 (placeholders), P2-175 (contenu de la tablette tactique), P2-176 (simulateur : avertissement et
  statuts), P2-177 (~45 messages d'erreur des routes en français + garde).
- Tests : 593 tests purs (analytics + `test_event_labels` + nouveau `test_i18n_agreement.py`, 12 tests dont exécution
  réelle des scripts i18n dans Node) OK localement. CI v12-ci : verte sur d7e7c06, 7fa3036, 207a12c (avances rapides de
  main) puis db0a11e ; échecs intermédiaires fce7f7d (`test_v10` cherchait « video facts required ») et 1b1e303
  (assertion simulateur trop large : valeurs brutes présentes dans le JSON embarqué de la page) → corrigés.
  Assertions adaptées au français : `test_v4`, `test_v10`, `test_extended` (mêmes exigences).
  Remarque : le dépôt a été renommé `aquametric-Waterpolo` (casse) : utiliser ce nom dans `gh api`.
- Lacunes : contenu de `services/simulation.py` (facteurs, explications) encore en partie en anglais ; restauration
  d'un texte serveur au retour en français = `textContent` (perd un éventuel balisage interne, seulement après changement
  de langue) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p,
  simulateur en français, P3-1.

### 2026-12-07 ~03:40–04:05 UTC (passage 88)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Angle : lacune du passage 87 (simulateur en partie en anglais).
- Faits : P2-178 (facteurs, classes, notes de recrutement et poste par défaut du simulateur en français).
- Tests : 617 tests purs locaux OK (analytics, `test_v11_simulation`, `test_event_labels`, `test_i18n_agreement`,
  `test_rating_labels` hors 1 test qui exige SQLAlchemy, absent en local) ; CI v12-ci verte sur `agent/p2-178`
  (be2287b) avant avance rapide de main.
- Lacunes : restauration d'un texte serveur au retour en français = `textContent` (perd le balisage interne) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~04:40–05:00 UTC (passage 89)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Angle : lacunes du passage 88 (restauration du balisage au retour en français), compteurs
  « (s) » restants dans les pages, pages encore rendues en anglais côté serveur.
- Faits : P3-28 (accords : séance vidéo, prospect, équipes nationales, capture, simulateur, station), P3-29 (balisage
  serveur restauré au retour en français), P2-179 (dossier entraîneur en français + badges de `knowledge.html`).
- Tests : 593 tests purs + `test_rating_labels` (3 nouveaux) + `test_i18n_agreement` (1 nouveau, échoue sans le
  correctif) OK localement. CI v12-ci verte sur ed8f242 (`agent/p3-28`) puis sur 5741218 (main).
  Incident : la branche locale contenait déjà P3-29 et P2-179 quand elle a été avancée sur main (CI lancée sur P3-28
  seul) ; CI relancée aussitôt sur main → verte. Leçon : pousser `<sha vérifié>:main`, jamais le nom de branche locale.
- Lacunes : surtitres de marque en anglais (« COACH INTELLIGENCE », « SHOT INTELLIGENCE », « PLAYER MATCH DATA »,
  « MODEL VALIDATION », « RAPID LONG-VIDEO PIPELINE », « SENIOR WOMEN »…, P3 cosmétique) ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p,
  surtitres anglais, P3-1.

### 2026-12-07 ~05:40–06:00 UTC (passage 90)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Dernier commit externe (ae6a9ec, `v12.css` seul) sans impact. Angle : lacune du passage 89
  (surtitres anglais), inventaire complet des surtitres `eyebrow` / `aq-eyebrow` des gabarits.
- Faits : P3-30 (surtitres et pages encore en anglais : entraîneurs, invité, matchs de référence, espace match,
  bibliothèques, équipes nationales, couverture joueuses).
- Tests : 595 tests purs locaux OK (analytics, `test_event_labels`, `test_i18n_agreement` + 1 nouveau) ; 10 gabarits
  touchés compilés par Jinja ; CI v12-ci verte sur 9684c51 (`agent/p3-30`) avant avance rapide de main.
- Lacunes : `national_teams.html` (non rendu, anglais) candidat à suppression P3-1 ; titres h1/h2 désormais tous en
  français dans les gabarits rendus ; P3-1 ouvert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1
  (gabarits morts : `national_teams.html`, chaîne capture v4…v15).

### 2026-12-07 ~06:40–07:00 UTC (passage 91)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Aucun commit externe depuis le passage 90. Angle : P3-1 (gabarits morts) + relecture de
  `analytics/advanced.py` (périodes, transitions, choix de tir : rien de faux trouvé, zones déjà dans le repère du but attaqué).
- Faits : P3-31 (`national_teams.html` supprimé ; garde-fou `tests/test_templates_referenced.py` contre les gabarits orphelins).
- Tests : nouveau test pur OK localement (et échoue si le gabarit est restauré) ; CI v12-ci verte sur b73e949 (`agent/p3-31`)
  avant avance rapide de main.
- Lacunes : aucune nouvelle ; P3-1 reste = aplatir la chaîne capture v4…v16 (gros chantier, faible gain).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~07:41–08:10 UTC (passage 92)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Revue des PR ouvertes : #112 (bonnets, déjà intégrée à main sauf une découpe partielle des
  masques), #118/#120/#122/#123 visent la branche `auto-calib-local` (logiciel local), #121 (rapport local) vise main :
  travail humain, non fusionné par l'agent. Angle : géométrie de la caméra MOBILE (P0-14) — points derrière la caméra.
- Faits : P1-189 (masques eau / volume / buts exacts quand une partie du bassin est derrière la caméra : jusqu'à 70 %
  de l'image faux avant), P1-190 (IoU du contrôle de calibration, même cause), P1-191 (caméra virtuelle du ballon :
  plus de faux ballon en miroir ; pixels au-dessus de l'horizon écartés de la détection), P1-192 (initialisation du vol
  du ballon : départ retrouvé à < 0,3 m au lieu de 50-80 m pour une caméra basse).
- Tests : nouveau `tests/test_tracking3d_masks_behind_camera.py` (38 tests, vérité terrain pixel par pixel ; 12 + 4 + 3
  échouent sans les correctifs) ; tests tracking3d / suivi purs OK localement (les 7 erreurs de `test_tracking3d_v1`
  = fastapi absent en local). CI v12-ci verte sur d2c4e8b, b9b5173, 87a7ae9 avant chaque avance rapide de main ;
  28624d3 vérifiée de même avant poussée.
- Lacunes : chemin YOLO de `detect` sans contrôle « devant la caméra » ; mesures sur vraie vidéo toujours requises.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~08:41–09:10 UTC (passage 93)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 92. Angle : lacune du passage 92 (chemin YOLO sans contrôle « devant
  la caméra »), puis tout ce qui dépend de l'orientation (caméra mobile, changement de côté à la mi-temps) dans `tracking3d/`.
- Faits : P1-193 (boîtes YOLO : devant la caméra, dans le bassin, zone gardien, bornées à l'image), P1-194 (vidéo
  annotée : plus d'étiquette en miroir ni de plantage OpenCV), P1-195 (section tactique : mi-temps par réglage ou
  changement de côté des gardiennes ; 2ᵉ mi-temps juste à ≥ 80 % au lieu de 50 %), P1-196 (équipe des gardiennes
  après la mi-temps), P1-197 (tirs reconnus en 2ᵉ mi-temps), P2-180 (cartes de chaleur orientées 1ʳᵉ mi-temps).
- Tests : 6 nouveaux fichiers (`test_tracking3d_yolo_guards`, `_overlay_behind_camera`, `_tactics_halftime`,
  `_gk_team_halftime`, `_shots_halftime`, `_heatmap_halftime`), chacun échoue sans son correctif ; 83 tests tracking3d
  purs OK localement. CI v12-ci verte sur chaque commit (branches `agent/<item>`) avant chaque avance rapide de main.
  Les branches `agent/*` ne peuvent pas être supprimées depuis la session (403 du proxy) : à nettoyer à la main.
- Lacunes : la section tactique ne peut détecter seule la mi-temps que si l'identité d'une gardienne traverse la
  mi-temps (sinon équipe déduite du côté) → renseigner « Mi-temps » reste nécessaire ; le suivi 3D (`Tracking3DJob`)
  n'est lié à aucun match, donc pas de pré-remplissage de la mi-temps depuis le codage / le tableau (contrairement au
  suivi 2D, P1-102).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~09:40–10:10 UTC (passage 94)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Seuls commits externes : `v12.css` (bot). Angle : modules de calcul jamais relus par l'agent
  (`ultimate_analytics`, `tactical_engine`, `performance_intelligence`, `team_scoring_patterns`, `match_statistics`,
  `player_deep_metrics`) — cohérence des définitions d'événements entre sections d'un même match.
- Faits : P1-198 (camp « neutre / incertain » crédité à notre équipe), P2-181 (« 1 » / « Q1 » = deux périodes), P1-199
  (Zone+ > 100 %, stops 5v6 < 0 %), P2-182 (phase non renseignée = « voie de but dominante » ; taux 6v5 incohérent),
  P1-200 (nos tirs contrés comptés comme contres défensifs), P1-201 (« exclusion » générique ignorée comme exclusion
  commise), P1-202 (contre défensif compté comme tir dans la lecture tactique), P3-32 (titres des médias en anglais),
  P1-203 (« 100 % d'arrêts » : buts adverses codés ignorés), P1-204 (% supériorité / stops 5v6 toujours 0 %).
- Tests : 7 fichiers de tests nouveaux ou complétés, chacun échoue sans son correctif (les tests dépendant de
  sqlalchemy vérifiés localement avec des modules factices, puis en CI) ; CI v12-ci verte sur chaque branche
  `agent/<item>` avant chaque avance rapide de main (rebase sur les commits CSS du bot, sans code touché).
- Lacunes : définitions encore divergentes entre modules (passe réussie avec ou sans `key_pass` : ultimate oui,
  performance / fiche joueuse non) — à trancher ; un événement d'une joueuse de NOTRE effectif saisi au camp
  « adversaire » n'est pas refusé par les formulaires (`url_analysis_routes`, `main.add_event`).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, lacunes
  ci-dessus, P3-1.

### 2026-12-07 ~10:35–11:05 UTC (passage 95)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Seul commit externe : `v12.css` (bot, rebase sans code touché). Angle : lacunes du passage 94
  (définition de la passe, joueuse de notre effectif au camp adverse) puis cohérence des totaux entre sections, et
  lacune du passage 93 (mi-temps du Tracking 3D rattaché à un match).
- Faits : P1-205 (passe clé = passe réussie dans la fiche joueuse et le tableau équipe), P1-206 (refus d'une joueuse de
  notre effectif au camp « Adversaire »), P2-183 (% passes réussies de l'espace d'analyse calculé — toujours vide avant),
  P2-184 (pertes de balle = pertes + passes ratées partout), P2-185 (mi-temps du Tracking 3D pré-remplie depuis le codage
  du match rattaché, décalage saisi, « à vérifier »).
- Tests : 5 fichiers nouveaux ou complétés (`test_pass_definition_consistency`, `test_roster_player_not_opponent`,
  `test_match_statistics_passes`, `test_tracking3d_halftime_from_match`, `test_tactics_link_routes`), les tests purs
  échouent sans leur correctif ; CI v12-ci verte sur chaque branche `agent/<item>` avant chaque avance rapide de main.
- Lacunes : dans l'espace d'analyse, les lignes joueuses ne prennent que les actions au camp « Notre équipe », alors que
  la fiche joueuse prend toutes ses actions (camp « neutre / incertain » compris) → à trancher (forcer « Notre équipe »
  quand une joueuse de l'effectif est choisie ?) ; `services/advanced_metrics.event_metric_summary` importée mais
  inutilisée (sans filtre de preuve) — code mort à retirer (P3).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, lacunes
  ci-dessus, P3-1.

### 2026-12-07 ~11:40–12:10 UTC (passage 96)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 95. Angle : lacune du passage 95 (joueuse de l'effectif au camp
  « neutre »), puis fuzzing du moteur statistique pur.
- Faits : P1-207 (joueuse de notre effectif saisie au camp « Neutre / incertain » → enregistrée « Notre équipe » dans
  les deux formulaires ; sans joueuse, « neutre » reste neutre).
- Vérifications sans correctif nécessaire : fuzzing de `analytics.events.compute` (300 journaux aléatoires, 1–150
  événements, toutes issues/situations, positions, gardiennes) et de `analytics.cli.generate_report` (150 rapports
  HTML) : aucune exception, aucun pourcentage hors [0, 100], aucun NaN/inf. Reconnaissance des liens YouTube
  (watch/youtu.be/shorts/live/embed/v/nocookie, paramètres dans le désordre) relue : complète. Fiche joueuse et
  évaluation filtrées sur les événements vérifiés : OK.
- Tests : `tests/test_roster_player_not_opponent.py` +2 (1er essai CI rouge : type « shot » inexistant dans le test,
  corrigé en `shot_on_target`) ; CI v12-ci verte (1356 tests) sur `agent/p1-207` avant l'avance rapide de main.
- Lacunes : événements DÉJÀ enregistrés avec une joueuse de l'effectif au camp « neutre » non migrés (toujours sur la
  fiche joueuse, hors stats d'équipe) — migration de données en production jugée trop risquée sans demande humaine.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p,
  lacune ci-dessus, P3-1.

### 2026-12-07 ~12:40–13:15 UTC (passage 97)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 96. Angle : lacunes des passages 95–96 (données « neutre » d'avant
  P1-207, import mort).
- Faits : P1-208 (camp effectif à la lecture : joueuse de l'effectif + « neutral » = « Notre équipe » dans les 8 modules
  de calcul, sans migration de données), P3-33 (import inutilisé retiré de `main.py`).
- Tests : `tests/test_event_perspective_legacy_neutral.py` (5 tests, 4 échouent sans le correctif) ; suite locale
  (sans fastapi) identique avant/après (mêmes 15 échecs d'environnement) ; CI v12-ci verte sur `agent/p1-208` et
  `agent/p3-33` avant chaque avance rapide de main. La suppression des branches `agent/*` distantes est refusée (403) :
  branches laissées en place.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~13:40–14:15 UTC (passage 98)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Seul commit externe : `v12.css` (bot). Angle : import multi-fichiers de stats — fuzzing de `json_to_csv`
  (20 000 documents JSON aléatoires) et de `merge_csv_files` sur des JSON (5 000 imports à deux fichiers) : aucune
  exception hors ValueError (gérée et listée) ; puis sondage du vocabulaire d'exports anglophones / français réels.
- Faits : P2-186 (« Shot blocked », « Shot post », « Crossbar », « Goal 6x5 » sans parenthèses, « Shot on target » +
  issue), P2-187 (penalty avec l'issue dans le type, « Fast break goal », « Goal from centre », « Shot over »,
  « Turnover 30s », « Steal won » ; « Penalty raté » seulement avec une issue).
- Tests : `tests/test_analytics_import_shot_wordings.py` (9 tests, échouent sans les correctifs) ; 588 tests purs
  analytics OK localement ; CI v12-ci verte sur `agent/p2-186` avant chaque avance rapide de main.
- Lacunes : un « time » seul dans un export JSON est refusé (temps restant, écoulé ou vidéo ?) — choix volontaire,
  message clair ; techniques de tir codées comme type (« Lob », « Backhand », « Skip shot ») + issue pourraient devenir
  un tir avec la technique en note (P2, à faire).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p,
  techniques de tir en type, P3-1.

### 2026-12-07 ~14:40–15:20 UTC (passage 99)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 98. Angle : lacune du passage 98 (techniques de tir en type), puis
  sondage d'autres écritures d'exports (catégories World Aquatics « X shot », terminologie US, feuilles de club).
- Faits : P2-188 (technique de tir en type + issue = tir, technique en note), P2-189 (« Action / Extra / 5m / Centre /
  Counter shot » + issue = tir dans la situation ; « Major / Minor foul »), P2-190 (ponctuation d'emphase finale, « wide
  left », « blocked by defender », « Faute de penalty », « Perte de balle 30s », faute ordinaire obtenue), P2-191
  (colonne « Shot type » / « Type de tir » gardée dans la note).
- Tests : `tests/test_analytics_import_shot_wordings.py` 9 → 18 tests ; 597 tests purs analytics OK localement ; CI v12-ci
  verte sur `agent/p2-188`, `agent/p2-189`, `agent/p2-190`, `agent/p2-191` avant chaque avance rapide de main.
- Lacunes : placement du tir en issue (« top corner », « low left ») sans le résultat : refusé (but ou arrêt ?) — voulu ;
  « Contra foul », « Faute grave » laissés inconnus (sens incertain).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~15:40–16:25 UTC (passage 100)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Aucun commit externe depuis le passage 99. Angle : relecture complète d'un rapport
  statistique généré (match synthétique réaliste, 4 périodes, 160 événements) — chiffres croisés entre comparatif,
  défense, gardiennes, exclusions, feuille joueuses : cohérents ; fuzzing de `box_score.parse_files` / `render_html` /
  `minutes_checks` / `to_csv`↔`from_csv` (12 000 feuilles aléatoires) : aucune exception hors ValueError.
- Faits : P2-192 (pourcentages arrondis moitié vers le haut : 1/8 = 13 %, plus « 12 % » alors que 3/8 = 38 %), P3-34
  (décimales à la française dans le rapport : « 6,3 m », « +0,3 but », « ±0,0 »).
- Tests : `tests/test_analytics_percent_rounding.py` (3 tests, échouent sans les correctifs) ; attentes de
  `test_analytics_signed_zero_p3_16.py` passées à la virgule (mêmes cas) ; suite locale sans fastapi : mêmes 15 échecs
  d'environnement avant/après ; CI v12-ci verte sur `agent/p2-192` et `agent/p3-34` avant chaque avance rapide de main.
- Lacunes : pages secondaires (scouting, profils, simulation, intelligence) arrondissent encore avec `round()` (au pair)
  — P3, faible enjeu (indices de confiance / couverture, pas les stats du match).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~16:41–17:15 UTC (passage 101)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Aucun commit externe depuis le passage 100. Sondages : import (BOM, « Quarter/Time »,
  chronos « 7'30 »/« 7.30 », issues ambiguës) → refus et messages clairs conformes ; fusion multi-fichiers d'un même but
  codé à 1 s d'écart dans deux fichiers → gardé deux fois mais signalé par le contrôle P1-57 du rapport (« deux buts à
  1 s… doublon probable ») — comportement voulu ; liens YouTube (m., music., shorts, live, /v/, nocookie, `feature=share&v=`)
  reconnus ; rapport généré sur un petit match (exclusion propre + but en supériorité) : chiffres croisés cohérents.
- Faits : P3-35 (pages secondaires : pourcentages entiers moitié vers le haut via `analytics/rounding.half_up`), P3-36
  (bibliothèque / vision : « 33,3 % » à la française).
- Tests : `tests/test_percent_rounding_pages_p3_35.py` (3 tests, 2 échouent sans le correctif ; vérifiés localement avec
  bouchons sqlalchemy/models), `tests/test_library_percent_french_p3_36.py` (2 tests, échouent sans le correctif) ; 600 tests
  purs analytics OK ; CI v12-ci verte sur `agent/p3-35` et `agent/p3-36` avant chaque avance rapide de main.
- Lacunes : nombreux gabarits secondaires affichent encore « 33.3% » / « —% » (`analysis_library.html`,
  `_analysis_scoring_patterns.html`, `analysis_result.html` — ce dernier masqué par `analysis_result_clean_v2`) ; piste :
  global Jinja `pct()` dans `services/rating_labels.install_rating_labels` (P3). Le dépôt a été renommé
  `azertyuiop95200/aquametric-Waterpolo` (redirection GitHub active, push OK).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, global
  `pct()` pour les gabarits secondaires, P3-1.

### 2026-12-07 ~17:40–18:25 UTC (passage 102)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 101. Angle : lacune du passage 101 (global Jinja `pct()`).
- Faits : P3-37 (global `pct()` + bibliothèques / premium / national), P3-38 (lien URL, scouting, simulation, profils,
  prospects, session vidéo ; indices `|round|int` au pair → moitié vers le haut), P3-39 (ancien rapport, fiche ultimate,
  suffixe « % » conditionnel).
- Tests : `tests/test_pct_global_p3_37.py` (5 tests) ; CI v12-ci verte sur `agent/p3-37`, `agent/p3-38`, `agent/p3-39`
  avant chaque avance rapide de main. Suite locale complète trop lente sans fastapi (> 2 min) : vérification par CI.
- Lacunes : décimales à point restantes dans `analysis_video_actions.html` (« 12.5 s ») et `vision.html` (secondes du
  graphe) — P3, faible enjeu ; piste : global `dec()` à côté de `pct()`.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, `dec()`,
  P3-1.

### 2026-12-07 ~18:41–19:20 UTC (passage 103)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Aucun commit externe depuis le passage 102. Angle : lacune du passage 102 (global `dec()`),
  puis relecture des textes visibles du rapport principal (candidats, progression, limites, tableau de toutes les
  statistiques, rapport portable) à la recherche d'anglais et de nombres bruts.
- Faits : P3-40 (global `dec()`, rapport principal / vision / export), P3-41 (résumés de candidats « Dense vision
  refinement » → français), P3-42 (messages de progression des moteurs en français), P3-43 (limites des analyses
  traduites à l'affichage, y compris analyses déjà enregistrées), P3-44 (tableau « Toutes les statistiques du match » :
  plus de « 0.30000000000000004 »), P3-45 (durée Vision du rapport portable, couverture des actions vidéo), P3-46 (type
  de vidéo et confiance vision en français), P3-47 (rapport portable : instants / confiance des candidats ; confiance des
  actions de la fiche match), P3-48 (espace d'analyse : confiances), P3-49 (limites sur les pages secondaires).
- Tests : nouveaux `test_dec_global_p3_40.py` (6), `test_candidate_summary_french_p3_41.py` (3, vérifiés localement avec
  bouchons sqlalchemy/models), `test_progress_messages_french_p3_42.py` (2), `test_limitations_french_p3_43.py` (5),
  `test_measurement_table_decimals_p3_44.py` (3), `test_video_type_label_p3_46.py` (4). 1ʳᵉ CI rouge sur P3-40
  (« 'dec' is undefined » : fragment rendu par un environnement Jinja nu dans `test_analysis_measurement_recovery`) →
  format inline dans les fragments, test inchangé ; ensuite CI v12-ci verte avant chaque avance rapide de main.
- Lacunes : `vision.html` garde un `{% set video_types %}` devenu inutile (P3, nettoyage) ; limites anglaises écrites par
  d'autres moteurs non littérales (f-strings) non traduites — aucune trouvée dans le parcours principal.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~19:40–20:20 UTC (passage 104)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 103. Angle : relecture intégrale de deux rapports statistiques générés
  (match avec penalty sans faute codée, prolongation 3 min, contre-attaque codée sur les tirs seuls ; match avec
  possessions en situation) et des exports CSV équipes / périodes / joueuses, chiffres recalculés à la main (temps en tête,
  plus longues périodes sans but, durées de possession, moment du tir) : tous justes, sauf les deux défauts ci-dessous.
- Faits : P1-209 (méthode : « Périodes de 8 min » en dur → durée réglée + prolongations ; numéros internes « (P1-72) »
  retirés des contrôles de cohérence), P1-210 (buts en contre-attaque mesurés par les tirs codés : ligne défense et export
  cohérents avec « par situation »), P3-50 (variable inutile de `vision.html`).
- Tests : nouveaux `test_analytics_period_note_p1_209.py` (4), `test_analytics_ca_goals_measured_p1_210.py` (3, 2
  échouent sans le correctif) ; 607 tests purs analytics OK ; CI v12-ci verte sur `agent/p1-209`, `agent/p1-210`,
  `agent/p3-50` avant chaque avance rapide de main.
- Lacunes : la suppression des branches distantes `agent/*` est refusée (HTTP 403) — elles s'accumulent (~350) ; à faire
  par un humain si besoin (sans enjeu fonctionnel).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~20:40–21:25 UTC (passage 105)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 104. Angle : fuzzing aléatoire de tout le parcours d'import
  (scripts jetables, non versionnés) — `merge_csv_files` (CSV / TSV / XML timeline / JSON / XLSX via openpyxl,
  encodages, 1 à 3 fichiers, alias d'équipe, parties vidéo), `box_score.parse_files` + `compare_with_coding` +
  `render_html`, `validate_payload` (page de codage), puis `cli.generate_report` et `coding_summary` sur ~1 100 codages
  fusionnés, avec invariants vérifiés (somme par période = total équipe pour buts, tirs, arrêts, possessions, exclusions,
  pertes, supériorités ; buts encaissés = buts adverses ; passes décisives joueuses = équipe ; pourcentages dans [0, 100]).
  Échappement HTML vérifié (noms d'équipe, joueuses, notes, gardienne, feuille de totaux) : aucun défaut.
- Faits : P1-211 (colonne « partie » infinie -> 500), P1-212 (lectures du tableau NaN / Infinity).
- Tests : nouveaux `test_analytics_part_overflow_p1_211.py` (2), `test_analytics_scoreboard_nonfinite_p1_212.py` (2) ;
  611 tests purs analytics OK ; CI v12-ci verte sur `agent/p1-211` et `agent/p1-212` avant chaque avance rapide de main.
- Lacunes : aucune nouvelle dans le parcours d'import ; les fuzzers n'ont trouvé aucune violation d'invariant statistique.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~21:40–22:15 UTC (passage 106)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 105. Angle : événements au même instant de jeu (le chrono du
  water-polo s'arrête à chaque coup de sifflet : but, changement, penalty partagent souvent la même seconde) — l'ordre
  des lignes du fichier décidait du temps de jeu, du +/-, des contrôles de cohérence et des passes décisives déduites.
- Faits : P1-213 (entrées / sorties traitées après l'action au même instant, sorties avant entrées ; ordre du fichier
  gardé au même instant qu'un tir de penalty), P1-214 (passe décisive rangée après le but à la même seconde).
- Tests : nouveaux `test_analytics_lineup_same_instant_p1_213.py` (8, 5 échouent sans le correctif),
  `test_analytics_assist_same_second_p1_214.py` (4, 2 échouent sans le correctif) ; 623 tests purs analytics OK ; CI
  v12-ci verte sur `agent/p1-213` et `agent/p1-214` avant chaque avance rapide de main.
- Lacunes : exclusion et but à la même seconde (`after_exclusions`, `fautes_graves`) comptés « suivis d'un but » quel
  que soit l'ordre réel — ambigu (tir direct sur coup franc possible), laissé tel quel volontairement.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.

### 2026-12-07 ~22:40–23:00 UTC (passage 107)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine). Aucun commit externe depuis le passage 106. Angle : cohérence entre les sections du rapport
  qui décrivent la suite des exclusions et des temps morts.
- Faits : P1-215 (colonne « But adverse ≤ 20 s » : premier but de la fenêtre seulement, cohérent avec « Exclusions
  adverses suivies d'un but »).
- Tests : nouveau `test_analytics_exclusion_first_goal_p1_215.py` (3, 2 échouent sans le correctif) ; 626 tests purs
  analytics OK ; CI v12-ci verte sur `agent/p1-215` avant l'avance rapide de main.
- Lacunes (décision humaine) : « Temps morts suivis d'un tir » (`after_timeouts`) compte un tir de l'équipe même si
  l'adversaire a tiré entre-temps (ballon perdu puis récupéré) ; seul une possession adverse codée coupe la suite.
  Corriger contredirait l'attente explicite de `test_analytics_score_flow.py::test_after_timeouts_counts_first_shot_of_requesting_team`
  (tir B à 4:40 entre le temps mort A et le but A) — non modifié par l'agent.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-07 ~23:40 – 2026-12-08 ~00:15 UTC (passage 108)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 107. Angle :
  chiffres et phrases produits par le suivi vidéo (`tracking3d/stats`, `tactics`, `fusion`, `youtube`) et le rapport
  consolidé du match local (`match_report`), moins audités que `analytics/`.
- Faits : P1-216 (sprints = effort > 2 m/s tenu ≥ 1 s, plus un par image au-dessus du seuil), P1-217 (« avant-centre
  doublée » seulement si ces défenses pèsent ≥ 30 %), P1-218 (action Gemini non comptée ne confirme plus un tir : plus
  de but compté depuis une observation à confiance insuffisante), P1-219 (heures YouTube / décalage « nan » / « inf »
  refusés), P3-51 (partie citée une fois par joueuse), P3-52 (parts défensives = temps, V. max expliquée).
- Tests : nouveaux `test_tracking3d_sprints_p1_216.py` (4), `test_tracking3d_observations_p1_217.py` (3),
  `test_tracking3d_fusion_uncounted_p1_218.py` (2), `test_tracking3d_parse_clock_nonfinite_p1_219.py` (10),
  `test_match_report_quarts_dedup_p3_51.py` (1) ; 737 tests purs analytics + tracking3d OK localement (7 erreurs
  `test_tracking3d_v1` = fastapi absent, connu) ; CI v12-ci verte sur chaque branche `agent/*` avant l'avance rapide.
- Lacunes : `tactics._action_tendencies` lit `x_m or x_depart_m` (un tir à x = 0,0 m prendrait le départ) — sans
  enjeu réel (ligne de but) ; `systemes_defensifs` n'expose pas le nombre d'images (aucun seuil d'échantillon pour
  « défend surtout »), à envisager avec P0-14 sur vraies vidéos.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, seuil d'échantillon des observations tactiques, P3-1.

### 2026-12-08 ~00:40–01:10 UTC (passage 109)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 108. Angle :
  lacunes notées au passage 108 (seuil d'échantillon des observations tactiques, tir à x = 0).
- Faits : P1-220 (tendances tactiques seulement au-delà de 30 s analysées, échantillon affiché ; tir à x = 0 m),
  P1-221 (même règle pour les légendes des séquences 3D ; part exprimée en temps).
- Tests : nouveaux `test_tracking3d_observations_sample_p1_220.py` (5), `test_tracking3d_key_sequences_sample_p1_221.py`
  (2) ; 744 tests purs analytics + tracking3d +
  match_report OK localement (7 erreurs `test_tracking3d_v1` = fastapi absent, connu) ; CI v12-ci verte sur `agent/p1-220` et `agent/p1-221` avant
  chaque avance rapide de main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~01:40–02:20 UTC (passage 110)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 109. Angle :
  valeurs aberrantes encore acceptées à l'import (instant vidéo) et possessions vidéo proposées par le modèle.
- Faits : P1-222 (video_s négatif refusé à l'import, plus de lien « ▶ -1:30 »), P1-223 (possession vidéo traversée par
  un début de possession adverse écartée, dit dans la note), P1-224 (bonnet de gardienne hors 1–14 signalé).
- Tests : nouveaux `test_analytics_negative_video_s_p1_222.py` (4, 3 échouent sans le correctif),
  `test_video_possession_crossed_p1_223.py` (3, 1 échoue sans le correctif ; vérifié localement avec SQLAlchemy simulé),
  `test_analytics_keeper_cap_range_p1_224.py` (2, 1 échoue sans le correctif) ; 750 tests purs analytics + tracking3d + match_report OK (7 erreurs `test_tracking3d_v1` = fastapi absent, connu) ;
  CI v12-ci verte sur `agent/p1-222`, `agent/p1-223` et `agent/p1-224` avant chaque avance rapide de main.
- Lacunes / environnement : la suppression des branches distantes `agent/*` est refusée (HTTP 403 du proxy) — branches
  laissées, à nettoyer par un humain si besoin. `video_s` absurde mais positif (ex. 1e9 s) reste accepté : la durée de
  la vidéo n'est pas connue à l'import pur (contrôle possible côté route avec la durée du fichier — piste P2).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, contrôle video_s ≤ durée vidéo côté route, P3-1.

### 2026-12-08 ~02:40–03:15 UTC (passage 111)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 110. Angle :
  piste notée au passage 110 (video_s ≤ durée de la vidéo, côté route).
- Faits : P1-225 (instant vidéo au-delà de la fin de la vidéo du match retiré, événement gardé, listé à part),
  P1-226 (instant relatif plus long que sa partie rejeté : plus de glissement dans la partie suivante).
- Tests : nouveaux `test_analytics_video_beyond_end_p1_225.py` (4), test de route
  `test_match_stats.py::test_import_drops_video_instant_beyond_known_youtube_duration_p1_225`,
  `test_analytics_part_length_p1_226.py` (2) ; 756 tests purs analytics + tracking3d + match_report OK localement
  (7 erreurs `test_tracking3d_v1` = fastapi absent, connu) ; CI v12-ci verte sur `agent/p1-225` et `agent/p1-226` avant
  chaque avance rapide de main.
- Lacunes : un match par capture navigateur (vidéo enregistrée d'un extrait YouTube) n'a pas de durée de référence
  fiable pour `video_s` (temps YouTube ou temps de la capture ?) : aucun contrôle de fin appliqué, volontairement.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~03:40–04:15 UTC (passage 112)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 111. Angle :
  pertes silencieuses et faux comptes dans les lecteurs d'import (JSON, Excel, CSV, timeline XML), sondés par des cas
  réels d'exports. Fuzz de 400 CSV aléatoires → `merge_csv_files` + `generate_report` : 0 plantage.
- Faits : P1-227 (entrée JSON non-objet listée), P1-228 (colonnes Excel > 40 lues, en-tête > 100 refusé), P1-229
  (ligne CSV décalée rejetée, suite de note finale recomposée), P1-230 (bonnet dans un objet JSON imbriqué), P1-231
  (graphies d'un groupe XML réunies), P1-232 (colonne en double CSV/JSON sans écrasement ; motifs gardés si tout est
  rejeté), P1-233 (liste JSON non statistique ne rejette plus l'action), P1-234 (drapeaux JSON 1/0, « true »),
  P1-235 (colonnes drapeaux CSV/Excel « PowerPlay » 1/0 : supériorité plus comptée en jeu placé), P1-236 (situations
  « Extra man », « Penalty kill », « 6-5 »…), P2-193 (« poteau rentrant » = but).
- Tests : 11 nouveaux fichiers (`test_analytics_json_non_object_p1_227`, `_xlsx_wide_p1_228`, `_csv_surplus_p1_229`,
  `_json_object_list_p1_230`, `_timeline_group_case_p1_231`, `_duplicate_columns_p1_232`, `_json_list_non_stat_p1_233`,
  `_json_flag_values_p1_234`, `_csv_flag_columns_p1_235`, `_situation_words_p1_236`, `_post_in_p2_193`), chacun
  échouant sans son correctif ; 804 tests purs analytics + tracking3d + match_report OK localement (7 erreurs
  `test_tracking3d_v1` = fastapi absent, connu) ; CI v12-ci verte sur chaque branche `agent/*` avant avance rapide de main.
- Lacunes : coordonnées JSON imbriquées (« position: {x, y} », « location: [x, y] ») listées non lues — unité / repère
  inconnus (mètres ? 0–100 ? pixels ?), à ne lire que si un format d'export documenté le précise ; abréviations de
  situation « PP » / « EV » / « MD » refusées volontairement.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~04:40–05:05 UTC (passage 113)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 112. Angle :
  vérification À LA MAIN de chaque chiffre de rapports CLI fictifs (match 8–6 avec penalty, supériorités, gardiennes,
  zones ; match avec possessions et entrées / sorties ; match nul + tirs au but), puis invariants sur 300 matchs
  aléatoires (sommes joueuses ≤ / = totaux d'équipe, périodes = totaux, situations = tirs, gardiennes) : 0 écart après
  correctifs.
- Faits : P1-237 (penalties provoqués séparés des exclusions provoquées par joueuse : nouvelle colonne « Pen. obt. »,
  colonne CSV `penalties_obtenus`), P1-238 (« TAB » dans la colonne periode du format natif = tirs au but).
- Tests : `test_analytics_penalty_drawn_player_p1_237.py` (3), `test_analytics_native_tab_period_p1_238.py` (3), chacun
  échouant sans son correctif ; 818 tests purs analytics + tracking3d + match_report + local OK localement (7 erreurs
  `test_tracking3d_v1` = fastapi absent, connu) ; CI v12-ci verte sur `agent/p1-237` et `agent/p1-238` avant avance
  rapide de main.
- Lacunes : la suppression des branches `agent/*` distantes est refusée par le proxy (HTTP 403) : `agent/p1-237` reste
  sur GitHub (inoffensive, contenu déjà dans main). Brutalité (exclusion + penalty au même instant) comptée comme 2
  fautes personnelles : à vérifier contre une feuille officielle avant de changer (règle non confirmée).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~05:40–06:05 UTC (passage 114)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 113. Angle :
  exclusions pour le reste du match (3e faute, brutalité, EWS) à travers temps de jeu, +/-, cohérence et tableau des fautes.
- Faits : P1-239 (joueuse exclue définitivement sortie de l'eau à sa faute : temps de jeu et +/- justes sans sortie
  codée), P1-240 (actions après une brutalité / EWS signalées), P1-241 (remplaçante non signalée comme 8e joueuse,
  sortie codée ensuite non « orpheline » ; `events.definitive_foul` partagée), P2-194 (colonne « Exclusion définitive »
  remplie pour brutalité / EWS).
- Tests : `test_analytics_definitive_exclusion_time_p1_239.py` (6 tests, chacun échouant sans son correctif) ; 699 tests
  purs analytics + match_report OK localement ; CI v12-ci verte sur `agent/p1-239`, `agent/p1-240`, `agent/p1-241`,
  `agent/p2-194` avant chaque avance rapide de main.
- Lacunes : brutalité = exclusion + penalty comptés comme 2 fautes personnelles (règle non confirmée, inchangé) ;
  après une brutalité, l'infériorité dure 4 min (pas 20 s) : « Exclusions suivies d'un but » (fenêtre 20 s) et le
  contrôle 1b ne le modélisent pas — à traiter seulement avec une source de règles confirmée.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~06:40–07:10 UTC (passage 115)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 114. Angle :
  vérification À LA MAIN de trois rapports CLI fictifs (match avec prolongations + temps en tête / séries / dernière
  minute ; match avec possessions, passes, sprints, interceptions, relances, moment du tir ; séance de tirs au but avec
  colonne gardienne) : tous les chiffres recalculés exacts (temps en tête, plus longue période sans marquer, durées
  moyennes de possession, tranches 0-10 / 10-20 / 20+ s, arrêts par gardienne, dédoublonnage tir contré / ligne contre),
  incohérence volontaire de score en prolongation bien signalée.
- Fait : P2-195 (arrêts des gardiennes pendant la séance de tirs au but).
- Tests : `test_analytics_shootout_goalkeepers_p2_195.py` (4 tests, 2 échouent sans le correctif) ; 702 tests purs
  analytics OK localement ; CI v12-ci verte sur `agent/p2-195` avant avance rapide de main.
- Lacunes : durée des prolongations par défaut = durée d'une période (8 min) quand elle n'est pas réglée ; les règles
  World Aquatics récentes vont directement aux tirs au but, les anciennes prévoyaient 2 × 3 min — ne changer le défaut
  qu'avec une source de règles confirmée (paramètre `overtime_s` disponible).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~07:40–08:20 UTC (passage 116)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 115. Angle
  nouveau : fichiers de stats PARTIELS réalistes importés seuls (feuille de buteuses, feuille de fautes, possessions
  seules, codage d'une seule équipe, exclusions sans colonne situation) et chiffres affirmés sans données ; performance
  vérifiée (3 000 actions : fusion 0,2 s, rapport 0,3 s).
- Faits : P1-242 (buts en supériorité inconnus quand la situation des tirs n'est jamais codée et qu'un but suit une
  exclusion adverse), P1-243 (feuille de buteuses : tirs / réussite / arrêts non mesurés), P1-244 (feuille de fautes
  seule : score et buts non mesurés), P1-245 (codage d'une seule équipe : score « n – ? » et indicateurs dépendant de
  l'adversaire non mesurés).
- Tests : 4 nouveaux fichiers (13 tests, tous échouent sans leur correctif) ; 729 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-242`, `agent/p1-243`, `agent/p1-244`, `agent/p1-245`.
  Écart de méthode : P1-243 a atteint main en même temps que P1-242 (commit fait sur la branche `agent/p1-242`) avant la
  fin de sa propre CI ; sa CI (même commit) s'est ensuite terminée en succès.
- Lacunes : possessions seules (aucun tir) : buts de supériorité / contre-attaque lus sur les possessions toujours
  plafonnés à 0 par P1-154 (décision P1-183 testée : `test_capped_situation_goals_from_possessions_are_explained_p1_183`)
  alors que le score est désormais « – – – » — à revoir seulement si un humain valide de lever le plafond sans tir codé.
  P1-243 au niveau match seulement (une équipe codée avec ses seuls buts à côté d'une équipe complète garde « 100 % »).
  P1-245 : seuil de 20 actions arbitraire (documenté) ; la page web (`match_stats_routes`, résumé du codage) n'affiche
  pas encore l'avertissement « équipe non codée » hors du rapport.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, avertissement « équipe non codée » dans le résumé de codage web, P3-1.

### 2026-12-08 ~08:40–09:05 UTC (passage 117)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 116. Angle :
  propager les règles « codage partiel » (P1-243 / P1-244 / P1-245, jusque-là limitées au rapport complet) aux autres
  consommateurs du codage : résumé de la page résultat, rapport portable, contrôle avec le tableau relu, comparaison
  avec la feuille de totaux, contrôle de la colonne « score » d'un export.
- Faits : P1-246 (résumé / contrôle du tableau : score inconnu pour équipe non codée ou sans tir — fini le « 5 – 0 »
  comparé au tableau), P1-247 (feuille de totaux : plus de faux écarts « n buts sur la feuille, 0 dans le codage »),
  P1-248 (colonne score : seule la part de l'équipe codée contrôlée), P1-249 (feuille de buteuses : nombre de tirs
  inconnu dans le résumé), P1-250 (couverture des 12 familles : « Partiel » / « Non mesuré » pour ces codages partiels).
- Tests : 4 nouveaux fichiers + 1 test ajouté (14 tests, tous échouent sans leur correctif sauf les gardes de non-
  régression explicites) ; 730 tests purs analytics + match_report OK localement ; CI v12-ci verte sur `agent/p1-246`,
  `agent/p1-248` (contient P1-247), `agent/p1-249` et `agent/p1-250` avant chaque avance rapide de main.
- Lacunes : la règle « équipe non codée » (≥ 20 actions de l'autre) est maintenant dupliquée dans `events.compute`,
  `app_bridge.coding_summary` et `score_column_conflicts` (même constante `ONE_TEAM_MIN_EVENTS`) ; `box_score` l'applique
  sans seuil (une équipe sans aucune action n'a rien de comparable) — factoriser en P3 si elle évolue.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~09:40–10:25 UTC (passage 118)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` en attente). Aucun commit externe depuis le passage 117. Angle :
  la lacune notée au passage 116 (« P1-243 au niveau match seulement ») — cas réaliste d'un import multi-fichiers :
  codage complet d'une équipe + feuille de buteuses de l'autre.
- Faits : P1-251 (règle « buts seuls » par équipe : `events.shots_measured`, rapport, exports CSV, couverture, résumé),
  P1-252 (feuille de totaux : tirs / arrêts adverses plus comparés à un codage de buts seuls), P1-253 (finition et
  choix de tir non calculés sur une référence de zones faussée), P1-254 (tirs par joueuse par situation / zone :
  « n/– »), P1-255 (zones et situations d'équipe : « n/– »).
- Tests : 5 nouveaux fichiers (16 tests, échouent sans leur correctif sauf gardes de non-régression) ; 759 tests purs
  analytics + match_report + tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-251`, `agent/p1-252`,
  `agent/p1-253`, `agent/p1-254`, `agent/p1-255` avant chaque avance rapide de main.
- Lacunes : seuil `GOALS_ONLY_TEAM_MIN` = 3 (arbitraire, documenté ; 1–2 buts seuls restent « mesurés » pour garder
  les tests historiques P1-243 / P3-18 / box_score). `advanced.moment_tir` (tirs après 20 s de possession) n'applique
  pas encore la règle (cas rare : possessions codées avec feuille de buteuses). Règles « codage partiel » désormais
  réparties entre `events` (`shots_measured`, `_goals_only_team`, `ONE_TEAM_MIN_EVENTS`) et leurs consommateurs —
  factorisation possible en P3.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, `moment_tir` avec buts seuls, P3-1.

### 2026-12-08 ~10:40–11:15 UTC (passage 119)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 118.
  Angle : derniers consommateurs des tirs qui ignoraient la règle « buts seuls » (P1-243 / P1-251). Vérifié sans
  changement : dynamique par période (rapport + CSV), points clés finition / supériorité, avertissement « équipe non
  codée » de la page résultat (`#uncodedTeams`, déjà présent depuis P1-246 — lacune du passage 116 close).
- Faits : P1-256 (moment du tir dans la possession : « n/– », plus de verdict « tirs forcés » sur des buts seuls),
  P1-257 (après temps mort : suite en tir non mesurée pour une équipe à buts seuls).
- Tests : 2 nouveaux fichiers (5 tests, 3 échouent sans leur correctif) ; 2 tests existants mis à jour sans perte
  d'intention (détail sous P1-256 / P1-257) ; 764 tests purs analytics + match_report + tracking_setup OK localement ;
  CI v12-ci verte sur `agent/p1-256` et `agent/p1-257` avant chaque avance rapide de main.
- Lacunes : séance de tirs au but codée avec ses seuls buts → « 3/3 » (cas rare, non traité) ; plancher « occasions de
  supériorité ≥ buts » donne « 4/4 (100 %) » quand les exclusions adverses sont sous-codées (pas propre aux buts seuls).
  `git push` vers main renvoie parfois « RPC failed 403 » alors que la mise à jour est faite : vérifier avec
  `git ls-remote` avant de réessayer.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~11:40–12:15 UTC (passage 120)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 119.
  Angle : les deux lacunes notées au passage 119.
- Faits : P1-258 (séance de tirs au but codée avec ses seuls buts : « 3/– » au lieu de « 3/3 », arrêts de séance non
  mesurés), P1-259 (plancher « occasions de supériorité ≥ buts » : % de supériorité / d'infériorité défendue non mesuré,
  « 2/≥2 »), P1-260 (même plancher dans la colonne « Sup. » par période).
- Tests : 2 nouveaux fichiers (7 tests, 4 échouent sans leur correctif) ; 2 tests existants mis à jour sans perte
  d'intention (détail sous P1-259) ; 771 tests purs analytics + match_report + tracking_setup OK localement ; CI v12-ci
  verte sur `agent/p1-258`, `agent/p1-259`, `agent/p1-260` avant chaque avance rapide de main.
- Lacunes : export CSV par période (`periods_csv`) garde le nombre d'occasions plancher sans marque ; la page web
  (`stats_summary`) n'affiche pas de % de supériorité, donc non concernée.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~12:40–13:05 UTC (passage 121)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 120.
  Angle : lacune du passage 120 (plancher d'occasions dans les exports) et ses autres consommateurs.
- Faits : P1-261 (exports CSV équipes / périodes : occasions plancher « ≥2 »), P1-262 (couverture : famille supériorité
  « Partiel » quand les occasions sont un plancher).
- Vérification complémentaire sans changement : fuzz de 1 000 codages aléatoires (scratchpad, non versionné) —
  aucun plantage, aucun % > 100, aucune valeur négative ; invariants vérifiés (buts / tirs / occasions = somme des
  périodes, buts ≤ cadrés ≤ tirs, infériorité = supériorité adverse, arrêts = cadrés adverses − buts adverses, buts des
  joueuses ≤ buts d'équipe, passes décisives ≤ buts, exclusions obtenues = commises adverses). Le moteur statistique
  est cohérent sur ces axes.
- Tests : 2 nouveaux tests (échouent sans leur correctif) ; 773 tests purs analytics + match_report + tracking_setup OK
  localement ; CI v12-ci verte sur `agent/p1-261` et `agent/p1-262` avant chaque avance rapide de main.
- Lacunes : aucune nouvelle de priorité P0/P1 trouvée ; le travail utile restant dépend des vidéos réelles (P0-10 / P0-14)
  et de décisions humaines (PR #111, `after_timeouts`).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~13:40–14:30 UTC (passage 122)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 121.
  Angle : robustesse et justesse de l'IMPORT de fichiers de stats (le fuzz du passage 121 portait sur le moteur).
  Fuzz d'import (scratchpad, non versionné) : 2 000 lots de 1 à 3 fichiers aléatoires (en-têtes, séparateurs, BOM,
  latin-1, octets aléatoires, valeurs extrêmes, décalages de parties) → `merge_csv_files` puis `generate_report` :
  aucun plantage. Revue sémantique des valeurs limites acceptées → 3 corrections.
- Faits : P1-263 (période > 9 rejetée : « 99 » créait 94 prolongations « non codées »), P1-264 (période 9 hors séance
  de tirs au but rejetée : le but s'ajoutait au score ; « 9 » + tirs_au_but sans chrono accepté), P1-265 (chronos
  tous entiers ≤ 8 signalés comme probables minutes, jamais convertis).
- Tests : 2 nouveaux fichiers (8 tests, 4 échouent sans leur correctif) ; 781 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-263`, `agent/p1-264`, `agent/p1-265` avant chaque
  avance rapide de main.
- Lacunes : la séance de tirs au but écrite en période 4 avec situation tirs_au_but n'est pas vérifiée (rare) ;
  périodes 7–8 acceptées (prolongations successives NCAA) sans contrôle du nombre de prolongations réellement jouées.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~14:40–15:00 UTC (passage 123)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 122.
  Angle : lacunes du passage 122 (séance de tirs au but en période 4, prolongations 7-8 non contrôlées).
- Faits : P1-266 (tir de séance codé avant le dernier événement du match signalé), P1-267 (prolongation codée après des
  prolongations sans événement signalée), P1-268 (prolongations 3-4 en but en or : égalité préalable exigée, actions
  après le but en or signalées).
- Tests : 3 nouveaux fichiers (8 tests, 4 échouent sans leur correctif) ; 789 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-266` et `agent/p1-268` (branche empilée contenant les
  trois commits) avant l'avance rapide de main.
- Note environnement : la suppression des branches distantes `agent/*` échoue (« remote end hung up ») — branches
  laissées en place, sans conséquence.
- Lacunes : temps morts en prolongation non contrôlés (règle variable selon le règlement) ; aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~15:40–16:00 UTC (passage 124)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 123.
  Angle : lacune du passage 123 (temps morts en prolongation).
- Fait : P1-269 (plus d'1 temps mort par équipe en prolongation signalé ; ferme au-delà de 3 sur le match).
- Tests : 1 nouveau fichier (3 tests, 2 échouent sans le correctif) ; 792 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-269` avant l'avance rapide de main.
- Lacunes : temps mort codé pendant la séance de tirs au but (période 9) non contrôlé — règle non vérifiée, laissé
  tel quel. Le moteur de cohérence couvre désormais l'essentiel des règles ; aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~16:40–17:10 UTC (passage 125)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 124.
  Angle : lacune du passage 114 (infériorité de 4 min après une brutalité, règle World Aquatics établie).
- Faits : P1-270 (tirs / possessions en surnombre 1 à 4 min après une brutalité plus signalés à tort, y compris sur la
  période suivante), P1-271 (tir « jeu placé » pendant ces 4 min signalé comme supériorité probable).
- Tests : 1 nouveau fichier (6 tests, 4 échouent sans leur correctif) ; 798 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-270` et `agent/p1-271` avant chaque avance rapide de main.
- Lacunes : occasions de supériorité après une brutalité (1 occasion pour 4 min ; 2 buts → plancher, % non mesuré) et
  « Après exclusion » (fenêtre 20 s) inchangés — prudents ; entrée de la remplaçante avant 4 min non contrôlée.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~17:40–18:20 UTC (passage 126)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 125.
  Angle : lacune du passage 125 (occasions de supériorité après une brutalité).
- Faits : P1-272 (plancher d'occasions dû à une brutalité : raison « exclusions non codées » remplacée par « brutalité :
  4 min de surnombre » dans les tuiles, points clés et couverture ; plancher et % non mesuré conservés), P1-273 (contrôle
  de cohérence 4b : plus de « exclusions probablement non codées » pour des buts dans les 4 min d'une brutalité).
- Tests : 1 nouveau fichier (6 tests, 5 échouent sans leur correctif) ; 804 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur la branche empilée `agent/p1-273` avant l'avance rapide de main.
- Lacunes : « Après exclusion » (fenêtre 20 s) compte une brutalité comme une exclusion temporaire (fait chronologique,
  libellé exact, laissé tel quel) ; aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~18:40–19:10 UTC (passage 127)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 126.
  Angle : essai exploratoire d'un export anglais (Quarter/Clock/Team/Cap/Event/Result, Home/Away) → import correct une
  fois « Notre équipe » renseigné ; « Time » ambigu refusé avec explication (choix assumé) ; sprint en fin de période
  accepté sans remarque → P1-274.
- Faits : P1-274 (sprint codé après d'autres actions de jeu de la période signalé), P3-53 (rejets identiques regroupés).
- Tests : 1 nouveau fichier (3 tests, 2 échouent sans le correctif) ; 807 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-274` puis sur `agent/p3-53` (empilée) avant l'avance rapide de main.
- Lacunes : la réponse JSON de l'import (`erreurs`) reste ligne par ligne (usage machine, laissé tel quel) ; aucune
  nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décision
  sur `after_timeouts`, P3-1.

### 2026-12-08 ~19:40–20:05 UTC (passage 128)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décision `after_timeouts` (P1-90) en attente). Aucun commit externe depuis le passage 127.
  Essais exploratoires (rapport complet sans possessions, avec possessions/passes/entrées, export « Temps écoulé » en deux
  fichiers Q1/Q2 avec noms d'équipe, séance de tirs au but) : chiffres recalculés à la main, tous justes.
- Fait : P1-275 (remplaçante entrée avant les 4 min d'une brutalité signalée — lacune du passage 125).
- Tenté puis annulé : contrôle « séance de tirs au but non conclue » (ex. 3/3 – 1/2 déclaré gagné alors que l'adversaire
  a encore 3 tirs sous 5 tireuses + mort subite). Contredit `test_analytics_shootout_checks.py::test_valid_shootout_raises_nothing`
  (séance 2/2 – 1/2 jugée « valide ») et le nombre de tireuses varie selon les règlements (jeunes, locaux) : **décision
  humaine** (règle à 5 tireuses ou paramètre) avant d'ajouter ce contrôle ; test non modifié.
- Tests : 1 nouveau fichier (3 tests, 2 échouent sans le correctif) ; 812 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-275` avant l'avance rapide de main.
- Lacunes : aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but), P3-1.

### 2026-12-08 ~20:40–21:15 UTC (passage 129)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90) et format de séance de tirs au but en attente). Aucun
  commit externe depuis le passage 128. Essais exploratoires recalculés à la main : match complet avec penalty,
  3e exclusion, temps mort, gardiennes ; match 4×7 min + 2 prolongations de 3 min avec possessions, entrées/sorties et
  période oubliée ; exports CSV équipes / périodes / joueuses ; import « ; » à virgule décimale — tous justes.
- Faits : P1-276 (2 buts seuls d'une équipe face à ≥ 6 tirs manqués adverses codés : plus de « 2/2 (100 %) » ni de
  « 0 % d'arrêts » affirmés), P3-54 (légende des penalties concédés dans le tableau des exclusions).
- Tests : 2 nouveaux fichiers (3 tests, 1 échoue sans le correctif) ; 815 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-276` avant l'avance rapide de main.
- Lacunes : « tirs / possession » d'une équipe à buts seuls reste calculé d'après les issues de possession (plancher
  fondé sur des données codées, laissé tel quel) ; aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but), P3-1.

### 2026-12-08 ~21:40–22:10 UTC (passage 130)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90) et format de séance de tirs au but en attente). Aucun
  commit externe depuis le passage 129. Essai exploratoire : match 2 périodes avec penalty, exclusion, contre-attaque,
  coup franc direct, sprint, temps mort, gardiennes — chiffres recalculés à la main, justes ; un faux signalement trouvé.
- Fait : P1-277 (penalty converti après possession « penalty_obtenu » plus signalé comme « ligne manquante »).
- Tests : 1 nouveau fichier (4 tests, 1 échoue sans le correctif) ; 819 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci sur `agent/p1-277` avant l'avance rapide de main.
- Lacunes : aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but), P3-1.

### 2026-12-08 ~22:40–23:05 UTC (passage 131)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90) et format de séance de tirs au but en attente). Aucun
  commit externe depuis le passage 130. Essais exploratoires recalculés à la main : match 2 périodes avec sprint,
  interception, contre, relance, duel, exclusion, temps mort ; import de 2 fichiers « ; » avec noms d'équipe et ligne en
  double (dédoublonnée) + « Arrêt » codé par la gardienne ; temps de jeu et +/- avec entrées/sorties — tous justes, un
  faux signalement trouvé.
- Fait : P1-278 (temps mort de l'équipe qui vient de récupérer le ballon plus signalé « n'a pas le ballon »).
- Tests : 1 nouveau fichier (4 tests, 3 échouent sans le correctif) ; 823 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-278` avant l'avance rapide de main.
- Lacunes : aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but), P3-1.

### 2026-12-08 ~23:40–00:20 UTC (passage 132)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90) et format de séance de tirs au but en attente). Aucun
  commit externe depuis le passage 131. Essais exploratoires recalculés à la main : match 2 périodes avec exclusions,
  supériorités, penalty, contre, temps mort (cartes, % arrêts, durées de possession, après exclusion / temps mort) ;
  import CSV anglais « ; » (Period/Clock/Cap/Action/Outcome, « Save » de gardienne, « 6v5 ») avec rapport complet
  (temps en tête, séries, plus longue période sans marquer) ; chronos « 45 » / « 0:05.3 » ; export Sportscode XML — tous
  justes ; un message d'import trompeur trouvé.
- Fait : P1-279 (rejets XML / JSON citent l'action d'origine).
- Tests : 1 nouveau fichier (3 tests, échouent sans le correctif) ; 829 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci sur `agent/p1-279` avant l'avance rapide de main.
- Lacunes : aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but), P3-1.

### 2026-12-09 ~00:40–01:10 UTC (passage 133)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90) et format de séance de tirs au but en attente). Aucun
  commit externe depuis le passage 132. Essais exploratoires recalculés à la main : match 2 périodes avec poteau,
  interception, contre, centre, coup franc direct, exclusion + but en supériorité (durées de possession, moment du tir,
  temps en tête, plus longue période sans marquer) ; entrées/sorties sur 4 périodes (minutes, +/-) ; import d'un
  fichier par équipe « ; » (arrêt de la gardienne fusionné au tir adverse, exclusion provoquée / commise et penalty
  obtenu / concédé fusionnés) ; temps écoulé « Elapsed » + prolongation « OT1 » ; sprints, duels, relances, 3 temps
  morts — tous justes, un zéro inventé trouvé.
- Fait : P1-280 (fautes ordinaires codées pour une seule équipe : l'autre « – », plus « 0 »).
- Tests : 1 nouveau fichier (4 tests, 3 échouent sans le correctif) ; 830 tests purs analytics + match_report +
  tracking_setup OK localement ; CI v12-ci verte sur `agent/p1-280` avant l'avance rapide de main.
- Lacunes : « jeu articulé autour de la #N » (points clés) et « Plaque tournante » désignés dès UNE passe réussie
  (comportement voulu par un test P3-6 existant : non modifié ; seuil minimal à décider) ; aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~01:40–02:00 UTC (passage 134)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but et seuil de plaque
  tournante en attente). Aucun commit externe depuis le passage 133. Essais exploratoires recalculés à la main : match
  4 périodes (temps en tête 19:55 / égalité 12:05, plus longue période sans marquer, % arrêts, cadrés) ; fichier en
  ordre inverse (identique) ; gardiennes par bonnet (colonne « gardienne ») ; possessions + situations ; chronos « 7.30 »
  (refusés « ambigus » à l'import web, lus en secondes seulement par la ligne de commande) ; penalties, centre, coup
  franc, sprints — justes sauf la famille « tir raté dans une situation spéciale » (3 corrections).
- Fait : P1-281 (libellé de temps mort dans la colonne joueur ≠ joueuse), P1-282 (tir raté en contre-attaque = une
  contre-attaque), P1-283 (tir raté en supériorité relève les occasions + alerte), P1-284 (tir en infériorité atteste
  une supériorité adverse).
- Tests : 4 nouveaux fichiers (14 tests, chacun échoue sans son correctif) ; 829 tests purs analytics OK localement ;
  CI v12-ci verte sur `agent/p1-281`, `agent/p1-282`, `agent/p1-283` (2 commits) et `agent/p1-284` avant chaque avance
  rapide de main.
- Lacunes : branches distantes `agent/p1-28x` non supprimables (proxy) ; aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~02:40–03:10 UTC (passage 135)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but et seuil de plaque tournante en attente).
  Aucun commit externe depuis le passage 134. Angle nouveau : fuzz (3 000 matchs aléatoires `generate_report` + 12
  invariants de `compute` — buts ≤ tirs, sup/inf réciproques, penalties/exclusions obtenus = concédés adverses… : tous
  tenus ; 20 000 imports aléatoires `merge_csv_files` / JSON / XML : aucun plantage ; 20 000 feuilles de totaux : un
  plantage) ; essai manuel feuille de totaux (buts/tirs combinés, ligne Total, minutes min:s, ligne rejetée) et match
  penalty / centre / coup franc recalculé à la main (juste).
- Fait : P3-55 (minutes de la feuille de totaux en min:s), P1-285 (écart ligne Total ↔ lignes lues signalé), P1-286
  (case « inf » / « nan » d'une feuille de totaux : plus d'erreur 500), P1-287 (plage du suivi « inf » / « nan » refusée).
- Tests : 4 nouveaux fichiers + 1 test de route (21 cas, chacun échoue sans son correctif) ; 843 tests purs analytics OK
  localement ; CI v12-ci verte sur `agent/p3-55`, `agent/p1-285`, `agent/p1-286` et `agent/p1-287` avant chaque avance
  rapide de main.
- Lacunes : champs `float = Form(...)` des routes de capture (v16 → chaîne v4…v15) acceptent « Infinity » / « NaN »
  (Pydantic) — seule source réaliste : requête forgée sur ses propres données (le lecteur YouTube renvoie une durée
  finie) ; à assainir à l'entrée de v16 si la chaîne est aplatie (P3-1). Aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~03:40–04:05 UTC (passage 136)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but et seuil de plaque
  tournante en attente). Aucun commit externe depuis le passage 135. Angle nouveau : import Excel (`xlsx_import`) —
  cases au format heure non finies / démesurées, attributs de style malformés ; fuzz 4 000 classeurs d'événements
  (`merge_csv_files`) + 4 000 feuilles de totaux Excel (`parse_files`, `render_html`, `minutes_checks`,
  `compare_with_coding`) : aucun plantage après correctifs ; `video_s` démesuré (1e300) sans durée vidéo connue gardé
  (non affiché dans le rapport, seulement le saut du lecteur de codage : non traité, faible enjeu).
- Fait : P1-288 (case heure « inf » / 1e400 : plus d'erreur 500 ; 1e300 : plus de chrono « 00:00 » inventé), P3-56
  (attribut de style malformé : plus de classeur refusé avec un message Python anglais).
- Tests : 2 nouveaux fichiers (5 tests, 4 échouent sans les correctifs) ; 848 tests purs analytics OK localement ; CI
  v12-ci verte sur `agent/p1-288` (2 commits) avant l'avance rapide de main.
- Lacunes : aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~04:40–05:15 UTC (passage 137)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but et seuil de plaque
  tournante en attente). Aucun commit externe depuis le passage 136. Angle nouveau : paramètres d'adresse et champs
  numériques de la capture par lien YouTube (lacune du passage 135) + recherche de valeurs recopiées sans échappement
  dans du HTML/JS construit en Python (f-strings, `json.dumps` inline, `|safe`) : un seul endroit trouvé (v5).
- Fait : P1-289 (portée « inf » → script de capture planté), P1-290 (sécurité : `scope_mode` reflété sans échappement
  = injection de script par lien piégé ; noms d'équipe/adversaire échappés), P1-291 (champs « inf »/« nan » des routes
  session/finish neutralisés à l'entrée de v16 ; lecture inconnue = 0 %, jamais 100 %).
- Tests : 2 nouveaux fichiers (6 tests de route/unitaires ; non exécutables localement faute de fastapi, vérifiés par la
  CI) ; CI v12-ci verte sur `agent/p1-289` et `agent/p1-291` avant chaque avance rapide de main.
- Lacunes : aucune nouvelle P0. Les gabarits Jinja utilisent `tojson` (échappe `<`), aucun `|safe` trouvé.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~05:40–06:20 UTC (passage 138)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but et seuil de plaque
  tournante en attente). Aucun commit externe depuis le passage 137. Angle nouveau : assemblage réel de plusieurs
  fichiers vidéo (`services/video_parts`) avec ffmpeg local — mélanges avec / sans son, même encodage / encodages
  différents, insertion, absence de ffprobe ; précision des instants décalés.
- Fait : P2-196 (une partie muette supprimait le son de tout le match → sifflets indétectables ; silence aligné, parties
  muettes signalées « sans son — non mesuré » dans le rapport ; détection du son sans ffprobe), P3-57 (instants codés
  décalés après insertion : précision au millième au lieu de 6 chiffres significatifs).
- Tests : 1 nouveau fichier (6 tests) + 2 tests ajoutés/renforcés (`test_video_parts_audio.py` : « partie muette → vidéo
  seule » remplacé par l'exigence plus forte « son gardé, durée, drapeaux » + cas « aucun son ») + 1 test P3-57 ; tous
  échouent sans les correctifs ; 20 tests `test_video_parts*` + 848 tests purs analytics OK localement (ffmpeg présent) ;
  CI v12-ci verte sur `agent/p2-196` et `agent/p3-57` avant chaque avance rapide de main.
- Lacunes : `services/audio_whistle` n'utilise que le `ffmpeg` du PATH (pas celui d'imageio) — sans effet en Docker
  (paquet ffmpeg), seulement pour une installation locale sans ffmpeg système (P3, non traité). Aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~06:40–07:15 UTC (passage 139)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but et seuil de plaque
  tournante en attente). Aucun commit externe depuis le passage 138. Angle nouveau : modules analytics les moins
  audités (`spatial`, `shot_context`, `camera_motion`, `tracking_export`, `json_events` valeurs non finies).
- Fait : P1-292 (distances / sprints par piste : un changement d'identité de piste — saut de 6 m — était lissé en
  déplacement plausible et compté ; coupure sur positions brutes), P3-58 (sifflets : ffmpeg d'imageio utilisé hors PATH,
  lacune du passage 138).
- Tests : 2 nouveaux fichiers (7 tests, ceux de P1-292 sur le saut échouent sans le correctif) ; 860 tests purs
  analytics/suivi OK localement ; CI v12-ci verte sur `agent/p1-292` et `agent/p3-58` avant chaque avance rapide de main.
- Note : la suppression des branches `agent/*` via `git push --delete` / `gh api DELETE` est refusée par le proxy
  (403) ce passage — branches `agent/p1-292` et `agent/p3-58` laissées (déjà fusionnées dans main, sans risque).
- Vérifié sans défaut : `json_events` (NaN / Infinity → rejet listé), `shot_context` (côté attaqué par période sur images
  brutes, cohérent), `camera_motion.plausible`.
- Lacunes : aucune nouvelle P0.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~07:40–08:00 UTC (passage 140)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but et seuil de plaque
  tournante en attente). Aucun commit externe depuis le passage 139. Angle nouveau : modules peu cités dans le backlog
  (`timeline_xml`, `scoreboard_clock`, `stats_export`, `pool`, `teams`, `tracking_export`, `report_first_visual`,
  `video_action_schema`, `measurement_report`).
- Fait : P1-293 (timeline XML : début « inf » → but entier rejeté, segment de période de fin infinie qui datait tout).
- Tests : 1 nouveau fichier (2 tests, échouent sans le correctif) ; 855 tests purs analytics OK localement ; fuzz
  9 000 timelines XML aléatoires (instants non finis, groupes doublés, boutons équipe/bonnet) via `merge_csv_files` :
  aucun plantage, aucune valeur inf/nan dans le CSV produit ; CI v12-ci verte sur `agent/p1-293` avant l'avance rapide.
- Vérifié sans défaut : `scoreboard_clock` (NaN/inf → raison), `stats_export`, `pool.parse_pool_length` (nan/inf refusés),
  `tracking_export`, `report_first_visual` (pics d'activité jamais convertis en action), `video_action_schema`
  (`allow_inf_nan=False`, bonnet/équipe effacés sans preuve), `ultimate_analytics.note_tags` (non finis écartés).
- Remarque (non traitée, choix de conception existant) : dans un CSV, un `video_s` illisible rejette la ligne entière
  (listée), alors qu'un instant au-delà de la fin de la vidéo est seulement retiré (événement gardé). Cohérence à
  décider si un utilisateur s'en plaint ; `services/cap_number_vision.py` n'est importé nulle part (code mort, P3).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~08:40–09:25 UTC (passage 141)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but et seuil de plaque
  tournante en attente). Aucun commit externe depuis le passage 140. Angle nouveau : entrée vidéo du suivi 3D
  (`tracking3d_routes._store_video`, multi-fichiers du logiciel local) comparée à l'import principal ; fuzz
  `generate_report` (1 500 codages aléatoires : aucun plantage, aucun nan/inf/None/pourcentage > 100 % ou négatif) et
  invariants `compute` (2 000 codages : buts/tirs d'équipe = lignes codées, chronologie finale = buts, somme des
  buteuses ≤ buts) — sans défaut.
- Fait : P2-197 (suivi 3D : .mts / .ts / .mpg / .3gp… refusés → acceptés et convertis en .mp4 avant lecture OpenCV),
  P2-198 (multi-fichiers : tout ou rien, plus d'analyses orphelines, fichier fautif nommé), P2-199 (WebM sans durée :
  durée −9·10¹⁵ s → réparée par copie de flux, sinon 0 = inconnue), P2-200 (logiciel local : même vidéo lue
  directement → refus explicite au lieu d'une analyse vide), P3-59 / P3-60 (réponse Gemini mal formée, variantes
  d'adresse YouTube).
- Tests : 2 nouveaux fichiers (5 tests de route, vérifiés par la CI ; 3 tests purs exécutés localement) ; 899 tests purs
  locaux OK (2 fichiers non collectables localement faute de fastapi, préexistant) ; CI v12-ci verte sur
  `agent/p2-197`, `agent/p2-198`, `agent/p2-199` et `agent/p2-200` avant chaque avance rapide de main.
- Vérifié sans défaut : `analytics/csv_safe`, `rounding`, `xlsx_import` (relu), `services/analysis_diagnostics`,
  `remote_video` (garde « référence uniquement »), `video_action_provider`.
- Lacunes : aucune nouvelle P0. `tracking3d/autocolors`, `calib_check`, `autocalib` lisent aussi le nombre d'images
  OpenCV sans garde, mais ne sont appelés qu'après `_store_video` (copie réparée, P2-199) ou sur une vidéo refusée
  ensuite par le pipeline (P2-200) — sans effet constaté, non traité.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), P3-1.

### 2026-12-09 ~09:40–10:15 UTC (passage 142)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but, seuil de plaque tournante). Aucun commit
  externe depuis le passage 141. Angle nouveau : enregistrements de navigateur / d'écran (WebM sans durée) dans le
  parcours PRINCIPAL d'import (fichier unique, multi-fichiers, ajout / insertion de parties), reproduits localement avec
  ffmpeg (`-f webm pipe:1`).
- Fait : P1-294 (multi-fichiers : parties WebM sans durée refusées « illisibles » → réparées en place et assemblées ;
  fichier unique réparé avant l'analyse ; suivi vidéo jamais en durée négative ; insertion d'une partie oubliée idem),
  P2-201 (modules du suivi 3D : nombre d'images négatif jamais lu comme une durée, lacune du passage 141).
- Tests : 2 nouveaux fichiers (5 tests, ffmpeg + OpenCV, 4 exécutés localement, 1 dépend de fastapi → CI) ; tests purs
  analytics + video_parts OK localement (875) ; CI v12-ci verte sur `agent/p1-294` (2 commits) avant l'avance rapide de
  main ; CI v12-ci verte sur `agent/p2-201` avant l'avance rapide.
- Vérifié sans défaut : `video_action_runner` (normalise déjà un WebM sans durée), `vision_baseline` (normalisation +
  gardes `> 0`), `browser_capture_media._opencv_metadata`, `local_start_routes._probe`.
- Lacunes : aucune nouvelle P0. `services/cap_number_vision.py` (lecture des numéros de bonnet, 296 lignes) n'est importé
  nulle part : GARDÉ volontairement (brique candidate pour l'identité des joueuses, à brancher comme « candidat à
  vérifier » avec preuves répétées) — ne pas supprimer sans décision.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions
  humaines (`after_timeouts`, format de séance de tirs au but, seuil de plaque tournante), brancher `cap_number_vision`
  comme candidat (P2, à évaluer), P3-1.

### 2026-12-09 ~10:40–11:05 UTC (passage 143)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; décisions `after_timeouts` (P1-90), format de séance de tirs au but, seuil de plaque
  tournante). Aucun commit externe depuis le passage 142. Angles nouveaux : (1) évaluation de `cap_number_vision` avant
  tout branchement ; (2) tests métamorphiques de `events.compute` — échange des équipes A↔B (1 500 codages) et ordre des
  lignes mélangé (1 500 codages) : résultats identiques (à l'ordre d'affichage près), aucun défaut ; XSS des champs
  codés / noms / titre dans `generate_report` (400 codages hostiles) : rien de non échappé ; (3) parité des entrées
  multi-fichiers (import du site, suivi 3D, logiciel local, ajout de parties).
- Fait : P2-202 (bonnets : échantillonnage par paires ; brique évaluée — 23 s/image, 0/3 numéros lus, 2 faux — NON
  branchée), P2-203 (logiciel local : caméscopes .mts/.ts/.mpg trouvés et convertis, WebM sans durée réparé, original
  intact), P2-204 (ordre naturel Q2 < Q10 dans suivi 3D, logiciel local, regroupement), P1-295 (même vidéo choisie deux
  fois = durée et actions doublées → refus nommé partout : import, ajout/insertion de parties y compris contre les
  parties déjà assemblées via empreinte SHA-256 du manifeste, suivi 3D multi-fichiers, logiciel local, regroupement).
- Tests : 4 nouveaux fichiers (13 tests ; 7 purs exécutés localement, 6 de route → CI) ; 978 tests purs locaux OK
  (7 erreurs préexistantes faute de fastapi) ; CI v12-ci verte sur `agent/p2-202`, `agent/p2-203`, `agent/p2-204`,
  `agent/p1-295` avant chaque avance rapide de main. Une CI rouge intermédiaire sur `agent/p1-295` (3 tests existants
  simulaient deux quart-temps avec le même fichier, désormais refusé) → fixtures à contenus distincts, assertions
  inchangées, puis verte.
- Lacunes : P1-296 (YouTube : lecteur figé sans état « buffering » — publicité, image figée — décale tous les instants
  suivants ; piste détaillée dans l'item, non vérifiable sans accès YouTube). Suivi 3D : `.ogv` accepté à l'import du
  site mais pas au suivi 3D (mineur, non traité).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~97 % (P1-296 découvert).
- Prochaines priorités : P1-296 (avec lecteur YouTube simulé sous Playwright), fusion PR #111 (humain) pour P1-31,
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions humaines (`after_timeouts`, séance de tirs au but, seuil de
  plaque tournante), P3-1.

### 2026-12-09 ~11:40–12:10 UTC (passage 144)
- Audit : P0/P1 restants toujours bloqués hors P1-296 (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111,
  fusion humaine ; décisions `after_timeouts`, séance de tirs au but, seuil de plaque tournante). Aucun commit externe
  depuis le passage 143.
- Fait : P1-296 en 3 étapes (capture YouTube : chronologie gelée tant qu'un lecteur intégré s'écarte de l'instant attendu
  `segmentStarts[i]` + temps actif × vitesse — gel sans « buffering », publicité insérée ou d'avant-match, micro-coupures,
  retard de démarrage de ~1,3–2 s qui décalait jusqu'ici TOUS les instants ; lecteur replacé à l'instant attendu ; lecteur
  mort abandonné après 90 s avec message « à vérifier »), P2-205 (`.ogv`/`.ogg` au suivi 3D et au logiciel local).
- Tests : `tests/test_youtube_player_stall_p1_296.py` (10 tests, JS extrait de `capture_turbo_routes_v7` exécuté sous Node
  avec lecteurs/horloge simulés, chaque scénario avec témoin sans correctif), `tests/test_youtube_player_stall_page_p1_296.py`
  (page servie v16 + validité JS de tous les scripts — CI), `tests/test_tracking3d_ogv_p2_205.py` (2) ; 863 tests purs
  locaux OK ; CI v12-ci verte sur `agent/p1-296`, `agent/p2-205`, `agent/p1-296b` (2 runs) avant chaque avance rapide.
- Lacunes : comportement réel de l'API IFrame YouTube pendant une publicité (temps/durée renvoyés) non vérifiable ici ;
  la correction du retard de démarrage saute ~1,5 s de contenu au début de chaque capture (frames figées enregistrées à la
  place) — préférable à un décalage permanent, à confirmer sur une vraie capture.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : vérifier P1-296 sur une vraie capture YouTube (humain : comparer l'instant d'un but au temps
  du lecteur), fusion PR #111 (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions humaines,
  P3-1.

### 2026-12-09 ~12:40–13:15 UTC (passage 145)
- Environnement : **pip fonctionne de nouveau** → suite complète exécutée localement (1 776 passés, 4 échecs
  environnementaux attendus faute de `rapidocr-onnxruntime==1.4.4`, verts en CI) ; section « Environnement » mise à jour.
- Angle nouveau : parcours de bout en bout RÉEL (TestClient, sans simulation) pour les 3 entrées — fichier unique
  (vidéo synthétique ffmpeg 24 s), multi-fichiers (Q2.mp4 + Q1.mp4 dans le désordre + 2 CSV `,` / `;` dont une ligne
  invalide), lien YouTube (`/analysis/url/create` → capture d'onglet) : toutes les pages du parcours répondent 200
  (résultat, statistiques, codage, rapport HTML, ZIP, CSV, statut), ordre Q1/Q2 respecté, score codé juste (1–1,
  2 / 2 tirs), périodes 3–4 manquantes signalées, aucun candidat compté comme statistique.
- Fait : P2-206 (chronologies du rapport en français : types/issues internes remplacés par des libellés, valeurs
  d'origine conservées), P2-207 (lecture tactique rédigée au lieu d'un dictionnaire brut ; renvoi explicite au rapport
  statistique quand un codage existe).
- Tests : `tests/test_unified_timeline_labels_p2_206.py` (4), `tests/test_tactical_summary_p2_207.py` (4) ; suite
  complète locale OK (hors 4 échecs environnementaux) ; CI v12-ci sur `agent/p2-206` avant l'avance rapide de main.
- Lacunes : P2-208 (lecture tactique aveugle au codage / fichier de stats — « Données insuffisantes » sur un match
  entièrement codé ; atténué par la note de P2-207). Pas d'autre texte brut (`mot_mot`) restant sur les pages du
  parcours après correctifs.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P2-208, vérifier P1-296 sur une vraie capture YouTube (humain), fusion PR #111 (humain) pour
  P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, décisions humaines, P3-1. Réutiliser le parcours de bout en
  bout réel (scripts décrits ci-dessus) à chaque passage pour détecter des régressions d'affichage.

### 2026-12-09 ~13:40–14:15 UTC (passage 146)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; décisions humaines). Aucun commit externe depuis le passage 145. Suite complète locale disponible (pip OK).
- Fait : P2-208 (lecture tactique : tableau « Lecture du codage par situation » — buts / tirs / possessions codés par
  situation et par équipe, hors vidéo, mêmes règles d'inconnu que le score, alerte si la colonne situation n'est jamais
  codée ; page résultat + rapport portable), P1-297 (« perd le ballon sur 100 % de ses possessions » alors que la seule
  possession finissait par un but → % non mesuré, écart expliqué), P1-298 (possessions / pertes codées pour une seule
  équipe → « – » chez l'autre, jamais 0). Défauts P1-297 / P1-298 trouvés par le parcours de bout en bout réel (lien
  YouTube + import CSV → page résultat / statistiques).
- Tests : `test_tactical_coded_situations_p2_208.py` (6), `test_analytics_loss_ratio_p1_297.py` (3),
  `test_analytics_possessions_one_team_p1_298.py` (4) ; suite complète locale 1 782 passés (hors 4 échecs
  environnementaux rapidocr) ; CI v12-ci verte sur `agent/p2-208`, `agent/p1-297`, `agent/p1-298b`, `agent/p3-elision` avant chaque avance rapide de main.
- Lacunes : P2-209 (fin des 30 s non comptée comme perte — décision staff). Fait aussi (P3) : élision des noms d'équipe
  dans les points clés (« Meilleure période d'Équipe B », « Choix de tir d'Aix » ; `analytics.report.de`).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P2-209 (décision), vérifier P1-296 sur une vraie capture YouTube (humain), fusion PR #111
  (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1. Continuer le parcours réel avec des
  codages variés (une seule équipe, possessions partielles, feuilles de totaux) pour débusquer d'autres « 0 » abusifs.

### 2026-12-09 ~14:40–15:30 UTC (passage 147)
- Audit : P0/P1 restants toujours bloqués (vraies vidéos 1080p, PR #111, décisions humaines). Aucun commit externe
  depuis le passage 146. Angle : codages variés (une seule équipe, types codés d'un seul côté) sur le rapport complet.
- Fait : P1-299 (passes d'une seule équipe → « – » chez l'autre, tableau individuel + `joueuses.csv`), P1-300 (duels /
  relances d'une seule équipe → « – », somme des actions défensives partielle ; 2 assertions existantes mises à jour,
  changement de comportement documenté), P1-301 (adversaire présent seulement par ses fautes / temps morts = non codé :
  score « ? », plus de « jamais en tête »).
- Exploré sans changement : interceptions / contres / penalties / sprints d'un seul côté (0 plausible, P1-103), temps de
  jeu d'une seule équipe, temps morts, penalty + but sur penalty.
- Tests : `test_analytics_passes_one_team_p1_299.py` (4), `test_analytics_duels_relances_one_team_p1_300.py` (3),
  `test_analytics_one_team_fouls_only_p1_301.py` (4) ; suite complète locale 1 802 passés (hors 4 échecs
  environnementaux rapidocr) ; CI v12-ci verte sur `agent/p1-299`, `agent/p1-300` (et `agent/p1-301`) avant avance rapide.
- Fait aussi : P2-210. Lacunes : P2-210 traité dans le même passage (équipe « non codée » à cause d'un codage d'une seule équipe : ses exclusions commises codées sont
  masquées en « – » dans la défense et les exports — les réafficher sans réactiver score / supériorités).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P2-209 (décision), vérifier P1-296 sur une vraie capture YouTube (humain), PR #111
  (humain) pour P1-31, P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1.


### 2026-12-09 ~15:40–16:25 UTC (passage 148)
- Audit : P0/P1 restants toujours bloqués (vraies vidéos 1080p, PR #111, décisions humaines). Aucun commit externe
  depuis le passage 147. Angles : décision P2-209, cohérence exports / couverture / points clés avec P1-298…P1-301,
  balayage automatique de 40 codages aléatoires (texte brut, None/nan, % > 100) et de 200 codages pour des invariants
  (buts = encaissés adverses, arrêts + buts adverses = cadrés adverses, sup ↔ inf adverses, sommes par période) : RAS.
- Fait : P2-209 (décision : fin des 30 s comptée à part, ligne « Fins des 30 s (hors pertes) »), P1-302 (exports CSV :
  possessions / pertes de l'équipe non codée vides au lieu de 0), P1-303 + P2-211 (codage d'une seule équipe :
  exclusions obtenues et supériorité de l'équipe codée réaffichées quand les fautes adverses sont codées), P1-304
  (couverture des 12 familles alignée : « Partiel » au lieu de « Mesuré »), P2-212 (pertes hors périodes à possessions
  signalées à côté du %), P1-305 (pertes individuelles de l'équipe non codée « – »).
- Tests : `test_analytics_shot_clock_p2_209.py` (5), `test_stats_export_possessions_one_team_p1_302.py` (4),
  `test_analytics_excl_obtained_one_team_p1_303.py` (3), `test_analytics_coverage_one_side_p1_304.py` (3),
  `test_analytics_player_losses_unknown_p1_305.py` (2) ; 4 assertions existantes mises à jour (comportement documenté
  dans P1-304 / P2-212). Suite complète locale 1 820 passés (hors 4 échecs environnementaux rapidocr) ; CI v12-ci verte
  sur `agent/p2-209`, `agent/p1-302`, `agent/p2-211`, `agent/p1-304` (et `agent/p1-305`) avant chaque avance rapide.
- Lacunes : pertes codées par lignes « perte » d'une seule équipe SANS aucune possession codée → l'autre reste à 0
  (règle d'équipe P1-298 inchangée, à trancher si un cas réel apparaît). Messages de cohérence citant les codes du
  fichier (« exclusion_obtenue », « jeu_place ») : volontaire (vocabulaire de codage à corriger dans le fichier).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : vérifier P1-296 sur une vraie capture YouTube (humain), PR #111 (humain) pour P1-31,
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1. Réutiliser les balayages aléatoires (scripts décrits ci-dessus :
  codages aléatoires → `build` / exports, recherche de texte brut et d'invariants) après chaque changement d'`analytics/`.

### 2026-12-09 ~16:40–17:10 UTC (passage 149)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine). Aucun commit externe depuis le passage 148. Angle : lacune notée au passage 148 (pertes d'une seule équipe
  sans possession codée).
- Fait : P1-306 (lignes « perte » d'une seule équipe, aucune possession codée de l'autre → ses pertes « – » au
  comparatif, par période, dans les exports et par joueuse, au lieu de 0). Vérifié sans changement : sprints (ligne =
  sprint gagné, 0 possible), points clés et couverture sur ce codage.
- Tests : `test_analytics_losses_one_team_p1_306.py` (5) ; suite complète locale 1 825 passés (hors 4 échecs
  environnementaux rapidocr) ; CI v12-ci verte sur `agent/p1-306` avant avance rapide de main.
- Lacunes : aucune nouvelle P0/P1.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 (aplatir la chaîne capture_turbo v4…v16, gros chantier).

### 2026-12-09 ~17:40–18:20 UTC (passage 150)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 149. Angles : P3-1 (seul item actionnable)
  par étapes sûres, rapport complet d'un match nominal (deux équipes, 4 périodes, tous types codés : générateur
  aléatoire vérifié à la main contre la vérité terrain — score, tirs, arrêts, supériorités, séries, temps en tête,
  exclusions / penalties, tableaux individuels : RAS), ordre des fichiers multi-parties.
- Fait : P3-1 étapes (a)–(d) (V8 fusionnée dans V7 ; finalisations /finish mortes de V4–V9 et page / image /
  finalisation mortes de la base retirées ; `capture_turbo_routes_v4.py` et `_v8.py` supprimés, ~1 000 lignes mortes en
  moins ; tests source réorientés vers les modules réellement servis, assertions conservées) ; P1-307 (parties vidéo et
  fichiers de stats nommés « Première / Deuxième période », « first / second quarter » rangés dans l'ordre du match).
- Tests : `test_natural_order_ordinals_p1_307.py` (4) ; suite complète locale 1 821 passés (hors 4 échecs
  environnementaux rapidocr) ; CI v12-ci verte sur `agent/p3-1-v8`, `agent/p3-1-finish`, `agent/p3-1-base`,
  `agent/p1-307` avant chaque avance rapide de main. (`live-browser-capture-e2e` : rouge avant ce passage, P1-31.)
- Lacunes : `music.youtube.com/watch?v=…` non reconnu comme YouTube (traité en lien générique) — mineur, non traité ;
  chronos YouTube « t=1:02:03 » lus 0 (format non produit par YouTube).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 suite (fusions de couches vivantes V6→V7, V9→V10 : relancer
  le script d'inventaire AST décrit dans P3-1 après chaque étape).

### 2026-12-09 ~18:40–19:20 UTC (passage 151)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 150. Angles : lacunes YouTube notées au
  passage 150, P3-1 (fusions de couches vivantes).
- Fait : P3-61 (liens `music.youtube.com` reconnus partout, départ « t=1:02:03 » lu, « t=inf » = début) ; P3-1 (e)
  V9 fusionnée dans V10 et (f) V6 fusionnée dans V7 (code déplacé tel quel, 12 → 10 fichiers de capture).
- Attention numérotation : P3-58…P3-60 existaient déjà (passages 139/141) → toujours chercher le plus grand numéro
  (`grep -o "P3-[0-9]*" docs/AGENT_BACKLOG.md | sort -t- -k2 -n | tail -1`) ET les branches `agent/*` existantes avant
  d'en nommer une (une branche distante du même nom fait refuser le push et la CI tourne sur l'ancienne).
- Tests : `test_youtube_music_and_clock_start_p3_61.py` (3, 2 échouent sans le correctif) ; suite complète locale
  1 824 passés à chaque étape (les 2 fichiers rapidocr désélectionnés localement, verts en CI) ; CI v12-ci verte sur
  `agent/p3-61`, `agent/p3-1-v9` (et `agent/p3-1-v6`) avant chaque avance rapide de main.
- Lacunes : aucune nouvelle P0/P1. V5 reste importée par `priority_analysis_routes` et par
  `test_analysis_measurement_recovery` (non exécutable localement) : la fusionner seulement avec la CI comme juge.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 suite (V5→V7, V11→V12…).

### 2026-12-09 ~19:40–20:15 UTC (passage 152)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 151. Angles : P3-1 (fusion V5→V7),
  formes de liens YouTube (live/, shorts/, m., nocookie, embed ?start=, youtu.be ?t=1h2m3s, #t= : RAS), doublons entre
  fichiers de stats importés ensemble (déjà gérés, `app_bridge` ~l. 1359).
- Fait : P3-1 (g) V5 fusionnée dans V7 (10 → 9 fichiers de capture) ; P3-62 (`time_continue=` lu comme départ).
- Tests : `test_youtube_time_continue_p3_62.py` (2) ; suite complète locale 1 824 puis 1 826 passés (2 fichiers
  rapidocr désélectionnés localement ; leur partie bandeaux vérifiée à la main avec OCR simulé sur V7) ; CI v12-ci verte
  sur `agent/p3-1-v5` et `agent/p3-62` avant chaque avance rapide de main.
- Lacunes : aucune nouvelle P0/P1. Fusions restantes de P3-1 (V7→V10, V11…V16) touchent des modules surveillés par
  `live-browser-capture-e2e.yml` (rouge depuis P1-31) ou remplacés par de nombreux tests (`v7.run_*`) : ne les faire
  qu'avec un juge e2e vert.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P3-1 suite quand la CI e2e sera verte.

### 2026-12-09 ~20:40–21:25 UTC (passage 153)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; P2-202 : ne pas brancher). Commit externe `63e1d1e` (CSS seul). Angles : fuzz de l'import
  (3 000 fichiers CSV aléatoires, encodages/séparateurs/valeurs extrêmes : aucun plantage) et du générateur de rapport
  (800 journaux aléatoires valides, prolongations, TAB, bassins : aucun plantage) ; parcours réel TestClient qui suit
  TOUS les liens d'un match (stats seules, vidéo unique synthétique, 2 parties vidéo, lien YouTube) en lisant le texte
  rendu → 3 défauts de logique trouvés.
- Fait : P1-308 (page du match, rapport coach, analyse approfondie, tactique : bandeau « N actions codées · score codé »
  + lien rapport statistique au lieu de « 0 événement / Score tagué —–— » seuls ; vision / interpréteur sans vidéo :
  explication au lieu de « Source tierce » / bouton voué au refus 400) ; P1-309 (« lectures du score » = lectures où un
  score est reconnu, plus le texte OCR illisible ; rapport coach : nombre au lieu de « OUI ») ; P3-63 (« confiance LOW »
  → « Confiance faible » dans la chronologie unifiée ; accords « 0 changement … 0 événement confirmé »).
- Tests : `test_coded_stats_notice_p1_308.py` (3), `test_score_readings_count_p1_309.py` (4),
  `test_timeline_confidence_french_p3_63.py` (2) ; suite complète locale 1 832+ passés (2 fichiers rapidocr désélectionnés,
  verts en CI) ; CI v12-ci verte sur `agent/p1-308`, `agent/p1-309`, `agent/p1-309b`, `agent/p3-63` avant avance de main.
- Lacunes : aucune nouvelle P0. Pistes : le script de parcours (`register` → import → suivre tous les liens
  `/matches/{id}/…` → texte rendu sans script/style) est très productif — le relancer après chaque gros changement
  d'interface ; les pages historiques (`/report`, `/intelligence`, `/tactics`) gardent deux sources (événements tagués
  vs codage) : une vraie fusion (calculer leurs indicateurs depuis le codage) serait P2, à faire sans dupliquer
  `analytics/`.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p, P2 : indicateurs des pages historiques depuis le codage.

### 2026-12-09 ~21:40–22:30 UTC (passage 154)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 153. Angle : parcours réel
  TestClient d'un match « Men » (stats seules, puis vidéo synthétique ffmpeg importée SANS simulation) en lisant le texte
  rendu de toutes les pages `/matches/{id}/…` + recherche des jetons `snake_case` / anglais restants.
- Fait : P2-213 (rapport statistique d'un match masculin accordé au masculin, `analytics/wording.py`) ; P3-64 (même
  accord sur toutes les pages HTML d'un match masculin, middleware sous GZip, navigation inchangée) ; P2-214 (tableaux de
  mesures : plus de clés internes « readiness SPARSE », « player attribution pct »…) ; P3-65 (codes bruts de la page du
  match, titres d'extraits, badges de phase).
- Tests : `test_report_wording_men_p2_213.py` (4), `test_match_pages_wording_men_p3_64.py` (3),
  `test_measurement_labels_p2_214.py` (2), `test_media_and_phase_labels_p3_65.py` (4) ; suite complète locale 1 839 →
  1 844+ passés (2 fichiers rapidocr désélectionnés, verts en CI) ; CI v12-ci verte sur `agent/p2-213`, `agent/p3-64`,
  `agent/p2-214` (et `agent/p3-65`) avant chaque avance rapide de main. Surcoût mesuré du middleware : ~1 ms par page
  (match féminin), 3–10 ms (match masculin, réécriture).
- Lacunes : textes produits côté navigateur (`static/*.js`, i18n) restent au féminin pour un match masculin ; pages
  globales (fiches joueuses, tableau de bord) aussi (choix : navigation commune). Après parcours, plus aucun jeton
  `snake_case` visible sur les 11 pages d'un match vidéo (hors nom de colonne `video_s` sur la page de codage, voulu).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ; relancer le parcours (jetons bruts, accords) sur un match en
  plusieurs parties vidéo et sur un match YouTube capturé.

### 2026-12-09 ~22:40–23:20 UTC (passage 155)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 154. Angle : parcours réel TestClient d'un
  match importé en 2 parties vidéo (ffmpeg testsrc/testsrc2 + son, 12 s chacune) en suivant tous les liens
  `/matches/{id}/…` (11 pages HTML, 19 preuves, exports CSV/JSON/HTML : tous 200). Deux fichiers identiques : refus 400
  attendu (P1-295) confirmé.
- Fait : P3-66 (codes bruts de confiance/version et accords en nombre ; badge « rating-v2 » erroné) ; P2-215 (bandeau
  des pages historiques : buts / tirs / efficacité codés par équipe et par situation).
- Tests : `test_raw_codes_and_counts_p3_66.py` (5), `test_coded_notice_indicators_p2_215.py` (2) ; suite complète
  locale 1 853 puis 1 855 passés (2 fichiers rapidocr
  désélectionnés, verts en CI).
- Lacunes : cartes KPI de la page interprétation (« 0 » + « indices de score… ») gardent une légende au pluriel (forme
  de légende, acceptable) ; parcours d'un match YouTube capturé (capture navigateur réelle) toujours non rejoué ici.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ; P2 : indicateurs des pages historiques depuis le codage.

### 2026-12-09 ~23:40 – 2026-12-10 ~00:10 UTC (passage 156)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 155. Angles : (1) parcours réel TestClient
  d'un match YouTube capturé (capture navigateur simulée par une vraie vidéo VP9 ffmpeg envoyée en morceaux, finish →
  rapport) en suivant tous les liens (10 pages, toutes 200) ; (2) parcours d'un match créé depuis une feuille de fautes
  seule (16 pages) ; (3) contrôle d'invariants sur 3 000 codages aléatoires (`analytics.events.compute` : buts = somme des
  périodes = somme des joueuses = somme des situations, tirs ≥ cadrés ≥ buts, encaissés = buts adverses, arrêts ≤ tirs
  cadrés adverses non marqués…) → AUCUNE violation.
- Fait : P1-310 (« Arrêts 0/0 » par période sans tir codé) ; P1-311 (section tirs « 0/0 (–) » + demi-bassins vides,
  message supériorité faux « au moins un but suit… », « but adverse ≤ 20 s : non » inconnu, points clés) ; P2-216
  (bandeau du rapport statistique sans codage ni événement vérifié) ; P2-217 (page résultat d'un match sans vidéo :
  blocs de traitement vidéo vides retirés, plus d'offre Tracking 3D sans lien) ; P1-312 (possessions sans tir : buts après
  perte / tirs par possession / moment du tir non mesurés).
- Tests : `test_analytics_no_shots_saves_p1_310.py` (9), `test_stats_page_empty_p2_216.py` (1),
  `test_result_page_no_video_p2_217.py` (2) ; suite complète locale 1 861 → 1 867 passés (2 fichiers rapidocr
  désélectionnés, verts en CI) ; CI v12-ci verte sur `agent/p1-310`, `agent/p2-216`, `agent/p2-217` (et `agent/p1-312`) avant chaque
  avance rapide de main.
- Lacunes : la capture YouTube simulée (10 s VP9 testsrc2) publie 0 échantillon Vision (« too_few_retained_frames ») mais
  1 candidat « activité visuelle » dans la chronologie — cohérent (candidat signalé à vérifier), à revoir sur vraie
  capture ; « Pen. obt. » par joueuse : « 0 » côté équipe codée, « – » côté adverse quand la provocatrice n'est pas codée
  (acceptable, à confirmer).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ; relancer les parcours (script : register → import/capture → suivre
  tous les liens `/matches/{id}/…` → texte rendu) sur d'autres formes partielles (passes seules, contres / interceptions
  seuls, entrées / sorties seules) en cherchant « 0/0 », « 0 % » et zéros sur des familles non codées.

### 2026-12-10 ~00:40–01:30 UTC (passage 157)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 156. Angle (priorité notée au passage 156) :
  rapports `analytics.cli.generate_report` sur codages partiels — passes seules, contres / interceptions / pertes seuls,
  entrées / sorties seules, duels / relances seuls, sprints / temps morts seuls, tirs sans tireuse ni exclusion, tirs d'une
  seule équipe — en cherchant « 0/0 », « 0 % » et zéros sur des familles non codées.
- Fait : P1-313 (passes décisives « 0 » par joueuse sans aucun tir codé ; « Tirs localisés 0/0 » / « Tirs avec tireuse
  0/0 » en qualité des données) ; P1-314 (aucune exclusion ni possession 6c5 codée : « supériorité 0/0 », « infériorité
  défendue 0/0 », « Sup. 0/0 » par période → « 0/– · occasions non mesurées » ; export CSV vide au lieu de « ≥0 » ;
  `sup_floor_brutality` vrai à tort sur liste vide corrigé).
- Tests : `test_analytics_passes_only_p1_313.py` (3), `test_analytics_man_up_unknown_p1_314.py` (4) ; suite complète
  locale 1 870 → 1 874 passés (2 fichiers rapidocr désélectionnés, verts en CI) ; CI v12-ci verte sur `agent/p1-313`,
  `agent/p1-314` (et `agent/p1-314b`) avant chaque avance rapide de main.
- Vérifié sans défaut : entrées / sorties seules, sprints / temps morts seuls, contres / interceptions seuls (« Contres 0 »
  côté sans contre = règle P1-103 « type codé pour l'autre équipe »), pertes par période (« – » côté sans perte, P1-305),
  « Arrêts 0/0 » d'une période sans tir adverse alors que des tirs sont codés (vrai 0/0, gardé).
- Lacunes : « 1/≥1 » reste la forme du plancher quand des buts « superiorite » existent sans exclusion (voulu, P1-259) ;
  parcours YouTube réel toujours non rejoué.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, vérifier P1-296 sur une vraie capture YouTube (humain),
  P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ; poursuivre les codages partiels côté pages HTML de l'application
  (page du match, interprétation, feuille de match) et exports JSON, pas seulement le rapport `generate_report`.

### 2026-12-10 ~01:40–02:25 UTC (passage 158)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Seul commit externe : bot CSS `73d11f2` (rebase sans conflit). Angle (priorité du
  passage 157) : parcours réels TestClient sur codages partiels côté pages HTML de l'appli, exports JSON / CSV / ZIP,
  import multi-fichiers (CSV `,` + `;`, classeur .xlsx à feuilles par période + feuille de totaux), aller-retour
  export → réimport (remplacer / ajouter : identique), vidéo importée en 2 fichiers (dont un sans son), feuille de totaux seule.
- Fait : P2-218 (`report.json` / `/api/…/performance` : clé `coded_stats`) ; P1-315 (export CSV joueuses : buts / tirs
  par situation vides quand aucune situation n'est codée) ; P1-316 (+ suites : feuille de totaux seule — bandeaux du
  rapport statistique, de la page résultat, des pages tagués, `report.json`, README de l'export ; feuille d'une seule équipe « 5 – ? »).
- Tests : `test_report_json_coded_stats_p2_218.py` (3), `test_export_player_situations_uncoded_p1_315.py` (2),
  `test_box_sheet_only_banner_p1_316.py` (5) ; suite complète locale 1 877 → 1 884 passés (2 fichiers rapidocr
  désélectionnés, verts en CI) ; CI v12-ci verte sur `agent/p1-315`, `agent/p1-316`, `agent/p1-316b`, `agent/p1-316c`. Écart de méthode :
  `P1-316 (suite)` a été poussé sur main avec le rebase avant la fin de sa CI (tests ciblés verts) — CI verte ensuite.
- Vérifié sans défaut : codages partiels de 24 actions (tirs d'une seule équipe, exclusions, pertes, tirs sans
  position, passes + tirs, buteuses, fautes d'une équipe, tirs au but seuls, gardiennes) sur toutes les pages liées ;
  exports équipes / périodes ; vidéo 2 parties (correspondance des parties, « sans son » non mesuré, candidats « à vérifier »).
- Lacunes : `/api/…/performance` garde un `statboard` de zéros quand aucun événement n'est tagué (`event_count` 0 ;
  vrai pour les événements tagués, désormais accompagné de `coded_stats`) ; feuille de totaux seule : « Points clés »
  et « Comparatif » restent « – » (la feuille n'est pas mélangée aux sections chronologiques, voulu).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; P3-1 (aplatissement V6→V5/V7, V9→V10) si rien d'autre ; poursuivre les parcours
  réels sur combinaisons feuille de totaux + codage partiel + liens YouTube multiples.

### 2026-12-10 ~02:40–03:20 UTC (passage 159)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 158. Angle (priorité du passage 158) :
  parcours réels TestClient sur combinaisons feuille de totaux + codage partiel + liens YouTube multiples.
- Fait : P1-317 (+ suite : match en plusieurs liens YouTube non calés — les lignes « partie 2, 3 » d'un fichier de
  codage étaient REJETÉES avec leurs buts → gardées sans instant vidéo, avis « Instants vidéo retirés, à vérifier ») ;
  P2-219 (+ suite : `/stats/import/new` enregistre le lien YouTube et ses parties saisis dans le même formulaire ; bouton
  du lien avec fichiers de stats choisis → confirmation et envoi par le bouton des statistiques, vérifié dans Chromium).
- Tests : `test_youtube_uncalibrated_part_p1_317.py` (5), `test_stats_import_with_youtube_p2_219.py` (5) ;
  `test_match_stats.py::test_several_youtube_links_for_one_match` mis à jour vers le nouveau comportement (assertions
  aussi strictes, décision dans P1-317) ; suite complète locale 1 884 → 1 894 passés (2 fichiers rapidocr désélectionnés,
  verts en CI) ; CI v12-ci verte sur `agent/p1-317` (et `agent/p2-219` avant l'avance rapide de main).
- Vérifié sans défaut : événements + feuille de totaux dans un même import (écarts buts / tirs par équipe et par joueuse
  listés « à vérifier », colonnes non codées non comparées) ; issue « manqué » refusée avec la raison (ambiguë, voulu
  P2-130) ; pages résultat / match / rapport / export HTML d'un match « stats + lien YouTube ».
- Lacunes : la page « Coder le match » sur une partie YouTube non calée calcule `partOffset` = NaN (instant non
  enregistré : à confirmer sur un vrai lecteur) ; « Ajouter au codage » d'un fichier déjà importé sans instant vidéo
  puis réimporté avec instants = doublon signalé « même instant, détails différents » (d'où le conseil « Remplacer »).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; vérifier dans Chromium la page « Coder le match » multi-liens (partie non calée,
  instant NaN) ; poursuivre les parcours réels (vidéo importée + lien YouTube + fichiers de stats sur un même match).

### 2026-12-10 ~03:40–04:30 UTC (passage 160)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 159. Angle (priorités du passage 159) : page
  « Coder le match » multi-liens dans Chromium (lecteur YouTube simulé), parcours lien YouTube + fichier vidéo importé +
  fichiers de stats sur un même match, « Ajouter au codage » avec / sans instants.
- Fait : P2-220 (±5 s et flèches inactifs dans une partie YouTube non calée → `v.seekBy`) ; P1-318 (instants codés sur le
  lien YouTube puis fichier importé : avis « à vérifier » sur page résultat / codage / rapport stats / export, retirés de la
  3D des tirs, sauf durées identiques) ; P1-319 (même action avec et sans instant vidéo dans deux sources : comptée une fois
  au lieu de doubler le score).
- Tests : `test_coding_seek_uncalibrated_part_p2_220.py` (2, Chromium), `test_youtube_timebase_after_attach_p1_318.py` (4),
  `test_merge_video_completion_p1_319.py` (4) ; suite complète locale 1 894 → 1 900 (puis + P1-319) passés (2 fichiers
  rapidocr désélectionnés, verts en CI) ; CI v12-ci verte sur `agent/p1-318` et `agent/p1-319` avant chaque avance rapide de main ; suite locale finale 1 904 passés.
- Lacunes : P2-221 (durée d'un lien YouTube unique jamais relevée) ; le « partOffset NaN » noté au passage 159 est sans
  conséquence sur les données (instant non enregistré, `isFinite` partout) — seul le déplacement était cassé (corrigé).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; P2-221 ; poursuivre les fusions multi-sources (feuille de match + export vidéo :
  colonnes complémentaires x/y, passeuse, gardienne sur la même action).

### 2026-12-10 ~04:40–05:20 UTC (passage 161)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 160. Angle (priorités du passage 160) :
  P2-221 puis fusions multi-sources (feuille de match + export vidéo, colonnes complémentaires).
- Fait : P2-221 (+ suite : durée d'un lien YouTube unique relevée par « Coder le match » et par la page de capture →
  P1-225 / P1-318 s'appliquent au lien unique) ; P1-320 (même action, colonnes complémentaires x/y, passeuse, instant,
  gardienne dans deux sources : une seule action complétée) ; P1-321 (tir sans tireuse d'un côté, avec de l'autre : une
  seule action ; aucune fusion si le fichier a plusieurs lignes au même instant, ordre des fichiers indifférent).
- Tests : `test_single_youtube_duration_p2_221.py` (6, dont 1 Chromium), `test_merge_complementary_columns_p1_320.py` (5) ;
  suite complète locale 1 909 → 1 915 passés (2 fichiers rapidocr désélectionnés, verts en CI) ; CI v12-ci verte sur
  `agent/p2-221` avant l'avance rapide de main (puis `agent/p1-320`, `agent/p1-321`). Parcours réel TestClient
  `/stats/import/new` feuille + export vidéo : 2 buts (et non 4), passeuse + x/y + instant réunis.
- Lacunes : la joueuse reste dans l'identité des actions autres que les tirs (perte / faute sans joueuse d'un côté = deux
  lignes « à vérifier », voulu par prudence) ; situation vide d'un côté et « supériorité » de l'autre = deux lignes
  (une situation vide vaut « jeu placé » à la lecture : non traitée comme complémentaire).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; situation vide vs renseignée entre deux sources (décider si complémentaire en
  distinguant « vide » de « jeu placé » à la lecture brute) ; poursuivre les parcours réels multi-sources.

### 2026-12-10 ~05:40–06:05 UTC (passage 162)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 161. Angle (priorité du passage 161) :
  situation vide vs renseignée entre deux sources.
- Fait : P1-322 (situation non codée dans une source = complémentaire de la situation codée dans l'autre, seulement si la
  source ne code aucune situation ; sinon contradiction signalée).
- Tests : `test_merge_situation_column_p1_322.py` (4) ; suite complète locale 1 915 → 1 919 passés (2 fichiers rapidocr
  désélectionnés, verts en CI).
- Lacunes : pertes / fautes sans joueuse d'un côté restent deux lignes « à vérifier » (voulu, P1-321).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; poursuivre (vérifié : un tir sans issue est rejeté avec la raison, jamais compté en double —
  rien à faire) ; CI v12-ci verte sur `agent/p1-322` avant l'avance rapide de main ; poursuivre les parcours réels multi-sources.

### 2026-12-10 ~06:40–07:25 UTC (passage 163)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine — `verify-live` toujours rouge sur main ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 162.
  Angle : parcours réels dans Chromium (TestClient servi par `page.route`, JS exécuté) — match créé depuis un CSV,
  vidéo synthétique 20 s importée, vidéo en 2 fichiers — sur les pages résultat, analyse approfondie, vision, interpréteur, suivi.
- Fait : P1-323 (analyse approfondie sans événement tagué : plus de « Tirs 0 » / comparaison 0 – 0 sous le score codé) ;
  P1-324 (fin d'extrait = fin réelle, plus « 14,4–24,6 s » sur 20 s) ; P2-222 (candidat sifflet en français, anciens
  candidats traduits à l'affichage) ; P2-223 (niveaux / clés internes du tableau « Analyst engineer » en français) ;
  P1-325 (fenêtres de jeu probables bornées à la durée ; % à la française sur la page vision) ; P2-224 (fichier d'origine
  + instant local de chaque extrait / candidat d'une vidéo en plusieurs fichiers ; note d'extrait dupliquée masquée).
- Tests : `test_engineer_lab_untagged_p1_323.py` (2, Chromium), `test_clip_end_and_whistle_text_p1_324.py` (3),
  `test_vision_windows_bounded_p1_325.py` (3), `test_result_video_part_labels_p2_224.py` (3) ; suite complète locale
  1 919 → 1 930 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main
  après suite locale verte (pas de branche CI ce passage).
- Lacunes : `static/analysis-metrics-surface.js` ne se monte plus (code mort chargé partout, P3, test existant) ; zones
  candidates du tableau à 0 % encore listées sur la page vision (honnête mais bruyant) ; l'interpréteur affiche « L1.7 »
  (jargon de niveau interne).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; poursuivre les parcours Chromium (JS exécuté) sur les autres pages de match
  (rapport tactique, fiches joueuses, export HTML) pour un match vidéo + codage partiel.

### 2026-12-10 ~07:40–08:25 UTC (passage 164)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 163. Angle (priorités du passage 163) :
  parcours réels TestClient (match créé depuis un CSV, lien YouTube seul, vidéo synthétique 30 s importée + codage
  partiel, CSV riche de 99 actions) sur rapport tactique, centre des rapports, page match, export HTML, .zip, liste des
  matchs, tableau de bord, rapport statistique.
- Fait : P2-225 (« L1.7 » retiré du titre de l'interpréteur) ; P2-226 (zones du tableau à 0 % masquées sur la page
  vision) ; P1-326 (export HTML d'un match sans vidéo : « Match sans vidéo » au lieu de « Vidéo identifiée mais non
  analysée ») ; P1-327 (dossier jamais analysé : « Analyse automatique pas encore faite / en cours » au lieu de « Analyse
  sans mesures sportives … La fin du traitement ») ; P1-328 (le .zip contient le même rapport portable que le
  téléchargement, avec le codage) ; P3-67 (10 « famille non évaluée » → une phrase) ; P2-227 / P2-229 (actions codées
  visibles dans « Vos matchs » et « Reprendre une analyse ») ; P3-68 (libellés de situation dans un contrôle de
  cohérence) ; P2-228 (colonne receveuse lue sur les passes, avec ou sans colonne passeuse).
- Tests : `test_autonomy_level_label_p2_225.py` (3), `test_vision_windows_bounded_p1_325.py` (+1),
  `test_portable_report_no_video_p1_326.py` (3), `test_scoreboard_not_run_p1_327.py` (4),
  `test_video_action_families_not_evaluated_p3_67.py` (2), `test_matches_list_coding_p2_227.py` (2),
  `test_receiver_column_p2_228.py` (3) ; deux assertions existantes remplacées par l'assertion équivalente du nouveau
  texte (`test_analysis_empty_report_export.py`, `test_analytics_consistency.py`) ; suite complète locale 1 930 → 1 948
  passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI) ; v12-ci verte sur main pour les pushs
  e6c5d41 → 135d037 (les suivants en cours au moment du journal).
- Lacunes : bloc « Analyse automatique des actions — l'administrateur doit connecter le moteur » affiché aussi pour un
  lien seul ; `_html_report` (ancien générateur du .zip) ne sert plus que de repli — à retirer avec son test
  (`test_analysis_measurement_recovery`, environnemental) quand la décision est documentée ; `team_kpis.csv` du .zip
  vide pour un match codé (voulu : événements vérifiés seuls, README précisé).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; continuer les parcours réels (vidéo importée + analyse terminée + codage, export
  .zip d'une vidéo en 2 fichiers, fiches joueuses depuis un codage importé).

### 2026-12-10 ~08:40–09:20 UTC (passage 165)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 164. Angle : fichiers de stats « de club »
  réalistes (colonnes Nom / Zone / Player, faute + issue, passe décisive sur sa ligne) passés par `merge_csv_files` puis
  par le parcours réel TestClient (match créé depuis un CSV ; vidéo importée en 2 fichiers + codage avec « partie » + .zip).
- Fait : P1-329 (faute d'issue « exclusion » / « penalty » dans sa vraie catégorie, issue inconnue rejetée) ; P2-230
  (noms des joueuses lus et affichés à côté du bonnet, rapport + tableur) ; P2-231 (zone de tir écrite comptée telle
  quelle) ; P2-232 (noms dans les chronologies de la page résultat) ; P1-330 (passe décisive 1–3 s avant le but rattachée,
  signalée) ; P2-233 (effectif lu dans le .zip). Vérifié sans défaut : instants « partie » d'une vidéo en 2 fichiers corrects dans le .zip ; bloc moteur vidéo
  pour un lien seul (juste, Gemini lit YouTube).
- Tests : `test_foul_issue_kind_p1_329.py` (3), `test_player_names_import_p2_230.py` (7), `test_coded_shot_zone_p2_231.py`
  (2), `test_assist_before_goal_p1_330.py` (3) ; deux assertions existantes adaptées au nouveau comportement voulu
  (`test_analytics_import_drawn_foul_issue.py` : « Player » lu comme nom ; `test_match_stats.py` : exemple de colonne non
  lue « Zone » → « Arbitre ») ; suite complète locale 1 948 → 1 964 passés avant chaque push (2 fichiers rapidocr
  désélectionnés, verts en CI). Poussé directement sur main après suite locale verte.
- Lacunes : nom d'une gardienne codée seulement en colonne « gardienne » perdu (aussi absente de `effectif_lu.csv`) ; JSON à clés
  hétérogènes (« player.number » sur une ligne, « cap » sur une autre) : la 2ᵉ clé reste non lue.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; lacunes ci-dessus ; continuer les exports de club réels (Water Polo Manager,
  feuilles LEN/FFN avec noms) et les fiches joueuses alimentées par le codage importé.

### 2026-12-10 ~09:40–10:00 UTC (passage 166)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 165. Angle : lacunes du passage 165 (noms
  des gardiennes, clés JSON hétérogènes) puis en-têtes d'exports réels (Shooter, Assist name, Shot type).
- Fait : P2-234 (nom de la gardienne), P2-235 (bonnet JSON sous deux clés), P2-236 (colonne Shooter / Tireuse),
  P2-237 (nom de la passeuse décisive), P3-69 (Shot type plus annoncée non lue).
- Tests : `test_goalkeeper_name_p2_234.py` (5), `test_json_cap_keys_p2_235.py` (2), `test_shooter_column_p2_236.py` (2),
  `test_assist_name_p2_237.py` (2), `test_technique_column_not_unread_p3_69.py` (1) ; aucun test existant modifié ;
  suite complète locale 1 964 → 1 976 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI).
  Poussé directement sur main après suite locale verte. Note : le dépôt annonce un déplacement vers
  `azertyuiop95200/aquametric-Waterpolo` (casse) — le push sur l'ancienne URL fonctionne toujours.
- Lacunes : nom de la joueuse 2 d'une exclusion / faute (équipe adverse selon le type) jamais rattaché (voulu tant que
  l'équipe n'est pas certaine) ; « Temps » seul reste refusé (voulu, P2-87).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; continuer les en-têtes d'exports réels (Water Polo Manager, LEN/FFN) et la
  vérification des noms dans les fiches joueuses / rapport tactique.

### 2026-12-10 ~10:40–11:30 UTC (passage 167)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 166. Angle : écritures de feuilles de club
  (situation comme action, issues précisées, en-têtes abrégés) puis parcours réel TestClient (match créé depuis un CSV de
  club avec noms → `/statistiques`, `/analysis/result`, rapport portable, .zip).
- Fait : P2-238 (« Contre-attaque » / « Supériorité » / « 6c5 » + issue de tir = tir dans cette situation ; « Tir à 5 m »
  = penalty), P2-239 (« Récupération » refusée avec la raison), P2-240 (« Réussi » = but, « Raté (arrêt) » = arrêt…),
  P2-241 (« Eq », « Side », « Res »), P2-242 (noms dans la liste des buts, l'évolution du score, les exclusions, le
  réseau de passes, les tirs au but). Vérifié sans défaut sur le parcours réel : statistiques joueuses (buts, passes
  décisives, situations, cadrés), bilan exclusions / supériorité, chronologie unifiée avec noms.
- Tests : `test_situation_type_p2_238.py` (4), `test_header_abbrev_p2_241.py` (2), `test_names_goal_list_p2_242.py` (2) ;
  aucun test existant modifié (P2-240 restreint pour respecter `test_shot_technique_without_shot_issue_is_rejected`,
  décision P2-188) ; suite complète locale 1 976 → 1 984 passés avant chaque push (2 fichiers rapidocr désélectionnés,
  verts en CI). Poussé directement sur main après suite locale verte.
- Lacunes : P2-243 (rapport portable : « Buts : Non mesuré » au-dessus du score codé) ; colonne `nom` du tableur
  joueuses placée en fin de ligne (P2-230, voulu pour compatibilité ; à reconsidérer) ; « Detail » / « Geste » / « Play »
  restent non lus (sens incertain, voulu).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : P2-243 ; PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; continuer les parcours réels (rapport portable et .zip d'un match importé).

### 2026-12-10 ~11:40–12:20 UTC (passage 168)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 167. Angle : P2-243 puis parcours réel
  TestClient (match créé depuis un CSV de club « ; » avec noms, gardienne, passeuses → `/statistiques`,
  `/analysis/result`, rapport portable, .zip).
- Fait : P2-243 (plus de colonne « Non mesuré » au-dessus du score codé), P2-244 (2ᵉ joueuse et gardienne dans la
  chronologie unifiée), P2-245 (« Jeu placé » plus affiché sur une exclusion / perte non située ; gardienne).
  Vérifié sans défaut (recalculé à la main) : temps en tête / égalité (19:10 / 12:50 sur 32:00), plus longue période sans
  marquer, % arrêts, bilan d'exclusions, liste des buts avec noms, `evenements_codes.csv` du .zip (noms, gardienne).
- Tests : `test_no_confirmed_stats_p2_243.py` (3), `test_timeline_second_player_p2_244.py` (3),
  `test_coded_timeline_situation_p2_245.py` (2) ; aucun test existant modifié ; suite complète locale 1 987 → 1 990 → 1 992
  passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : « Temps » seul toujours refusé (voulu, P2-87, même quand les valeurs décroissent dans chaque période) ;
  note des passes décisives absente pour une équipe sans aucune passeuse codée (voulu : non mesuré).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; parcours réel d'un match en 2 fichiers vidéo + codage avec gardiennes / noms
  (chronologie unifiée avec instants vidéo et liens).

### 2026-12-10 ~12:40–13:15 UTC (passage 169)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 168. Angle (priorité notée au passage 168) :
  parcours réel d'un match en 2 fichiers vidéo + CSV de club (noms, gardienne, passeuse, video_s) → page résultat,
  `/statistiques`, rapport portable, .zip, `/codage`, page du match, puis vérification dans Chromium (uvicorn + Playwright).
- Fait : P1-331 (liens « ▶ » redirigés vers le rapport : instant perdu — défaut majeur trouvé seulement dans un vrai
  navigateur), P2-246 / P2-247 / P2-248 (fichier ou partie YouTube d'origine + instant local dans toutes les chronologies),
  P2-249 (codage), P2-250 (page du match). Vérifié sans défaut : liste des buts, bilan d'exclusions, gardienne, .zip.
- Tests : 6 nouveaux fichiers (13 tests) ; aucun test existant modifié ; suite complète locale 1 994 → 1 996 → 1 999 → 2 001
  → 2 005 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : « marque autant dans chaque période » quand les DERNIÈRES périodes ne sont pas codées (décision P1-132 : seul le
  bandeau « Score partiel » le dit ; à reconsidérer sans casser `test_analytics_insights`) ; `seekMatchVideo` sur un lien
  YouTube seul envoie `seekTo` 400 ms après le chargement (iframe peut-être pas prête : à vérifier sur vrai navigateur avec
  réseau) ; `evenements_codes.csv` du .zip garde l'instant global (voulu : réimportable sans double décalage).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; continuer les vérifications DANS CHROMIUM (Playwright + uvicorn, cf. passage 169) :
  JS des pages résultat / codage / statistiques (liens, sauts, formulaires) — c'est là que P1-331 se cachait.

### 2026-12-10 ~13:40–14:30 UTC (passage 170)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 169. Angle (priorité notée) : vérifications
  DANS CHROMIUM (uvicorn + Playwright) — match créé depuis un CSV de club « ; » (noms, gardienne, passeuses, situations) →
  page résultat, `/statistiques`, `/codage` (ajout d'un tir et d'une possession au clic, enregistrement automatique, relecture
  après rechargement), page du match, analyse approfondie, suivi ; puis import réel d'un fichier vidéo synthétique (ffmpeg).
- Fait : P2-251 (journal de codage en français + noms, texte échappé), P3-70 (contrôles de cohérence sans codes internes),
  P3-71 (« tirs ? – 3 » expliqué), P3-72 (aide d'import repliée). Recalculé à la main sans défaut : temps en tête / égalité,
  plus longues périodes sans marquer, % arrêts, supériorités / infériorités défendues, fautes par joueuse, gardienne.
  Aucune erreur JS / console sur les 7 pages visitées ni sur le codage interactif.
- Tests : `test_coding_journal_labels_p2_251.py` (2, dont 1 Chromium), `test_coded_shots_label_p3_71.py` (2) ; assertions
  de 2 tests remplacées par les libellés français (aussi strictes) ; suite complète locale 2 008 puis 2 009 passés avant
  chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : vidéo synthétique avec bandeau « GRA 1 - 0 ROU » dessiné : 0 lecture du score localement (rapidocr absent
  de l'environnement de l'agent — non concluant, à refaire en CI ou avec rapidocr) ; équipe dont tous les tirs codés sont des
  buts = tirs « non mesurés » (P1-251, voulu ; maintenant expliqué).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; Chromium : formulaire « Nouvelle analyse » (`match_new.html` + JS mobile) de bout en
  bout par clics (fichier, plusieurs fichiers, liens YouTube multiples, fichiers de stats), page `/matches` et tableau de bord.

### 2026-12-10 ~14:40–15:25 UTC (passage 171)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 170. Angle (priorité notée) : formulaire
  « Nouvelle analyse » de bout en bout PAR CLICS dans Chromium (uvicorn + Playwright) : lien YouTube + partie 2 (options),
  2 fichiers vidéo (identiques puis distincts, ffmpeg), puis page résultat pendant et après l'assemblage.
- Fait : P2-252 (erreurs de formulaire = page lisible, plus de JSON brut), P2-253 (état « assemblage en cours » au lieu de
  « Aucune vidéo »), P3-73 (catégorie en français). Vérifié sans défaut : lien YouTube + partie supplémentaire → page de
  capture d'onglet ; 2 fichiers → manifeste (part1 00:00, part2 00:08) ; doublon détecté.
- Tests : 3 nouveaux fichiers (8 tests) ; aucun test existant modifié ; suite complète locale 2 017 passés avant push
  (2 fichiers rapidocr désélectionnés, verts en CI).
- Puis P3-75 (« Portée : automatique ») ; P3-74 = faux positif (élément fixe sur capture pleine page). Parcouru aussi par
  clics : mode téléphone (viewport Pixel 5 : lien → dossier ; fichier → analyse), « Créer le match depuis les statistiques »
  (CSV « ; » avec noms) → `/statistiques` recalculé à la main sans défaut (arrêts %, temps en tête 10:00 / égalité 6:00,
  plus longues périodes sans marquer 15:00 / 11:00). Aucune erreur JS. Suite complète 2 018 passés avant le 2ᵉ push.
- Lacunes : aucune nouvelle ; xlsx / options (durée des périodes, bonnet) du formulaire stats pas encore cliqués.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; Chromium : formulaire en mode téléphone (viewport mobile) et « Créer le match depuis
  les statistiques » (CSV + xlsx + options), page `/matches` et tableau de bord.

### 2026-12-10 ~15:40–16:05 UTC (passage 172)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 171. Angle (priorité notée) : Chromium
  (uvicorn + Playwright) — « Créer le match depuis les statistiques » avec un .xlsx « Home / Away » + noms + options
  (7 min, 25 m, extérieur), puis xlsx + csv ensemble (doublon entre fichiers, chrono 7:30 invalide sur périodes de 7 min),
  `/matches`, tableau de bord, « Mon équipe », les 19 pages de « Plus d'outils » et les pages du match.
- Fait : P2-254 (score codé dans « Vos matchs » / « Reprendre une analyse »), P3-76 (sources du tableau de bord
  distinctes, accord), P2-255 (« Prochain match » = match déjà joué), P2-256 (ligne « Supériorité 1 / 1 (100 %) » du
  bandeau lue comme taux de conversion). Recalculé à la main sans défaut : score 3 – 2 (équipe à l'extérieur non
  inversée), tirs / cadrés, % arrêts 0 % / 25 %, temps en tête 18:00 / 1:20 / égalité 8:40 sur 28:00, plus longues périodes
  sans marquer 17:00 / 27:00, exclusion + « but adverse ≤ 20 s », import multi-fichiers (1 rejet motivé, 1 doublon).
  Aucune erreur JS ni page en erreur sur les 25 pages visitées.
- Tests : 4 nouveaux fichiers (6 tests) ; aucun test existant modifié ; suite complète locale 2 020 → 2 021 → 2 023 →
  2 024 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : codes « superiorite » encore cités bruts dans 2 messages du rapport (couverture, définitions — assertés tels
  quels par 2 tests ; c'est aussi la valeur à écrire dans le CSV) ; arrondi 66,7 % / 67 % entre bandeau et rapport.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; Chromium : import JSON / XML Sportscode par le formulaire, feuille de totaux par
  joueuse seule, pages « Mon équipe » / repérage reliées aux matchs analysés.

### 2026-12-10 ~16:40–17:15 UTC (passage 173)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 172. Angle (priorité notée) : import par le
  formulaire d'un export Sportscode XML (boutons par équipe, groupes Period / Clock / Player / Outcome / Situation) + JSON
  (drapeau powerPlay) ; feuille de totaux seule ; « Importer » de la page de codage dans Chromium ; « Mon équipe » /
  repérage reliés aux matchs analysés.
- Fait : P2-257 (avis d'import titrés « recouvrement entre fichiers » et coupés), P3-77 (compteurs vides du bandeau,
  formats annoncés), P2-258 (alerte « 0 événement importé » pour une feuille de totaux), P2-259 (onglet « Matchs
  analysés » de « Mon équipe »), P2-260 (repérage → matchs analysés). Recalculé à la main sans défaut sur XML + JSON :
  score 3 – 2, temps en tête 30:40 / égalité 1:20 sur 32:00, plus longues périodes sans marquer 28:15 / 18:00, % arrêts
  33 % / 0 % (hors cadre exclu), supériorité 2/≥2, exclusion suivie d'un but ≤ 20 s.
- Tests : 4 nouveaux fichiers (10 tests, dont 2 Chromium) ; aucun test existant modifié ; suite complète locale 2 026 →
  2 029 → 2 031 → 2 034 → 2 035 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI).
- Lacunes : feuille de totaux seule = comparatif d'équipes tout en « – » (totaux seulement en fin de rapport, bandeau
  explicatif présent) — piste : colonne « feuille » dans le comparatif, sans mélanger avec le codage ; « Mon équipe » reste
  propre à Granville (équipe codée en dur) ; Playwright n'expose pas les fichiers d'une requête interceptée (tests d'upload
  par navigateur : remettre le contenu dans le gestionnaire de route).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; comparatif d'équipes depuis une feuille de totaux seule (P2, voir lacunes) ;
  Chromium : bibliothèque de matchs / historique des analyses avec matchs codés.

### 2026-12-10 ~17:40–18:15 UTC (passage 174)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 173. Angle : lacunes notées au passage 173
  (feuille de totaux seule) puis pages « bibliothèque / historique / espace de travail / séance vidéo » avec un match codé
  et un match « feuille de totaux » (TestClient puis Chromium).
- Fait : P2-261 (comparatif d'équipes depuis une feuille de totaux seule), P3-78 (bandeau stats codées arrondi comme le
  rapport : 67 %, plus 66,7 %), P2-262 (historique d'analyses : actions codées / feuille / score + lien Statistiques,
  « Match sans vidéo »), P1-317 (bibliothèque d'analyse : plus de « 0 / 0 » pour des indicateurs non mesurés), P2-263
  (espace de travail + séance vidéo : bandeau des stats codées, indicateurs non mesurés dits tels). Vérifié dans Chromium :
  4 pages, aucune erreur JS, textes conformes après exécution du JS.
- Tests : 5 nouveaux fichiers (8 tests) ; 1 assertion existante mise à jour (P2-262 : ancien libellé « événement codé »
  = défaut corrigé, force égale) ; suite complète locale 2 039 → 2 040 → 2 041 → 2 042 → 2 043 passés avant chaque push
  (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : la couverture « SPARSE · 0 % » des cartes de la bibliothèque ignore le codage (couverture des preuves vidéo
  seulement — à titrer ou compléter) ; codes « superiorite » cités bruts dans 2 messages (valeur CSV, laissé tel quel).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; titre de la couverture des cartes de bibliothèque ; Chromium : pages joueuses /
  équipes reliées aux joueuses du codage (bonnets / noms importés).

### 2026-12-10 ~18:40–19:20 UTC (passage 175)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 174. Angle : lacunes du passage 174
  (couverture des cartes de bibliothèque) puis effectif / joueuses / équipes reliés aux matchs codés ou importés.
- Fait : P3-79 (bibliothèque : « Preuves vidéo : Insuffisante · 0 % », plus de « SPARSE »), P2-264 (fiche joueuse :
  statistiques codées match par match), P2-265 (fiche équipe : joueuses lues dans les codages proposées à l'effectif),
  P2-266 (fiche équipe : matchs analysés + bilan V/N/D), P2-267 (bilan : codage partiel mis à part). Parcours vérifié
  dans Chromium (import CSV → équipe → ajout joueuse → fiche) : aucune erreur JS ; texte de la page « Joueuses » mis à jour.
- Tests : 4 nouveaux fichiers (6 tests) ; aucun test existant modifié ; suite complète locale 2 044 → 2 046 → 2 047 →
  2 049 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : un codage d'une seule équipe avec < ONE_TEAM_MIN_EVENTS actions donne un score adverse « 0 » (règle
  existante P1-246, pas « ? ») et compte au bilan ; bonnet qui change d'un match à l'autre non suivi par la fiche
  joueuse ; « Mon équipe » reste propre à Granville.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; fiche joueuse : feuille de totaux (MatchBoxScore) en plus du codage ;
  tableau de bord (`/dashboard`) relié aux matchs codés.

### 2026-12-10 ~19:40–20:05 UTC (passage 176)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 175. Angle : lacunes du passage 175
  (feuille de totaux sur la fiche joueuse, score adverse « 0 » d'un codage d'une seule équipe compté au bilan,
  tableau de bord).
- Fait : P2-268 (fiche joueuse : matchs à feuille de totaux seule), P1-318 (bilan d'équipe : codage d'une seule équipe
  hors bilan, `silent_teams`), P3-80 (tableau de bord : feuille de totaux), P3-81 (score d'équipe non codée marqué dans
  les listes).
- Tests : 4 nouveaux fichiers (6 tests) ; 1 test existant mis à jour (P2-266 : ONE_SIDE n'est plus une victoire 1 – 0 —
  défaut corrigé, force égale ; dict du bilan avec la clé `one_team`) ; suite complète locale 2 053 → 2 054 passés avant
  chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : le score affiché d'un codage d'une seule équipe reste « 1 – 0 » (règle P1-246 pour les extraits < 20 actions,
  désormais marqué) ; bonnet qui change d'un match à l'autre non suivi par la fiche joueuse ; « Mon équipe » propre à
  Granville (choix produit, club de l'utilisateur).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; fiche joueuse : rapprochement par nom quand le bonnet diffère d'un match à l'autre
  (proposé « à vérifier », jamais fusionné tout seul).

### 2026-12-10 ~20:40–21:45 UTC (passage 177)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111 toujours
  ouverte, fusion humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 176. Parcours import CSV
  (en-têtes anglais, colonne « Time » ambiguë refusée avec explication, « Clock » acceptée) et .xlsx (heure Excel) revérifiés :
  rapport cohérent (temps en tête, séries, arrêts % recalculés à la main). Angle : fiche joueuse / fiche équipe sur
  plusieurs matchs codés.
- Fait : P2-269 (fiche joueuse : match sous un autre bonnet proposé à vérifier, hors total), P2-270 (fiche équipe :
  cumul des statistiques codées, k / n matchs mesurés, % recalculés sur les sommes), P2-271 (fiche équipe : cumul par
  joueuse de l'effectif), P3-82 (cumul vide expliqué). Vérifié dans Chromium : fiche équipe, aucune erreur JS.
- Tests : 3 nouveaux fichiers (7 tests) ; aucun test existant modifié ; suite complète locale 2 056 → 2 058 → 2 060 →
  2 061 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : le cumul d'équipe ignore les matchs à feuille de totaux seule (dit sur la page ; piste : totaux d'équipe de
  la feuille quand ses colonnes existent, sans mélanger avec le codage) ; le cumul par joueuse compte les matchs au codage
  partiel (comme la fiche joueuse) — à signaler par match.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; cumul d'équipe depuis les feuilles de totaux ; codage partiel signalé dans le
  « Match par match » de la fiche joueuse.

### 2026-12-10 ~21:40–22:15 UTC (passage 178)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 177. Angle : lacunes du passage 177 (codage
  partiel sur la fiche joueuse, cumul d'équipe sans les feuilles de totaux), puis parcours multi-fichiers (2 moitiés de
  journal + feuille de totaux ; 2 feuilles de totaux, une par équipe, reconnues par le nom de fichier) revérifié à la main :
  comparatif, déroulé du score, temps en tête, arrêts %, fautes : tous justes.
- Fait : P2-272 (fiche joueuse / cumul par joueuse : match au codage partiel signalé, hors total), P2-273 (cumul d'équipe
  étendu aux feuilles de totaux seules, colonnes complètes seulement), P2-274 (joueuses des feuilles de totaux proposées à
  l'effectif), P2-275 (rapport statistique : score de la feuille dans l'en-tête au lieu de « – – – »), P2-276 (page
  principale du rapport : score de la feuille + étape 2 « faite » pour un match à feuille seule), P2-277 (rapport
  portable : plus de tableau « Non mesuré » au-dessus de la feuille).
- Tests : 6 nouveaux fichiers (10 tests) ; 4 fichiers existants aux fixtures complétées à 4 périodes (P2-264/268/269/271 :
  actions adverses ajoutées, sinon le match devient « codage partiel » hors total ; assertions inchangées) ; suite complète
  locale 2 062 → 2 064 → 2 065 → 2 067 → 2 069 → 2 070 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI).
  Poussé directement sur main.
- Lacunes : la colonne « Matchs » du cumul par joueuse compte désormais les seuls matchs du total (partiels et « à
  vérifier » dits à côté) ; un codage d'une seule période reste « partiel » partout (règle P1-58), ce qui peut surprendre
  pour un extrait volontaire ; codes bruts « superiorite » dans les Définitions (valeur CSV, laissé tel quel).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; Chromium : page résultat d'un match à feuille seule ; phrase générique du
  rapport portable « Aucun score final… sans couverture complète » à nuancer quand une feuille donne le score.

### 2026-12-10 ~22:40–23:05 UTC (passage 179)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 178. Angle : lacunes du passage 178 (phrase
  générique du rapport portable), puis relecture dans Chromium de la page résultat et du rapport portable pour trois
  entrées : feuille de totaux seule (aucune erreur JS, étape 2 cohérente), lien YouTube sans données, journal CSV complet.
- Fait : P3-83 (rapport portable : la phrase sur le score nomme sa source — feuille de totaux ou codage complet —,
  inchangée si partiel), P2-278 (« Toutes les statistiques du match » sans événement confirmé : une phrase au lieu de
  ~60 lignes « — · non mesuré », « 0 événement non confirmé exclu » et section individuelle vide), P3-84 (Définitions :
  libellé « supériorité » au lieu du code brut), P3-85 (chronologie unifiée sans instant vidéo : colonne « Vidéo » vide
  retirée, ordre réel annoncé).
- Tests : 3 nouveaux fichiers (6 tests) ; aucun test existant modifié ; suite complète locale 2 070 → 2 074 → 2 076 passés
  avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : page résultat d'un match à journal seul = « Chronologie codée » et « Chronologie unifiée » au contenu identique
  (toutes deux repliées ; un test existant attend la seconde — à trancher sans affaiblir le test) ; le .zip d'un match sans
  vidéo contient ~15 fichiers vidéo vides (`automatic_*`, `events.csv`, séquences…) — dossier « complet » assumé, piste :
  README qui dit « aucune vidéo : fichiers 02–05 vides » ; « Buts et score : Partiel » quand seuls les buts d'une équipe
  sont codés alors que le score est juste (la famille couvre aussi les tirs manqués).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; README du .zip adapté à un match sans vidéo ; doublon des deux chronologies.

### 2026-12-10 ~23:40–00:15 UTC (passage 180)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 179. Angle : lacunes du passage 179, puis
  couverture des 12 familles sur un journal complet SANS position des tirs (cas le plus courant d'un CSV de club).
- Fait : P3-86 (.zip d'un match sans vidéo : README « MATCH SANS VIDÉO », fichiers vidéo à en-têtes seuls = non mesuré),
  P1-332 (« Buts et score ◐ Partiel » sur tout match codé sans x/y alors que le score est juste → « Mesuré »), P2-279
  (famille « Partiel » : la composante manquante est nommée), P2-280 (tirs manqués / arrêts inconnus d'une équipe « buts
  seuls » dits même quand la famille était déjà partielle).
- Non fait (laissé) : doublon « Chronologie codée » / « Chronologie unifiée » d'un match à journal seul — deux tests
  existants exigent les deux blocs (`test_agent_import_pipeline` l. 339 et 378) ; piste : n'y toucher que si l'on peut
  fusionner sans affaiblir ces tests (ex. phrase « mêmes lignes » dans le résumé de la seconde).
- Tests : 4 nouveaux tests de couverture (3 fichiers) + 2 tests ajoutés au fichier P1-326 ; aucun test existant modifié ;
  suite complète locale 2 081 → 2 083 → 2 085 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI).
  Poussé directement sur main.
- Lacunes : une famille finalement « Non mesuré » peut garder un « — manque : … » (ex. gardiennes d'une feuille de
  buteuses : « manque : relances ») — exact mais redondant ; « Fautes, exclusions ● Mesuré » quand une seule équipe a des
  exclusions codées (0 exclusion de l'autre indiscernable d'un non-codage — même ambiguïté que les penalties, laissé).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; relire dans Chromium la couverture d'un match codé avec x/y et video_s.

### 2026-12-11 ~00:40–01:25 UTC (passage 181)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 180. Angle : lacune du passage 180, puis
  relecture (texte + Chromium 390 px) d'un match codé complet avec x/y et video_s, et d'un fichier vidéo réellement analysé.
- Fait : P2-281 (famille « Non mesuré » sans « manque » hérité), P2-282 (analyse tactique : phase sans séquence vérifiée →
  renvoi au codage de la même situation, au lieu de « 0 — aucune séquence codée » sous un tableau de 11 possessions 6c5),
  P1-333 (tirs hors du bassin : page résultat alignée sur le rapport complet — couverture « Partiel » + alerte ; « hors du
  bassin » distingué de « sans position »), P2-283 (rapport statistique : 671 px → 390 px sur mobile), P2-284 (liste des
  matchs 804 px, codage 428 px → 390), P2-285 (« Choix de tir… Partiel » nomme le suivi manquant), P2-286 (page résultat
  d'une vidéo analysée 814 px → 390), P2-287 (`/suivi/image` au-delà de la fin : dernière image au lieu d'un 404).
- Tests : 8 nouveaux fichiers (17 tests) ; aucun test existant modifié ; suite complète locale 2 085 → 2 102 passés avant
  chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : pages hors parcours qui débordent à 390 px (P3-87) ; « Après une perte… l'adversaire marque sur 0/2
  possessions » ne compte que les possessions adverses IMMÉDIATEMENT suivantes (normal sur un vrai match, mais un codage où
  deux possessions de la même équipe se suivent sous-estime le dénominateur — non signalé).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; relire dans Chromium 390 px le multi-fichiers (2 vidéos + CSV) avec menus ouverts ;
  P3-87.

### 2026-12-11 ~01:40–02:10 UTC (passage 182)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 181. Angle : lacune du passage 181, puis
  relecture serveur réel + Chromium 390 px (menus `<details>` ouverts) du multi-fichiers (2 vidéos + CSV) — aucun
  débordement ni erreur JS —, d'un match par 2 liens YouTube et d'un match stats seules en catégorie hommes.
- Fait : P2-288 (pertes suivies d'une possession de la même équipe signalées dans le point clé de transition), P1-334
  (« Club A » hommes après « Club A » femmes devenait un match « Féminin », bassin 25 m : équipe choisie par nom ET
  catégorie), P2-289 (liste des matchs : catégorie écrite à côté des homonymes), P3-87 (4 pages hors parcours qui
  débordaient à 390 px : corrigées, vérifiées dans Chromium).
- Tests : 3 nouveaux fichiers (9 tests) ; aucun test existant modifié ; suite complète locale 2 102 → 2 105 → 2 107 →
  2 111 passés avant push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : `analysis_match_routes._ensure_workspace_team`, `analysis_product_routes._url_team`,
  `url_analysis_routes._analysis_team` cherchent encore l'équipe par nom seul (routes sans champ catégorie, probablement
  masquées/historiques — à vérifier avant d'y toucher) ; un CSV avec issue de tir « manque » / « raté » est rejeté à
  dessein (P2-130 : ambigu) — correct, le bandeau d'import le dit.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; vérifier si les 3 recherches d'équipe par nom seul sont atteignables.

### 2026-12-11 ~02:40–03:00 UTC (passage 183)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 182. Lacune du passage 182 vérifiée :
  `_url_team` (analysis_product_routes) et `_analysis_team` (url_analysis_routes) sont sur `POST /analysis/url/create`,
  masqué par `analysis_input_routes_v3` (route réelle, déjà par nom + catégorie) ; `_ensure_workspace_team`
  (analysis_match_routes) n'a plus aucun appelant → les 3 sont inatteignables, rien à corriger (code mort, P3).
  Angle : journal de club complet (2 équipes, exclusions, penalty, temps mort, séance de tirs au but) recalculé à la main
  (temps en tête 14:00 / 1:00 / 17:00, plus longues disettes 11:40 / 9:00, % arrêts 29 / 14 %, cadrés 70 / 100 % : justes).
- Fait : P2-290 (« Penalty » sans issue tranché par le tir de penalty au même instant), P2-291 (compte d'événements
  qui nomme les tirs au but), P2-292 (prolongations sans durée réglée annoncées dans le bandeau), P3-88 (code mort
  `_ensure_workspace_team` supprimé).
- Tests : 3 nouveaux fichiers (12 tests) ; aucun test existant modifié ; suite complète locale 2 111 → 2 120 → 2 123 passés
  (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : « Pertes de balle » « – » pour une équipe sans perte codée quand l'autre en a : relu, cohérent (règle par
  équipe, comparatif = période = joueuses) — rien à faire ; « Coder le match » propose « = période » (non réglé,
  bandeau P2-292 gardé) ou 3 / 4 / 5 min — correct ; colonne « Temps » ambiguë toujours refusée (P2-87, décision
  gardée) ; `_url_team` / `_analysis_team` : routes masquées, gardées (test qui lit leur source).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p.

### 2026-12-11 ~03:40–04:15 UTC (passage 184)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 183. Angle nouveau : PERFORMANCE mesurée
  (TestClient, codages synthétiques de 475 et 2 900 lignes, 10 à 30 matchs par compte), puis lacune du passage 180
  (exclusions d'une seule équipe).
- Fait : P2-293 (résumé du codage en cache par contenu : « Vos matchs » 10 gros matchs 4,1 s → 0,07 s), P3-89
  (contrôle « supériorité sans exclusion » O(n³) → O(n²), résumé 0,39 → 0,14 s), P3-90 (moment du tir : tirs adverses
  filtrés une fois), P1-335 (exclusions codées d'un seul côté : plus de « bilan +12 », « 0 », « 0/0 » affirmés ;
  « – », planchers, couverture « Partiel », point clé « à vérifier »), P2-294 (statistiques calculées en cache : fiche
  équipe 30 matchs 1,3 → 0,25 s).
- Tests : 4 nouveaux fichiers (10 tests ; équivalence aléatoire contre les anciennes formules pour P3-89 / P3-90) ;
  aucun test existant modifié ; suite complète locale 2 123 → 2 127 → 2 128 → 2 131 → 2 132 passés avant chaque push
  (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : 1ᵉʳ affichage (cache froid) d'une fiche équipe à gros codages toujours lent (~0,4 s par match de 2 900 lignes :
  lecture + contrôles de cohérence) ; caches par processus (chaque worker a le sien) ; `advanced._in_possession` balaie
  tout le codage par possession (0,09 s) ; import limité à 3 000 actions (`app_bridge.MAX_EVENTS`, message clair) — à
  relever seulement si un vrai codage détaillé le dépasse ; interceptions / contres codés d'un seul côté restent « 0 »
  chez l'autre (décision P1-300 gardée : 0 plausible).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; mesurer le temps des pages d'un match VIDÉO analysé (page résultat, suivi).

### 2026-12-11 ~04:40–05:20 UTC (passage 185)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 184. Angle (priorité du passage 184) :
  temps des pages d'un match VIDÉO réellement analysé (vidéo ffmpeg 4 min 1280×720, 78 Mo, import → analyse complète
  172 s en TestClient). Pages résultat / statistiques / codage / suivi / rapport HTML : 0,01–0,26 s (rien à faire).
- Fait : P2-295 (.zip complet envoyé ligne par ligne : 59 s → 2,5 s), P2-296 (extraits dont le fichier a disparu
  jamais recréés : retirés puis recréés sans doublon), P2-297 (export .zip qui découpait jusqu'à 2 min d'extraits dans
  la requête : au-delà de 6, fond + note dans le dossier ; 122 s → 3 s).
- Tests : 3 nouveaux fichiers (5 tests, tous échouent sans les correctifs) ; aucun test existant modifié (le test qui lit
  la source de l'export — réglages 72/72 — reste vert) ; suite complète locale 2 132 → 2 134 → 2 135 → 2 137 passés avant
  chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : `POST /analysis/evidence-pack` (« régénérer les extraits ») découpe aussi dans la requête (~1–2 min sur un
  match avec beaucoup d'événements vérifiés) — même traitement de fond possible ; la page résultat ne dit pas « extraits
  en préparation » pendant le fond P2-297 ; lecture vidéo `scan_local_video` : 53 s sur 73 en `VideoCapture.set`
  (GOP de 10 s) — lecture séquentielle (grab) possible quand les échantillons sont rapprochés, gain surtout sur vidéos
  courtes ; 1ʳᵉ découpe des extraits ~89 s pour 4 min (fond, normal).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; evidence-pack en fond + indication « en préparation » sur la page résultat.


### 2026-12-11 ~05:40–06:25 UTC (passage 186)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 185. Angle : priorités du passage 185
  (evidence-pack en fond, « en préparation », lecture vidéo) puis profilage de l'import complet (vidéo ffmpeg 2 min
  720p : 96 % du temps en ffmpeg d'extraits, dont des doublons).
- Fait : P2-298 (« Max séquences » en tâche de fond au-delà de 6 extraits + « en préparation » sur la page résultat,
  couvre aussi le fond de l'export), P3-91 (échantillons vidéo lus en avançant, mêmes images : 17,0 → 6,9 s sur 4 min),
  P3-92 (preuves exactes après la galerie et seulement pour les instants non couverts : 20 doublons en moins, import
  2 min 69,9 → 54,2 s), P2-299 (galerie : repli sur la preuve exacte du même instant au-delà du quota d'extraits).
- Tests : 4 nouveaux fichiers (8 tests) ; aucun test existant modifié (`max_candidates=28` gardé dans
  `complete_analysis_runner`, constante `EXACT_EVIDENCE`) ; suite complète locale 2 137 → 2 140 → 2 142 → 2 144 → 2 145
  passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : images T−2 / T0 / T+2 = 3 processus ffmpeg (un seul processus à 3 entrées : mêmes images, −22 % sur les
  images, ~3 s par import de 2 min — faible gain, non fait) ; extraits ré-encodés en `veryfast` mono-fil (~1,25 s par
  extrait 720p de 8 s : coût principal restant, choix mémoire Render gardé) ; `media_in_preparation` est par processus
  (plusieurs workers : l'indication peut manquer sur un autre worker, sans conséquence sur les données).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; profiler `run_rapid_analysis` / OCR du tableau (≈ 17 s sur 2 min).


### 2026-12-11 ~06:40–07:40 UTC (passage 187)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 186. Profilage de l'OCR du tableau
  (priorité du passage 186) : 4 s sur 2 min de vidéo 720p (10 images, ~27 appels Tesseract), rien à gagner. Angle
  retenu : parcours réels (TestClient + vidéos ffmpeg AVEC un vrai bandeau « HOME 3 - 2 AWAY Q2 7:59 » au chrono qui
  défile) — fichier unique, 2 fichiers (Q1 « 1-0 » puis Q3 « 5-4 »), fichier avec un but au tableau (3-2 → 4-2).
- Fait : P1-336 (périodes lues au tableau gardées : une vidéo P3–P4 n'est plus renumérotée P1–P2, complétion limitée
  aux périodes après la dernière lue ; « Période 2 » au lieu de « 2 »), P1-337 (limite Vision « aucune lecture du
  score » remplacée quand le tableau a été lu), P3-93 (décimaux à la virgule dans 7 gabarits), P1-338 (saut de score
  > 2 entre deux fichiers : plus aucun but n'était repéré jusqu'à la fin de la vidéo ; période absente signalée),
  P2-300 (« Goal candidate home » → libellé français, « 39,9 s »).
- Tests : 6 nouveaux fichiers (12 tests, ceux des correctifs échouent sans eux) ; aucun test existant modifié ; suite
  complète locale 2 145 → 2 150 → 2 152 → 2 155 → 2 157 passés avant chaque push (2 fichiers rapidocr désélectionnés,
  verts en CI). Poussé directement sur main.
- Lacunes : avec 2 fichiers Q1 + Q3, rien n'indique en tête du rapport (bandeau « Résultats partiels ») que la Q2
  manque — seul le candidat de changement de période le dit ; le rapport statistique d'un match sans codage montre
  une ligne « P1 » même si la vidéo ne couvre que la Q2 (aucune donnée, sans conséquence chiffrée) ; d'autres types
  de candidats peuvent encore s'afficher via le repli « mon_type » → « Mon type » (anglais) : balayer
  `services/*` pour les `event_type` émis sans libellé.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; période(s) absente(s) dans le bandeau « Résultats partiels » ; balayage des
  libellés de candidats anglais.


### 2026-12-11 ~07:40–08:10 UTC (passage 188)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 187. Angle : lacunes du passage 187 puis
  parcours réels TestClient (2 CSV aléatoires Q1–Q2 / Q3–Q4, aller-retour export CSV -> import, feuille .xlsx de totaux
  + CSV d'événements, liens YouTube sans « https:// » dans les 3 formulaires) : tout cohérent sauf décimaux / dates.
- Fait : P1-339 (période absente de la vidéo écrite en tête du rapport et dans l'export HTML), P3-94 (décimaux à la
  virgule dans le rapport statistique : « x=9,2 m »), P3-95 (dates à la française). Balayage des libellés de candidats
  anglais (lacune du passage 187) : tous les `event_type` émis par `services/*` ont un libellé français — rien à faire.
- Tests : 3 nouveaux fichiers (10 tests) ; aucun test existant modifié ; suite complète locale 2 157 → 2 161 → 2 165 →
  2 167 → 2 168 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : feuille de totaux + codage d'une équipe à 2 buts seulement (< `GOALS_ONLY_TEAM_MIN`) : « 4 tirs sur la
  feuille, 2 dans le codage » signalé (seuil voulu par P1-252, à revoir si des utilisateurs s'en plaignent) ; rapport
  statistique sans codage : ligne « P1 » de tirets dans « Dynamique par période » (`events.compute` : `or [1]`, sans
  conséquence chiffrée) ; `/matches/{id}/analysis/workspace` (gabarit `match_analysis_workspace.html`) répond
  404 : route masquée ou retirée, gabarit peut-être mort (P3).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; parcours réel vidéo 2 fichiers + suivi.


### 2026-12-11 ~08:40–09:20 UTC (passage 189)
- Audit : P0/P1 restants toujours bloqués (P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p ; P1-31 : PR #111, fusion
  humaine ; P2-202 : ne pas brancher). Aucun commit externe depuis le passage 188. Angle : priorité du passage 188,
  parcours réel TestClient « 2 fichiers vidéo (ffmpeg, contenus différents) → page résultat → suivi → /statistiques ».
  Constats : doublon de fichiers bien refusé (400 explicite) ; calibration automatique en échec honnête sur la vidéo
  synthétique (aucune ligne de bassin dessinée) ; chronologie « fichier 2 · 00:07 » juste.
- Fait : P2-301 (raison d'échec commune du suivi écrite une fois, message jamais coupé au milieu d'un mot), P2-302
  (pas de ligne « P1 » inventée sans codage), P2-303 (état du suivi visible à l'étape 3 de la page résultat).
- Tests : 3 nouveaux fichiers (6 tests, ceux des correctifs échouent sans eux) ; aucun test existant modifié ; suite
  complète locale 2 168 → 2 174 passés avant le push (2 fichiers rapidocr désélectionnés, verts en CI). Poussé sur main.
- Lacunes : la vidéo synthétique de test (`tests/synthetic_pool_video.py`) n'a ni lignes ni buts : un parcours réel du
  suivi AUTOMATIQUE de bout en bout est impossible sans une vraie vidéo (ou un rendu synthétique avec lignes 2/5/6 m
  et buts — piste P2 pour tester `auto_points` + `_run_parts` sans simulation) ; `/statistiques` ne mentionne pas un
  suivi en échec (seulement « Suivi vidéo calibré » requis dans la couverture).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 sur une vraie capture YouTube (humain), P0-10 (e) /
  P0-14 (b–d) sur vraies vidéos 1080p ; rendu synthétique avec lignes et buts pour éprouver la calibration auto.


### 2026-12-11 ~09:40–10:15 UTC (passage 190)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube) ; aucun
  commit externe depuis le passage 189. Angle : lacunes du passage 189 — `/statistiques` muet sur un suivi en échec,
  et surtout la piste « rendu synthétique avec lignes et buts » pour éprouver la calibration AUTOMATIQUE de P0-10 sans
  simulation (jusqu'ici, tous les tests remplaçaient `auto_calibrate_long`). Vérifié : `match_analysis_workspace.html`
  n'est PAS mort (servi par `rapid_analysis_routes` sur `/match-analysis/{id}`) — lacune du passage 188 close.
- Fait : P2-304 (état du suivi en tête du rapport statistique), P2-305 (banc de calibration auto à caméra connue +
  mesures), P1-340 (plus de « écart moyen 0,00 m » : écart réel du bord opposé, côté caméra non contrôlé dit),
  P1-341 (extrémités de la ligne d'eau au pixel près : côté caméra 0,49 → 0,41 m), P1-342 (couleur du bonnet lue à
  la taille du bonnet : équipes 87 → 99 % sur la chaîne complète calibration auto + suivi sous panoramique).
- Tests : 5 nouveaux fichiers / 7 tests (les correctifs échouent sans eux) ; aucun test existant modifié ; suite
  complète locale 2 175 → 2 178 → 2 179 → 2 180 passés avant chaque push (2 fichiers rapidocr désélectionnés, verts en
  CI). Poussé directement sur main.
- Lacunes : calibration auto encore biaisée de ~0,9° en lacet (ligne d'eau = droite, mal conditionnée) → buts comme
  repères du côté proche ; `detect` rejette les bonnets lointains < 12 px² (5 joueuses vues sur 12 sur le banc) —
  à régler seulement avec de vraies vidéos (risque de faux bonnets sur l'écume) ; `Pool.inside` garde une marge de
  0,5 m hors du bassin (un bord sombre côté caméra donnait de fausses têtes à y = -0,3 m sur une première version du
  banc : à surveiller sur vraie vidéo).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 % (suivi vidéo P0-10 : chaîne
  automatique désormais mesurée de bout en bout sur banc ; précision réelle toujours à établir sur vraies vidéos).
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; avec le banc P2-305 : buts comme repères proches dans `autocalib` (viser lacet < 0,3°, côté caméra < 0,2 m).


### 2026-12-11 ~10:40–11:20 UTC (passage 191)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 190. Angle : priorité du passage 190,
  biais de lacet de la calibration automatique, diagnostiqué avec la vérité terrain du banc P2-305.
- Fait : P1-343 (verticale pondérée par la longueur des segments : côté caméra 0,47/0,30/0,41 → 0,16/0,15/0,12 m sur
  3 décors, lacet 1,1° → 0,2° ; chaîne calibration auto + suivi sous panoramique : positions médiane 0,41 → 0,21 m,
  p90 0,53 → 0,28 m, seuils du test P1-342 resserrés), P2-306 (banc avec zoom, pondération angulaire).
- Tests : 2 nouveaux fichiers (2 tests) ; seuils resserrés (jamais relâchés) dans `test_autocalib_synthetic_p2_305`
  et `test_tracking_chain_p1_342` ; suite complète locale 2 181 passés avant le 1er push, 2 182 avant le 2e
  (2 fichiers rapidocr désélectionnés, verts en CI). Poussé directement sur main.
- Lacunes : tangage de la verticale mal contraint (P2-306, ~0,4° avec zoom) → repère du côté proche ; bonnets lointains
  < 12 px² toujours rejetés (5 joueuses vues sur 12 : à régler sur vraie vidéo).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 % (suivi vidéo : précision du banc
  désormais ~0,2 m ; précision réelle à établir sur vraies vidéos).
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; repère du côté proche (poteaux de buts) pour le tangage ; détection des petits bonnets sur vraie vidéo.


### 2026-12-11 ~11:40–12:20 UTC (passage 192)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 191. Angle : vérification indépendante
  de la justesse et de la robustesse du parcours sans vidéo et YouTube. Outils (scratchpad, non versionnés) :
  (1) robot qui suit tous les liens d'un match (fichier de stats + lien YouTube ; YouTube seul en 2 parties) et
  cherche None/NaN/undefined/anglais/« {{ » et HTTP ≥ 400 : 19 et 21 pages, RIEN trouvé (le seul 404 était la
  redirection externe vers youtu.be suivie par TestClient) ; scores identiques sur toutes les pages ;
  (2) recalcul à la main de `statistiques_equipes.csv` sur un codage aléatoire de 56 actions (buts, tirs, cadrés,
  arrêts et %, contres, exclusions commises / obtenues, penalties, buts en infériorité, contre-attaques) : tout juste ;
  (3) fuzzing de l'import (230 fichiers aléatoires, séparateurs / encodages / valeurs absurdes ; 11 pages + .zip par
  import réussi) : 0 erreur 500. Deux défauts de lecture trouvés : P3-96, P3-97. (4) import de fichiers vidéo
  piégés (« ../../evil.mp4 », « ..\\..\\w.mp4 », nom de 300 caractères, .exe, fichier vide) : chemins sûrs, refus
  clairs ; mais un faux .mp4 était accepté puis échouait en silence → P1-344.
- Fait : P3-96 (séparateur « | »), P3-97 (durée de période « 8 min »), P1-344 (vidéo importée illisible : échec dit
  en français avec la marche à suivre, plus de « aucun traitement n'a eu lieu »), P1-345 (fichier illisible parmi
  plusieurs : la page nomme enfin le fichier en cause).
- Tests : 2 nouveaux fichiers (17 tests, 9 échouent sans les correctifs) ; aucun test existant modifié ; suite complète
  locale 2 182 (avant) → 2 199 passés (2 fichiers rapidocr désélectionnés, verts en CI). Poussé sur main.
- Lacunes : aucune nouvelle côté import / rapport. La justesse des statistiques codées semble acquise ; le reste de
  l'objectif dépend de vraies vidéos (suivi, bonnets, ballon) et d'actions humaines.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; tangage de la calibration auto (repère du côté proche : poteaux de buts, ou lignes horizontales dans la
  profondeur), bonnets lointains < 12 px².


### 2026-12-11 ~12:40–13:20 UTC (passage 193)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 192. Angle : lacune « bonnets lointains
  rejetés » (5 joueuses vues sur 12 sur le banc), diagnostiquée rejet par rejet avec la vérité terrain du banc.
- Fait : P2-307 (visage cherché sous le bonnet, en proportion : rappel des têtes 0,38 → 0,98 ; chaîne complète
  5,1 → 12,0 joueuses par image, sans fausses têtes en plus).
- Tests : 1 nouveau fichier (2 tests, 1 échoue sans le correctif) ; seuils resserrés (jamais relâchés) dans
  `test_tracking_chain_p1_342` ; suite complète locale 2 199 → 2 201 passés (2 fichiers rapidocr désélectionnés, verts en CI). Poussé sur main.
- Lacunes : tangage de la calibration auto (P2-306) toujours ouvert ; détecteur `tracking3d/detect.py` (page 3D) non
  concerné, à évaluer de même sur le banc.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; tangage de la calibration auto (repère du côté proche) ; rappel du détecteur `tracking3d` sur le banc.


### 2026-12-11 ~13:40–14:30 UTC (passage 194)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 193. Angle : les deux pistes du passage
  193, mesurées avec la vérité terrain du banc P2-305.
- Fait : P2-308 (détecteur de la page 3D : bonnets blancs teintés turquoise par la compression — rappel 0,86 → 0,99,
  fausses détections 0,6 → 0,13 par image), P2-309 (bord proche du bassin pour le tangage de la calibration auto —
  côté caméra avec zoom 0,42 → 0,10 m ; bandeau sur le bord : ignoré).
- Tests : 2 nouveaux fichiers (5 tests, tous échouent ou n'existent pas sans les correctifs) ; seuils resserrés dans 2
  tests du banc ; suite complète locale 2 201 → 2 203 → 2 206 passés (2 fichiers rapidocr désélectionnés, verts en CI).
  Poussé sur main après chaque item.
- Lacunes : 7 bonnets foncés sur 360 encore manqués par le détecteur 3D (occultations du banc, non analysées) ; le
  banc n'a ni ballon ni reflets : la détection du ballon de la page 3D n'est pas mesurée.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; ballon sur le banc (P2) pour mesurer `Detector` / `ball3d` ; bonnets foncés restants.


### 2026-12-11 ~14:40–15:30 UTC (passage 195)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 194. Angle : la piste du passage 194
  « ballon sur le banc » — ballon jaune ajouté au banc P2-305 (tenu / passes balistiques avec traînée / sur l'eau).
- Fait : P2-310 (faux ballons de la ligne d'eau jaune 1,46 → 0,10 par image ; carte des objets fixes suivie malgré le
  panoramique), P2-311 (possession avec caméra mobile : 0,03 → 0,92 des images tenues — défaut de justesse réel des
  passes / tirs de la page 3D en P0-14), P2-312 (passe retombée sur l'eau : plus de vol fictif de 10–20 m ni de
  receveuse inventée).
- Tests : 3 nouveaux fichiers (5 tests, 4 échouent sans les correctifs) ; aucun test existant modifié ; suite complète
  locale 2 206 → 2 208 → 2 211 passés (2 fichiers rapidocr désélectionnés, verts en CI). Poussé sur main après chaque item.
- Lacunes : vols hauts du côté opposé perdus par le détecteur (14 % des images de vol ; l'élargissement essayé prenait
  le décor jaune : annulé) ; vol sans receveuse : profondeur peu contrainte (~0,5 m) ; le vol commence 1–2 images
  avant le lâcher (possession qui s'arrête tôt) ; `classify_flights` (passe / interception / tir) non mesuré sur le banc.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; `classify_flights` et `tracking3d.pipeline.run` complet sur le banc avec ballon (CameraTrack vraie) ; bonnets
  foncés restants.


### 2026-12-11 ~15:40–16:30 UTC (passage 196)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 195. Angle : pistes du passage 195
  (`classify_flights` non mesuré, vol qui commence avant le lâcher).
- Fait : P2-313 (passe à la pointe rattrapée par une coéquipière comptée comme tir → passe), P2-314 (possession
  prolongée jusqu'au lâcher : reprojection des vols 13–28 → 0,3–1,6 px, vitesse des passes/tirs juste à 1,6 % médian).
- Tests : 2 nouveaux fichiers (3 tests, 2 échouent sans les correctifs) ; aucun test existant modifié ; suite complète
  locale 2 211 → 2 213 → 2 214 passés (2 fichiers rapidocr désélectionnés, verts en CI). Poussé sur main après chaque item.
- Lacunes : tir contré par une défenseuse de champ classé « perte/interception » (pas « tir contré ») — à trancher
  sur vraies vidéos ; vols hauts du côté opposé perdus (14 %) toujours ouverts ; bonnets foncés restants.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; `tracking3d.pipeline.run` complet sur le banc avec ballon (CameraTrack vraie) ; tir contré.


### 2026-12-11 ~16:40–17:25 UTC (passage 197)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 196. Angle : piste du passage 196
  « `tracking3d.pipeline.run` complet sur le banc avec ballon (CameraTrack vraie) », puis scénarios de tirs ajoutés au banc.
- Fait : P2-315 (ballon retombé sur l'eau puis ramassé près du point d'arrivée : passe « mouillée » / perte comptée —
  pertes 5 → 7 sur 7, « de » / « vers » tous justes), P2-316 (période immobile au milieu du segment : plus de vol
  fictif de 65 m / 178 km/h ; image d'arrivée exclue de l'ajustement : plus de tir court « cadré »).
- Tests : 2 nouveaux fichiers (6 tests, 4 échouent sans les correctifs) ; aucun test existant modifié ; suite complète
  locale 2 214 → 2 216 → 2 220 passés (2 fichiers rapidocr ignorés, verts en CI). Poussé sur main après chaque item.
- Lacunes : après un ballon « téléporté » (sorti du champ puis revu ailleurs) le ballon tenu n'est retrouvé qu'après
  ~0,5 s (5 images sans détection, banc) ; le banc ne fait pas entrer le ballon dans le but (tir cadré réel non mesuré
  de bout en bout) ; tir contré toujours classé « perte/interception ».
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; tir qui entre dans le but sur le banc (ballon dans le filet) ; reprise du ballon après sortie du champ.


### 2026-12-11 ~17:40–18:35 UTC (passage 198)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 197. Angle : lacunes du passage 197
  (tir contré classé perte, ballon retrouvé tard après une téléportation).
- Fait : P2-317 (tir arrêté par une défenseuse de champ = « tir » contré, jamais cadré, au lieu d'une perte ; fusion
  « Tir bloqué »), P2-318 (ballon revu ailleurs 3 images de suite repris tout de suite, images précédentes remplies).
- Tests : 2 nouveaux fichiers (6 tests, 2 échouent sans les correctifs) ; aucun test existant modifié ; suite complète
  locale 2 220 → 2 224 passés (avec P2-317 ; 2 fichiers rapidocr ignorés, verts en CI), puis relancée avec P2-318.
- Lacunes : seuils du tir contré (45 km/h, 13 m) non validés ; tir dans le but toujours non simulé par le banc ; vols
  hauts du côté opposé perdus (14 %).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; tir qui entre dans le but sur le banc ; contres sur le banc (défenseuse qui capte un tir).


### 2026-12-11 ~18:40–19:20 UTC (passage 199)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 198. Angle : piste du passage 198
  « tir qui entre dans le but sur le banc » (ballon visé exactement dans le filet avec le modèle de traînée).
- Fait : P2-319 (tirs dans le but comptés « non cadrés » : extrapolation au plan du but sans traînée → 3/3 faux ;
  corrigé par `goal_plane_crossing`, aussi pour le tir contré).
- Tests : 1 nouveau fichier (3 tests, échouent sans le correctif) ; aucun test existant modifié ; suite complète locale
  2 229 passés (2 fichiers rapidocr ignorés, verts en CI). Poussé sur main.
- Complément : gardienne au banc (bonnet rouge) — arrêt = tir cadré vers elle, mesuré de bout en bout (4e test) ;
  suite complète 2 230 passés.
- Lacunes : ballon dans le filet
  vu derrière la ligne de but : état « libre » ensuite (aucun événement « but » déduit — volontaire, à garder
  « candidat » : le suivi ne voit pas le filet) ; vols hauts du côté opposé perdus (14 %).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; gardienne qui se déplace / plonge et tirs à rebond sur l'eau (« tir à la rebondie ») sur le banc.


### 2026-12-11 ~19:40–20:15 UTC (passage 200)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 199. Angle : piste du passage 199
  « tirs à rebond sur l'eau sur le banc ».
- Fait : P2-320 (tir à la rebondie dans le but compté « non cadré » 3/3 → modèle balistique à un rebond ; vitesse juste).
- Tests : 1 nouveau fichier (4 tests, échouent sans le correctif) ; aucun test existant modifié ; suite complète locale
  2 234 passés (2 fichiers rapidocr ignorés, verts en CI). Poussé sur main.
- Lacunes : ricochets multiples non modélisés ; tir rebondi contré ; gardienne qui plonge toujours absente du banc ;
  vols hauts du côté opposé perdus (14 %).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Essai complémentaire (non commité, banc) : passe rebondie de 10 m (rebond e = 0,55, k = 0,75) captée par une
  coéquipière IMMOBILE : rebond retrouvé 3/3 (erreur 7–9 px → 1,0–1,1 px, vitesse à ± 1 km/h), mais « passe » 1/3
  seulement — dans les 2 autres cas le ballon tenu immobile par une receveuse immobile n'est plus détecté juste après
  la réception (probablement la carte des objets fixes P2-310 : artefact du banc, une vraie receveuse bouge) → « vol »
  sans receveuse. Piste : faire nager la receveuse sur le banc avant de conclure à un défaut.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; gardienne qui se déplace / plonge sur le banc ; passe rebondie vers une receveuse qui nage (banc).


### 2026-12-11 ~20:40–21:10 UTC (passage 201)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 200. Angle : piste du passage 200
  « passe rebondie vers une receveuse qui nage ».
- Fait : P2-321 (passe courte à la rebondie jamais comptée à 10 i/s : seuil de vol minimal exprimé en durée).
- Tests : 1 nouveau fichier (2 tests, échouent sans le correctif) ; aucun test existant modifié ; 36 fichiers 3D/ballon
  164 passés ; suite complète locale 2 244 passés (4 échecs rapidocr environnementaux connus, verts en CI). Poussé sur main.
- Lacunes : possession prise au rebond (distance de passe sous-estimée) ; gardienne qui plonge absente du banc ;
  ricochets multiples ; vols hauts du côté opposé perdus (14 %).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; possession au rebond (ballon au ras de l'eau ≠ ballon tenu) ; gardienne qui plonge sur le banc.


### 2026-12-11 ~21:40–22:15 UTC (passage 202)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 201. Angle : piste du passage 201
  « possession au rebond / distance de passe sous-estimée ».
- Fait : P2-322 (distance des passes mesurée jusqu'à la réception — défaut général à basse cadence ; possession coupée
  aux bouts quand le ballon bouge vite par rapport à la joueuse).
- Tests : 1 nouveau fichier (3 tests) ; aucun test existant modifié ; 37 fichiers 3D/ballon 167 passés ; suite complète
  locale 2 247 passés (4 échecs rapidocr environnementaux connus, verts en CI). Poussé sur main.
- Lacunes : vitesse d'une passe reçue au rebond surestimée (réception supposée à hauteur de main) ; gardienne qui
  plonge absente du banc ; ricochets multiples ; vols hauts du côté opposé perdus (14 %).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; gardienne qui plonge sur le banc ; hauteur de réception (main vs ras de l'eau) déduite de la dynamique.


### 2026-12-11 ~22:40–23:25 UTC (passage 203)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte ; P1-296 : vraie capture
  YouTube ; P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 202.
- Parcours réel de bout en bout (TestClient, sans simulation) « nouvelle analyse depuis 2 fichiers de stats »
  (`periode1.csv` + `periode2.csv`, séparateur `;`, 36 lignes : tirs localisés toutes issues, situations, exclusions
  d'une seule équipe) : `/statistiques`, `/analysis/result`, `/matches/{id}`, `/codage`, `report.html`,
  `statistiques.csv` → tous 200, aucun « None / nan / undefined ». Chiffres recalculés À LA MAIN : score 5–4, % tirs
  cadrés, % arrêts (20 % / 29 %), contres 4/2, arrêts par période, temps en tête (3:53 / 9:47 / égalité 2:20), plus
  longue période sans marquer (8:22 / 5:45), séries, zones (somme = tirs), tirs « en supériorité » sans exclusion dans
  les 20 s (4:55 et 5:00) → TOUS JUSTES ; périodes 3–4 manquantes et exclusions d'un seul côté bien signalées.
- Essai P2-322 suite (hauteur de réception d'une passe au rebond) : annulé, chiffres notés sous P2-322 ; code remis
  à l'identique.
- Examiné sans changer : but codé à la MÊME seconde qu'une exclusion. « Exclusions suivies d'un but » et le tableau
  des exclusions comptent `0 <= Δt` ; l'alerte P1-242 « buts en supériorité inconnus » compte `0 < Δt`. Départager
  par l'ordre des lignes serait faux en multi-fichiers (une feuille de fautes importée après la feuille de tirs met
  toutes les exclusions « après ») et `consistency._excl_window` admet déjà 2 s d'imprécision de saisie : laissé tel
  quel (piste : n'agir que si une vraie feuille montre le cas).
- Tests : aucun code modifié ; 5 tests P2-321/P2-322 passés avant et après l'essai.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; gardienne qui plonge sur le banc ; même audit de bout en bout pour l'entrée « lien YouTube + fichier de
  stats » et « vidéo en plusieurs fichiers » (TestClient + vidéo ffmpeg).


### 2026-12-11 ~23:40–00:30 UTC (passage 204)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 203.
- Parcours réel de bout en bout (TestClient) « lien YouTube en 3 parties + 2 fichiers de stats » (`p12.csv` `;` avec
  situation/video_s/zone, `p34.csv` `,` sans situation) : 12 pages / exports → 200, aucun « None / nan / undefined ».
  Chiffres recalculés à la main : score 3–3, cadrés 67 % / 100 %, % arrêts 25 % / 25 %, contres, arrêts par période,
  temps en tête 22:10 / 0:00 / égalité 9:50, plus longue période sans marquer 14:50 / 21:30, supériorité 1/1 → justes,
  SAUF le tableau par situation → P1-345 corrigé.
- Fait : P1-345 (tirs d'une source sans situation = « situation non codée », plus « jeu placé ») ; P3-90 (« 1 tir sur
  3 hors penalty », plus « 1 tirs », note des zones codées, `report.py`).
- Tests : 1 nouveau fichier (3 tests, échouent sans le correctif) + 1 test ajouté à `test_coded_shot_zone_p2_231.py` ;
  aucun test existant modifié ; suite complète locale 2 243 passés (fichiers rapidocr désélectionnés, verts en CI).
  Poussé sur main (2 commits).
- Lacunes : possessions d'une source sans situation toujours « jeu placé ».
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; même audit de bout en bout « vidéo en plusieurs fichiers » (TestClient + vidéo ffmpeg).


### 2026-12-12 ~00:40–01:20 UTC (passage 205)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 204. Angle : lacune du passage 204
  (possessions d'une source sans situation toujours « jeu placé »), reproduite avec 2 CSV réels via `merge_csv_files`.
- Fait : P1-346 (possessions d'une source sans situation = « non codée » ; contre-attaques affichées comme minimum ;
  tableau de lecture tactique avec ligne « Situation non codée »).
- Tests : 1 nouveau fichier (4 tests, échouent sans le correctif) ; aucun test existant modifié ; suite complète locale
  2 247 passés (fichiers rapidocr désélectionnés, verts en CI). Poussé sur main.
- Complément : « Buts encaissés en contre-attaque » marqué « (minimum) » quand l'adversaire a des possessions sans
  situation (5e test) ; suite complète 2 248 passés.
- Lacunes : audit de bout en bout « vidéo en plusieurs fichiers » à refaire
  (dernier au passage 145).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; audit de bout en bout « vidéo en plusieurs fichiers » (TestClient + vidéo ffmpeg).


### 2026-12-12 ~01:40–02:15 UTC (passage 206)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 205.
- Parcours réel de bout en bout (TestClient, SANS simulation, analyse vidéo réelle) « vidéo en 3 fichiers » (Q2, Q1, Q3
  envoyés dans le désordre, 12 s chacun, avec son) + import d'un CSV (6 lignes, video_s 3→30) : 10 pages / exports → 200,
  aucun « None / nan / undefined » ; parties réordonnées Q1/Q2/Q3 (début 0:00 / 0:12 / 0:24) ; liens vidéo « fichier 2 ·
  0:03 » justes ; chiffres recalculés à la main (score 2–1, réussite 67 % / 50 %, cadrés, arrêts 50 % / 0 %, temps en
  tête 12:40 / égalité 11:20, plus longue période sans marquer 19:30 / 14:50) → justes ; sifflets candidats « à
  vérifier », jamais comptés. Script : `/tmp` (non versionné) — même méthode que le passage 145.
- Fait : P1-347 (bilan des exclusions non affirmé / « au moins » quand des exclusions manquent), P3-91 (sommaire du ZIP).
- Tests : 2 nouveaux fichiers (4 tests, 3 échouent sans les correctifs) ; aucun test existant modifié ; suite complète
  locale 2 252 passés (fichiers rapidocr désélectionnés, verts en CI).
- Lacunes : préfixes de dossiers en double dans le ZIP (07_rosters / 07_statistiques, 08_official_context /
  08_suivi_video) — cosmétique, laissé.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Complément : suivi lancé sur ce match en 3 fichiers non calibrables (mire ffmpeg) → échec explicite partie par partie
  sur `/suivi`, `/api/matches/{id}/suivi` et en tête de `/statistiques` (« Distances, cartes et 3D absentes ») : juste.
  Le suivi réussi sur vidéo synthétique calibrable est déjà couvert par `tests/test_tracking_routes.py`.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; parcours de bout en bout « lien YouTube seul + fichier de stats avec feuille de totaux par joueuse ».


### 2026-12-12 ~02:40–03:15 UTC (passage 207)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 206.
- Parcours réel de bout en bout (TestClient) « lien YouTube seul + feuille de totaux par joueuse » (puis + journal de
  3 actions en mode « ajouter ») : toutes les pages GET du match → 200 (sauf `/video` et `/vision/contact-sheet` 404
  attendus sans fichier, `browser-capture/status` 422 sans paramètre), aucun « None / nan / undefined » ; écarts
  feuille / codage listés et périodes manquantes signalées ; ZIP complet relu.
- Fait : P1-348 (couverture des 12 familles « Partiel » quand la feuille les renseigne, au lieu de « Non mesuré » sous
  un score 5 – 3), P2-323 (points clés tirés de la feuille seule), P3-98 (tableau joueuses vide → phrase), P2-324
  (README de l'export : A / B = noms des équipes).
- Tests : 2 nouveaux fichiers (8 tests) ; aucun test existant modifié ; suite complète locale 2 258 puis 2 260 passés
  (fichiers rapidocr désélectionnés, verts en CI).
- Lacunes : `statistiques_equipes.csv` d'un match à feuille seule entièrement vide (indicateurs du codage, README le
  dit) — un export « comparatif de la feuille » serait plus utile ; `statistiques_periodes.csv` garde des lignes P1 vides.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; tableur équipes d'une feuille de totaux seule.


### 2026-12-12 ~03:40–04:05 UTC (passage 208)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 207. Angle : lacune du passage 207
  (tableur équipes vide pour un match à feuille de totaux seule, lignes « période 1 » vides).
- Fait : P2-325 (`box_score.teams_csv`, route `/matches/{id}/feuille_equipes.csv`, lien du menu Exporter, ZIP
  `feuille_totaux_equipes.csv` + README ; `periods_csv` sans événement = en-tête seul).
- Parcours réel de bout en bout (TestClient, analyse vidéo réelle) « fichier vidéo unique 20 s + CSV d'événements `;`
  + feuille de totaux » : 10 pages / exports → 200, aucun « None / nan / undefined » ; tableur par période recalculé à
  la main (buts, tirs, arrêts, exclusions obtenues, supériorités par période) → juste ; nouveau tableur feuille juste.
- Tests : 1 nouveau fichier (4 tests, échouent sans le correctif) ; aucun test existant modifié ; suite complète locale
  2 264 passés (fichiers rapidocr ignorés, verts en CI). Poussé sur main.
- Lacunes : aucune nouvelle trouvée sur ce parcours.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; sinon P3-1 (aplatissement de la chaîne capture_turbo_routes, par étapes).


### 2026-12-12 ~04:40–05:30 UTC (passage 209)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 208.
- Vérification de justesse par génération aléatoire (script non versionné, 1 500 journaux d'événements aléatoires de 0
  à 120 lignes, toutes périodes / issues / situations, positions hors bassin, séance de tirs au but) sur
  `events.compute` + `cli.generate_report` (féminin / masculin) : aucune exception ; invariants tenus partout (buts ≤
  tirs, cadrés ≤ tirs, Σ buts par période = buts, % entre 0 et 100, arrêts ≤ cadrés adverses, buts en supériorité ≤
  occasions hors plancher, passes décisives ≤ buts, score final de la chronologie = buts d'équipe, chronologie triée,
  temps en tête + adverse + égalité = durée, Σ buts des joueuses ≤ buts d'équipe, arrêts des gardiennes ≤ arrêts
  d'équipe, minutes 0–40) ; aucun « None / nan / undefined / inf% » dans le HTML. Aucune lacune trouvée.
- Fait : P3-1 (h) — fusion V11 → V12 (8 fichiers de capture au lieu de 9).
- Tests : aucun test ajouté (déplacement de code), 1 test source réorienté vers V12 (assertions inchangées) ; suite
  complète locale 2 264 passés (fichiers rapidocr ignorés) ; CI `v12-ci.yml` + `live-browser-capture-e2e.yml`
  déclenchées sur la branche `agent/p3-1-v11` : `v12-ci.yml` VERT ; `live-browser-capture-e2e.yml` rouge à l'étape
  « Wait for this commit … on active Render » (rien d'autre exécuté) — elle exige le déploiement Render du commit, donc
  ne peut pas juger une branche, et est rouge sur main depuis le 11/12 (P1-31). Poussé sur main.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; P3-1 suite (V13 → V14).


### 2026-12-12 ~05:40–06:15 UTC (passage 210)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 209.
- Fait : P3-1 (i) — fusion V13 → V14 (7 fichiers de capture au lieu de 8).
- Tests : aucun test ajouté (déplacement de code) ; 3 cibles de monkeypatch et 2 assertions de source réorientées vers
  V14 (même garantie) ; tests de capture 68 passés ; suite complète locale 2 264 passés (fichiers rapidocr ignorés) ;
  CI `v12-ci.yml` sur la branche `agent/p3-1-v13` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; P3-1 suite (V15 → V16).


### 2026-12-12 ~06:40–07:10 UTC (passage 211)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture
  YouTube ; P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 210.
- Fait : P3-1 (j) — fusion V15 → V16 (6 fichiers de capture au lieu de 7).
- Tests : aucun test ajouté (déplacement de code) ; 1 import et 3 cibles de monkeypatch réorientés vers V16 (même
  garantie) ; tests de capture 146 passés ; suite complète locale 2 264 passés (fichiers rapidocr ignorés) ; CI
  `v12-ci.yml` sur la branche `agent/p3-1-v15` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; P3-1 suite (V12 → V14).


### 2026-12-12 ~07:40–08:20 UTC (passage 212)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture
  YouTube ; P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 211.
- Fait : P3-1 (k) — fusion V12 → V14 (5 fichiers de capture au lieu de 6) ; P3-1 (l) — retrait de `_v11_finish` /
  `_v12_finish` mortes.
- Tests : aucun test ajouté (déplacement de code) ; 1 import et 1 lecture de source réorientés vers V14 (assertions
  inchangées) ; tests de capture 122 passés ; suite complète locale 2 264 passés (fichiers rapidocr ignorés) ; CI
  `v12-ci.yml` sur la branche `agent/p3-1-v12` : VERTE. Poussé sur main.
- Lacunes : `_v11_finish` / `_v12_finish` (ex-V11/V12) étaient du code mort depuis V13 → retirées (l). (l) : tests de
  capture 124 passés, suite complète locale 2 264 passés, CI `v12-ci.yml` (branche `agent/p3-1-l`) VERTE. Poussé.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; P3-1 suite (V10 / V7).


### 2026-12-12 ~08:40–09:35 UTC (passage 213)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture
  YouTube ; P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 212.
- Fait : P3-1 (m) — fusion V10 → V14 et retrait du /finish V10 mort (4 fichiers de capture au lieu de 5).
- Tests : aucun test ajouté (déplacement de code) ; 1 import et 5 lectures de source réorientés vers V14, 1 assertion
  ajustée au /finish réellement servi (89 % → 91 %) ; tests de capture 215 passés ; suite complète locale 2 264 passés
  (fichiers rapidocr ignorés) ; CI `v12-ci.yml` sur la branche `agent/p3-1-v10` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle. Fusion V7 → V14 jugée à faible gain (nombreux points de remplacement des tests).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; P3 restants (V7 → V14 facultatif).


### 2026-12-12 ~09:40–10:35 UTC (passage 214)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 213.
- Parcours réel Chromium (entrée multi-fichiers) : 2 CSV d'événements (« ; » + « , », un par mi-temps, mode Ajouter) →
  score 3–3, 11 actions, contrôles de cohérence pertinents ; feuille de totaux .xlsx avec ligne « Total » → totaux justes
  (Total non recompté). Défaut trouvé : feuille d'une seule équipe sans colonne equipe refusée → P2-326.
- Fait : P2-326 (équipe déclarée à l'import pour les fichiers sans colonne equipe).
- Tests : 6 ajoutés ; suite complète locale 2 270 passés (fichiers rapidocr ignorés) ; CI `v12-ci.yml` sur la branche
  `agent/p2-326` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; nouveaux parcours réels Chromium pour trouver des défauts d'import (formats d'export d'autres outils).


### 2026-12-12 ~10:40–11:15 UTC (passage 215)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 214.
- Sonde d'import (exports d'autres langues) : fichiers allemands, hongrois, croates, néerlandais entièrement refusés → P2-327.
- Fait : P2-327 (vocabulaire d'export multilingue sans ambiguïté).
- Tests : 6 ajoutés ; suite complète locale 2 276 passés (fichiers rapidocr ignorés) ; CI `v12-ci.yml` sur la branche
  `agent/p2-327` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle (penalty / ballon gagné / temps non qualifié restent refusés volontairement).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; autres sondes d'import (exports grecs/serbes cyrilliques, Sportscode/Nacsport réels).


### 2026-12-12 ~11:40–12:30 UTC (passage 216)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 215.
- Sonde d'import (cyrillique / grec) : exports serbes, russes, grecs entièrement refusés ; noms cyrilliques confondus → P2-328.
- Fait : P2-328 (translittération au lieu d'effacement + vocabulaire russe/grec).
- Tests : 7 ajoutés ; suite complète locale 2 283 passés (fichiers rapidocr ignorés, 10 min) ; CI `v12-ci.yml` sur la branche `agent/p2-328` : VERTE. Poussé sur main.
- Lacunes : feuilles de TOTAUX (`box_score`) en russe/grec : en-têtes non traduits (refus clair, pas de faux chiffre).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; en-têtes de feuilles de totaux multilingues (box_score) si utile.


### 2026-12-12 ~12:40–13:30 UTC (passage 217)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 216.
- Fait : P2-329 (feuilles de totaux multilingues, lacune du passage 216), P2-330 (libellés de période multilingues,
  trouvé par sonde : « 1. Viertel », « 2de kwart », « Primo tempo », « 1-я четверть » rejetés), P2-331 (colonne
  combinée buts/tirs multilingue).
- Tests : 51 ajoutés (11 + 31 + 9) ; suite complète locale 2 334 passés (fichiers rapidocr ignorés, 9 min) ; CI
  `v12-ci.yml` sur la branche `agent/p2-329-331` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle (penalty / « Tor » seul / « Passes » / mi-temps restent volontairement non lus).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; sondes d'import restantes (exports Sportscode/Nacsport réels si un exemple est fourni).


### 2026-12-12 ~13:40–14:20 UTC (passage 218)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 217.
- Sonde des liens YouTube (20 variantes comparées entre `services/video`, `benchmark_matches`, `tracking3d/youtube`) :
  hôte en majuscules refusé, identifiant mal encodé propagé → P2-332.
- Fait : P2-332.
- Tests : 4 ajoutés ; suite complète locale 2 336 passés (fichiers rapidocr ignorés, 8 min) ; CI `v12-ci.yml` sur la
  branche `agent/p2-332` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle (attribution_link, /playlist, /@chaîne restent refusés volontairement : pas une vidéo unique).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; autres sondes d'entrée.


### 2026-12-12 ~14:40–15:20 UTC (passage 219)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 218.
- Sonde de justesse : 3 matchs de vérité construits à la main (tirs/gardiennes/exclusions ; possessions/passes/pertes ;
  prolongations + tirs au but), chaque chiffre du rapport recalculé à la main → tout juste, sauf 2 formulations.
- Fait : P2-333 (zones ex æquo), P2-334 (en-tête des liaisons au pluriel).
- Tests : 3 ajoutés ; suite complète locale 2 340 passés (fichiers rapidocr ignorés, 9 min) ; CI `v12-ci.yml` sur la
  branche `agent/p2-333` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; P3-1 (fusions de couches de capture V12→…, CI e2e comme juge).


### 2026-12-12 ~15:40–16:30 UTC (passage 220)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 219.
- Sonde des formats d'entrée : .ods (LibreOffice / Google Sheets) et .xlsm refusés alors que lisibles → P2-335.
- Fait : P2-335.
- Tests : 6 ajoutés ; suite complète locale 2 346 passés + 1 échec corrigé (texte de `match_new` attendu par P3-77, phrase gardée) ; CI `v12-ci.yml` sur la branche `agent/p2-335` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle (.xls binaire, .xlsb, .numbers restent refusés avec marche à suivre : formats binaires/propriétaires).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; autres sondes d'entrée.


### 2026-12-12 ~16:40–17:20 UTC (passage 221)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 220.
- Sonde de performance de l'import multi-fichiers (`merge_csv_files`, 2 fichiers de 300 → 1 400 lignes) : linéaire
  (0,06 → 0,29 s), rien à corriger.
- Fait : P3-99 (modules v2 morts retirés). Découvert : P3-100 (bibliothèque « ultimate » masquée par la page premium,
  décision produit) grâce à un inventaire des routes par appel réel (l'ordre de `app.routes` ne montre pas les
  `_IncludedRouter` de FastAPI 0.168 : les tests d'ordre qui le lisent peuvent se tromper).
- Tests : 4 ajoutés ; suite complète locale 2 351 passés (fichiers rapidocr ignorés, 9 min) ; CI `v12-ci.yml` sur la
  branche `agent/p3-99` : VERTE. Poussé sur main.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos
  1080p ; P3-100 (décision produit) ; tests d'ordre de routes à rendre « par appel réel ».


### 2026-12-12 ~17:40–18:30 UTC (passage 222)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 221.
- Fait : P3-101 (aide `tests/route_resolution.py` validée par vrais appels ; 7 tests d'ordre/présence de routes réécrits par
  résolution réelle), P3-100 (décision : bibliothèque = page premium ; 6 enregistrements masqués « ultimate »/« operational »
  retirés, test faux remplacé). Découvert : P3-102 (module/gabarits « ultimate » désormais non servis ; un identifiant YouTube
  codé en dur non vérifié pour la finale U20 USA–ESP).
- Tests : 8 + 1 ajoutés ; suite complète locale 2 359 passés ×2 (fichiers rapidocr ignorés, ~10 min) ; CI `v12-ci.yml` VERTE
  sur `agent/p3-101` (poussé sur main) ; sur `agent/p3-100` 1er essai ROUGE (étape smoke du workflow lisant `app.routes`, corrigée), 2e essai VERT.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-102 (après décision sur TnZjH0VeCsQ) ; P3-1.


### 2026-12-12 ~18:40–19:25 UTC (passage 223)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; seul commit externe : CSS du bot (`v12.css`, déjà noté). Le dépôt a été renommé
  `aquametric-Waterpolo` (W majuscule) : `git remote set-url` fait ; l'ancienne adresse redirige encore.
- Fait : P3-102 (décision : TnZjH0VeCsQ non vérifié → non reporté ; module + 3 gabarits non servis retirés, dont
  `analysis_library_detail.html` porteur de chiffres tactiques non sourcés ; tests migrés vers les pages rendues ; fiche
  premium : buteuses reliées à leur profil).
- Tests : 6 tests réécrits par appel réel (aucun affaibli sur ce que voit l'utilisateur) ; suite complète locale
  2 359 passés (fichiers rapidocr ignorés, 8 min 45) ; CI `v12-ci.yml` sur `agent/p3-102` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle. Backlog ouvert : P1-31 / P1-296 / P0-10 (e) / P0-14 (b–d) (humain), P3-1 (V7 dans V14,
  gain faible, CI e2e comme juge).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-12 ~19:40–20:10 UTC (passage 224)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 223.
- Sonde de justesse des statistiques (fuzz : 400 journaux aléatoires, prolongations, tirs au but, tirs hors bassin) :
  buts joueuses = buts équipe, buts par période / par situation / chronologie = score, arrêts = tirs adverses arrêtés,
  cadrés = buts + arrêts, tous les pourcentages dans [0, 100] ; 120 rapports HTML (femmes/hommes) sans « nan »/« None » :
  rien à corriger.
- Fait : P1-349 (match en plusieurs liens YouTube : lecteurs bornés sur la bonne partie à l'instant local — séance vidéo,
  signets de l'instantané / export .zip, cartes de séquences tactiques ; passage non plaçable expliqué).
- Tests : 3 ajoutés (échouent sans le correctif) ; suite complète locale 2 362 passés (fichiers rapidocr ignorés, 7 min) ;
  CI `v12-ci.yml` sur `agent/p1-349` : VERTE ×2. Poussé sur main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-12 ~20:40–21:20 UTC (passage 225)
- Audit : les P0/P1 restants sont toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 224.
- Sonde des noms de fichiers vidéo multi-parties (caméras courantes) : chapitres GoPro mal ordonnés → P2-336.
  Sonde des liens YouTube (t=1h2m3s, live, app=desktop, /v/, #t=) : rien à corriger (`/e/ID`, format obscur, reste refusé).
- Fait : P2-336.
- Tests : 3 ajoutés ; suite complète locale 2 365 passés (fichiers rapidocr ignorés, 7 min) ; CI `v12-ci.yml` sur
  `agent/p2-336` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-12 ~21:40–22:15 UTC (passage 226)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 225.
- Sondes (rien à corriger) : (1) propriété des données par appel réel — utilisateur B (puis visiteur anonyme) sur les
  98 routes GET/à paramètres avec les identifiants du match / club / équipe / joueuse de A : aucune fuite, aucun 500 ;
  (2) performance — codage de 400 et 1 600 actions : import ≤ 0,2 s, `/statistiques` ≤ 0,26 s, page résultat ≤ 0,22 s ;
  (3) HTML servi (9 pages) : aucun identifiant en double, aucune balise mal fermée ; (4) exploration de 400 liens internes
  + 31 fichiers statiques : aucun 4xx/5xx ; (5) Chromium 390 px, 60 pages visitées : aucune erreur JS ni console.
- Fait : P3-103 (déclencheurs du contrôle e2e de capture : 4 fichiers supprimés retirés, base + V7 ajoutées).
- Tests : 2 ajoutés (échouent sans le correctif) ; suite complète locale 2 367 passés (fichiers rapidocr ignorés, 8 min).
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-12 ~22:40–23:20 UTC (passage 227)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 226.
- Sonde de fichiers vidéo réels difficiles (ffmpeg : corrompu, tronqué, 1 s, sans audio, rotation 90°, fréquence
  d'images variable, .MOV avec type vide/octet-stream, fichier vide, 3 parties dont une corrompue) par import réel puis
  balayage de 34 routes GET du match : fichier vide refusé (400), corrompu = échec expliqué, rotation lue droite par
  OpenCV (dimensions cohérentes), multi-parties = assemblage refusé en nommant la partie fautive. Défauts : `/suivi` en
  500 sur vidéo illisible → P1-350 ; ponctuation doublée du message d'assemblage → P3-104.
- Fait : P1-350, P3-104.
- Tests : 2 ajoutés + 1 assertion renforcée (échouent sans les correctifs) ; suite complète locale 2 369 passés
  (fichiers rapidocr ignorés, 9 min) ; CI `v12-ci.yml` sur `agent/p1-350` : VERTE. Poussé sur main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-12 ~23:40 – 12-13 00:25 UTC (passage 228)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 227.
- Sondes : (1) idempotence des 98 routes GET (instantané base + fichiers avant/après, 3 matchs : stats, vidéo, YouTube) :
  rien à corriger ; (2) concurrence réelle (uvicorn + 3 requêtes simultanées) : deux analyses en parallèle du même
  match → P1-351. Astuce : `app.routes` contient des `_IncludedRouter` (FastAPI récent) → parcourir
  `rt.original_router.routes` pour énumérer toutes les routes ; TestClient sérialise les requêtes (course invisible).
- Fait : P1-351, P1-352 (double clic sur « Lancer le suivi vidéo » : 500 / deux suivis concurrents).
- Tests : 5 ajoutés (échouent sans les correctifs) ; suite complète locale 2 374 passés (fichiers rapidocr ignorés, 8 min).
  Astuce : plusieurs `TestClient` partageant le cookie = requêtes réellement simultanées (un seul TestClient sérialise).
  Attention : ces TestClient ont chacun leur boucle d'événements → une route `async def` (ex. `coding_import`) y paraît
  sujette aux mises à jour perdues (4 imports « ajouter » simultanés → 3 événements au lieu de 5) alors que sur uvicorn
  (une seule boucle, aucun `await` entre lecture et écriture du codage) le résultat est juste (5/5, vérifié ×3) :
  toujours confirmer une course sur uvicorn avant de « corriger ».
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  sonde de concurrence sur les autres écritures (codage `/api/matches/{id}/codage` en double onglet — route synchrone,
  donc en parallèle dans le pool de fils ; capture navigateur `/finish` en double) ; imports de stats simultanés : OK ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~00:40–01:20 UTC (passage 229)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 228.
- Sondes de concurrence (plusieurs `TestClient` partageant le cookie ; routes `def` = pool de fils, donc course réelle
  aussi sous uvicorn) : codage `/api/matches/{id}/codage` en double onglet = OK (route `async`, sans `await` entre
  lecture et écriture ; contrôle de révision 409) ; `/browser-capture/finish` en double → P1-353 ; `/register` en
  double → P1-354 ; recensement des insertions « une ligne unique par match » → P1-355 ; Chromium, double clic sur
  « Nouvelle analyse » → P2-337.
- Fait : P1-353, P1-354, P1-355, P2-337.
- Tests : 8 ajoutés (tous échouent sans leur correctif) ; suite complète locale 2 380 passés (fichiers rapidocr
  ignorés, 7 min 30) + 7 tests Chromium du formulaire (P2-337, P2-219) passés.
- Lacunes : aucune nouvelle. Piste : d'autres formulaires de création (équipes, joueuses, séances vidéo) n'ont pas de
  garde-fou de double envoi côté navigateur (doublons possibles, pas d'erreur 500) — P3 si rien d'autre.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  garde-fou double envoi des autres formulaires de création ; P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~01:40–02:40 UTC (passage 230)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 229.
- Fait : P2-338 (piste du passage 229 : double envoi des formulaires de création équipe / joueuse — garde-fou serveur
  contre les doublons exacts + garde-fou générique `app.js` pour tout formulaire POST classique). Séances vidéo :
  déjà protégées (`busy` dans `video-session-builder.js`) ; clubs : déjà dédoublonnés côté serveur.
- Tests : 5 ajoutés (4 échouent sans le correctif) ; suite complète locale 2 387 passés (fichiers rapidocr ignorés,
  8 min 30) ; CI `v12-ci.yml` sur `agent/p2-338` : VERTE (~12 min, plus lente qu'avant). Poussé sur main.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~02:40–03:30 UTC (passage 231)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 230.
- Sonde « cycle de vie des données » : aucune route ne permettait de supprimer un match (seules les tâches Tracking 3D
  et les séances vidéo avaient une suppression) → P2-339.
- Fait : P2-339 (suppression d'un match : route + bouton confirmé + service générique par graphe de clés étrangères,
  fichiers propres au match seulement), P2-340 (modifier adversaire / compétition / date d'un match).
- Tests : 8 ajoutés (échouent sans les correctifs : routes absentes) ; suite complète locale 2 395 passés (fichiers
  rapidocr ignorés, 7 min) ; vérification Chromium 390 px (annuler / confirmer, noms avec apostrophes et guillemets,
  pas de défilement horizontal de page) ; CI `v12-ci.yml` sur `agent/p2-340` (P2-339 + P2-340) : VERTE avant poussée sur main.
- Lacunes : capture navigateur / suivi 3D en cours n'empêchent pas la suppression (P3 si constaté gênant) ; pas de
  bouton de suppression sur la page du match elle-même (liste seulement).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  autres sondes de cycle de vie (renommer / supprimer une équipe, une joueuse, un club ?) ; P3-1 (V7 → V14).


### 2026-12-13 ~03:40–04:35 UTC (passage 232)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 231.
- Sonde « cycle de vie des données » (suite) : aucune route pour corriger / retirer une joueuse ni renommer / supprimer
  une équipe → P2-341, P2-342 ; lacunes du passage 231 → P2-343 ; doublons accentués en SQLite → P3-105 ; en-tête
  mobile de la page résultat → P3-106.
- Fait : P2-341, P2-342, P2-343, P3-105, P3-106.
- Tests : 13 ajoutés (routes absentes ou échec sans correctif) ; suites complètes locales 2 400 puis 2 407 passés
  (fichiers rapidocr ignorés, ~9 min ; une exécution intermédiaire a eu 4 échecs parce que j'avais cassé le gabarit
  résultat PENDANT qu'elle tournait — ne jamais modifier `templates/` pendant une suite) ; CI `v12-ci.yml` VERTE sur
  `agent/p2-342` et `agent/p2-343` avant poussée ; vérifications Chromium 390 px (effectif, équipe, menu Match, score).
- Lacunes : capture navigateur `/finish` en cours pendant une suppression (P2-343, non testé).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  autres pages en 390 px (rapport statistique, codage) ; P3-1 (V7 → V14) si rien d'autre.


### 2026-12-13 ~04:40–05:20 UTC (passage 233)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 232.
- Sonde « pages en 390 px » (piste du passage 232) : balayage Chromium de ~50 pages (match codé importé, match vidéo
  importé en 2 parties, tâche Tracking 3D, équipe, joueuse, pages produit) : 2 débordements → P3-107 ; aucune erreur
  JS de page, aucune erreur 500. Sonde de cohérence des chiffres (CSV de 7 lignes, dont 2 « tir » sans issue) :
  score 2–1 et tirs 3–1 identiques sur résultat, rapport statistique, rapport HTML, rapport simple et CSV ; lignes sans
  issue rejetées et listées — OK. Import vidéo 2 parties (8 s + 6 s, catégorie Men) : tableau des parties juste.
- Fait : P3-107.
- Tests : 2 ajoutés (échouent sans le correctif) ; suite complète locale 2 410 passés (fichiers rapidocr ignorés,
  8 min) ; CI `v12-ci.yml` sur `agent/p3-107` : VERTE avant poussée ; balayage 390 px refait en russe et en français
  (langue posée dans `localStorage['aquametric.language']`) : aucun débordement.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre. Script de balayage : voir P3-107 (TestClient + `page.route`, ~2 min).


### 2026-12-13 ~05:40–06:50 UTC (passage 234)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 233.
- Sondes : (1) fuzz des statistiques (300 codages aléatoires → `events.compute`, 120 rapports HTML complets) : buts par
  équipe exacts, aucun NaN / None / pourcentage hors 0–100, aucune exception — OK ; (2) cycle de vie : fichiers restant
  après « Supprimer » → P2-344 ; capture navigateur en finalisation (reste de P2-343) → P2-345 ; autres tâches de fond
  → P2-346 ; (3) formulaire « Nouvelle analyse » : vidéo + fichiers de stats choisis ensemble = fichiers de stats
  perdus en silence → P1-356.
- Fait : P2-344, P2-345, P2-346, P1-356.
- Tests : 13 ajoutés (11 échouent sans leur correctif) ; suites complètes locales 2 415, 2 418 puis 2 423 passés
  (fichiers rapidocr ignorés, ~10 min) ; CI `v12-ci.yml` VERTE sur `agent/p2-345`, `agent/p2-346`, `agent/p1-356`
  avant chaque poussée ; vérification Chromium (uvicorn) du formulaire vidéo + CSV : page d'import « 2 événements
  retenus », analyse vidéo terminée sur le même match.
- Lacunes : aucune nouvelle. Remarque : production en SQLite (`render.yaml`) → les identifiants de matchs supprimés
  sont réattribués ; tout fichier ou ligne indexé par `match_id` et oublié par la suppression réapparaîtrait sur le
  match suivant (P2-344/345 ferment les cas connus).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  autres combinaisons du formulaire (plusieurs vidéos + stats : couvert par le même code, à sonder en Chromium) ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~06:40–07:25 UTC (passage 235)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 234.
- Sondes : (1) piste du passage 234 « plusieurs vidéos + fichier de stats » dans le même formulaire (TestClient, 2 vidéos
  ffmpeg distinctes + CSV, catégorie Men) : 303 vers la page d'import, 2 événements retenus, vidéo assemblée analysée,
  tableau des parties juste ; 2 vidéos IDENTIQUES = refus 400 explicite (P1-295) — OK. (2) exports de stats en
  anglais / espagnol / français « Temps » : fichier entier refusé tant que la colonne n'est pas renommée → P2-357.
- Fait : P2-357.
- Tests : 14 ajoutés (échouent sans le correctif) ; suite complète locale 2 434 passés (fichiers rapidocr ignorés,
  9 min) + 1 040 tests import/analytics après le dernier ajustement ; vérification Chromium 390 px (Nouvelle analyse,
  résultat, codage : sélecteur visible, pas de débordement ; import « Time » déclaré écoulé → score 1–1 au rapport) ;
  CI `v12-ci.yml` sur `agent/p2-357` : VERTE avant poussée.
- Lacunes : minutes et secondes en deux colonnes (P2-97) restent à fusionner à la main (piste : avec le sens déclaré,
  réunir « Min » + « Sec » en m:ss — seulement si les deux colonnes existent et sont entières).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P2-97 bis (Min + Sec déclarés) ; P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~07:40–08:15 UTC (passage 236)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 235.
- Fait : P2-97 bis (Min + Sec réunis quand le sens du temps est déclaré).
- Tests : 9 ajoutés (7 échouent sans le correctif) ; suite complète locale 2 446 passés (fichiers rapidocr ignorés, 9 min) ;
  CI `v12-ci.yml` sur `agent/p2-97-bis` avant poussée.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~08:40–09:15 UTC (passage 237)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 236.
- Sondes : (1) rapport complet d'un match synthétique réaliste (105 actions : exclusions, penalties, temps morts,
  titulaires ; 8 min puis 7 min) relu en analyste — score, supériorités, infériorités défendues, % arrêts par gardienne
  et par situation, déroulé du score (temps en tête, séries, disettes) recalculés à la main : tout juste ; (2) imports
  métamorphiques (même match découpé par période, par équipe, au hasard en 2–5 fichiers, recouvrement ; colonnes
  permutées, « ; » + virgule décimale, noms d'équipe au lieu de A/B, BOM + CRLF, en-têtes en majuscules, « #5 ») :
  événements identiques au fichier unique (seule remarque : un découpage AU HASARD des titulaires d'une même équipe
  dans deux fichiers signale « même instant… à vérifier » sur les lignes entree à 8:00 — découpage irréaliste, non
  corrigé) ; (3) propriété des données sur les 61 routes POST/PUT/DELETE (utilisateur B puis anonyme, identifiants
  de A, instantané de toute la base) : aucune donnée de A touchée → seule anomalie : P1-358 ; (4) fuzz des 61 routes
  en propriétaire (NaN, inf, 1e309, 5 000 caractères, octet nul, chemins « ../ », dates impossibles ; formulaire et
  JSON) : aucune erreur 500 ; (5) noms piégés (`<img onerror>`, `<svg onload>`) dans équipe, adversaire, compétition,
  nom de joueuse, note, zone, nom de fichier : 20 pages HTML du match échappées ; seuls CSV / JSON contiennent le
  texte brut (types `text/csv` en pièce jointe et `application/json`, `nosniff`) — OK.
- Fait : P1-358.
- Tests : 2 ajoutés (échouent sans le correctif) ; suite complète locale 2 448 passés (fichiers rapidocr ignorés,
  9 min) ; CI `v12-ci.yml` sur `agent/p1-358` avant poussée.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~09:40–10:20 UTC (passage 238)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 237.
- Sonde : fichier unique RÉELLEMENT analysé (faux .mp4 aléatoire de 200 ko, fichier vide) : vide = 400 clair ; faux .mp4 =
  échec « Fichier vidéo illisible » bien affiché (page match, résultat) mais aucun moyen de réimporter → P1-359.
- Fait : P1-359.
- Tests : 3 ajoutés (2 échouent sans le correctif) ; suite complète locale 2 451 passés (fichiers rapidocr ignorés,
  12 min) ; CI `v12-ci.yml` sur `agent/p1-359` avant poussée.
- Lacunes : aucune nouvelle (refus 400 « fichier vide » vu en JSON par TestClient : un navigateur reçoit bien la page
  `form_error.html`, P2-252 — `wants_html_page` lit l'en-tête Accept ; non-défaut).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~10:40–11:30 UTC (passage 239)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 238.
- Sondes : (1) import multi-fichiers vidéo dont une partie est un faux .mp4 (TestClient, analyse réelle) : échec
  « Partie 2 (Q2.mp4) illisible » affiché, formulaire de réimport proposé — OK, rien à corriger ; (2) vocabulaire des
  fichiers de stats (~120 écritures : buts contre son camp, remises en jeu, challenge, repères de timeline, remplacements,
  tir + issue / situation / bonnet dans une même case, nom d'équipe dans la case de type, italien / espagnol / allemand /
  hongrois / croate) → 9 lacunes, toutes corrigées ; (3) vérification de bout en bout (« Nouvelle analyse » depuis un CSV
  mêlant ces écritures) : score 3 – 1 attendu, refus expliqués affichés — a révélé la combinaison P2-366 bis.
- Fait : P2-360, P2-361, P2-362, P2-363, P2-364, P2-365, P2-366 (+ bis), P2-367 (+ bis), P2-368 (+ bis).
  Règle tenue partout : une écriture n'est lue que si elle est sans ambiguïté et sans contradiction avec les autres
  colonnes ; le but contre son camp, « Saved by 7 » sans « GK », « A shot », « Gol en contra » ne sont jamais devinés.
- Tests : 26 ajoutés (chaque fichier échoue sans son correctif) ; 1 assertion complétée (`test_multilang_exports_p2_327` :
  « Ballgewinn » toujours refusé, désormais avec la raison) ; suites complètes locales 2 454, 2 465, 2 475 puis 2 478 passés
  (fichiers rapidocr ignorés, ~11 min) ; CI `v12-ci.yml` VERTE sur `agent/p2-360-362`, `agent/p2-363`, `agent/p2-364-367`
  et `agent/p2-368` avant chaque poussée de main.
- Lacunes (non faites, P3) : « Blocked by 7 » (bonnet de la défenseuse dans l'issue : pas de place sur la ligne du tir),
  « Gol de penalti » (« penalti » seul ambigu), « Gol en contra » (but encaissé ou contre son camp ?), fichier d'une équipe
  déclarée dont la case de type porte aussi le nom d'équipe.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~11:40–12:30 UTC (passage 240)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 239.
- Sondes : (1) performance de l'import de stats à la limite (2 990 lignes, 1 fichier) : `merge_csv_files` 0,25 s, au-delà
  de 3 000 refus explicite — OK ; (2) vocabulaire « penalty » des exports étrangers (lacune laissée au passage 239) et
  fautes commises / provoquées dans ces langues → P2-369, P2-370.
- Fait : P2-369, P2-370 (règle tenue : « penalti » seul reste refusé comme « penalty » seul ; « recibido » / « subito »
  ambigus jamais lus).
- Tests : 30 ajoutés (27 échouent sans le correctif) ; 2 assertions complétées (`test_multilang_exports_p2_327`,
  `test_cyrillic_greek_exports_p2_328` : refus toujours exigé, raison désormais vérifiée) ; suite complète locale
  2 508 passés (fichiers rapidocr ignorés, 7 min) ; CI `v12-ci.yml` sur `agent/p2-369-370` avant poussée.
- Lacunes (P3, non faites) : « Blocked by 7 », « Gol en contra » (inchangées, ambiguës).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.



### 2026-12-13 ~12:40–13:15 UTC (passage 241)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 240.
- Sonde : ~40 écritures françaises courantes d'un fichier de stats d'entraîneur (arrêt gardien, transversale, à côté,
  engagement, brutalité, carton jaune, récupération, « Tir à 6 contre 5 »…) : arrêts de gardienne bien rendus à l'équipe
  tireuse, ambiguïtés (récupération, carton, raté) refusées avec raison — 2 lacunes → P2-371, P2-372.
- Fait : P2-371, P2-372.
- Tests : 4 ajoutés (2 échouent sans le correctif) ; suite complète locale 2 512 passés (fichiers rapidocr ignorés,
  10 min) ; CI `v12-ci.yml` sur `agent/p2-371` avant poussée.
- Lacunes (P3, non faites) : « Faute contre attaque » (faute offensive ou faute en contre-attaque ? ambigu, refusé),
  « Exclusion définitive » comptée comme exclusion simple (pas de type « exclusion définitive » distinct dans `events`).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  P3-1 (fusion V7 → V14) si rien d'autre.


### 2026-12-13 ~13:40–14:20 UTC (passage 242)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte, CI « Mobile Regression » /
  « Verify live Render » toujours rouges sur main ; P1-296 : vraie capture YouTube ; P0-10 (e) / P0-14 (b–d) : vraies
  vidéos 1080p) ; aucun commit externe depuis le passage 241.
- Sonde : ~30 écritures d'issue / de type de tir (contreuse dans l'issue, technique entre parenthèses, poste de tir) →
  P2-373, P2-374, P2-375.
- Fait : P2-373, P2-374, P2-375 (règle tenue : contreuse jamais attribuée, « Blocked by GK », « Raté (lob) » refusés).
- Tests : 7 ajoutés (5 échouent sans le correctif) ; suite complète locale (fichiers rapidocr ignorés) avant poussée.
- Lacunes (P3) : « Tir en extension », « Bras roulé », « Rollout » (techniques au sens non standard, non lues).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  le vocabulaire des fichiers de stats arrive à saturation : privilégier des sondes de bout en bout (rapport multi-fichiers
  vidéo + stats) plutôt que de nouveaux mots.


### 2026-12-13 ~14:40–15:15 UTC (passage 243)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 242.
- Sondes de bout en bout (TestClient, vidéos synthétiques ffmpeg, analyse réelle non simulée) : (1) 2 vidéos + 2 fichiers
  de stats P1-P2 / P3-P4 dans le même formulaire → P1-376 ; (2) lien YouTube + fichier de stats anglais avec colonne
  « Video » → P2-376. Vérifié sans défaut : garde-fou des vidéos en double, colonne « Time » ambiguë refusée avec raison,
  décalage des instants par « Partie », chronologie unifiée (candidats séparés des événements codés).
- Fait : P1-376 (penalty ≠ situation codée), P2-376 (instant vidéo « Timecode » / « Video 0:45 » lu, jamais deviné).
- Tests : 13 ajoutés (9 échouent sans le correctif) ; suite complète locale 2 532 passés (fichiers rapidocr ignorés,
  7,5 min) ; CI `v12-ci.yml` VERTE sur `agent/p1-376` avant poussée.
- Lacunes (P3) : lien ▶ affiché « 65:10 » au lieu de « 1:05:10 » au-delà d'une heure de vidéo (lisible, cosmétique).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  continuer les sondes de bout en bout (formulaire réel, combinaisons vidéo + stats + lien) plutôt que le vocabulaire.


### 2026-12-13 ~15:40–16:20 UTC (passage 244)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 243.
- Fait : P3-377 (instant vidéo « h:mm:ss » au-delà d'une heure, partout où il s'affichait en minutes seules).
- Tests : 5 ajoutés (échouent sans le correctif) ; suite complète locale 2 541 passés (fichiers rapidocr ignorés,
  ~9 min) après correction d'un rendu de test (gabarit découpé rendu sans les fonctions globales réelles).
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  sondes de bout en bout (formulaire réel dans Chromium, combinaisons vidéo + stats + lien).


### 2026-12-13 ~16:40–17:20 UTC (passage 245)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 244.
- Sonde Chromium du formulaire réel « Nouvelle analyse » (uvicorn) : (A) ordinateur, 2 vidéos + 2 CSV → rapport stats
  « 2 fichiers, 5 événements », page résultat avec correspondance des parties et chronologie unifiée ; (B) lien YouTube +
  2 CSV via « Créer le match depuis les statistiques » ; (C) téléphone 390 px, 1 vidéo + 1 CSV (score partiel P3-P4
  signalé). Chiffres du rapport recalculés à la main (temps en tête, séries, % arrêts, supériorité) : justes. Aucune
  erreur JS. Défaut trouvé → P1-378. Sonde fichiers de stats (noms seuls, « 7 - Dupont », Quart/Min/Sec, colonne Score) →
  P3-379.
- Fait : P1-378 (pas de « forte activité visuelle » sur une vidéo immobile), P3-379 (« #Dupont »).
- Tests : 5 ajoutés (4 échouent sans les correctifs) ; suite complète locale verte avant chaque poussée (fichiers rapidocr
  ignorés, ~7,5 min).
- Lacunes (mineures) : « #nom » restant dans les messages de contrôle (voir P3-379) ; pré-analyse d'une vidéo figée
  encore notée « Confiance modérée » (type « short_clip_candidate », sans incidence sur les statistiques).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  sondes de bout en bout sur des vidéos synthétiques ANIMÉES (joueuses mobiles) pour vérifier les candidats restants.


### 2026-12-13 ~17:40–18:40 UTC (passage 246)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 245.
- Fait : P3-380 (« #nom » retiré des messages de contrôle : codage, feuille de match, penalty reconstitué), P3-381 (vidéo
  figée = « Vidéo figée (aucun mouvement mesurable) », confiance faible, au lieu de « Extrait court · Confiance modérée »).
- Tests : 6 ajoutés (P3-380 : échouent sans le correctif ; P3-381 : type et limite absents sans le correctif) ; suite
  complète locale 2 545 passés (fichiers rapidocr ignorés, 12 min) avant la poussée de P3-380, relancée avant P3-381 : 2 548 passés.
- Note : `git push` signale que le dépôt a été renommé (`aquametric-Waterpolo`) ; l'ancienne adresse redirige toujours.
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  sondes de bout en bout sur vidéos synthétiques ANIMÉES (joueuses mobiles) pour vérifier les candidats restants.


### 2026-12-13 ~18:40–19:20 UTC (passage 247)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 246.
- Sondes de bout en bout (TestClient, analyse réelle non simulée) : (1) vidéo synthétique ANIMÉE 40 s (12 joueuses mobiles,
  panoramique lent) → 4 candidats « action non classée », confiance faible, à vérifier, aucune mesure inventée ; suivi
  vidéo : calibration automatique refusée avec raison explicite (vidéo sans lignes ni buts) — honnête ; (2) classeur .xlsx
  à deux feuilles nommées comme les équipes → match créé, score / tirs / cadrage / arrêts / temps en tête recalculés à la
  main : justes ; page résultat, rapport HTML, ZIP (dossier 07_statistiques), tableurs CSV cohérents ; (3) CSV avec
  « Temps » ambigu + colonne « Video » → P3-382.
- Fait : P3-382 (message de refus : la piste « choisir le sens de la colonne Temps » n'était plus citée à côté d'un temps vidéo).
- Tests : 3 ajoutés (1 échoue sans le correctif) ; suite complète locale 2 551 passés (fichiers rapidocr ignorés, 8 min).
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p
  (le banc synthétique n'a ni lignes ni buts : la calibration automatique ne peut pas y être éprouvée de bout en bout).


### 2026-12-13 ~19:40–20:20 UTC (passage 248)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 247.
- Sonde nouvelle (jamais faite) : impression PDF A4 dans Chromium du rapport statistique et de la page résultat d'un match
  importé (CSV 61 lignes) → P2-383 (barres du comparatif perdues, colonne coupée, menus imprimés, thème sombre).
- Fait : P2-383.
- Tests : 3 ajoutés (échouent sans le correctif) ; suite complète locale verte (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle ; pistes : vérifier l'impression des autres pages longues (codage, suivi vidéo) si demandé.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-13 ~20:40–21:20 UTC (passage 249)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 248. CI main (aaa3cb1) : CI, Full Integration,
  Web Smoke, local verts ; Mobile Regression / Verify live Render rouges (P1-31, connu).
- Sondes : (1) fichiers de stats avec séance de tirs au but (« TAB », mort subite avec la même tireuse deux fois),
  prolongations, périodes écrites en toutes lettres : justes, rien à corriger ; (2) deux fichiers d'un même match aux équipes
  A / B inversées → P1-384 (stats doublées sans signalement) ; fichiers identiques / à moitié recouvrants : doublons bien retirés.
  (3) impression des pages codage / suivi vidéo (piste du passage 248) : pages de saisie et de pilotage, les résultats sont dans
  le rapport statistique déjà imprimable → non traité (faible valeur).
- Fait : P1-384.
- Tests : 5 ajoutés (2 échouent sans le correctif) ; suite complète locale 2 559 passés (fichiers rapidocr ignorés, 8 min).
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p ;
  piste P1-384 (inversion A/B déclarée à l'import).


### 2026-12-13 ~21:40–22:20 UTC (passage 250)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 249.
- Fait : P2-385 (piste de P1-384 : inversion A / B déclarée par fichier à l'import, vérifiée dans Chromium — cases rendues,
  valeur envoyée dans le formulaire).
- Tests : 9 ajoutés (les tests de fusion échouent sans le correctif) ; suite complète locale verte (fichiers rapidocr ignorés).
  Premier lancement : 2 échecs dus à mon changement (attribut inséré dans `name="files" multiple`, appel direct de
  `coding_import` depuis `premium_ingest_routes` sans le nouveau paramètre) → corrigés avant la poussée.
- Lacunes : limite XML notée dans P2-385.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-13 ~22:40–23:20 UTC (passage 251)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 250.
- Sonde nouvelle : assemblage multi-fichiers de vidéos de téléphone à rotation d'affichage différente → P1-386 (partie
  retournée assemblée à l'envers). Vidéo unique tournée : OpenCV et ffmpeg appliquent la rotation, juste.
- Fait : P1-386.
- Tests : 3 ajoutés (échouent sans le correctif) ; tests d'assemblage existants verts ; suite complète locale 2 570 passés
  (fichiers rapidocr ignorés, 10 min).
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-13 ~23:40–00:20 UTC (passage 252)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 251.
- Sonde nouvelle (suite du passage 251) : assemblage de parties vidéo de format son différent → P1-387 (son de la partie
  44,1 kHz raccourci dans la vidéo assemblée, sifflets décalés). Résolution / cadence / rotation différentes : déjà gérées.
- Fait : P1-387.
- Tests : 3 ajoutés ; tests d'assemblage existants verts (32) ; suite complète locale verte (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~00:40–01:10 UTC (passage 253)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 252.
- Sondes : (1) rapport statistique d'un match synthétique (14 actions : supériorités, exclusion en fin de période,
  penalty, temps mort, but à 0:05) — chiffres recalculés à la main (temps en tête 17:42 / 0:55 / 13:23, % cadrés,
  % arrêts, distances moyennes, zones, choix de tir) : tous justes ; (2) but marqué EN INFÉRIORITÉ puis but adverse dans
  les 20 s de l'exclusion : « non » dans la colonne « But adverse ≤ 20 s » = conforme (l'équipe exclue a récupéré la
  balle, l'exclusion a pris fin) ; (3) formes de liens YouTube (live, shorts, embed, nocookie, music, sans https) :
  reconnues (sans https : normalisé à l'entrée, P2-56) ; (4) NOUVELLE : propriété des données par balayage dynamique de
  toutes les routes à identifiant → P1-388 (aucune fuite ; garde permanente ajoutée).
- Fait : P1-388.
- Tests : 1 ajouté (vérifié qu'il échoue avec une route fuyante temporaire) ; suite complète locale 2 574 passés
  (fichiers rapidocr ignorés, 9 min 37).
- Lacunes : aucune nouvelle (piste `{job_id}` notée dans P1-388 : contrôlée par lecture, `_job()` partout).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~01:40–02:30 UTC (passage 254)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 253.
- Sonde nouvelle (entrées 1/2 fichier(s) de stats) : colonne « chrono » contenant un temps qui MONTE (temps écoulé mal
  nommé) → P1-389 (chaque période rangée à l'envers sans avertissement), et le cas symétrique (temps écoulé qui descend).
- Fait : P1-389.
- Tests : 10 ajoutés (4 échouent sans le correctif) ; tests d'import du temps (P1-265, P2-357, P2-97 bis) verts ; suite
  complète locale verte (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~02:40–03:20 UTC (passage 255)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 toujours ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 254.
- Sonde nouvelle (entrées 1/2 fichier(s) de stats) : colonne équipe avec les noms des équipes (1) dans l'ordre inverse du
  formulaire → juste (Nice 2 – 1 Lyon) ; (2) avec des noms différents de ceux du match → refus « equipe doit être A ou B »
  incompréhensible → P2-390.
- Fait : P2-390.
- Tests : 2 ajoutés (1 échoue sans le correctif) ; suite complète locale verte (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.



### 2026-12-14 ~03:40–04:20 UTC (passage 256)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 255.
- Sonde nouvelle (entrées 1/2 fichier(s) de stats) : classeur modèle d'entraîneur avec feuilles masquées (« Listes »,
  « Exemple » remplie d'actions d'exemple) → P1-391 (buts d'exemple comptés, score faux, sans avertissement).
- Fait : P1-391.
- Tests : 5 ajoutés (4 échouent sans le correctif) ; tests Excel / .ods existants verts (41) ; suite complète locale verte
  (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle. Choix documenté : les LIGNES masquées d'une feuille visible restent lues (filtre
  automatique d'Excel = vraies actions cachées à l'écran, les ignorer ferait perdre des buts).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~04:40–05:20 UTC (passage 257)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 256.
- Sondes nouvelles (entrées 1/2 fichier(s) de stats) : chrono « -0:10 » (lu 0:10 sans rien dire → P1-392) ; bonnet
  « 7 (C) » / « 1 (GK) » (capitaine coupée en deux joueuses → P1-393) ; périodes « 1T », « I »…« IV »,
  « 1re prolongation » refusées (P2-394) ; types de feuilles de club « Tir réussi », « Exclu », « TM »,
  « Contre-attaque but », « Engagement gagné » refusés (P2-395). Vérifiés justes / déjà signalés : ligne « Total »,
  en-tête répété, bonnets 0 / 25 (contrôle de cohérence 1–14), doublon dans un même fichier (contrôle « doublon probable »),
  chrono 8:30 (refusé), « 5.30 » (ambigu, refusé).
- Fait : P1-392, P1-393, P2-394, P2-395.
- Tests : 43 ajoutés (P1-392 : 6 échouent sans le correctif ; P1-393 : 10) ; suite complète locale verte
  (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Petites pistes non retenues (documentées) : « EX » en type (ambigu
  exclusion / extra), « II. Viertel », nom de fichier « match - 3e periode.csv ».
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~05:40–06:30 UTC (passage 258)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 257.
- Sondes nouvelles (entrées 1/2 fichier(s) de stats) : ~110 écritures de types / issues de feuilles de club (« Faute grave »,
  « Nage gagnée », « But CA », « Tir raté », « Capté », « GB »…) → P2-396 ; nom de fichier « match - 3e periode.csv » → P2-396 (c) ;
  colonne équipe « Nice » pour « OGC Nice Natation » → P2-397. Vérifiés justes / déjà signalés : chronos (« 7.00 » ambigu,
  « 7:60 », « 7h00 » refusés ; « 7min00 », « 00:07:00 » lus), fautes / exclusions / penalties provoqués (équipe inversée,
  provocatrice en joueur2), brutalité (exclusion + penalty), Home / Away et couleurs sans réglage (refus expliqué).
- Fait : P2-396, P2-397.
- Tests : 10 ajoutés (P2-396 : 4 échouent sans le correctif) ; suite complète locale verte (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Pistes non retenues (ambiguës, documentées dans P2-396) : « Tir sauvé / stoppé »,
  « EDCR / EDAR », « Duel », « Hors-jeu » ; chrono « 7 min », « 420s », « 7:00 restant » (rares).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~06:40–07:15 UTC (passage 259)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 258.
- Sondes nouvelles : (1) entrée 3, ~16 formes de liens YouTube (live, shorts, m., music., nocookie, /v/, /watch/ID,
  playlist, chaîne @…/live, embed live_stream / videoseries, attribution_link, /e/) → P2-398 ; (2) piste du passage 258
  « 7:00 restant » + formes de chrono (pleine chasse, « 7 : 00 », « 07:00.0 ») → P2-399. Vérifié juste : statistiques
  d'un match court (supériorités, penalty, contre-attaque, arrêts, après exclusion / temps mort).
- Fait : P2-398, P2-399.
- Tests : 13 ajoutés (P2-398 : 2 échouent sans le correctif) ; suite complète locale 2 657 passés (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Non retenus (rares) : liens « /e/ID », « attribution_link » ; chrono « 7h », « 7:00 min ».
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~07:40–08:40 UTC (passage 260)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 259.
- Sondes nouvelles : (1) entrée 2, ordre des parties vidéo avec copies numérotées / suites (« match.mp4 »,
  « match (1).mp4 », « Q1-suite.mp4 ») → P1-400 (première partie assemblée en DERNIER) ; (2) entrées 1/2, noms de
  fichiers de stats avec marque de copie (« Q2 (1).csv », « Copie de Q3 ») et classeurs .ods / .xlsm à une feuille → P2-401.
  Vérifié juste : même fichier de stats importé deux fois → lignes identiques fusionnées sans doublon.
- Fait : P1-400, P2-401.
- Tests : 21 ajoutés (P1-400 : 4 échouent sans le correctif) ; 3 assertions de forme de clé mises à jour (même sens) ;
  suite complète locale 2 677 passés (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Non retenus : « Q2_v2.csv », « Q2 final.csv », « stats Q2.csv » (ambigus, refus
  conservé) ; renumérotation IMG_9999 → IMG_0001 d'un téléphone (rare, non devinable sans date).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~08:40–09:30 UTC (passage 261)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 260.
- Sondes nouvelles : (1) entrées 1/2, export d'appli anglophone complet (~40 écritures : « 6v5 Goal », « Goalie save »,
  « Free throw goal », « Drawn ejection », « Field block », « 5 meter »…) → P2-402 ; (2) feuilles de club françaises
  (« But de loin », « But à 2 m », « But en lob », situation « CA ») → P2-402 (e)/(f). Vérifiés justes de bout en bout
  (TestClient, /statistiques + exports équipes / joueuses) : match complet à 15 actions (score, réussite, cadrage, arrêts %,
  supériorités « ≥ », exclusions suivies d'un but ≤ 20 s, temps en tête, séries) ; équipe à buts seuls codés (« – »).
- Fait : P2-402.
- Tests : 8 ajoutés (6 échouent sans le correctif) ; suite complète locale 2 685 passés (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Non retenus (ambigus) : « Attempt », « 7v6 », « surnombre », « contre » en situation,
  « Passage en force », « Ballon volé », « Possession perdue » (rares, à revoir si un vrai fichier les contient).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~09:40–10:10 UTC (passage 262)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte, CI « Mobile Regression » et
  « Verify live Render » toujours rouges sur 3ac7ebf, les 4 autres vertes ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 261.
- Sondes nouvelles (entrées 1/2) : ~90 écritures de types / issues (arrêts, pertes, remises en jeu, exclusions, penalties,
  remplacements) et ~25 noms de fichiers (période / équipe). Trouvé : P2-403. Vérifiés justes : « Exclusion provoquée » /
  « Penalty obtenu » (équipe inversée, provocatrice en joueur2), « Faute offensive » (perte), « Tir contré », remplacement
  et rebond refusés avec la raison, « Nice - Q1.csv » sans colonne équipe : équipe NON déduite (prudent : le fichier peut
  contenir les deux équipes) — gardé tel quel.
- Fait : P2-403.
- Tests : 6 ajoutés (5 échouent sans le correctif) ; suite complète locale 2 691 passés en 9 min 45 (fichiers rapidocr ignorés).
  Note environnement : la suite complète a pris > 10 min ce passage (2 cœurs) → la lancer en arrière-plan (nohup) et lire le log.
- Lacunes : aucune nouvelle bloquante.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~10:40–11:30 UTC (passage 263)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ; P0-10 (e) /
  P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 262.
- Sondes nouvelles (entrées 1/2) : ~30 formes de fichiers « sales » (en-tête répété, ligne de totaux, ligne de commentaire
  « # », titre, « sep=; », guillemets, espace insécable, CRLF + lignes vides, en-têtes en majuscules accentuées, chronos
  « 7'00" » / « 7m00 » / « 00:07:00 », bonnets « #5 » / « n°5 » / « 13 GK » / « 5.0 », issues « Goal! » / « ✓ »,
  type émoji) → P2-404, P3-405. Vérifié juste à la main sur un match de 14 actions : score, temps en tête / à égalité,
  plus longue période sans marquer, % arrêts par période, supériorités, buts encaissés en contre-attaque.
- Fait : P2-404, P3-405.
- Tests : 9 ajoutés (P2-404 : 5 échouent sans le correctif) ; tests d'import (1 170, avec P3-405) verts ; suite complète locale 2 697 passés en 10 min 42 (avec P2-404, fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Non retenu : ligne de titre répétée avant chaque bloc collé (refusée « periode
  illisible », rare).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~11:40–12:15 UTC (passage 264)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 263.
- Sondes nouvelles (entrée 3 « lien(s) YouTube ») : ~35 formes de liens collés (redirections Google / Facebook, page de
  consentement, attribution_link, Studio, caractères invisibles, liens séparés par « ; » / « | » / sans espace, tous les
  liens dans le champ principal, « … » final, « &amp; ») → P2-406, P2-407. Vérifiés justes : liste de lecture, direct de
  chaîne, « /clip/ » toujours refusés avec la raison ; ordre naturel des fichiers vidéo multiples (GoPro GX01/GX02,
  « Premier / Deuxième quart », « Q3 (1) ») déjà correct.
- Fait : P2-406, P2-407.
- Tests : 5 ajoutés (4 échouent sans les correctifs) ; suite complète locale 2 705 passés en 9 min 08 (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Non retenu : lien « youtube.com/clip/… » (extrait d'une vidéo : identifiant de la
  vidéo source introuvable sans réseau) — refus explicite gardé.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~12:40–13:20 UTC (passage 265)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 264.
- Sondes nouvelles : (1) balayage HTTP de TOUTES les routes GET / POST (520 requêtes : identifiants du propriétaire, d'un
  autre compte, inexistant, négatif, non numérique ; formulaires vides) : aucune erreur 500, aucune route qui modifie ou
  montre le match d'un autre compte (les fiches joueuses / entraîneurs / scouting ouvertes à tous sont des données publiques
  du catalogue, l'évaluation d'un match reste filtrée par propriétaire) — script : boucle sur `app.routes` avec deux
  TestClient, en excluant `/logout` (sinon faux « redirige vers /login ») ; (2) performance : 2 000 actions importées =
  import 0,3 s, `/statistiques` 0,2 s, export .zip 0,4 s ; (3) justesse recalculée à la main sur 400 actions aléatoires
  (buts, tirs, % réussite, % cadrés, arrêts, % arrêts : identiques) ; (4) classeur « Q1…Q4 + Bilan » → P2-408 ;
  (5) entrée 3 : pages résultat / codage / stats d'un match « lien seul » (mode téléphone et ordinateur) cohérentes.
- Fait : P2-408.
- Tests : 4 ajoutés (échouent sans le correctif) ; suite complète locale 2 709 passés en 8 min 45 (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Non retenu : `input_device` autre que desktop / phone (requête forgée seulement)
  → 400 JSON « Mode d'appareil invalide. » (le formulaire envoie toujours une valeur valide).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~13:40–14:20 UTC (passage 266)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 265.
- Sondes nouvelles : (1) invariants du calcul statistique sur 200 matchs aléatoires (5 à 300 actions) : somme des buts /
  tirs par joueuse = équipe, par période = total, par situation = tirs, issues = tirs, cadrés = buts + arrêts, arrêts A =
  tirs arrêtés de B, exclusions commises A = obtenues B, penalties concédés A = obtenus B, supériorités A = infériorités B,
  buts en supériorité A = encaissés en infériorité B : AUCUN écart ; (2) vidéo à cadence d'images VARIABLE (jamais sondée) :
  parcours principal et suivi `analytics/pipeline.py` justes (recherche par instant), Tracking 3D faux (datation
  « numéro / cadence ») → P1-409.
- Fait : P1-409.
- Tests : 6 ajoutés ; Tracking 3D + logiciel local (176) verts ; suite complète locale 2 715 passés en 8 min 32 (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. À mesurer sur vraies vidéos : temps de réencodage d'une heure de 1080p à cadence
  variable sur Render (fait dans la tâche de fond, message « Vérification de la cadence d'images »).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~14:40–15:30 UTC (passage 267)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 266.
- Sondes nouvelles : (1) rapports de match nul 0-0 / 2-2, match à sens unique, une seule équipe codée : cohérents (aucune
  phrase de vainqueur, arrêts / cadrés justes) ; (2) entrées 1/2 : fichier AUDIO seul renommé .mp4 et mélange vidéo + audio
  seul → refus motivés justes ; (3) parties de tailles / cadences / fréquences son différentes (640×360 25 i/s mono
  44,1 kHz + 1280×720 50 i/s + 640×480) : assemblage juste ; (4) **pixels non carrés (jamais sondé)** : partie HDV
  écrasée de 25 % à l'assemblage → P1-410 ; Tracking 3D et suivi du match (calibration automatique fausse de 5 à 8 m)
  → P1-410 (b), P1-411.
- Fait : P1-410, P1-411, P3-412.
- Tests : 11 ajoutés (le test de calibration automatique échoue sans le correctif : écarts 5–8 m) ; suite complète locale
  2 718 passés en 11 min 43 avant P1-411, 2 724 passés en 12 min 08 avec P1-410 + P1-411, 2 726 passés en 12 min 51 avec P3-412 (fichiers rapidocr ignorés).
- Lacunes : aucune nouvelle bloquante. Message d'un fichier AUDIO seul juste mais vague → P3-412.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~15:40–16:25 UTC (passage 268)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 267.
- Sondes nouvelles (jamais faites) : (1) parties .ts à horodatage de départ non nul (100 s, 200 s) : assemblage juste ;
  (2) **codecs des parties** : H.264 + HEVC de même taille joints par copie = seconde moitié indécodable → P1-414 ;
  H.264 Baseline + High (même format de pixels) : SPS réinséré, décodage complet (copie gardée, profil quand même mis
  dans la signature par prudence) ; (3) **codecs illisibles par les navigateurs** en .mp4 / .mov (ProRes, H.264 4:4:4 /
  10 bits) gardés tels quels → P2-413 ; (4) **vidéo entrelacée** (1080i de caméscope) jamais désentrelacée → P2-415.
- Fait : P1-414, P2-413, P2-415.
- Tests : 13 ajoutés (les 2 cas mélangés de P1-414 échouent sans le correctif) ; suite complète locale 2 736 passés en
  9 min 48 avec P1-414 + P2-413 ; 2 739 passés en 9 min 42 avec P2-415 (fichiers rapidocr ignorés). NB : la suite dépasse désormais
  10 min → la lancer en arrière-plan (`nohup … &`) et relire la sortie, l'outil coupe à 10 min.
- Lacunes : à mesurer sur Render : temps de réencodage d'1 h de 1080i ou de ProRes (progression affichée).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~16:40–17:30 UTC (passage 269)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 268.
- Sondes nouvelles (jamais faites) : (1) vidéo HDR HLG d'iPhone (HEVC 10 bits BT.2020) : teintes conservées,
  saturation / luminosité −25 à −30 %, toujours dans les masques d'eau → pas de défaut démontré (noté sous P2-416) ;
  (2) **encodages des fichiers de stats hors UTF-8** : Mac Roman (Excel pour Mac) → P2-416 ; fins de ligne CR seules
  (« CSV Macintosh ») → P2-416 (b) ; Windows-1250 (croate, serbe, hongrois, polonais) → P2-417 ; Windows-1251 /
  1253 (russe, serbe cyrillique, grec) → P2-418 ; en-tête grec du temps restant → P2-419 ; (3) variantes CSV
  (« sep=; », séparateur final, note sur deux lignes, tout entre guillemets, espaces, insécable, « | ») : justes.
- Fait : P2-416, P2-417, P2-418, P2-419.
- Tests : 62 ajoutés (+ 22 cas sautés : caractère absent de l'encodage) ; suite complète locale 2 796 passés en 10 min 46 avec P2-416 → P2-418 (fichiers rapidocr ignorés) ; 2 801 passés en 11 min 50 avec P2-419.
- Lacunes : tchèque en Windows-1250 lu en Windows-1252 (noms approchés, « ř » = octet du « ø » danois) ; XML de
  timeline non UTF-8 sans déclaration (exports réels en UTF-8) — non traités.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~17:40–18:15 UTC (passage 270)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 encore ouverte ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 269.
- Sondes nouvelles (formats de classeurs jamais lus) : (1) **Excel 97-2003 .xls** refusé depuis P2-55 → P2-420 (lu avec
  `xlrd`, nouvelle dépendance pure Python) ; (2) **page HTML nommée .xls** (« Exporter vers Excel » des sites) →
  P2-421 ; (3) **Classeur XML 2003** (SpreadsheetML, .xml ou .xls) → P2-422 ; fuzz : 1 500 .xls altérés + 3 000
  HTML / XML altérés → uniquement des refus motivés (ValueError), aucune exception serveur.
- Fait : P2-420, P2-421, P2-422.
- Tests : 25 ajoutés (fichiers BIFF8 de test dans `tests/data_xls/`) ; suite complète locale 2 815 passés en 12 min 44
  avec P2-420 ; 2 826 passés en 12 min 34 avec P2-420 → P2-422 (fichiers rapidocr ignorés).
- Lacunes : `.xlsb` (Excel binaire 2007+) et `.numbers` toujours refusés avec la marche à suivre ; tchèque en
  Windows-1250 toujours lu en Windows-1252 (P2-417).
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~18:40–19:20 UTC (passage 271)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 270.
- Sondes nouvelles (jamais faites) : (1) **accessibilité** de TOUTES les pages HTML GET (routeurs inclus) : `lang`,
  nom accessible des champs, `alt` des images, boutons vides, identifiants en double, graphiques SVG → P3-423 ;
  (2) **fuseau horaire** des heures affichées → P2-424 ; (3) liens YouTube exotiques (live, music, shorts, nocookie,
  `/v/`, `app=desktop`, playlist seule, chaîne `/@club/live`) : justes (lien sans https:// normalisé avant, P2-56).
- Fait : P3-423, P2-424.
- Tests : 5 ajoutés (le balayage P3-423 échoue sans le correctif) ; suite complète locale 2 831 passés, 22 sautés en 11 min 05 (fichiers rapidocr ignorés).
- Lacunes : lien « Importer » de la barre de codage (`<label><input type=file hidden><u>`) inaccessible au clavier
  (l'import du formulaire plus bas de la même page l'est) — non traité, faible gain.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.


### 2026-12-14 ~19:40–20:20 UTC (passage 272)
- Audit : P0/P1 restants toujours bloqués côté humain (P1-31 : PR #111 ; P1-296 : vraie capture YouTube ;
  P0-10 (e) / P0-14 (b–d) : vraies vidéos 1080p) ; aucun commit externe depuis le passage 271.
- Sondes nouvelles (jamais faites) : (1) **langues d'export non couvertes** (portugais, tchèque / slovaque, roumain :
  pays de water-polo) → fichier ENTIER refusé → P2-426, P2-427, P2-429 ; (2) **colonne du nom en langue étrangère**
  (« Nombre », « Nome », « Név », « Ime », « Имя »…) perdue à côté du bonnet, « Broj » / « Sapka » non lus → P2-428 ;
  (3) tchèque en Windows-1250 (lacune P2-417) → P2-427 ; lacune « Importer » au clavier (passage 271) → P3-425.
- Fait : P3-425, P2-426, P2-427, P2-428, P2-429.
- Tests : 26 ajoutés ; suite complète locale 2 832 passés, 22 sautés en 9 min 10 avec P3-425 (fichiers rapidocr ignorés) ;
  2 857 passés, 22 sautés en 8 min 50 avec P2-426 → P2-429.
- Lacunes : roumain / polonais en Windows-1250 non détectés (UTF-8 seulement) ; polonais, turc, japonais non couverts.
- Avancement estimé : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 %.
- Prochaines priorités : PR #111 (humain) pour P1-31, P1-296 (humain), P0-10 (e) / P0-14 (b–d) sur vraies vidéos 1080p.
