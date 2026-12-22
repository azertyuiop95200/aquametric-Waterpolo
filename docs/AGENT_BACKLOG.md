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

> **Archivage (passage 433)** : les items terminés avant le passage 425 et les journaux anciens sont dans
> `docs/AGENT_BACKLOG_ARCHIVE.md` (chercher un item par `grep`, ne pas le lire en entier). Ici : items ouverts, items
> récents, 8 derniers journaux. À refaire quand ce fichier dépasse ~150 Ko.

Légende : [ ] à faire · [x] fait · [~] partiel/bloqué. Marque « EN COURS <horodatage UTC> » sur l'item pris.

### P0 — bloque l'objectif

- [ ] **P2-1176 EN COURS 2026-12-22 16:55 UTC (passage 461)** Sonde : match avec prolongations + tirs au but importé en plusieurs fichiers, export (`/export.zip`, CSV) relu contre le rapport.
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

- [x] **P1-1061 « EXCLUSION + PENALTY » COMPTÉ DEUX FAUTES PERSONNELLES** (passage 449, entrées 1/2 ; reste de P1-1050) Règle vérifiée dans le règlement
  World Aquatics (CR 2026, extrait BWPL) : art. 17.1 une faute personnelle par faute d'exclusion OU de penalty ; le penalty accordé avec une exclusion est la
  sanction du même acte (action violente 10.8.2 ; entrée irrégulière 11.1.6.2 « only one Personal Foul »). Avant : joueuse à 1 faute puis « Exclusion + penalty »
  importé (P1-743 / P1-744, sans note) = « 3 ⛔ », sortie de l'eau (temps de jeu, +/-) et exclusion définitive à tort. `events.brutality_second_row` généralisé :
  exclusion + penalty concédé de la même joueuse au même instant = une faute (chaque colonne garde sa ligne) ; deux lignes du même type jamais fusionnées.
  `tests/test_exclusion_penalty_one_personal_foul_p1_1061.py` (3 échouent sur main d'avant).
- [x] **P2-1062 SÉANCE DE TIRS AU BUT INCOMPLÈTE OU PROLONGÉE NON SIGNALÉE** (passage 449, entrées 1/2) Règlement WA (annexe 3 art. 1.4) : 5 tirs par équipe en
  alternance, arrêt dès qu'une équipe ne peut plus être égalée, puis mort subite par paire. `consistency.shootout_decided` + `_shootout_order_checks` : séance
  arrêtée avant un vainqueur acquis (« 3–2 après 4 tirs chacune ») ; tirs codés après le vainqueur acquis (seulement si les tirs sont codés en alternance) ;
  rien si seuls les buts sont codés (P1-258). 200 séances valides tirées au hasard : aucune alerte. Le test P1-55 « séance valide » utilisait 2 tirs chacune à
  2–1 (non terminée) : données remplacées par une séance complète, assertion inchangée. `tests/test_shootout_order_p2_1062.py`.
  LIMITE : une compétition de jeunes à 3 tireuses serait signalée « pas encore acquis » (message « à vérifier » qui cite le règlement).
- [x] **P1-1070 FEUILLES PAR ÉQUIPE DÉCOUPÉES (QUARTS, MI-TEMPS, ONGLETS) : SITUATIONS FAUSSES DANS LES DEUX SENS** (passage 450, entrée 2) Essai différentiel
  multi-fichiers (40 matchs × 11 découpages : recouvrement Q1-3 / Q2-4, tiers, CSV + Excel mélangés, onglets doublés, lettres A/B inversées déclarées, équipe × quart,
  équipe × mi-temps, classeur par équipe, onglets équipe × quart) comparé à la même feuille en un fichier par équipe. Deux défauts, même cause (`_mark_uncoded_situations`,
  P1-963) : (a) « Granville Q1.csv » … « Cherbourg Q4.csv » : la période du nom n'était pas lue (noms d'équipe absents de `_quarter_sheet_form`), un quart d'une équipe
  sans contre-attaque devenait « situation non codée » alors que ses autres quarts en codent ; (b) « Cherbourg MT1/MT2.csv » ou « Cherbourg.xlsx » (onglets Q1…Q4)
  d'une équipe qui ne code AUCUNE situation : ses tirs devenaient « jeu placé » grâce aux contre-attaques de Granville (même en-tête), au lieu de « non codée » (P1-345).
  Corrigé : la forme d'une feuille d'une seule équipe porte l'équipe. `tests/test_team_quarter_files_p1_1070.py` (échoue sur main d'avant). Sans défaut : recouvrements,
  tiers, mélange CSV / Excel, doublons, lettres inversées déclarées (`swapped_files`).

- [x] **P2-1071** (passage 450, entrée 2) « Q1.csv » … « Q4.csv » d'un même match dont l'en-tête change d'ordre ou de mots (« Quart » / « Période », « Bonnet » / « N° »,
  « Action » / « Événement ») : pas reconnus comme une feuille découpée, un quart sans contre-attaque devenait « situation non codée ». La forme compare maintenant les
  colonnes LUES, triées. Test dans `tests/test_team_quarter_files_p1_1070.py`. (« Temps » seul reste refusé : sens ambigu, P2-357, voulu.)

- [x] **P2-1072 « AJOUTER » UN QUART À UN CODAGE ENREGISTRÉ ≠ IMPORTER LES QUARTS ENSEMBLE** (passages 450–451, entrée 2) Quarts importés un par un (mode
  « Ajouter ») : un quart sans contre-attaque ni supériorité écrite, ajouté après (ou avant) un quart qui en code, rendait ses tirs « situation non codée » ;
  importés ensemble : « jeu placé » (P1-963). Corrigé par la piste du passage 450 : table nouvelle `MatchStatSheetForms` (create_all, révision du codage où
  elle a été écrite ; caduque dès que le codage change ailleurs) avec `{forme (+ #équipe) : situations écrites ?, complete}`. `merge_csv_files(prior_forms=,
  forms_out=)` → `_mark_uncoded_situations` : forme déjà codée = quart codé ; codage existant fait seulement de feuilles de formes désormais codées = ses tirs
  rouverts (et un « non codée » posé par l'import précédent est retiré). Sans forme enregistrée, ou fichier complet d'un autre staff : P1-345 inchangé.
  Sonde : 120 matchs × ordres au hasard (quarts, équipe × quart) + 80 en mi-temps : 0 écart. `tests/test_add_quarter_keeps_sheet_form_p2_1072.py` (route comprise).
- [x] **P2-1080 JOUEUSE SEULEMENT « PROVOQUEUSE » SANS NOM DE L'EFFECTIF** (passage 451, entrée 2) Essai différentiel actions + feuille de totaux par joueuse
  (17 colonnes, buts / tirs par situation, arrêts, buts encaissés…) + effectif importés ensemble vs actions seules : 200 matchs pour la comparaison
  feuille / codage (aucun faux écart ; toute erreur injectée vue ou refusée par contrôle interne), 30 par la route (mêmes statistiques). Seul défaut : la
  2e joueuse d'une exclusion / d'un penalty provoqués (équipe adverse) n'était pas nommée (`nom_joueur2` lu seulement pour tir / passe) ; corrigé dans
  `merge_csv_files` + `events.compute` ; `box_score._coded_keys_by_name` : receveuse d'une passe = même équipe. `tests/test_actions_box_roster_together_p2_1080.py`.
- [x] **P2-1081 NOMS PERDUS SELON L'ORDRE D'IMPORT** (passage 451, entrée 2) Effectif + feuille par joueuse ajoutés APRÈS les actions (« Ajouter »), ou
  importés AVANT elles : statistiques sans aucun nom (noms gardés pour la feuille seule), alors qu'importés ensemble chaque joueuse est nommée.
  Corrigé à la LECTURE (`_stats_source` → `_named_by_box` → `roster_sheet.name_coding_csv`) : le codage enregistré n'est pas modifié (une feuille seule ne
  touche pas au codage : P3-524, essai de réécriture retiré) ; un nom écrit dans le codage prime. Les 3 ordres donnent le même CSV joueuses (12 matchs).
- [x] **P1-1082 2E MI-TEMPS IMPORTÉE SEULE, QUARTS 1–2 : FONDUE DANS Q1 / Q2** (passage 451, entrée 2) « MT2.csv » dont les quarts recommencent à 1,
  ajouté à un codage de la 1re mi-temps (ou importé avant elle) : ses actions tombaient dans les quarts 1 et 2 (buts par période faux ; au mieux un
  « doublon à 5 s »). `bundle.join_halves` : une 2e mi-temps seule contenant le quart 1 (jamais possible) est renumérotée 3–4 comme dans une paire, dit ;
  quart 2 seul = ambigu, laissé. `tests/test_lone_second_half_quarters_p1_1082.py`.
- [x] **P1-1083 FEUILLE PAR JOUEUSE D'UNE SEULE PÉRIODE LUE COMME LE MATCH, SANS UN MOT** (passage 451, entrée 2) « Q1.csv » (ou « MT1.csv ») importé
  seul : totaux d'un quart lus comme ceux du match ; Q2…Q4 ajoutés ensuite refusés « valeurs différentes » sans dire quoi faire. Rien n'est deviné ni
  additionné (seul l'import des quatre ensemble additionne, P1-1001) : point à vérifier « lue comme les totaux du MATCH… importer ensemble toutes les
  feuilles en « Remplacer » ». `tests/test_lone_period_player_sheet_said_p1_1083.py`. PISTE : garder la période de la feuille enregistrée pour additionner
  les quarts ajoutés un par un (même idée que P2-1072).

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

- [x] **P1-1060 ESSAI DIFFÉRENTIEL CONTRES / INTERCEPTIONS / SPRINTS PAR PÉRIODE ET PROLONGATIONS** (passage 449, entrées 1/2) Générateur gardé en test
  (`tests/test_defense_sprint_overtime_differential_p1_1060.py`, 40 matchs × 5 formes ; 300 en sonde) : sprint à chaque période, interceptions (perte adverse codée
  ou non), tirs contrés codés tir + ligne / tir seul / ligne seule / mélangés par période, lignes dans le désordre, remplacements, 2 prolongations de 3, 4 ou 8 min
  (durée non réglée). Totaux d'équipe, buts par période (prolongations comprises), contres / interceptions / sprints / pertes par joueuse, temps de jeu, +/- :
  AUCUN écart. Contrôles de cohérence sur 1 000 matchs valides : AUCUNE fausse alerte (après correction du générateur : prolongations seulement après égalité).
  Rapport HTML vérifié à la main sur un match à 2 prolongations (comparatif, buts par période, « prolongations de 8 min » dans la méthode).

- [x] **P1-1050 BRUTALITÉ COMPTÉE COMME DEUX FAUTES PERSONNELLES** (passage 448, entrées 1/2) Essai différentiel des gardiennes et des exclusions définitives
  (`tests/test_goalkeeper_definitive_differential_p1_1050.py`, 60 matchs × 5 formes en test, 200 en sonde) : titulaires, changement de gardienne en début de période ou
  juste avant un penalty (même instant), penalties, exclusions, 3e faute (exclusion ou penalty), brutalités, remplaçante entrée 20 s / 4 min après ; formes : complet,
  sans positions, lignes mélangées, tir du penalty écrit avant la faute, « sortie » codée avec l'exclusion définitive. Arrêts d'équipe, par gardienne, par situation, par
  zone, relances, buts / tirs par joueuse, temps de jeu, +/- : AUCUN écart. SEUL défaut : une brutalité est lue en DEUX lignes (exclusion + penalty concédé notées
  « brutalité », P2-92) et comptait DEUX fautes personnelles : joueuse avec 1 faute puis une brutalité = « 3 ⛔ » et « exclue pour le reste du match (3e faute
  personnelle) ». Corrigé : `events.brutality_second_row` (même joueuse, même instant, note « brutalité ») utilisé par `definitive_foul`, `fouls_by_player_period` et
  `consistency.personal_fouls` ; l'exclusion et le penalty restent comptés chacun dans leur colonne. Le test échoue sur main d'avant.
  RESTE (non tranché, règle à confirmer) : « Exclusion + penalty » (P1-743, sans note) compte aussi deux fautes ; prolongations sans durée réglée = 8 min supposées (dit dans la méthode).
- [x] **P1-1051 « TEMPS MORT SUIVI D'UN TIR » COMPTAIT LE TIR D'UNE ATTAQUE SUIVANTE** (passage 448, entrées 1/2) Sans possessions codées (cas le plus
  courant), temps mort de A, perte de A, tir de B, puis tir de A 30 s après = « suivi d'un tir (but) ». Seule une possession adverse codée cassait la suite (P1-79).
  Corrigé (`events.after_timeouts`) : perte de l'équipe, interception ou tir adverse entre les deux = pas une suite (seule l'équipe en possession demande un temps
  mort : contrôle P1-278). `tests/test_timeout_follow_without_possessions_p1_1051.py`. Un test existant (`test_analytics_score_flow`, P2-34) plaçait un tir adverse
  entre le temps mort et le tir compté : tir adverse déplacé APRÈS ce tir (même intention : seul le 1er tir de l'équipe compte), assertions inchangées.


- [~] **P0-886 LE TRAVAIL FAIT SUR `main` N'ARRIVE PROBABLEMENT PAS À L'UTILISATRICE — décision humaine** (passage 431) D'après le document de projet Claude
  « 08_tracking_aquametric_README » (3/12/2026), le site utilisé est `aquametric-ultimate-guest.onrender.com`, construit depuis la branche
  **`feature/elite-performance-2026`**, et le logiciel du PC vient de `auto-calib-local` (puis `match-complet`, active le 21/12). P1-530 surveille un AUTRE service
  (`aquametric-polo-coach`). Mesuré le 21/12 : `main` a 1 724 commits absents de `feature/elite-performance-2026` (dernier commit 3/12), qui en a 497 absents de
  `main` ; 1 575 / 287 avec `match-complet`. **À décider par un humain** : (a) déployer `main` sur le site utilisé, après y avoir fusionné ce qui manque (PR
  #104/#105 : fiches joueuses), ou (b) dire à l'agent sur quelle branche travailler. L'agent ne change ni Render ni la branche déployée (règle).
  PISTE pour l'agent, sans déploiement : préparer sur une branche `agent/…` la fusion de `feature/elite-performance-2026` dans `main`, testée, SANS la pousser sur main.


- [x] **P0-857** (passage 428, entrée 3) LIEN YOUTUBE : PRESQUE AUCUN BUT REPÉRÉ. `priority_analysis_routes` remplaçait les 240 lectures du tableau
  demandées après la capture par **10** pour tout le match (réglage de latence d'avant « rapport d'abord », caché dans une enveloppe : invisible en
  lisant V16). Enveloppe retirée ; le rapport initial sort toujours tout de suite, ce travail passe par la file (P1-847), borné à 180 s. Relecture
  d'une capture sans images gardées : 96 au lieu de 4 / 8. Images synthétiques, moteur du site, 80 min en 4 vues x2 : 2 buts candidats sur 8 → 8 sur 8,
  19 s de calcul, 282 Mo (inchangé). `tests/test_long_capture_whole_match_p1_855.py`.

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
- [x] **P1-888 RÈGLES 2025-2026 ABSENTES DU RAPPORT** (passage 433, entrées 1/2/3) Le rapport appliquait à tous les matchs les règles d'avant juillet 2025 :
  exclusion 20 s, possession 30 s, terrain de 30 m par défaut pour les hommes. Textes vérifiés (World Aquatics 25/06/2025, WP 1.2 / 8.12 / 9.3 ; FFN 2025-2026,
  art. 1.2 / 4.1.1 / 9.3) : 18 s, 28 s (puis 18 s), 25 m pour tous. `analytics/rules.py::rules_for(date du match)` : avant le 1/7/2025 = anciennes règles ; date absente
  ou illisible = règles actuelles, et le rapport l'écrit (Définitions, `#reglesMatch`). Effets : buts « suivant une exclusion », occasions tronquées, contrôles de
  cohérence, libellés « Fins des 28 s », bassin (`match_pool`, donc suivi vidéo). Un suivi déjà calculé sur 30 m : le bandeau existant demande de le relancer.
  CHOIX : `ev.compute` / `generate_report` / `consistency.checks` SANS `rules` gardent les anciennes règles (compatibilité) → tout nouvel appel de l'application doit passer
  `rules=rules_for(match.match_date)`. `tests/test_rules_2025_p1_888.py`.
- [x] **P1-889** (passage 433, entrées 1/2) Attaque prolongée par une exclusion ou un penalty concédé adverse (possession remise à 18 s) : tir à plus de 35 s « non rattaché » et
  possession de plus de 40 s hors de la durée moyenne, alors que les deux sont réguliers. `advanced.possession_limit`. L'héritage de la situation (6c5) n'est PAS étendu : à ce
  moment le surnombre est fini. Rebond offensif : non codé comme tel, donc indécidable, rien n'est prolongé. `tests/test_possession_reset_p1_889.py`.
- [x] **P1-891 EXCLUSIONS SIMULTANÉES = SUPÉRIORITÉS INVENTÉES** (passage 434, entrées 1/2) Une joueuse de chaque équipe exclue au même instant : égalité
  numérique (World Aquatics, art. 10.9.1 et 10.9.3). Codées comme le message d'import le conseillait (une ligne par joueuse), elles donnaient une occasion de
  supériorité à CHAQUE équipe, une « infériorité défendue », un « but adverse ≤ 18 s » et 18 s de possession en plus. `advanced.simultaneous_exclusions` /
  `man_down_exclusions` : fautes toujours comptées, rien d'autre ; dit dans le rapport (`#exclusionsSimultanees`). Même période et même chrono exigés, une seule
  paire à 2 contre 1, brutalité (4 min) appariée à une brutalité seulement. `tests/test_simultaneous_exclusions_p1_891.py`.
- [x] **P1-892 EXCLUSION ARRÊTÉE À TORT PAR LA PAUSE** (passage 434, entrées 1/2) La durée d'exclusion est en temps de jeu effectif et continue à la période
  suivante (World Aquatics, art. 2.3.8.1 et 10.5.2.1) ; le moteur exigeait la même période : un but à 6 contre 5 juste après la pause comptait 2 occasions
  (« ≥ », % non mesuré), avec une fausse alerte « exclusions non codées ». `advanced.carried_exclusions` : exclusion comptée dans la période de l'attaque,
  SEULEMENT si le codage dit « superiorite » dans le délai, sans but ni autre exclusion entre les deux. `tests/test_exclusion_over_period_break_p1_892.py`.
- [x] **P1-893 « 28 s » ET « EXCLUSION 18 s » REFUSÉS À L'IMPORT** (passage 434, entrées 1/2) Tout le vocabulaire d'import ne connaissait que les anciennes durées :
  « 28s violation », « Dépassement des 28 s », « Exclusion 18 s » = « type inconnu » (pertes et exclusions rejetées), « Turnover - 28s » = raison perdue. Sur
  1 100 écritures comparées (30/20 contre 28/18), 335 étaient lues autrement, 0 maintenant. `app_bridge._season_2025_words` (en FIN de module) décline chaque
  mot connu : tout nouveau mot avec « 30 s » / « 20 s » est couvert tout seul. `tests/test_shot_clock_28_words_p1_893.py`.
- [x] **P1-894 VOCABULAIRE FRANÇAIS REFUSÉ À L'IMPORT** (passage 434, entrées 1/2) « Contre-faute » (cause de perte la plus courante), « balle coulée », « hors-jeu 2 m »,
  « attaque placée », « zone plus » (FFN : « un bon travail en zone plus (4/8) »), « homme en plus », « but en contre » = « type inconnu » ou « situation
  inconnue » : ligne ENTIÈRE rejetée, but compris, alors que l'anglais était lu. Lus en type, en issue et en situation. Mots à double sens (« tir en contre »,
  « faute personnelle », « but refusé », « zone » seul) toujours refusés, avec la raison. `tests/test_french_vocabulary_p1_894.py`.
- [x] **P1-895** (passage 434) « Point shot » (anglais : poste 3, face au but, le plus loin) était rangé dans la zone « pointe » (français : avant-centre à 2 m),
  l'opposé. Même confusion dans l'interface : zone « point » du tag rapide et de la carte des tirs affichée « Pointe » (au point le plus éloigné du but), et une
  joueuse de POINTE recevait les conseils d'une arrière (« tir lointain »). Zone « extérieur axe » / « Arrière (face au but) » maintenant ; tags « Pointe » déjà saisis
  à la main par ce menu : intention inconnue, non convertis ; un test qui attendait la mauvaise traduction (P2-656, une valeur) est corrigé, pas assoupli.
- [x] **P1-896 FEUILLES DE TOTAUX FRANÇAISES** (passage 434, entrées 1/2) « PD » d'une feuille française (passes décisives) était compté comme PENALTIES OBTENUS sans rien dire :
  non lu maintenant, avec la question, sauf sur une feuille World Aquatics (ED, EF, SV… présents) ou à côté d'une colonne « passes décisives ». En-têtes de club
  perdus et maintenant lus : « Buts zone plus », « Zone + (buts/tirs) », « Penalties marqués », « Buts 5m », « PDB », « P. déc. », « Expulsions », « Exclusions 20s /
  18s », « Excl. prov. », « Parades », « Engagements gagnés »… Les parties d'un total (« contre-fautes ») restent listées. `tests/test_french_box_headers_p1_896.py`.
- [x] **P1-897 JOURNAUX ESPAGNOLS / ITALIENS** (passage 435, entrées 1/2) « Lanzamiento » (mot du règlement espagnol pour « tir »), « Uomo in più » / « Hombre
  de más » (supériorité), « Falta en ataque », « Fallo semplice », « Expulsión a favor »… : ligne ENTIÈRE rejetée, but compris. Lus ; mots à double sens
  (« Fallo » : faute en italien, tir raté en espagnol ; « Espulsione subita ») refusés avec la raison. `app_bridge._romance_words_p1_897`.
- [x] **P1-898 FEUILLES DE TOTAUX ESPAGNOLES / ITALIENNES** (passage 435) La colonne « Gol » d'une feuille italienne n'était pas lue : TOUS les buts de la feuille
  perdus ; de même « Assist », « Palle rubate », « Robos », « Goles en superioridad », « Rigori segnati »… `tests/test_romance_vocabulary_p1_897.py`.
- [x] **P1-899 ÉCRITURES DE CLUB FRANÇAISES** (passage 435, entrées 1/2) Sonde de 150 cases réelles : « Buts », « But à égalité », « Penalty transformé », « Arrêt GB »,
  « Arrêt sur penalty », « PDB », « Hors-jeu », « Temps mort demandé », « Exclusion au centre »… = « type inconnu ». Lus. Chrono « 7 min », « :45 » ; période « T1 ».
  « PB », « PD », « 3e faute », « Exclusion adverse », « Attaque » : refusés avec la raison. `app_bridge._club_words_p1_899`.
- [x] **P1-900 COLONNE ÉQUIPE « NOUS / ADVERSAIRE »** (passage 435, entrées 1/2) L'écriture la plus naturelle d'un club faisait refuser TOUT le fichier. Équipe A = équipe
  du compte, donc « Nous » = A, « Eux / Adversaire / Adv » = B. Nom plus long que celui saisi (« Granville WP » pour « Granville ») lu si le reste est
  générique (jamais « Granville 2 »). Bonnet « N5 » / « B5 » = 5 (avant : deux joueuses, buts éclatés). `tests/test_club_writings_p1_899.py`.
- [x] **P1-901 EN-TÊTES FRANÇAIS DU JOURNAL D'ACTIONS** (passage 435, entrées 1/2) « Type d'action », « Actions », « N° période », « Chronomètre » : fichier ENTIER
  refusé ; « Issue du tir » : tous les tirs rejetés ; « Bonnet n° » : joueuses perdues ; « Type d'attaque » : supériorités comptées en jeu placé. Ponctuation
  retirée si la forme simple est connue (`_canon_header`), mots vagues (« Libellé », « Conclusion ») en dernier recours (`WEAK_HEADERS`). Apostrophe
  typographique « ’ » (Word, téléphone) = « ' » partout. « Temps », « Tps », « Temps de jeu » toujours demandés. `tests/test_french_headers_p1_901.py`.
- [x] **P1-902 EN-TÊTES DES FEUILLES DE TOTAUX** (passage 435, entrées 1/2) « Nb buts », « Nombre de buts », « Total buts » non lus (feuille sans buts ni tirs) ; « N° de
  bonnet » non lu : la joueuse devenait son nom, jamais rapprochée du codage ; « Nous / Adversaire » refusé. La colonne exacte prime, rien « en double ».
  `box_score._header_variant`, `tests/test_club_totals_headers_p1_902.py`.
- [x] **P1-903 MISES EN PAGE DES FEUILLES DE TOTAUX** (passage 435, entrées 1/2) En-tête sur deux lignes (« Buts » fusionné au-dessus de « 6c6 / 6c5 ») : le rapport
  affichait la SEULE première sous-colonne comme total des buts (chiffre faux) ; maintenant « Buts 6c6 » non lue, « Buts 6c5 » = supériorité. Une colonne par
  joueuse (« Bonnet ; 1 ; 5 ; 7 ») : lue. « Buts Q1 … Q4 » sans total : additionnés si les 4 y sont. `box_score._relayout`, `tests/test_totals_layouts_p1_903.py`.
- [x] **P1-904 UNE COLONNE PAR ÉQUIPE** (passage 435, entrées 1/2) Feuille de marque officielle (« Temps ; Blancs ; Bleus ; Action », bonnet sous son équipe) et tableau de
  club (« Nous ; Adversaire », « But 5 » dans la colonne) : fichier entier refusé. Lus (`app_bridge._two_team_columns`) ; blancs / bleus seulement avec la couleur de
  bonnet déclarée ; deux bonnets pour une action = ligne refusée ; colonnes de score courant jamais prises pour des bonnets. `tests/test_two_team_columns_p1_904.py`.
- [x] **P0-922 UN SEUL QUART PRIS POUR LE MATCH** (passage 437, entrées 1/2) Tableau PAR ÉQUIPE avec « Granville » et « Cherbourg » au-dessus de Q1…Q4 : le 1er quart
  devenait le match entier, sans un mot ; une ligne par équipe et par quart : buts additionnés, mais tirs, exclusions… du DERNIER quart. `analytics/team_periods.py` :
  somme P1–P4 et score par quart (en-têtes sur 1 ou 2 lignes, lignes, petits tableaux empilés). Case de buts vide ou quart absent : non lu.
  `tests/test_team_totals_by_quarter_p0_922.py`.
- [x] **P1-923** « Quart ; Granville ; Cherbourg » puis une ligne par quart : refusé. Score cumulé ou par quart : décidé par le total ou par un score qui baisse,
  sinon non lu. Ligne « TAB » : jamais dans le score.
- [x] **P1-924** Bonnet écrit sur la seule ligne du 1er quart (cases fusionnées enregistrées en CSV) : feuille refusée. Lu si le quart avance.
- [x] **P1-925 UN FICHIER (OU UNE FEUILLE) PAR JOUEUSE** « 5 Ana.csv » : totaux refusés, journal importé avec tous les buts « sans joueuse ».
  `analytics/player_file.py` : bonnet lu seulement en tête du nom et suivi d'un nom, ou annoncé (« n°5 »). `tests/test_player_files_p1_925.py`.
- [x] **P0-926 JOURNAL D'ACTIONS SANS AUCUN TEMPS : REFUSÉ, BUTS COMPRIS** (passage 437, entrées 1/2) La feuille la plus simple tenue au bord du bassin (« Quart ; Équipe ; Bonnet ;
  Action »). `analytics/untimed_journal.py` : actions COMPTÉES (feuille par joueuse + tableau d'équipes + score par quart), jamais datées, dit dans le
  rapport. « Tir arrêté » puis « Arrêt » sur deux lignes voisines = un seul tir ; non voisines : dit, à vérifier. Buts sans joueuse gardés dans le score
  (`team_sheet.complete_goals`, aussi dans les listes et le cumul de saison). `tests/test_untimed_journal_p0_926.py`.
- [x] **P1-927 EXPORTS JSON / XML RANGÉS** (passage 437, entrées 1/2) équipes > joueuses, quarts > actions, une clé par équipe, score par quart, JSON ligne à ligne, XML sans
  `<instance>` : tous refusés. `analytics/structured.py`, appelé SEULEMENT si la lecture habituelle ne garde aucune action. `tests/test_structured_exports_p1_927.py`.
- [x] **P1-928 à P1-931** Liste de buts (« Buteuse » sans colonne action) ; « Q1 7:30 » dans une seule case ; journal sans temps à côté d'une feuille de totaux ; grille à
  croix et colonne par équipe sans temps ; colonne « Nombre » (« But ; 3 »). `tests/test_simple_lists_p1_928.py`.
- [x] **P0-932 PLUSIEURS MATCHS DANS UN FICHIER : ADDITIONNÉS EN UN SEUL** (passage 437, entrées 1/2) Journal avec colonne « Adversaire » / « Date » / « Match » : toutes les actions
  réunies sans un mot ; feuille de SAISON (« Matchs ; 10 ; Buts ; 23 ») prise pour un match. Refusés avec la raison. `journal_layout.several_matches`.
- [x] **P1-933** Totaux par joueuse et par MI-TEMPS : seule la 1re était gardée. Somme des deux (case vide dans l'une : statistique vide). `box_score._sum_halves`.
- [x] **P1-934** Feuille de totaux de plusieurs matchs (« Adversaire » : Cherbourg, Lille) : seul le 1er était gardé. Refusée avec la raison.
- [x] **P2-935 COLONNE « NOMBRE » DANS UN JOURNAL DATÉ** (passage 438, entrées 1/2) « Perte ; 2 » : comptée une fois, et « 2 » lu comme un nom de joueuse. Deux actions,
  dit dans les points à vérifier ; une suite 1, 2, 3… est un numéro de ligne. `journal_layout.counted`. Tests du passage : `tests/test_notes_and_match_time_p1_938.py`.
- [x] **P2-936 NOTES DE TÉLÉPHONE** « Q1 7:30 Granville 5 But », « 5 Ana : 3 buts, 5 tirs » : fichier refusé. `analytics/free_text.py` (appelé par `flatten_unread`, .txt / .csv / .tsv) :
  journal ou totaux ; une ligne de journal non comprise est refusée et listée à son numéro ; un total dont une ligne n'est pas comprise : rien n'est lu.
  Messages WhatsApp recopiés, « (passe de 7) », tableau aligné avec des espaces : lus ; « Score final 4-2 » au milieu de totaux : listé, non lu.
  RESTE : « 5 Ana : 3/5 », « 1-0 Granville 5 » (but sans le mot), « Buts : Ana 3, Léa 2 ».
- [x] **P2-937 TOTAUX D'ÉQUIPES PAR MI-TEMPS** : somme des deux, score par quart dit inconnu ; « 3-2 puis 5-4 » sans total (cumulé ou non ?) : non lu. `team_periods._halves_as_quarters`.
- [x] **P1-938 / P1-942 ACTION ANNULÉE COMPTÉE** (passage 438, entrées 1/2) « But » avec la note « annulé » / « refusé », ou une colonne « Statut : Annulé », « Validé : non »,
  « Annulé : x » : le but comptait, sans un mot (ou colonne « non lue »). Ligne refusée et listée. Une colonne « Validé » entière à « non » n'écarte rien.
- [x] **P1-939 TEMPS ÉCOULÉ DEPUIS LE DÉBUT DU MATCH** (« 17:00 » = 3e quart) : toutes les actions après le 1er quart refusées. Ramené à chaque quart si toutes les lignes
  concordent avec leur quart ; sans colonne quart, seulement si le temps ne baisse jamais et atteint le 4e quart, et c'est dit. `journal_layout.match_elapsed`.
- [x] **P1-940 / P1-941 « MINUTE » ENTIÈRE, OU TEMPS VIDÉO SEUL (export Sportscode / Nacsport compris)** : fichier refusé, buts compris. Actions COMPTÉES comme un journal sans temps
  (P0-926), jamais datées, avec la marche à suivre ; si le tableau a été lu dans la vidéo, elles restent datées comme avant. `untimed_journal.read(loose=…)`.
- [x] **P1-943** « Coach Paul ; 0 ; 0 » dans une feuille de totaux : comptée comme une joueuse. Ignorée si elle ne porte aucune statistique.
- [x] **P0-944 UN MATCH EN DEUX MI-TEMPS OU QUATRE QUARTS, UN FICHIER (OU ONGLET) CHACUN** (passage 438, entrée 2) « MT1 » + « MT2 » : feuilles par joueuse = 1re mi-temps prise
  pour le match ; tableaux d'équipes refusés ; journaux dont la 2e mi-temps recompte ses quarts à 1 : buts jetés comme doublons. « Q1.csv » … « Q4.csv » de tableaux d'équipes
  au même score : un quart pris pour le match, sans un mot. Additionnés ; quart manquant : refusé. Feuilles PAR JOUEUSE nommées Q1.csv … Q4.csv : règle P2-516
  gardée (période à déclarer au formulaire, la page la demande ; onglets de classeur : lue dans le nom). `analytics/bundle.py`,
  `box_score.sum_halves`, `tests/test_match_in_several_sheets_p0_944.py`.
- [x] **P0-945 CLASSEUR « JOUEUSES » + « BILAN » OU « INFOS » : REFUSÉ EN ENTIER** (passage 438, entrée 1) dès qu'aucun onglet ne portait d'actions datées. Chaque onglet lisible
  est lu à sa façon, les autres sont nommés. Notes tapées dans une seule colonne Excel : lues (P2-936). `bundle.unpack`.
- [x] **P1-947** Deux fichiers sans temps notant les mêmes actions : comptées deux fois sans un mot. Dit (rien n'est retiré).
- [x] **P2-948** Feuilles par joueuse de DEUX matchs (fichiers ou onglets) : seule la 1re était gardée, l'autre listée ligne à ligne. Refusées avec la raison dès 4 joueuses
  contradictoires et la moitié des lignes ; une simple faute de saisie, ou des noms de quart (P2-516), restent listés comme avant.
- [x] **P2-949** Journal avec « Mi-temps » au lieu du quart : le refus dit maintenant pourquoi et quoi faire (la mi-temps ne donne pas le quart).
- [x] **P2-950** Score courant en deux colonnes (« Score A ; Score B ») : contrôlé contre les buts codés (un but manquant est signalé). `journal_layout.score_pair`.
- [x] **P2-951** Colonne « Couleur » (« Blanc / Bleu ») sans colonne équipe : lue comme l'équipe, avec la couleur de bonnet déclarée.
- [x] **P1-952 EFFECTIF (BONNET + NOM) IGNORÉ** (passage 439, entrées 1/2) Onglet « Effectif », « Granville » (bonnet, nom) ou fichier « effectif.csv » à côté des
  statistiques : « feuille ignorée », rapport limité à « #5 ». Les noms nomment les joueuses déjà présentes, relient un journal tenu par noms à ses bonnets, et n'ajoutent
  personne ; équipe non dite ou bonnet porté par deux noms : non utilisé, dit. Effectif seul : refus expliqué. `analytics/roster_sheet.py`, `merge_csv_files(known_names=…)`.
- [x] **P0-953 UN ONGLET PAR ÉQUIPE ET PAR QUART (« Granville Q1 »… ), OU PAR MI-TEMPS : REFUSÉ** (passage 439, entrées 1/2) alors que le nom dit tout. Additionnés si chaque équipe a
  ses quatre quarts (ou ses deux mi-temps). Fichiers « Granville_Q1.csv » : règle P2-516 gardée, la page demande la période (elle demandait l'équipe).
- [x] **P1-954 FORMULES EXCEL SANS RÉSULTAT ENREGISTRÉ** (passage 439) lues comme vides sans un mot : le nombre et les cases sont dits. `xlsx_import.formulas_without_value`.
- [x] **P0-956 BUT DÉCRIT EN TOUTES LETTRES PERDU** (passage 439, entrées 1/2) « But 6m », « But poste 2 », « But pivot », « But lucarne », « Tir 6m arrêté » : « type inconnu », donc but
  absent du score. Lus si TOUS les mots sont connus (situation, zone, sinon note) ; sinon refus qui dit que le but n'est pas compté. `analytics/shot_words.py`.
- [x] **P0-958 BLOC « GARDIENNES » LU AVEC LES COLONNES DES JOUEUSES DE CHAMP** (passage 439, entrées 1/2) Feuille par joueuse dont un bloc suivant a d'autres colonnes (« Arrêts ;
  Buts encaissés », ou « Tirs ; Buts » dans l'autre ordre) : les arrêts devenaient des BUTS et les buts encaissés des TIRS, sans un mot (existait depuis le début). Chaque
  en-tête de bloc est relu ; gardienne présente dans deux blocs : colonnes réunies. `box_score._next_block`.
- [x] **P1-955** Onglet ou fichier d'UNE joueuse avec « Q1 ; Q2 ; Q3 ; Q4 ; Total » : refusé. Lu ; total différent de la somme des quatre quarts : non lu. `player_file.as_box`.
- [x] **P1-959** Un onglet ou un fichier par action (« Buts », « Exclusions ») SANS temps : refusé alors que le même avec chrono était lu. `untimed_journal._clocked`.
- [x] **P1-960** Deux journaux côte à côte, un par équipe : refusés. `journal_layout.side_by_side` (les deux titres doivent nommer les deux équipes).
- [x] **P1-961** Deux tableaux sans titre l'un sous l'autre et une seule équipe déclarée : toutes les joueuses à cette équipe, sans un mot. Dit.
- [x] **P2-962** « Buts Q1 »… additionnées dans « Buts » n'étaient pas moins listées « colonnes non lues ». Corrigé.
- [x] **P1-963 LE MÊME MATCH DONNAIT D'AUTRES CHIFFRES EN QUATRE FICHIERS QU'EN UN SEUL** (passage 439, entrée 2) « Q1.csv » … « Q4.csv », situation écrite dans l'action (« But
  CA ») : un quart sans contre-attaque rendait tous ses tirs « situation non codée ». Feuilles d'un quart ou d'une mi-temps aux mêmes colonnes = une feuille découpée. Trouvé par
  un essai différentiel (match tiré au hasard, toutes les mises en page, comptage indépendant), gardé : `tests/test_same_match_same_numbers_p1_963.py`. Un fichier par
  ÉQUIPE sans aucune situation reste « non codé » (P1-345), dit.
- [x] **P1-964** Colonne « Provoquée par » / « Drawn by » (adversaire qui a obtenu l'exclusion, le penalty, la faute) : non lue. Comptée en exclusion ou penalty obtenu.
- [x] **P0-918 JOUEUSES DE L'ADVERSAIRE DONNÉES À NOTRE ÉQUIPE** (passage 436, entrées 1/2) Feuille en deux blocs, 2e titre écrit « Équipe : Cherbourg (bleus) » ou « Statistiques de
  Cherbourg » : titre non reconnu, donc ses joueuses et ses buts allaient à la PREMIÈRE équipe, sans un mot. Ces titres sont lus ; un titre vraiment inconnu fait refuser son bloc avec
  la raison. `box_score._title_words_team`. Tests P0-918 à P1-921 : `tests/test_teams_and_files_p0_918.py`.
- [x] **P1-919** Un fichier par équipe et par quart (« Granville Q1.csv », « Q2_Cherbourg.csv ») : refusé. Lu si le nom ne contient QUE le nom exact d'une équipe, une période, une date et
  des mots neutres. « match_q2 » et « Granville 2 » restent refusés (P2-51).
- [x] **P1-920** Un fichier par action (« buts.csv », « exclusions.csv ») sans colonne action : lu. « tirs.csv » non (issue inconnue).
- [x] **P1-921 DEUX PERSONNES CODENT LE MÊME MATCH** (passage 436, entrée 2) 7:30 dans un fichier, 7:28 dans l'autre : but compté deux fois sans un mot (seul l'instant exact était comparé).
  Écart de 5 s au plus, même équipe / action / joueuse, deux fichiers : dit, avec le nombre de buts peut-être en trop ; rien n'est retiré.
- [x] **P0-914 « TOTAL GRANVILLE » COMPTÉ COMME UNE JOUEUSE** (passage 436, entrées 1/2) Seul « Total » exact était reconnu : « Total Granville », « Total équipe »,
  « TOTAL : », « Somme », « Granville » en bas de feuille = une joueuse de plus, donc buts et tirs de l'équipe comptés DEUX fois, sans un mot ; « % ; 50 » = une joueuse à
  50 buts ; « Titulaires », « Remplaçantes », « Entraîneur : … » = joueuses vides. `box_score._summary_row` : jamais une ligne qui porte un numéro de bonnet ; total
  gardé comme contrôle. Une feuille déjà importée avec cette fausse joueuse est réparée à la relecture. `tests/test_summary_rows_p0_914.py`.
- [x] **P0-906 TOTAUX PAR JOUEUSE ET PAR PÉRIODE DANS UNE SEULE FEUILLE** (passage 436, entrées 1/2) Blocs « Quart 1 », « Quart 2 »… : SEUL le 1er quart était lu, comme le
  match entier (avec trois joueuses « Quart 2 »…) ; colonne « Période » : fichier refusé. `box_score._split_by_period` + règles de `sum_periods` (P1–P4 exigées). CHOIX : dans
  UNE même feuille, une joueuse absente d'un bloc y compte 0, et c'est écrit nom par nom (pour des FICHIERS séparés, l'option à cocher reste nécessaire).
- [x] **P1-907** Tableau croisé actions × joueuses (« Granville ; 5 - Ana ; 7 - Zoé »), et tirs détaillés par résultat sans colonne « Tirs » (somme dite, seulement si buts,
  arrêtés ET manqués y sont). « ; 1 ; 2 ; 3 ; 4 » reste refusé : bonnets ou périodes ?
- [x] **P1-908** Cases tenues à la main : bâtons « III » / « ||| » (« ||| » était effacé SANS le dire), « 3 (dont 1 pen.) », « 3 buts ». « 3 (1) », « IV », « x » restent refusés.
- [x] **P1-909** « Tirs (buts/total) », « 3/6 (50 %) », sigles à points. « P.D. » était compté comme penalties obtenus (le défaut de P1-896, avec des points). Colonnes « Zone + »,
  « Penalty » seules : toujours non lues, mais le rapport dit comment les écrire. P1-906 à P1-909 : `tests/test_totals_by_period_p0_906.py`.
- [x] **P0-910 JOURNAL AVEC DES LIGNES « QUART 1 », « QUART 2 »** (passage 436, entrées 1/2) sans colonne période : fichier entier refusé. `analytics/journal_layout.py`.
- [x] **P0-911 CASES FUSIONNÉES** (passage 436, entrées 1/2) « 1 » ou « Granville » fusionné sur 20 lignes : seule la 1re action était gardée. Fusions lues dans .xlsx / .ods / .xls /
  XML 2003 / page web (où un « rowspan » DÉCALAIT toute la ligne), jamais pour une statistique. En CSV (fusion perdue) : période reprise seulement si chacune est écrite une
  seule fois, dans l'ordre, et que le chrono ne repart jamais ; sinon refus comme avant.
- [x] **P1-912** Grille à une colonne par action (croix ou bonnet dans la case). Deux croix = ligne refusée, sauf « Tir » + « But ».
- [x] **P1-913** « But (passe 7) » : BUT rejeté. « 5 (7) » ou « 7->5 » dans la case bonnet : joueuse « 5 (7) » inventée ; but gardé, joueuse non attribuée, dit en note. Au passage : les
  numéros de ligne des refus étaient décalés dès qu'un CSV avait une ligne vide. P0-910 à P1-913 : `tests/test_journal_layouts_p0_910.py`.
- [x] **P1-915** Abréviations de l'application elle-même non relues (« Excl. com. », « Pen. concédés », « Buts c-a. ») ; « 6c5 tirs » ; « Buts par quart-temps » en titre ; arrêts « 8/15 ».
- [x] **P1-916** « Équipe », « Banc », « Coach » dans la case bonnet d'une action : plus une joueuse.
- [x] **P1-917 TABLEAUX PAR ÉQUIPE TENUS À LA MAIN** (passage 436, entrées 1/2) Titre au-dessus, « Nous ; Adversaire », indicateur au milieu, « Tirs (buts/total) ; 9/25 » : refusés.
  « Zone + ; 4/8 » disparaissait sans un mot : dit non lu (tirs ou occasions ?). `analytics/team_layout.py`, `tests/test_team_sheet_layouts_p1_917.py`.
- [x] **P0-905 FEUILLE DE TOTAUX EXCEL AVEC UN TITRE : REFUSÉE** (passage 435, entrées 1/2) « Granville - Cherbourg, 20/12 » en 1re ligne, puis l'en-tête : le titre
  (une case) était pris pour l'en-tête et TOUTES les colonnes sauf la première disparaissaient (.xlsx, .xls, .ods, HTML) ; le même tableau en CSV était lu.
  `xlsx_import._header_row` reconnaît les feuilles de totaux et les journaux sans période, et aucune colonne n'est plus jamais retirée. Aussi en CSV : titre
  au-dessus d'un journal « QT1.csv » sans colonne période ; feuille unique nommée « QT1 » = période 1. `tests/test_excel_title_row_p0_905.py`.
- [x] **P3-890** (passage 434) Bonnets de gardienne depuis 2025 (rouge de 2 à 14 pour une remplaçante, 15 = 3e gardienne en tournoi) : les deux messages le disent ;
  aucun chiffre changé. Règles 2026-2027 relues (World Aquatics 18/02/2026, FFN 26-27) : durées et terrain INCHANGÉS ; le rapport d'un match de 2026-2027 disait
  « règles 2025-2026 », il dit « en vigueur depuis juillet 2025 ».
- [x] **P1-884** (passage 431, entrée 3 surtout) Fenêtre d'un but quand les images sont trop espacées pour écarter un ralenti (4 vues ×2 : une image toutes les 6 s) :
  le doute est maintenant ÉCRIT (« regarder les 25 secondes qui la précèdent »), la fenêtre n'est pas changée. `scoreboard_refine.replay_doubts` : rien n'est
  dit si le chrono prouve le direct. Simulation 224 buts : avec chrono 1 doute = la seule fenêtre fausse ; sans chrono presque tous les buts (indécidable).
- [x] **P3-885** (passage 431, CI) `test_youtube_player_stall_p1_296` a encore échoué sur main (f0a0719 : 3 pauses au lieu d'1), 4e fois. Non reproduit en 1 300 exécutions (Node
  24.24.0 de la CI et 22, plusieurs options). Tout y est simulé sauf la compilation à la volée de Node : harnais lancé avec `--jitless`, assertions
  inchangées. HYPOTHÈSE : si l'échec revient, la cause est ailleurs.
- [x] **P1-880** (passage 431, entrées 1/2/3) ÉCRANS DE PAUSE / FIN / RALENTI MAL LUS PAR RAPIDOCR (moteur du site) : mots collés et « O » lu zéro (« END 0FQ411-5 »,
  « FINAL11-5 », « FINAL R0UEN 11 - 5 NICE », « REPLAYR0UEN3-2… »). Pause ou ralenti pris pour du jeu, ou score de l'écran perdu : le but de la
  dernière minute disparaissait. `scoreboard_ocr._unglue_status`, lectures réelles de 25 écrans. « FIN » seul (Finlande), « FINAL 4 » et « Q13-20 » (chrono
  possible) jamais transformés. `tests/test_glued_status_screens_p1_880.py`.
- [x] **P1-881** (passage 431, entrées 1/2/3, suite de P0-871) Cas restants du ralenti après un but, 30 matchs simulés par cas : but à la sirène dont le ralenti déborde
  sur la pause ou la fin (c'est souvent le but DÉCISIF : 98 → 100 %), tableau sans chrono (89 → 100 %), ralenti plein écran sans tableau (fenêtre
  de 30–40 s → 4 s). Vraie vidéo encodée 720p de 45 min + RapidOCR, 16 buts : 4 (passage 429) → 16 sur 16, fenêtres de 4 s au plus, 27 s de calcul.
  `tests/test_replay_edge_cases_p1_881.py` (avec P1-882 / P1-883).
- [x] **P1-882** (passage 431, entrée 3, capture ×2 lue depuis la vidéo) Score calculé en secondes de CAPTURE : chrono deux fois trop rapide (ralentis reconnus à tort),
  textes des buts dans la mauvaise unité. `rapid_match_analysis` : tout passe en secondes de match avant l'affinage.
- [x] **P1-883** (passage 431, entrée 3, repli quand trop peu d'images sont gardées, capture en 4 vues) Une lecture du tableau toutes les ~3 min, aucune relecture autour des
  buts. 96 lectures régulières puis le même affinage qu'un fichier, borné à 60 s ; premier rapport rapide (8 lectures) inchangé.
- [x] **P0-871** (passage 430, entrées 1/2/3) LE CHRONO S'ARRÊTE AU BUT : UN BUT SUR DEUX AVAIT UNE FENÊTRE PLACÉE APRÈS LE RALENTI. P0-870 reconnaît un ralenti sans
  mention au saut du chrono, mais en water-polo le chrono est arrêté du but à l'engagement : la fin du ralenti rejoint le chrono du but sans saut
  visible (les vidéos d'essai précédentes laissaient le chrono courir). Rien dans les lectures faites ne le distingue : il faut LIRE avant.
  `scoreboard_refine.hidden_replay_checks` : pour chaque but, relecture 20 s plus tôt (chrono qui suit la vidéo = direct prouvé, fini), sinon de 5 en 5 s
  jusqu'à 30 s ; image mal lue = une seconde juste à côté. Même recherche dans les images gardées d'une capture YouTube. Suite d'un ralenti reconnu =
  ralenti (`_continues_replay`). Partie d'avant un ralenti étiqueté « REPLAY » relue (P1-559 l'abandonnait). 15 matchs tirés au sort de ~60 min, 328 buts :
  fenêtres contenant le but, fichier 51 % → 99,7 % (sans chrono 42 → 99 %, chiffres mal lus 5 % : 53 → 99 %), capture YouTube 77 → 99 %
  (sans chrono 62 → 95 %). Vraie vidéo encodée 720p de 30 min + RapidOCR, 14 buts : 8 → 14 sur 14, +35 s de calcul. Budget : 7 lectures par but au plus, 150 au total.
  `tests/test_hidden_replay_stopped_clock_p0_871.py` (10). RESTE : images SYNTHÉTIQUES, à confirmer sur une vraie diffusion.
- [x] **P1-874** (passage 430, entrées 1/2/3) LA PAUSE ÉTAIT COMPTÉE DANS LA PÉRIODE : tableau figé sur « Q2 8:00 » avant l'engagement ou « Q1 0:00 » après la
  sirène = 2 à 3 minutes de trop dans les bornes affichées, chrono réparti faux pour les actions sans lecture du tableau, pause envoyée au moteur vidéo payant.
  `autonomous_engine._play_bounds` (jamais si le score change à 0:00 : but à la sirène, tirs au but) ; `scoreboard_refine._kick_off_gaps` relit autour de
  l'engagement, et un écran « END OF Q1 » borne le début de la période suivante. 80 périodes simulées : débuts faux de plus de 15 s 40 → 0 (tableau sur la
  période suivante), 10 → 0 (écran de pause), fins fausses de plus de 60 s 60 → 0. Budget des périodes 18 → 30 lectures. RESTE : tableau SANS chrono, ou
  masqué pendant la pause (début jusqu'à ~40 s trop tard). `tests/test_period_bounds_without_break_p1_874.py` (9).
- [x] **P1-875** (passage 430, entrées 1/2) « RELANCER » REMPLAÇAIT LA BONNE ANALYSE PAR UNE MAUVAISE : les boutons de `/matches/{id}/autonomy` et de
  `/match-analysis/{id}` faisaient une lecture à part (48 images, sans relecture, dans la requête) qui devenait la dernière analyse, donc celle du rapport. Ils lancent
  maintenant l'analyse complète en file d'attente (`start_real_analysis`), une seule à la fois. `tests/test_rerun_uses_full_analysis_p1_875.py` (3).
- [x] **P1-872** (passage 430, entrées 1/2/3) Un seul chrono lu trop bas (« 1:08, 0:00, 1:08 ») faisait passer tout le jeu suivant pour un ralenti
  pendant 45 s. `_forget_impossible_low_clocks` : descente plus rapide que la vidéo, démentie par la lecture suivante = chrono oublié, score gardé.
- [x] **P1-873** (passage 430, entrées 1/2/3) Score trop haut lu plusieurs fois mais SÉPARÉ par des lectures justes (« 5, 6, 5, 5, 6, 6, 5… ») : P0-867 ne le voyait
  pas, tous les buts étaient perdus jusqu'à ce que le vrai score rattrape l'erreur (3 buts sur 9 min dans un essai). `_drop_scattered_highs` : suite croissante
  qui contredit le moins de lectures ; seules les lectures au-dessus d'elle, démenties au moins 4 fois, 2 fois plus que lues, pendant 60 s, sont écartées.
- [x] **P0-870** (passage 429, entrées 1/2/3) LE CLIP PROPOSÉ POUR UN BUT MONTRAIT LA FIN DU RALENTI, PAS LE BUT : un ralenti sans mention « REPLAY » garde
  l'ancien score et un chrono plus bas que la dernière lecture (espacées de ~20 s) : jamais reconnu, la relecture serrée resserrait la fenêtre APRÈS lui
  (but à 230 s, fenêtre 246–249 s). `autonomous_engine._mark_out_of_time_replays` : le chrono saute plus vite que la vidéo au retour au direct, et la
  lecture d'avant s'accorde avec celle d'après = ralenti (sinon morceau absent, P1-568 inchangé). `scoreboard_refine` et la relecture des images d'une
  capture cherchent ensuite AVANT le ralenti. Vidéo synthétique 720p de 30 min en 3 fichiers, RapidOCR, 22 buts, ralenti après chacun, tableau masqué 90 s :
  fenêtres contenant le but 7 → 16 sur les 17 buts lisibles, même durée de calcul (~175 s, 2 cœurs) ; les 5 autres (1 avant la vidéo, 4 tableau masqué) sont listés
  avec leur intervalle (P1-866). `tests/test_goal_window_not_after_replay_p0_870.py` (16).
  RESTE : but en fin de période suivi d'un ralenti pendant la pause (chrono arrêté) ; ralenti étiqueté « REPLAY » : l'écart reste abandonné (P1-559).
- [x] **P1-869** (passage 429, entrées 1/2/3) Période mal lue plusieurs fois DE SUITE (P1-811 ne traitait qu'une lecture isolée) : « Q1 → Q3 »,
  « Q3 → Q1 », période 3 commencée à 195 s, « période Q2 absente de la vidéo ». `without_period_spikes` : suite de 60 s au plus, contredite des deux côtés
  par au moins 2 fois plus de lectures (au début / à la fin de la vidéo : seulement un retour en arrière). `tests/test_false_period_run_p1_869.py` (8).
- [x] **P0-867** (passage 429, entrées 1/2/3) UNE ERREUR DE LECTURE DE QUELQUES SECONDES FAISAIT PERDRE TOUS LES BUTS SUIVANTS : « 3 » lu « 8 » trois
  fois de suite (fréquent : la relecture serrée relit la même image toutes les 4 s) devenait la référence ; toutes les vraies lectures, plus basses,
  étaient écartées jusqu'à la fin de la vidéo. À +1, un faux but était compté. `autonomous_engine._drop_disproved_highs` : montée démentie ensuite au
  moins 2 fois plus souvent qu'elle n'a été lue, au moins 4 fois et 60 s = écartée. 400 matchs tirés au sort, 3 parasites de 5 à 120 s
  chacun : buts repérés 76 % → 98 %, faux buts 101 → 64 sur 6 723 (lectures simulées, pas de vraies images). Sans parasite : inchangé.
  Limite : erreur aussi longue que ce qui la dément (vidéo courte, fin de match) = indécidable, comportement d'avant.
- [x] **P1-868** (passage 429, entrées 1/2/3) Ralenti montrant l'ancien score, tableau SANS chrono lisible : le même but proposé deux fois, la seconde fenêtre
  étant après le ralenti. `_mark_old_score_replays` (4-2, 3-2, 4-2 en 45 s au plus = ralenti ; chrono qui continue de descendre = erreur de lecture).
  Même simulation avec un ralenti après chaque but : buts mal placés 3 796 → 2 638 sur 6 902 ; RESTE ceux dont le ralenti précède la première
  lecture du nouveau score (rien ne le prouve sans chrono). `tests/test_false_high_score_p0_867.py`.
- [x] **P1-865** (passage 429, entrée 3, plusieurs liens YouTube) BUT À LA JONCTION DE DEUX VIDÉOS PERDU SANS TRACE : chaque partie est analysée
  seule, une vidéo finie à 3–2 et la suivante commencée à 4–2 ne donnaient aucun candidat. Avec une vidéo par période, aucun changement de période
  ni but à la sirène n'était signalé. `services/youtube_parts.junction_candidates` : les mêmes règles que pour une vidéo unique, appliquées aux
  lectures des deux parties qui se suivent ; seuls les candidats à cheval sont gardés, jamais en double, jamais par-dessus une partie non capturée.
- [x] **P1-866** (passage 429, entrées 1/2/3) Rien ne disait si TOUS les buts du score étaient repérés : saut de plus de 2 buts (tableau masqué), vidéo
  commencée en cours de match, partie absente = buts passés sous silence. `analysis_diagnostics.goals_reconciliation` compare chaque but du dernier score
  relu aux candidats : « 5 sur 6 ont une fenêtre vidéo à vérifier », puis l'intervalle où chercher chaque but manquant (lien « revoir »), page
  résultat et rapport téléchargé. Rien n'est compté ni deviné. `tests/test_goals_across_video_parts_p1_865.py` (9, avec P1-865).
- [x] **P1-855** (passage 428, entrée 3) CAPTURE DE PLUS DE 12 MIN DE LECTURE : plus aucune image gardée après la 240e (une toutes les 3 s). En
  lecture x1 (seul mode possible en partageant un onglet YouTube externe) ou x2 à une vue, tout le match après 12 / 24 min était absent
  du rapport, présenté pourtant comme vérifié. `capture_turbo_routes_v7.thin_live_frames` : 720 images au plus ; pleine, une sur deux est effacée et
  l'écart double : toute la lecture reste couverte. 90 min en x1 : 8 buts candidats sur 8, dernière lecture à 5 390 s sur 5 400, 323 Mo.
- [x] **P1-856** (passage 428, entrée 3) Temps de lecture du tableau épuisé (serveur lent) = FIN DU MATCH jamais lue : images lues dans l'ordre du match.
  `mosaic_match_analysis.spread_order` : du plus grossier au plus fin (début, milieu, quarts…), puis remises dans l'ordre. Même défaut
  dans `_ocr_target_seconds` (plafond appliqué dans l'ordre du match), corrigé.
- [x] **P1-859** (passage 428, entrée 3) Fenêtre des buts d'une capture : images gardées entre deux scores différents lues aussi (8 par but, 120 au plus) :
  écart au vrai but de 6 à 34 s → 2 à 8 s sur la vidéo d'essai.
- [x] **P1-858** (passage 428, logiciel local avec Tesseract, toutes entrées) Petits chiffres : « ROUEN 0 - 0 NICE » lu « @-Q@ » : aucun score, ou parasite pris
  pour le score (« 4 ROUEN 1-Q@NICE » = faux 4–1). (a) chrono ou période lus sans score : seconde lecture par RapidOCR (déjà installé),
  gardée seulement si elle ne contredit rien ; (b) `_unread_zero_pair` : zéro non lu = pas de score. Moteur du site (RapidOCR) inchangé.
  `tests/test_second_ocr_reading_p1_858.py` (17). Même vidéo d’essai, 4 vues x2, Tesseract : 2 buts candidats sur 8 → 8, 260 lectures sur 260 justes.
- [x] **P1-852** (passage 428, entrée 2, suite de P1-849) Serveur arrêté juste après l'assemblage : l'ancienne vidéo et les nouvelles parties étaient
  effacées AVANT l'enregistrement en base → vidéo entière du match perdue, ou nouvelles parties perdues sans un mot. Base d'abord, ménage ensuite ;
  la fiche note le fichier assemblé (`target`) et l'ancien (`previous`) : fini = analyse seule (jamais ajouté deux fois), coupé = fichier partiel
  de plusieurs Go effacé. Panne imprévue (disque plein à l'écriture du manifeste…) = échec expliqué, plus jamais « en cours » à vie.
  `tests/test_assembly_interrupted_p1_852.py` (13).
- [x] **P1-849** (passage 427, entrées 1/2) ANALYSE PERDUE SI LE SERVEUR REDÉMARRE (ou si le logiciel local est fermé) : job « en cours » jamais fini, et
  les fichiers d'un match en plusieurs parties, pas encore assemblés, restaient sur le disque sans lien avec le match (tout à renvoyer).
  `services/analysis_resume.py` : fiche `UPLOAD_DIR/.travaux/job_<id>.json` pendant chaque analyse (quoi refaire, fichiers, position d'insertion), reprise
  au démarrage dans l'ordre d'arrivée (`main.lifespan`). Fiche touchée toutes les 15 s : jamais reprise tant qu'un autre serveur y travaille (45 s de
  silence exigées). Analyse qui arrête le serveur à chaque fois : 2 reprises au plus, puis échec expliqué. Vérifié : serveur tué (`kill -9`) pendant la
  conversion de la partie 2/2, relancé : assemblage et analyse terminés seuls. Limite : sur l'hébergement gratuit, disque et base sont effacés
  avec le serveur (P1-530), rien à reprendre.
  `tests/test_analysis_resume_p1_849.py` (14, avec P2-850 et P1-851).
- [x] **P1-851** (passage 427, entrée 3) Capture YouTube terminée, serveur arrêté pendant la vérification des images : lecture vérifiée du score et
  extraits jamais faits (« Traitement interrompu » après 10 min, seul le découpage des extraits pouvait être relancé). Les trois tâches d'après
  publication forment un seul travail (`capture_turbo_routes_v16.complete_published_capture`) avec sa fiche (`capture_<match>_<session>.json`),
  repris au démarrage ; une vérification déjà faite n'est pas refaite. 3 tests dans `tests/test_analysis_resume_p1_849.py`.
- [x] **P2-850** (passage 427) Suivi vidéo (P0-10) coupé par un redémarrage : affiché « en cours » pendant 3 h, relance et suppression du match
  refusées. Même reprise que P1-849 (fiche `suivi_<match>.json`).
- [x] **P2-848** (passage 427) Formulaire Tracking 3D : envoi par morceaux et reprise après coupure (P1-846), pour tous ses fichiers.
- [x] **P1-847** (passage 427, entrée 3) Fin de capture YouTube (vérification des images, découpe des extraits) hors de la file de P1-845 : elle
  pouvait tourner en même temps qu'une analyse de fichier sur 512 Mo. `services/capture_report_progress.in_analysis_slot` : même file, un tour par
  tâche ; l'attente est écrite dans l'état de la capture, la page dit « En attente : … » et une attente de plus de 10 min ne passe plus pour un
  « Traitement interrompu ». Le rapport initial reste publié tout de suite. Actions IA (fournisseur distant) volontairement hors file.
  `tests/test_capture_in_analysis_queue_p1_847.py` (3).
- [x] **P1-846** (passage 427, entrées 1/2) VIDÉO DE PLUSIEURS Go ENVOYÉE EN UNE SEULE REQUÊTE : une coupure du réseau à 95 % faisait tout recommencer, et
  la page n'affichait aucune progression. Maintenant (vidéos ≥ 20 Mo au total, formulaires « Nouvelle analyse », importer / remplacer / ajouter des
  parties) : morceaux de 4 Mo (`static/resumable-upload.js`, `resumable_upload_routes.py` : `POST /api/envois`, `PUT /api/envois/{clé}?offset=`,
  `services/resumable_upload.py`), pourcentage et temps restant, reprise automatique à l'octet près, aussi après rechargement de la page, session
  expirée ou redémarrage du serveur (24 h, même disque). Le formulaire envoie ensuite `video_envois` à la place des fichiers ; le fichier est DÉPLACÉ
  (une seule copie sur le disque au lieu de deux). Import refusé (partie en double) : fichiers gardés, pas à renvoyer. Sans JavaScript et sous 20 Mo :
  inchangé. Formulaire Tracking 3D : P2-848. `tests/test_resumable_upload_p1_846.py` (14, dont un vrai navigateur).
  Trouvé au passage : le contrôle de taille de P2-843 n'était chargé sur la page résultat QUE pendant une analyse, quand ses formulaires sont cachés ; corrigé.
- [x] **P1-845** (passage 426, entrées 1/2, serveur) AUCUNE LIMITE au nombre d'analyses vidéo simultanées : deux matchs importés à peu de
  temps d'écart (même compte ou non) tournaient ensemble ; sur 512 Mo, serveur tué et toutes les analyses perdues. `services/analysis_slots.py` :
  file d'attente premier arrivé, premier servi, commune à l'analyse d'un fichier, à l'assemblage, au suivi vidéo et au Tracking 3D (1 à la fois sur un
  petit serveur, sinon moitié des cœurs, au moins 2 ; `AQUAMETRIC_MAX_ANALYSES` force). La page dit « En attente : 1 autre analyse passe avant
  celle-ci » ; elle n'affiche plus « Le traitement ne répond plus » après 20 min quand le serveur confirme que l'analyse tourne. Serveur réel, 2
  vidéos 1080p de 1 min : 282 → 230 Mo au plus (images synthétiques), 36 → 58 s. RESTE : fin de capture YouTube et découpe
  d'extraits à l'export hors de la file ; une analyse en attente occupe un des 40 fils du serveur. `tests/test_analysis_slots_p1_845.py` (6).
- [x] **P1-844** (passage 426, entrées 1/2) Disque plein pendant le traitement, vidéo ACCUSÉE À TORT : « Assemblage incomplet : 0,0 s obtenues pour
  156,0 s attendues », « fichier endommagé ou codec non pris en charge » ; extraits manquants sans un mot. La cause est lue dans la sortie de ffmpeg
  (`upload_guard.ffmpeg_disk_full`), fichiers partiels effacés, note `#diskFullNote` sur le rapport si des séquences n'ont ni extrait ni image ET que
  le disque est plein. Vérifié sur un vrai disque de 30 Mo. `tests/test_disk_full_messages_p1_844.py` (5).
- [x] **P2-843** (passage 426, entrées 1/2) Vidéo au-dessus de la limite par fichier refusée seulement APRÈS l'envoi complet : `static/upload-size-check.js`
  le dit dès le choix (nom, taille, quoi faire) et bloque l'envoi, sur les 5 formulaires vidéo (`data-max-mb`). Vérifié dans Chromium.
- [x] **P1-842** (passage 426, entrées 1/2) Disque presque plein découvert à la fin d'un envoi de plusieurs Go (erreur 500, ou « error parsing the
  body ») : espace vérifié AVANT de recevoir (réception + copie = 2 fois la taille), refus 507 en français, « rien n'a été enregistré ».
- [x] **P1-841** (passage 426, sécurité) Mot de passe d'un compte essayable SANS LIMITE : la limite par adresse lit `X-Forwarded-For`, que le
  visiteur écrit (30 essais sur 30 acceptés). `services/login_throttle.py` : 20 échecs par compte et par 5 min (`AUTH_ACCOUNT_MAX_FAILURES`), mémoire
  bornée. Contrepartie connue : un tiers peut bloquer un compte 5 min.
- [x] **P1-840** (passage 426, sécurité) Un visiteur NON connecté pouvait remplir le disque : le corps du formulaire était écrit en entier avant la
  vérification de connexion (600 Mo reçus et écrits). `services/upload_guard.py` (sous la session) : > 1 Mo sans session = page de connexion
  sans rien lire (0 octet) ; taille non annoncée = arrêt à 1 Mo. `tests/test_upload_guard_p1_840.py` (14, avec P1-841 à P2-843).
- [x] **P1-839** (passage 425, entrées 1/2/3) Garde-fou permanent de la lecture du TEXTE du bandeau : 14 écritures de la période × 5
  dispositions × 8 paires de clubs, espaces supprimés au hasard (comme RapidOCR), vérité connue. 60 000 tirages : 5 290 valeurs FAUSSES et
  25 085 perdues avant ce passage → 5 fausses (toutes « 10:00 » : période 1 à 0:00 ou 10 min, indécidable) et 13 perdues. Corrigé en
  plus de P1-835 : « ROUEN 1 QT 2 4:46 5 » (période 1, score 2–5), « 7QT 3 1:47 », « PER 13:09 », « 3P15:48 », « 4:19Q1 », « NICE1. VIERTEL »,
  « 13-2OLYMPIACOS » (13–20). `tests/test_scoreboard_text_fuzz_p1_839.py` (21). Ajouter ici toute nouvelle écriture rencontrée.
- [x] **P1-837** (passage 425, entrées 1/2/3, moteur du site en 720p) « 0 » isolé entre deux textes jamais détecté (« ROUEN 0 Q1 7:59
  NICE ») : ni 0–0 ni 1–0 lus au début, donc premier but perdu ou fenêtre trop large. `_onnx_with_rescale` relit l'image à une autre
  échelle si les deux équipes et un chrono / une période sont lus avec moins de deux nombres ; retenu seulement avec même période,
  même chrono et nombre déjà lu présent. Aussi : « OUENO » (nom coupé + 0), « O-ONICE », « NICEQ3 » sans chrono. Banc 1280 :
  mid / two / light / alpha / cntr 100 % des scores, 0 faux. RESTE : texte sans plaque sur un public (chrono 0/20) ; « Q2 » lu « 02 »
  sans chrono (non deviné). `tests/test_isolated_zero_rescale_p1_837.py` (15).
- [x] **P1-836** (passage 425, entrées 1/2/3, lecture du tableau) Bandeau d'une ligne plus long que chaque zone candidate (« ROUEN 1 - 0
  NICE   2ND QUARTER 4:11 », « … 1ÈRE PÉRIODE 4:11 ») : score dans une zone, chrono dans l'autre → AUCUN score de toute la vidéo
  (donc aucun but proposé). `scoreboard_ocr._joined_band` relit les deux zones d'un seul tenant ; retenu seulement si la lecture
  redonne exactement le score de l'une et le chrono de l'autre. Banc : 0/60 → 60/60. Tests avec P1-835.
- [x] **P1-835** (passage 425, entrées 1/2/3, lecture du tableau PAR LE MOTEUR DU SITE) PÉRIODE EN TOUTES LETTRES (« PÉRIODE 1 »,
  « QUART-TEMPS 2 », « 1ÈRE PÉRIODE », « 2. VIERTEL ») : RapidOCR colle tout (« NICEPERIODE14:11 ») → période inconnue, chrono FAUX
  (14:11 pour 4:11) et, sur 8 images sur 10, plus rien de lu : ni période ni but de toute la vidéo. `_unglue_word_period`
  (prolongation, « 10:00 » ambigu et numéro perdu : rien deviné) ; 0–0 à deux-points ou tiret décollé lu « O:O » / « O- O »
  (équipes connues exigées). Banc `bench_scoreboard_styles.py` porté à 25 présentations (BENCH_MANQUES=1 affiche les lectures
  manquées, zone par zone) : 1 000 lectures par largeur, RapidOCR, 0 FAUX ; période 993 / 998, score 988 / 979 (960 / 1280).
  `tests/test_word_period_labels_p1_835.py` (27).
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
- [x] **P1-965** (passage 440) Essai différentiel sur le RAPPORT AFFICHÉ : 240 matchs tirés au hasard (possessions, passes, gardiennes, exclusions, prolongations), chaque chiffre de la
  page (comparatif, périodes, buts, situations, défense, gardiennes, joueuses, temps de jeu, +/-, moment du tir, réseau) égal à un comptage indépendant et aux exports ; page inchangée si l'on
  échange A et B ou l'ordre des lignes. Écarts trouvés et corrigés : export « Buts / possession » à une décimale (0,15 et 0,24 écrits « 0.2 »), 0,125 écrit « 0,12 », « +0 ».
  `tests/test_displayed_report_numbers_p1_965.py`.
- [x] **P1-966** Tir écrit AVANT un temps mort au même instant : compté « suivi d'un tir ». Corrigé (ordre des lignes).
- [x] **P2-967** Plaque tournante à égalité : les 2 ou 3 joueuses sont nommées.
- [x] **P2-968** Tri des tableaux du rapport : « – » passait en tête du tri croissant, les totaux d'équipe se mêlaient aux joueuses, « 12:45 » trié comme 12, second tableau trié sur la mauvaise
  colonne. `tests/test_sortable_tables_p2_968.py` (Chromium).
- [x] **P0-969 « BUTS.CSV » AVEC Q1 ; Q2 ; Q3 ; Q4 : UN SEUL BUT PAR JOUEUSE** (passage 440, entrées 1/2) Sans colonne « Total », chaque ligne valait un but : score 2 – 1 au lieu de 4 – 2. Module
  `analytics/quarter_columns.py`, appelé par `bundle.unpack` : statistique dite par le nom du fichier, l'onglet ou le titre ; quarts additionnés ; « Total » écrit gardé et signalé s'il diffère
  de leur somme (aussi pour « Buts Q1 … Q4 ; Buts ») ; « Buts » puis « Exclusions » empilés = deux feuilles (avant : exclusions lues comme des buts) ; côte à côte ; quart manquant ou
  statistique non dite : rien n'est compté, raison écrite (avant : « effectif seul »).
- [x] **P2-970** Classeur à un seul onglet « 5 Ana » : la joueuse de l'onglet est lue. **P2-971** « Statistique ; Ana ; Léa ; Zoé » (une colonne par prénom) lu (`player_file.names_in_columns`).
- [x] **P2-972** Feuille de totaux seule : la section Score disait « buts non mesurés, importer la feuille des buts » sous un en-tête « 4 – 2 ». Score final repris ; une seule équipe : dit ce qui manque.
- [x] **P1-973** En-têtes « Q1 Buts », « Buts 1er quart », « Q1 B ; Q1 T », quarts sur une ligne au-dessus, « Buts MT1 », « Buts/Tirs Q1 », « Arrêts/Tirs », « Passes réussies/tentées », « dont pen. » :
  refusés ou non lus (`quarter_columns.tidy`). **P1-974** « J1 ; J2 ; J3 ; Total » : total de saison pris pour le match ; refusé avec la raison.
- [x] **P1-975** Compte rendu « Granville 4 - 2 Cherbourg / Buteuses Granville : Ana (3), Léa » lu (`free_text._scorers`) ; « Ana 3 » sans le mot « buteuse » ni résultat concordant : non lu.
- [x] **P1-976 TEMPS DE JEU PAR QUART** (passage 441, entrées 1/2) « Temps de jeu Q1 … Q4 », « Minutes Q1 », « Q1 Temps de jeu », en minutes ou min:s : colonnes « non lues »,
  temps de jeu absent du rapport. Additionné si les quatre quarts y sont (prolongations comprises), écrit en min:s si un quart l'était ; « Temps de jeu » écrit à côté : gardé,
  écart dit (« min 28 au total, mais 29 ») ; une case illisible ou un quart absent : colonnes laissées non lues, la ligne et ses buts gardés. `box_score._period_sums/_minutes_sum`,
  `quarter_columns.tidy`. `tests/test_quarter_playing_time_p1_976.py`.
- [x] **P1-977 RAISON FAUSSE POUR UNE FEUILLE PAR QUART NOMMÉE** (passage 441, entrées 1/2) « Buts.csv » avec Q1 ; Q2 ; Q3 (sans Q4 ni Total) ou une case « 1 ? » :
  refus « la feuille ne dit pas de quelle statistique il s'agit » alors que le nom la dit. Vraie raison donnée (quart absent ; case ni nombre ni temps). Feuille, onglet ou tableau
  empilé « Temps de jeu » par quart : temps de jeu SEUL n'est jamais une feuille de totaux (règle P2-82, testée) : dit avec la façon de l'écrire ; empilé sous « Buts » et
  « Exclusions », il faisait échouer la lecture des exclusions (régression du passage, attrapée par sonde) : sauté et dit, les autres tableaux lus.
  `quarter_columns._stat/unreadable/playing_time/split`, `roster_sheet.read`, `bundle.unpack`. `tests/test_playing_time_sheet_by_quarter_p1_977.py`.
- [x] **P2-978** (passage 441, trouvé par sonde) Onglet « Buts » d'un classeur « Bonnet ; Nom ; Q1 … Q4 » avec une case « x » (bâton) mêlée aux nombres : la joueuse est rejetée
  pour « buts > tirs » (raison fausse) à côté d'un onglet « Tirs ». Chemin `box_score._period_sums` (titre P1-915) : « 1 + 0 + x + 1 ». FAIT : bâtons comptés comme dans les feuilles par
  quart de P0-969 ; tout autre texte refusé comme avant (« doit être un entier »). `tests/test_tally_marks_by_quarter_p2_978.py`.
- [x] **P2-979** (passage 441) « Q1 B ; Q1 T ; Q1 E … » : colonne « E » (exclusions) non lue. Lue seulement à côté de « B » et « T » ; seule : non lue comme avant.
  `quarter_columns.tidy`. `tests/test_quarter_letter_exclusions_p2_979.py`.
- [x] **P1-980 TEMPS DE JEU « 24'35 » : LIGNE ENTIÈRE REFUSÉE, BUTS COMPRIS** (passage 441, entrées 1/2) « 24'35 », « 24'35'' », « 24 min 35 », « 24m35s », « 24' », heure de
  tableur « 0:24:35 » ou « 24:35:00 » (« 24:35 » tapé dans un tableur puis exporté en CSV) : la joueuse disparaissait (score « – – – »). Lus ; « 7:75 », « 24h35 »,
  « 1:02:30 » refusés comme avant (règle P2-69 : case illisible = ligne refusée,
  testée). `box_score._playing_minutes`. `tests/test_playing_time_formats_p1_980.py`.
- [x] **P1-981 EXCEL : TEMPS DE JEU AU FORMAT HEURE LU 0,017 MINUTE, SANS UN MOT** (passage 441, entrées 1/2) Seul l'en-tête « Min » était converti ; « Temps de jeu »,
  « Temps joué », « Minutes jouées », « Playing time » (normalisés par `_header_map`) et les colonnes par quart restaient en fraction de jour. Convertis (xlsx, ods, xls : même
  `_table_to_csv`) ; colonne de temps du journal inchangée. `xlsx_import._table_to_csv`. `tests/test_xlsx_playing_time_cells_p1_981.py`.
- [x] **P1-982 « ✓✓ » LU COMME UNE CASE VIDE** (passage 441, entrées 1/2) Coches et croix (« ✓ », « ✔ ✔ », « × ») effacées par la translittération de `_norm` : case
  « non renseignée », buts perdus sans un mot. Feuille de totaux : refusées avec la raison, comme « x » (P1-908) ; colonnes par quart : bâtons, comme « x » (P0-969).
  `box_score._empty_cell`. `tests/test_check_marks_p1_982.py`.
- [x] **P1-983 CASES « ="2" » OU « '2 »** (passage 441, entrées 1/2) Export qui force le texte dans Excel (« ="5" ») ou apostrophe de saisie : feuille de totaux refusée
  ligne à ligne (« doit être un entier »), journal entier refusé (« periode illisible « ="1" » »). Ramenées à leur valeur avant toute lecture (CSV seulement).
  `bundle.excel_text_cells`. `tests/test_excel_text_cells_p1_983.py`.
- [x] **P1-990 LECTURE ISOLÉE DU TABLEAU : DEUX CANDIDATS POUR UN BUT, BUT ADVERSE PERDU** (passage 442, entrées 1/2/3) Sonde différentielle : 300 matchs tirés au hasard, lectures du tableau bruitées (3 % d'erreurs isolées), en une vidéo ou coupés en 2 à 4 vidéos (`aggregate_captures`). (a) « 1-4, 2-4 (une image), 1-4 ×9, 2-4 » : fenêtre ET but pour le même 1-4 → 2-4 (un match sur trois). Fenêtre démentie retirée (ancien score relu ≥ 2 fois et 2× plus que le pic), trace gardée dans le but (`earlier_disproved_reading`, phrase). (b) « 0-0, 1-0 (pic), 0-1 » : la lecture suivante était comparée au pic, le but adverse DISPARAISSAIT ; comparée à la dernière lecture sûre. (c) plusieurs vidéos : pic en fin de vidéo, démenti dans la suivante : même règle sur la chronologie reconstituée. `autonomous_engine.disproved_spike_pairs`, `youtube_parts._drop_spikes_across_parts`. Candidats en trop sur 120 analyses : 73 → 22 (pics jamais suivis du même but : restent des fenêtres à vérifier, voulu). `tests/test_isolated_score_spikes_p1_990.py`.
- [x] **P1-991** (passage 442) Deux pics isolés « 12-7 » à 42 s d'écart en fin de vidéo : les 36 s de jeu entre eux étaient prises pour un ralenti de l'ancien score (P1-868), un but jamais marqué était COMPTÉ. Le nouveau score relu après le « ralenti » doit tenir (lecture suivante pas plus basse). Même fichier de tests.
- [x] **P2-992** (passage 442, même sonde) « 0-2, 1-2, 0-2, 1-2… » avec chrono qui descend : fenêtre ET but pour le même 0-2 → 1-2, sans lien entre eux. La règle « truth gate v7 » (test existant `test_unconfirmed_ocr_spike_is_review_window…`) veut garder la fenêtre : gardée, mais elle renvoie au but (`same_score_change_as_second`, « un seul but au plus, à ne pas compter deux fois »). RESTE (ambiguïté voulue, non corrigée) : SANS chrono lisible, « 0-3, 1-3 (pic), 0-3 ×3, 1-3 » est le motif exact d'un ralenti de l'ancien score (P1-868) : un seul but compté, mais fenêtre placée au pic (≈ 25 s trop tôt si c'était un pic) ; ~130 cas sur 300 matchs bruités à 3 %. Seule la confiance de lecture les distingue : ne pas trancher sans vraie vidéo annotée.
- [x] **P1-1000 SONDE DES CHRONOS DE JOURNAL** (passage 443, entrées 1/2) 23 écritures de chrono et 25 de période passées par l'import réel : toutes lues ou refusées avec la vraie raison, sauf « 00:07:15,3 » (h:mm:ss de tableur, virgule française) : « chrono illisible », but perdu. Lu 7:15.3 (`app_bridge._CLOCK_HMS`). Restent refusés AVEC raison (voulu) : « 7.15 » / « 7,15 » (ambigu), « 7h15 », « 7''15 », période « 1/4 ». `tests/test_journal_clock_formats_p1_1000.py`.
- [x] **P1-1001 FICHIERS PAR JOUEUSE « Q1.csv » … « Q4.csv » : UN SEUL QUART PAR JOUEUSE** (passage 443, entrée 2) Décision laissée par le passage 441, prise : sans période déclarée, les quatre fichiers étaient réunis comme UNE feuille du match (chaque joueuse gardait un quart, les autres « valeurs différentes » ignorées), alors que les mêmes feuilles en onglets (P2-804) ou des tableaux d'équipes de mêmes noms (P0-944) étaient additionnés. Additionnés maintenant si les noms sont EXACTEMENT « Q1 » … « Q4 » (casse libre), les quatre présents, sans doublon. « p1.csv » … « p4.csv » : période toujours à déclarer (P2-516, test inchangé) ; quart manquant : rien n'est additionné, le point à vérifier le dit. Un test de P0-944 qui attendait l'ancien message est remplacé par l'assertion des totaux additionnés (plus forte). `match_stats_routes` (bloc P2-804). `tests/test_player_files_named_quarters_p1_1001.py`.
- [x] **P1-1010 PÉRIODE MAL LUE DEUX FOIS DE PRÈS = BUT PERDU** (passage 444, entrées 1/2/3) Sonde différentielle (100 matchs × 7 bruits, en une vidéo et en 3 vidéos) : « Q1 ×n, Q4, Q1, Q3, Q1 ×n » (deux lectures isolées séparées par UNE bonne lecture) : aucune n'avait deux voisins relus deux fois, « Q1 → Q3 » était pris pour « Période Q2 absente » et le but marqué à cet instant n'était PAS compté (« buts non filmés ») ; 6 buts perdus sur 200 analyses à 5 % de périodes mal lues. `without_period_spikes` : chaque lecture isolée est comparée aux périodes relues ≥ 2 fois de part et d'autre (≤ 60 s, seulement des isolées entre) ; au début / à la fin d'une vidéo, seulement un retour en arrière ; suites recalculées avant la règle P1-869 (un Q2 isolé coupait le voisin de « Q1, Q1 » en deux). 0 perdu, 0 en trop. Bruits sans défaut : chiffre perdu (12 lu 2), chrono figé 2 min 30, tableau masqué 30 s pendant un but, chrono + période, inversion des scores (fenêtres seulement). `tests/test_period_misreads_p1_1010.py`.
- [x] **P1-1011 MÊME BUT COMPTÉ DEUX FOIS EN PLUSIEURS VIDÉOS** (passage 444, entrées 2/3) « 1-2 » lu « 2-2 » sur 3 images près de la fin d'une vidéo : le démenti de 60 s (P0-867) était coupé par la fin de la vidéo, la partie comptait un but, la suivante le VRAI « 1-2 → 2-2 » : 5 buts en trop sur 100 matchs (rafale de 3 lectures fausses). `youtube_parts._drop_disproved_goals_across_parts` : règle P0-867 sur la chronologie reconstituée, but retiré SEULEMENT si le même changement est proposé plus tard (trace et phrase « un seul but » dans celui-ci). Même fichier de tests.
- [x] **P2-1012** (passage 444, reste de P1-1011, entrées 1/2/3) Rafale fausse (« 3-2 » au lieu de 2-2, 3 images) moins de 60 s avant la FIN d'une vidéo, suivie d'un but adverse (2-3) : 3-2 restait la référence et le but adverse était perdu (2 buts sur 100 matchs en 3 vidéos). `_drop_disproved_highs` : démenti de moins de 60 s accepté quand ≥ 4 lectures basses montrent un but de l'AUTRE équipe (un ralenti montre l'ancien score, jamais un but adverse). Vrai but suivi de 40 s de l'ancien score en fin de vidéo : toujours un but (testé). RESTE (choix P0-867, laissé) : rafale fausse suivie seulement de l'ancien score jusqu'à la fin de la vidéo (< 60 s) : indiscernable d'un vrai but suivi d'un ralenti, compté (≈ 1 match sur 100 avec une rafale forcée par match). Même fichier de tests.
- [x] **P1-1013 VIDÉOS QUI SE RECOUVRENT : MÊME BUT COMPTÉ DEUX FOIS** (passage 444, entrées 2/3) Partie 2 reprise 40 s avant la fin de la partie 1 (ou même vidéo importée deux fois) : chaque partie est placée après la fin de la précédente, le but vu à la fin de l'une et revu au début de l'autre était compté deux fois. Un score ne redescend jamais : le même passage « 1-0 → 1-1 » ne peut arriver qu'une fois. `youtube_parts._drop_overlap_duplicates` : candidat d'une vidéo plus tardive retiré (trace `seen_again_in_part` + phrase dans le premier), limite « vidéos qui se recouvrent, instants de la suivante décalés ». Fenêtre d'abord puis but confirmé : laissé à P1-990 / P2-992. RESTE : le décalage des instants de la vidéo suivante n'est pas corrigé (durée du recouvrement inconnue ; piste : la mesurer par le chrono lu des deux côtés de la jonction). `tests/test_overlapping_videos_p1_1013.py`.
- [x] **P1-1020 SUPÉRIORITÉ : TIR DE REBOND COMPTÉ COMME UNE 2e ATTAQUE** (passage 445, entrées 1/2) Essai différentiel (150 matchs tirés au hasard × 4 formes de codage : supériorités, rebonds, exclusions simultanées, fautes offensives, supériorité écoulée) : 63 % des matchs codés AVEC possessions avaient des occasions de supériorité gonflées (ex. 16 au lieu de 13). Cause : les lignes d'un même instant sont triées possession d'abord ; la possession adverse codée à la seconde du tir de rebond se plaçait entre les deux tirs de la même attaque et `advanced.situation_attempts` les comptait comme deux attaques (plancher > possessions 6c5). Corrigé : une possession adverse au même instant que le tir suivant ne sépare plus (même règle que `shot_timing`). Après : 0 écart sur 150 × 4. Reste traité par P2-1021. `tests/test_powerplay_rebound_same_instant_p1_1020.py`.
- [x] **P2-1021 TIR SANS SITUATION APRÈS LA FIN DE L'EXCLUSION COMPTÉ EN SUPÉRIORITÉ** (passage 445, entrées 1/2) Même essai (forme « tirs sans situation ») : 2 % des matchs, un but de plus en supériorité. Possession codée 6c5 commencée avec l'exclusion adverse au même instant, supériorité écoulée sans tir, but 26 s plus tard à égalité : il héritait de la supériorité (`inherit_shot_situation`, plafond 35 s). Maintenant : plus de 22 s après la dernière exclusion de ce camp pendant la possession = égalité numérique (`events._numbers_back_even`) ; possession commencée avant l'exclusion (aucune exclusion à son instant) : inchangé. Après : 0 écart sur 250 matchs × 4 formes (exclusions de fin de période jouées à la suivante comprises). `tests/test_man_up_inherit_expired_p2_1021.py`.
- [x] **P1-1023 PASSE DÉCISIVE PERDUE QUAND LA REMISE EN JEU ADVERSE PORTE LE CHRONO DU BUT** (passage 445, entrées 1/2) Même cause que P1-1020 : les lignes d'un même instant sont triées possession d'abord, la possession adverse qui suit le but (remise en jeu, chrono arrêté) se plaçait entre la passe et le but, et `events.infer_assists` (P1-162) ne déduisait plus la passe décisive : tout codage « possessions + passes, buts sans passeuse » affichait 0 passe décisive. Corrigé : une possession ADVERSE au même instant que le but est sautée ; une autre ligne entre les deux bloque toujours. Autres voisinages vérifiés (`consistency` 4j, 4j-ter, 4j-bis, `shot_timing`, `inherit_shot_situation`) : déjà protégés (P1-178). `tests/test_assist_same_instant_possession_p1_1023.py`.

- [x] **P1-1030 REMPLAÇANTE ENTRÉE À L'INSTANT DE SON PROPRE BUT : BUT ABSENT DE SON +/-** (passage 446, entrées 1/2) Essai différentiel du temps de jeu et du +/-
  (200 matchs × 3 formes : entrées/sorties simples, titulaires recodés à chaque période, sorties/entrées aux bornes des périodes ; changements à l'instant d'un but,
  3e faute personnelle remplacée 20 s plus tard ; périodes de 8, 7 et 6 min) : temps de jeu toujours exact ; +/- faux dans ~2 % des matchs quand l'entrée d'une
  joueuse et SON but sont codés à la même seconde (« actions d'abord », P1-213, la mettait dans l'eau après son but ; elle était aussi signalée « pas en jeu »).
  `events._actor_enters_first` (dans `lineup_order`, donc aussi `consistency`) : l'entrée d'une joueuse qui agit à cet instant passe avant les actions ; si son équipe a
  exactement 1 sortie + 1 entrée à cet instant, la sortie aussi. But adverse au même instant qu'une entrée : inchangé (actions d'abord).
  `tests/test_playing_time_differential_p1_1030.py` (générateur gardé, 600 matchs, 3 s).
- [x] **P1-1031 DURÉE MOYENNE DE POSSESSION GONFLÉE QUAND UNE SEULE ÉQUIPE A SES POSSESSIONS CODÉES** (passage 446, entrées 1/2) Durée = écart à la possession
  suivante codée : un club qui ne code que SES possessions obtenait 20 s d'attaque + 15 s d'attaque adverse = « 35 s ». `events._possession_end_before_opponent_ball` :
  tir / perte / passe adverse entre deux possessions, ou adversaire sans aucune possession codée dans la période → fin = dernier tir / perte de l'équipe ; aucun :
  non mesurée (remise par une exclusion / un penalty adverse sans tir : écart gardé). Deux équipes codées : inchangé. `tests/test_possession_duration_one_team_p1_1031.py`.
  RESTE : moyenne de saison (`team_season_stats`) pondérée par le nombre de possessions, pas par celles mesurées (écart faible).

- [x] **P1-1032 BONNETS « #7 » / « 07 » / « 7 » = TROIS JOUEUSES DANS LE CODAGE DE LA PAGE** (passage 446, entrées 1/2) La page de codage et l'API (`validate_payload`)
  enregistrent la case telle quelle ; seuls les imports passaient par `app_bridge._cap_label` (P1-50). Réseau de passes, plaque tournante, passes décisives
  déduites, temps de jeu : éclatés. `events._cap_text` dans `load_events` (joueur, joueur2, gardienne) : « #7 », « 07 », « # 12 » = numéro ; noms et « 1A » inchangés.
  `tests/test_cap_writings_coding_page_p1_1032.py`.
- [x] **P1-1040 ESSAI DIFFÉRENTIEL DES PASSES** (passage 447, entrées 1/2) 60 matchs tirés au hasard (passes réussies / ratées sans receveuse, interceptions,
  penalties, passe plus ancienne que 5 s) × 7 formes (complet, sans passeuse → déduite, sans possessions, « #7 » / « 07 », fichier à l'envers, lignes mélangées
  à chrono égal) : passes, réussies, reçues, passes décisives, réseau, plaque tournante, passeuses de la chronologie. **Aucun écart.** Générateur gardé en test
  (25 matchs × 4 formes, 5 s) : `tests/test_pass_differential_p1_1040.py`.
- [x] **P2-1041 RÉSEAU DE PASSES DESSINÉ PARTIEL SANS LE DIRE** (passage 447) Le dessin garde les 14 liaisons les plus utilisées et le tableau les 8 premières : sur
  un match codé complet (~90 liaisons par équipe), des joueuses manquaient au dessin sans un mot. Phrase « Réseau dessiné : les 14 liaisons les plus utilisées
  sur N ; tableau : les 8 premières » (`report.py::pass_block`). Même fichier de test.
- [x] **P1-1042 DURÉE MOYENNE DE POSSESSION DE LA SAISON MAL PONDÉRÉE** (passage 447, reste de P1-1031) La fiche équipe pondérait la moyenne de chaque match par
  TOUTES ses possessions, même celles dont la durée n'est pas mesurée (P1-1031). `compute` expose `duree_possession_n` ; `team_season_stats` pondère par ce nombre
  (ancien résultat sans la clé : possessions). Exemple : 15 s (2 mesurées / 3) et 10 s (2 / 2) → 12,5 s, pas 13,0 s.
  `tests/test_season_possession_duration_weight_p1_1042.py`.
- [x] **P1-1043 RECOUVREMENT DE DEUX VIDÉOS MESURÉ PAR LE CHRONO LU** (passage 447, entrées 2/3, reste de P1-1013) `youtube_parts.measured_overlap` : lectures du
  tableau (période + chrono) de part et d'autre de la jonction, chrono le plus proche (± 3 s) corrigé de l'écart ; valeurs lues plusieurs fois (chrono arrêté)
  écartées ; ≥ 3 écarts concordants (± 3 s, 80 % des paires) sinon rien. `aggregate_captures` : limite « Recouvrement mesuré : la vidéo 2 reprend environ 40 s
  avant la fin de la vidéo 1… retirer environ 40 s pour l'heure de jeu réelle » + `automatic.overlaps`. Les instants NE SONT PAS déplacés (ils servent à
  rejouer la vidéo : la chronologie des vidéos mises bout à bout reste juste) ; seule la phrase dit l'écart. `tests/test_overlap_measured_by_clock_p1_1043.py`.

### P2 — exhaustivité
- [x] **P2-861** (passage 428, entrée 3) Capture arrêtée avant la fin : les 240 lectures étaient réparties sur tout le match, donc 3 sur 4 perdues sur la
  dernière image quand un quart est vu. Réparties sur la durée vue de chaque vue. Test dans `tests/test_long_capture_whole_match_p1_855.py`.
- [x] **P2-860** (passage 428, entrées 1/2) Match entier importé : 32 relectures du tableau pour TOUS les buts, soit une ou deux par but (fenêtres de 14 à
  28 s). `rapid_match_analysis._refine_budget` : 5 par changement de score, 32 à 120. Vidéo synthétique 720p de 90 min, 22 buts : 22 trouvés avant comme
  après, fenêtres de 4 s partout, 46 → 61 s de calcul, 308 Mo. `tests/test_refine_budget_p2_860.py` (10).
- [x] **P2-854** (passage 428, entrée 3, disque) Images d'une capture YouTube remplacée (~1 Go par capture, 3,2 Mbit/s) gardées pour toujours alors que le
  site ne relit que la dernière. `services/disk_cleanup.py` (démarrage puis chaque heure) : effacées après 24 h, SAUF capture relue par une analyse
  d'actions (extraits découpés à la demande) ou à reprendre. État, rapport et extraits gardés. `tests/test_disk_cleanup_p2_853.py` (7).
- [x] **P2-853** (passage 428, entrées 1/2, disque) Envois par morceaux abandonnés effacés seulement quand quelqu'un en commençait un autre : même ménage horaire.
- [x] **P2-838** (passage 425, entrées 1/2/3) Chronologie unifiée : colonne « Temps de jeu » vide pour les buts candidats alors que le
  tableau était lu. `analysis_result_clean_v2._add_board_clock` : « P1 0:50 (tableau) » avec les règles strictes de l'import
  (`scoreboard_clock.clock_at`), sinon vide ; lectures d'une ancienne vidéo ignorées. Parcours réel : 3 buts sur 3 au chrono exact.
  `tests/test_candidate_board_clock_p2_838.py` (4).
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


### 2026-12-21 ~03:40–04:50 UTC (passage 424)
- Audit : CI de main en cours (1114a9d) au départ, précédentes vertes. Aucun item marqué EN COURS. P1-530 (Render), PR #111
  (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) toujours bloqués côté humain.
- **P1-832** assemblage, **P1-833** Tracking 3D (mémoire) ; **P1-834** trouvé en rejouant l'import de 3 fichiers 1080p différents sur un
  vrai serveur (uvicorn, RapidOCR) : 356 Mo au plus pour le parcours entier, `/health` 0,36 s au pire.
- Méthode : mesurer la mémoire en PSS (`Pss_Anon` de `/proc/<pid>/smaps_rollup`) sur l'arbre de processus ; RssAnon compte deux
  fois un processus fils juste créé (faux pics). `os.cpu_count` doit être forcé à 8 pour voir ce que voit un hébergement.
- Tests : 23 ajoutés (3 fichiers). Suite locale complète finale (Python 3.12 + RapidOCR, deux moitiés, dossiers neufs) : 5 170 passés, 62 ignorés,
  0 échec. CI GitHub VERTE sur `agent/p1-834` -> main en avance rapide (3 correctifs poussés ensemble).
- Avancement estimé (dépôt) : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 % (en ligne : bloqué par P1-530).
- Prochaines priorités : P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) sur vraies vidéos ; à défaut : mémoire de
  la capture YouTube sous 512 Mo ; « NICEQ2 » en fin de bandeau sans chrono (non lu) ; tableau semi-transparent, 0 isolé en 720p.


### 2026-12-21 ~04:40–05:50 UTC (passage 425)
- Audit : CI de main verte (d056c94). Aucun item marqué EN COURS. P1-530 (Render), PR #111 (P1-31), P1-534,
  P0-10 (e) / P0-14 (b–d) toujours bloqués côté humain.
- Angle : banc du tableau élargi de 13 à 25 présentations (période en toutes lettres, chrono absent, dixièmes, fond semi-transparent,
  noms longs…) avec RapidOCR, moteur du site. Semi-transparent, dixièmes, noms longs : déjà bons. Défauts IMPORTANTS trouvés :
  **P1-835** « PÉRIODE 1 » / « QUART-TEMPS » (écriture française la plus courante), **P1-836** bandeau long, **P1-837** 0 isolé.
- **P2-838** temps de jeu des candidats, trouvé en relisant la page résultat du parcours réel.
- Parcours réel (vidéo synthétique 720p de 3 min, « 1ÈRE PÉRIODE m:ss », RapidOCR, formulaire → page résultat) : 3 buts sur 3, aucun
  faux, fenêtres de 3 s (22 s pour le premier but avant ce passage), Q1 → Q2 exact (toujours « à vérifier »).
- **P1-839** lecture du texte tirée au sort (14 écritures de période) : 5 290 valeurs fausses → 5.
- Tests : 67 ajoutés (4 fichiers). Banc RapidOCR final en 1280 : période 999, score 999 sur 1 000, 0 faux. CI GitHub VERTE sur `agent/p1-835` puis sur la branche finale avant l'avance de main.
- Suite locale complète finale (Python 3.12 + RapidOCR, deux moitiés) : 5 237 passés, 62 ignorés, 0 échec. CI intermédiaires
  (`agent/p1-837`, `agent/p2-838`) ROUGES, jamais poussées sur main : « IRAQ2 » lu période 2 (défaut du passage, corrigé dans P1-839).
- À SURVEILLER : `test_youtube_player_stall_p1_296` a échoué UNE fois en CI (`stallPauseCount` 3 au lieu de 1) puis réussi sans
  modification de ce code : 2e récidive (P3-712,
  passage 394). 500 exécutions concurrentes locales : toujours 1 ; non élucidé. Le journal CI tronquait le diagnostic (`...`) : les
  assertions affichent maintenant tout en JSON (attentes inchangées) ; à lire à la prochaine récidive.
- Méthode : une suite complète locale en parallèle ralentit tout (2 cœurs) : préférer la CI de branche.
- Avancement estimé (dépôt) : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 % (en ligne : bloqué par P1-530).
- Prochaines priorités : P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) sur vraies vidéos ; à défaut : banc
  RapidOCR à deux lignes avec « PÉRIODE » en dessous, noms de clubs à chiffres, mémoire de la capture YouTube sous 512 Mo.


### 2026-12-21 ~05:40–06:20 UTC (passage 426)
- Audit : passage 425 encore en cours au départ (branches `agent/p1-839`, tableau de score) : autre domaine choisi. P1-530 (Render), PR #111
  (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) toujours bloqués côté humain.
- Angle : ce qui arrive à un envoi AVANT et PENDANT le traitement (visiteur non connecté, disque plein, deux analyses à la fois).
- **P1-840**, **P1-841**, **P1-842**, **P2-843**, **P1-844**, **P1-845** : voir les items. Chaque défaut reproduit d'abord sur un vrai
  serveur (uvicorn) ou un vrai disque plein (`mount -t tmpfs -o size=30M` : root disponible dans la session).
- Tests : 25 ajoutés (3 fichiers). Suite locale complète (Python 3.12 + RapidOCR, deux moitiés) : 5 261 passés, 62 ignorés, 1 échec (ordre des attributs HTML du champ vidéo,
  attendu par `test_agent_match_new_desktop_file`), corrigé dans les gabarits, test inchangé ; 339 tests des pages concernées relancés : 0 échec.
  CI GitHub VERTE sur `agent/p1-845` avant l’avance de main (CI ~13–15 min par branche).
- Avancement estimé (dépôt) : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 % (en ligne : bloqué par P1-530).
- Prochaines priorités : P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) sur vraies vidéos ; à défaut : fin de capture
  YouTube dans la file de P1-845 (et sa mémoire sous 512 Mo), envoi vidéo interrompu (réseau mobile) sans reprise, quota de disque par compte.


### 2026-12-21 ~06:40–07:25 UTC (passage 427)
- Audit : CI de main verte (9bcee49). Aucun item marqué EN COURS. P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d)
  toujours bloqués côté humain.
- Angle : ce qui est PERDU quand quelque chose s'interrompt (réseau pendant l'envoi, serveur pendant l'analyse).
- **P1-846**, **P1-847**, **P2-848**, **P1-849**, **P2-850**, **P1-851** : voir les items. Trouvé au passage : contrôle de taille P2-843 absent de la page
  résultat (script chargé seulement pendant une analyse), corrigé.
- Vérifications réelles : Chromium + uvicorn, 2 vidéos de 34 Mo, coupures réseau et serveur tué à 61 % puis relancé : fichiers exacts, rien renvoyé
  deux fois ; session expirée puis reprise ; formulaire de la page résultat ; formulaire Tracking 3D ; serveur tué en pleine conversion.
- Méthode : `route.fulfill` de Playwright se bloque après ~16 Mo de corps interceptés : pour tester un envoi, vrai serveur uvicorn dans un fil et
  `route.abort()` / `continue_()` seulement.
- Tests : 32 ajoutés (3 fichiers). CI GitHub VERTE sur `agent/p1-846` puis sur la branche finale avant chaque avance de main. En local (conteneur de ce
  passage), 5 tests de lecture d'image échouent AUSSI sur main sans mes changements (`test_competition_stage_labels_p1_561`, `test_overlay_crop_keeps_clock_p1_810`,
  `test_inline_band_no_dash_p1_551` ×2, `test_secondary_score_labels_p1_567`) : environnement (Tesseract / polices), verts en CI.
- Avancement estimé (dépôt) : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~98 % (en ligne : bloqué par P1-530).
- Prochaines priorités : P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) sur vraies vidéos ; à défaut : mémoire de la capture sous 512 Mo, quota de disque par compte.


### 2026-12-21 ~07:40–08:50 UTC (passage 428)
- Audit : CI de main verte (59ecb61). Aucun item marqué EN COURS. P1-530 (Render : site figé sur bb1b3ce), PR #111 (P1-31), P1-534, P0-10 (e) /
  P0-14 (b–d) toujours bloqués côté humain.
- Angle : relecture du code neuf du passage 427 (reprise après arrêt), puis mesure de bout en bout de la capture YouTube (mémoire sous 512 Mo).
- **P1-852**, **P2-853**, **P2-854**, **P0-857**, **P1-855**, **P1-856**, **P1-858**, **P1-859**, **P2-860**, **P2-861** : voir les items.
- LEÇON : les estimations « YouTube ~98 % » des passages précédents étaient fausses : personne n'avait compté les buts trouvés sur une capture
  LONGUE (tests de moins de 5 min). Le réglage fautif était dans une enveloppe posée à l'exécution. Restent deux enveloppes de ce type dans
  `priority_analysis_routes` (publication visuelle rapide, métadonnées de fin), relues : sans effet sur les mesures.
- Méthode : simulation d'une capture (images 1280×720 avec bandeau, une toutes les 3 s de lecture, `_persist_live_frame` + `thin_live_frames`, puis
  `_verify_after_publish`), buts à instants connus. Images SYNTHÉTIQUES : la lisibilité d'un vrai bandeau en 4 vues (640×360 par vue) reste à mesurer.
- Tests : 66 ajoutés (5 fichiers). CI GitHub VERTE sur `agent/p1-852`, `agent/p0-857` puis `agent/p2-861` (branche finale) avant chaque avance de main. En
  local, 1 530 tests liés au tableau et à la capture : les 5 échecs d'environnement connus (Tesseract / polices, voir passage 427).
- À SURVEILLER : `test_tracking3d_memory_p1_833::test_one_frame_queue_and_worker_same_results` a échoué UNE fois en local, machine surchargée (CSV
  différents d'un octet), puis 7 réussites sur 7 et CI verte ; code du Tracking 3D non modifié ce passage. Le suivi n'est peut-être pas
  déterministe avec plusieurs fils : à lire à la prochaine récidive.
- Avancement estimé (dépôt) : fichier unique ~98 % · multi-fichiers ~99 % · YouTube ~95 % (réévalué : à confirmer sur une vraie capture ; en ligne :
  bloqué par P1-530).
- Prochaines priorités : P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) sur vraies vidéos ; à défaut : même mesure de bout en bout
  (buts connus, match LONG) pour un match en plusieurs liens YouTube; images manquantes (onglet masqué).


### 2026-12-21 ~08:40–09:25 UTC (passage 429)
- Audit : CI de main verte (f1b56d2), passage 428 en fin de course au départ. Aucun item marqué EN COURS. P1-530 (Render), PR #111 (P1-31), P1-534,
  P0-10 (e) / P0-14 (b–d) toujours bloqués côté humain.
- Angle : COMPTER les buts retrouvés et vérifier que leur fenêtre CONTIENT le but (leçon du passage 428), sur des cas difficiles : jonction de vidéos, erreur
  de lecture répétée, ralenti sans mention, tableau masqué.
- **P1-865**, **P1-866**, **P0-867**, **P1-868**, **P1-869**, **P0-870** : voir les items.
- LEÇON : « but trouvé » ne suffit pas, la fenêtre doit contenir l'instant vrai. Les vidéos d'essai précédentes n'avaient pas de ralenti : 9 fenêtres
  sur 17 étaient APRÈS le but. Toute prochaine vidéo d'essai doit en avoir (générateur : décrit dans P0-870, tableau ancien score + ancien chrono 7 s après le but).
- Tests : 101 cas (4 fichiers). CI GitHub VERTE sur `agent/p1-865` (1abab42) puis `agent/p0-870` (219fff9) avant chaque avance de main. Suite locale complète : 5 455 passés, 63 ignorés,
  5 échecs de lecture d'image propres à ce conteneur (les mêmes qu'au passage 427 : Tesseract / polices), verts en CI
- Avancement estimé (dépôt) : fichier unique ~96 % · multi-fichiers ~96 % · YouTube ~95 % (réévalués : mesures sur images SYNTHÉTIQUES seulement,
  aucune vraie vidéo diffusée ; en ligne : bloqué par P1-530).
- Prochaines priorités : P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) sur vraies vidéos ; à défaut : ralenti pendant la pause (chrono
  arrêté) ; écart abandonné après un ralenti étiqueté « REPLAY » (P1-559) ; ralenti placé avant la première lecture du nouveau score sans chrono (P1-868).


### 2026-12-21 ~09:40–11:10 UTC (passage 430)
- Audit : CI de main verte (219fff9). Aucun item marqué EN COURS. P1-530 (Render : `/health` sert toujours bb1b3ce, vérifié dans le journal de `live-render.yml` du
  21/12 09:28), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) toujours bloqués côté humain.
- Angle : priorité laissée par le passage 429 (ralenti avec chrono arrêté), mesurée sur des matchs ENTIERS tirés au sort.
- **P0-871**, **P1-872**, **P1-873**, **P1-874**, **P1-875** : voir les items.
- LEÇON : le chrono de water-polo S'ARRÊTE au but (15–35 s). Les simulations d'avant le laissaient courir : la moitié des fenêtres étaient encore fausses.
- Méthode : simulateur seconde par seconde (4 périodes, arrêts de jeu, pauses affichées de 4 façons, ralentis de 5 types, masquages, chiffres mal lus pendant 3 s),
  branché sur `refine_observations` + `infer_candidates` : 330 buts en ~5 s, sans OCR. Version courte réutilisable dans
  `tests/test_hidden_replay_stopped_clock_p0_871.py` (`_Match`). À étendre avant toute nouvelle règle du moteur de score.
- Tests : 22 ajoutés (3 fichiers), 1 adapté (`test_video_pipelines_pass_match_team_names` : main.py ne lit plus le tableau, contrôle étendu à tout fichier qui le lit).
  CI GitHub VERTE sur `agent/p0-871` puis `agent/p1-874` avant chaque avance de main (la CI dure ~21 min, plus 2–3). Suite locale : les 5 échecs
  d'environnement connus (Tesseract / polices).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (mesures sur images SYNTHÉTIQUES ; en ligne : bloqué par P1-530).
- Prochaines priorités : P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) sur vraies vidéos ; à défaut : capture YouTube sans chrono (5 % des
  fenêtres encore après le ralenti : images espacées de 6 s), tableau masqué 15 % du temps (fenêtres de ~20 s), bornes de période sans chrono (P1-874).


### 2026-12-21 ~10:40–11:30 UTC (passage 431)
- Audit : CI de main verte (219fff9). Passage 430 encore en cours au départ, sans marque « EN COURS » : P0-871 a été refait en double (même numéro !), sa version
  est gardée, seuls les cas qu'elle laissait ont été ajoutés par-dessus. **LEÇON : marquer l'item « EN COURS » ET pousser tout de suite ; au départ,
  regarder les branches `agent/*` récentes (`git ls-remote`), pas seulement main.**
- **P1-880** à **P1-884**, **P3-885** : voir les items.
- Méthode : `uv venv -p /usr/bin/python3.12` + requirements + `rapidocr-onnxruntime==1.4.4` marche dans ce conteneur : moteur du site testable en local.
- Prochaines priorités : P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) sur vraies vidéos ; à défaut : images d'une capture YouTube espacées de
  6 s (4 vues ×2) : le nouveau score, visible 4 à 10 s avant le ralenti, peut tomber entre deux images.
- Tests : 41 cas ajoutés (2 fichiers). CI GitHub VERTE sur `agent/p1-881` (e83c93e puis 22143ae) avant chaque avance de main. Suite locale sous Python 3.12
  avec le moteur du site : seuls les 5 échecs d'environnement connus (Tesseract / polices), identiques sur l'ancienne version.
- Avancement estimé (dépôt) : fichier unique ~98 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES, aucune vraie diffusion mesurée ; en ligne : bloqué
  par P1-530).
- Découverte en fin de passage : **P0-886** (branche déployée ≠ `main`), utilisatrice prévenue par notification.


### 2026-12-21 ~11:40–13:05 UTC (passage 432)
- Audit : CI de main verte (22143ae). P1-530 (Render), PR #111 (P1-31), P1-534, P0-10 (e) / P0-14 (b–d) toujours bloqués côté humain. Aucun code changé sur `main`.
- Angle : P0-886 dit que le travail de `main` n'arrive pas à l'utilisatrice. Plutôt que d'ajouter un correctif de plus à `main`, préparation de la fusion
  avec la version active sur son PC : **P0-887**.
- LEÇON : quand deux branches ont réglé la même chose sur des preuves différentes (banc synthétique / vrai match), garder les deux réglages derrière un
  choix explicite ; prendre un seul côté faisait échouer 10 mesures du banc.
- Méthode : `git checkout --conflict=diff3`, puis comparer base→main et base→autre pour chaque conflit ; suite complète en 4 lots (2 cœurs : ~19 min).
- Tests (branche de fusion) : CI GitHub sur aa4fce9 : 5 573 passés, 64 ignorés, 1 échec (décimale avec un point dans un gabarit), corrigé
  dans 7916f47  ; CI de 7916f47 VERTE (5 574 passés, 64 ignorés).
- Avancement estimé (dépôt, inchangé) : fichier unique ~98 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : décision P0-886 / P0-887 ; P1-530 ; à défaut, étudier la fusion de `feature/elite-performance-2026` dans la branche de fusion.


### 2026-12-21 ~12:40–13:30 UTC (passage 433)
- Audit : CI principale de main verte (22143ae). Passage 432 actif sur P0-887 (branche `agent/fusion-match-complet`) : non touché.
- Angle nouveau : comparer les CONSTANTES du moteur aux textes officiels, au lieu de sonder encore le code contre lui-même.
- **P1-888**, **P1-889** faits ; **P3-890** noté ; backlog archivé (1,67 Mo → ~75 Ko, rien de perdu : contrôle ligne à ligne).
- LEÇON : les documents du projet Claude (`regles_officielles_water_polo_2025.md`) contenaient déjà la règle, appliquée dans `tracking3d` seulement. Les relire en début de passage.
- Tests : 20 cas ajoutés (2 fichiers) ; 2 tests adaptés car la RÈGLE a changé (30 m par défaut pour les hommes : vérifié désormais avec un match de 2024, et 25 m
  avec un match récent). CI GitHub VERTE sur `agent/p1-888` (383c666) avant l'avance de main ; suite locale : seuls les 5 échecs d'environnement connus (Tesseract / polices).
- Avancement estimé (dépôt) : fichier unique ~98 % · multi-fichiers ~98 % · YouTube ~96 % (inchangé : images SYNTHÉTIQUES pour la vidéo ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 (décision humaine), P0-887 (P1-888 / P1-889 déjà fusionnés dans `agent/fusion-match-complet`, commit 5de996b, rapport du logiciel local compris ; 1 293 tests ciblés verts en local, CI complète lancée, à lire ; le commit précédent 7916f47 est vert), P1-530, PR #111 ;
  à défaut : autres règles 2025 (prolongations absentes du règlement FFN, tirs au but), P3-890.


### 2026-12-21 ~13:40–14:40 UTC (passage 434)
- Audit : CI de main verte (5cdd532), CI de `agent/fusion-match-complet` verte (5de996b). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : règlement 2026 (World Aquatics 18/02/2026, FFN 2026-2027) contre le moteur, puis contre les MOTS lus à l'import, en français de club.
- **P1-891** à **P1-896**, **P3-890** : voir les items. P1-894 et P1-896 sont les plus utiles : une feuille française ordinaire perdait des lignes (buts compris) ou, pour « PD »,
  donnait un chiffre faux sans avertissement.
- LEÇON : sonder l'import avec une LISTE de mots réels (une ligne par mot, résultat imprimé) trouve plus en 1 min qu'une relecture. 433 passages avaient surtout enrichi l'anglais.
- Décision laissée ouverte : le +/- d'une joueuse exclue compte le but encaissé pendant son exclusion (elle est hors de l'eau) : convention, aucune règle officielle trouvée.
- Tests : 5 fichiers ajoutés ; 1 valeur attendue corrigée (P1-895, mauvaise traduction). CI GitHub VERTE sur `agent/p1-891` (da98810) puis `agent/p1-896` (5521a3e) avant chaque avance de main.
- Avancement estimé (dépôt) : fichier unique ~98 % · multi-fichiers ~98 % · YouTube ~96 % (inchangé : images SYNTHÉTIQUES pour la vidéo ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain ; ce passage est déjà fusionné dans `agent/fusion-match-complet`, 7aa7546, 1 519 tests ciblés verts en local, CI complète lancée, à lire) ; à défaut : même sonde de mots pour l'espagnol / l'italien des
  journaux d'actions, et pour la feuille de match FFN (PDF) ; prolongations absentes du règlement FFN.


### 2026-12-21 ~14:40–15:30 UTC (passage 435)
- Audit : CI de main verte (4425bfb), CI de `agent/fusion-match-complet` verte (7aa7546). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions
  humaines. Lu au passage : le plan de nuit du projet Claude (lecteur de numéros du PC, serveur local arrêté) ne concerne pas `main`.
- Angle : poursuite de la sonde du passage 434, mais sur TOUT ce qu'écrit un club : mots (espagnol, italien, français), en-têtes, colonne équipe, chrono, noms de fichiers,
  puis MISES EN PAGE de tableur.
- **P1-897** à **P1-904**, **P0-905** : voir les items. Les plus utiles : P0-905 (titre dans un classeur Excel), P1-900 (« Nous / Adversaire »), P1-901 (« Type d'action »),
  P1-902 (« Nb buts », « N° de bonnet »), P1-904 (feuille de marque « Blancs / Bleus »).
- LEÇON : l'estimation « fichier unique ~98 % » était trop haute : une feuille de totaux Excel ordinaire (titre, « N° de bonnet », « Nb buts ») était refusée ou vidée. Tester
  avec de vrais classeurs (openpyxl s'installe : `uv pip install openpyxl`), pas seulement des CSV propres.
- Sondes réutilisables : une liste de cases ou d'en-têtes, une ligne imprimée par essai (voir les paramètres des tests `*_p1_897` à `*_p1_904`).
- Tests : 7 fichiers ajoutés ; aucun test existant modifié. Une régression du passage attrapée par un test existant (« Gol en contra » = but encaissé, lu un moment comme but de
  contre-attaque) : « contra » seul est refusé avec la raison. Suite locale complète : 5 893 passés, 55 ignorés, seuls les 5 échecs d’environnement connus (Tesseract / polices). CI GitHub VERTE sur `agent/p0-905` (658a663) avant l’avance de main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % (réévalués à la baisse malgré les corrections : d'autres mises en page réelles restent à essayer) ·
  YouTube ~96 % (inchangé : images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; à défaut : même sonde de mises en page (une ligne par période et par joueuse, tableau croisé actions × joueuses avec
  bâtons « III », cellules « 3 (dont 1 pen.) »), exports réels de logiciels ; règle FFN des prolongations.
- `agent/fusion-match-complet` (P0-887) : `main` de ce passage y est fusionné (fcde665), 2 099 tests ciblés verts en local, CI complète lancée, à lire au prochain passage.


### 2026-12-21 ~15:40–16:30 UTC (passage 436)
- Audit : CI de main verte (658a663). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : MISES EN PAGE réelles de tableur (suite du passage 435) : une soixantaine de petites feuilles écrites comme un club les écrit, une ligne imprimée par essai.
- **P0-906** à **P1-921** : voir les items. Les plus graves : P0-914 (buts d'équipe doublés en silence) et P0-918 (joueuses adverses données à notre équipe), puis P0-906 (1er quart pris pour le match) et P0-911 (cases fusionnées).
- LEÇON : chercher d'abord les résultats FAUX sans avertissement (joueuse en trop, total doublé), pas seulement les refus. Un refus se voit, un double comptage non.
- LEÇON : 3 régressions du passage attrapées par des tests existants (journal anglais avec « Assist », export XML sans période, passeuse = buteuse) : corrigées, aucun test modifié.
- Tests : 5 fichiers ajoutés, aucun test existant modifié. CI GitHub VERTE sur `agent/p1-917` (2eca896) avant la 1re avance de main ; P0-918 à P1-921 : CI
  VERTE sur `agent/p0-918` (7c24fe6) avant la 2e. Suite locale : seuls les échecs d'environnement connus (moteur de lecture / Tesseract).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % (inchangé : chaque sonde de mises en page trouve encore des cas) · YouTube ~96 % (images SYNTHÉTIQUES ; en
  ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; à défaut : même sonde sur les JSON / XML d'autres logiciels et sur un fichier par joueuse (« 5 Ana.csv » :
  importé, mais sans joueuse), tableau d'équipes avec une colonne par équipe ET par période, journal sans chrono (aujourd'hui refusé), règle FFN des prolongations.
- `agent/fusion-match-complet` (P0-887) : `main` de ce passage y est fusionné sans conflit (c80636f), 2 874 tests ciblés verts en local, CI complète lancée, à lire au prochain passage.


### 2026-12-21 ~16:40–17:35 UTC (passage 437)
- Audit : CI de main verte (2eca896). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : suite des sondes de mises en page (passages 435 et 436), par la vraie route d'import, en cherchant d'abord les chiffres FAUX sans avertissement.
- **P0-922** à **P1-934** : voir les items. Les plus graves : P0-922 (un quart pris pour le match), P0-932 (plusieurs matchs additionnés), P0-926 (journal sans temps refusé).
- LEÇON : après chaque nouvelle lecture permissive, relancer une sonde « faux silencieux » sur les fichiers VOISINS (saison, plusieurs matchs, mi-temps, colonne « Nombre ») :
  la première version de P0-926 comptait « But ; 3 » pour un seul but et lisait « 3 » comme un bonnet ; trouvé par la sonde, pas par les tests.
- Tests : 5 fichiers ajoutés, aucun test existant modifié. Suites locales ciblées : 3 298 passés, 22 ignorés ; seuls échecs, ceux de l'environnement (moteur de lecture absent).
  CI GitHub VERTE sur `agent/p0-922` (8a9fd6c), `agent/p1-927` (38c5706) puis `agent/p1-933` (3175b69), chaque fois avant l'avance de main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % (inchangé : chaque sonde trouve encore des cas) · YouTube ~96 % (images SYNTHÉTIQUES ; en
  ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P2-935 à P2-937 ; puis la même sonde « faux silencieux ».
- `agent/fusion-match-complet` (P0-887) : `main` de ce passage y est fusionné sans conflit, 3 203 tests ciblés verts en local, CI complète lancée, à lire au prochain passage
  (celle du passage 436, c80636f, est verte).


### 2026-12-21 ~17:40–18:35 UTC (passage 438)
- Audit : CI de main verte (3175b69), CI de `agent/fusion-match-complet` verte (294af75). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : suite des sondes « faux silencieux », étendue à UN MATCH EN PLUSIEURS FEUILLES (mi-temps, quarts, onglets d'un classeur) et aux notes de téléphone.
- **P2-935** à **P2-937**, **P1-938** à **P1-943**, **P0-944**, **P0-945**, **P1-947** à **P2-951** : voir les items. Les plus graves : P0-944 (1re mi-temps prise pour le match, buts de
  la 2e jetés comme doublons), P0-945 (classeur ordinaire « Joueuses » + « Infos » refusé), P1-938 (but annulé compté).
- LEÇON : essayer un CLASSEUR complet comme un club le tient (onglet d'infos, onglet de bilan), pas seulement une feuille : P0-945 existait depuis le début.
- LEÇON : une règle déjà testée peut contredire une amélioration (P2-516 : feuilles par joueuse « p1.csv » jamais additionnées sans déclaration). 4 tests existants l'ont attrapé ;
  le code a été ramené à la règle, aucun test modifié. Lancer `tests/test_*period*`, `test_box_*`, `test_team_*` avant de pousser une branche.
- Tests : 2 fichiers ajoutés, aucun test existant modifié. Suite locale complète avant correction : 6 243 passés, 8 échecs (4 d'environnement, moteur de lecture
  absent ; 4 vrais, corrigés puis relancés avec 1 480 tests ciblés verts).
  CI GitHub VERTE sur `agent/p1-938` (d7efca2, puis 20fafdb) avant chaque avance de main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % (chaque sonde trouve encore des cas) · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué
  par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; restes de P2-936 ; sonde de classeurs réels (onglet « Effectif » dont les noms sont perdus, un onglet par équipe et par quart,
  formules sans valeur), journaux à deux observatrices avec temps.
- `agent/fusion-match-complet` (P0-887) : le code de ce passage y est fusionné sans conflit (d31208c), 1 180 tests ciblés verts en local, CI complète lancée, à lire au prochain passage.


### 2026-12-21 ~18:40–19:25 UTC (passage 439)
- Audit : CI de main verte (20fafdb), CI de `agent/fusion-match-complet` verte (d31208c). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : restes du passage 438 (effectif, onglet par équipe et par quart, formules sans valeur), vocabulaire des clubs, puis ESSAIS DIFFÉRENTIELS : un match tiré au hasard, écrit sous
  toutes ses formes, comparé à un comptage indépendant.
- **P1-952** à **P1-964** : voir les items. Les plus graves : P0-958 (arrêts de la gardienne lus comme des buts, sans un mot), P0-956 (« But 6m » absent du score), P0-953.
- LEÇON : l'essai différentiel trouve en une minute ce que les sondes à l'œil ne voient pas (P1-963). Résultat après correction : 150 matchs × 16 formes de journal, 60 matchs avec passeuses,
  gardiennes, situations, prolongations et tirs au but × 4 formes, 60 feuilles par joueuse × 13 formes : aucun écart, hors le cas voulu « un fichier par équipe sans situation » (P1-345).
- LEÇON : une lecture permissive nouvelle peut avaler un fichier voisin : « buts.csv » (bonnet, nom, équipe) aurait été pris pour un effectif et ses buts perdus ; testé.
- Tests : 5 fichiers ajoutés, aucun test existant modifié. Suite locale complète : 6 304 passés, 24 ignorés, 4 échecs d'environnement connus (moteur de lecture absent). CI GitHub VERTE sur
  d51799d, c199833, 58ab6a7 et 1e1d5c9. CI : environ 18 min par passage aujourd'hui (3 min avant) : pousser la branche tôt.
- ERREUR DU PASSAGE : c199833 (P0-958) a été poussé sur main à 19:02, AVANT la fin de sa CI (verte à 19:16) : la branche locale `agent/p1-952` avait avancé avec un deuxième commit et
  c'est son nom qui a été poussé. Sans conséquence. RÈGLE : pousser l'identifiant du commit validé (`git push origin <sha>:refs/heads/main`), jamais un nom de branche.
- Vérifiés en plus, aucun écart : exports XML Sportscode (60 matchs × 3 formes), temps de jeu et +/- (80 matchs avec entrées et sorties).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530). Non réévalué à la hausse :
  P0-958 existait depuis le début.
- Prochaines priorités : P0-886 / P0-887 (humain) ; même essai différentiel sur le RAPPORT
  affiché (chiffres de la page comparés aux exports) ; feuille par joueuse « Q1 ; Q2 ; Q3 ; Q4 ; Total » sans dire de quelle statistique il s'agit : non lue, sans dire comment l'écrire ;
  un fichier Excel à un seul onglet nommé « 5 Ana » : c'est le nom du fichier qui est lu.


### 2026-12-21 ~19:40–20:20 UTC (passage 440)
- Audit : CI de main verte (1e1d5c9). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : essai différentiel sur la page affichée (priorité du passage 439), puis feuilles par joueuse découpées par quart-temps.
- **P1-965** à **P1-975** : voir les items. Le plus grave : P0-969 (un but par joueuse quel que soit le nombre écrit), présent depuis P1-959.
- LEÇON : une lecture « une ligne = une action » est dangereuse dès que la feuille a d'autres colonnes de nombres non lues.
- LEÇON : le rapport codé était juste (aucun écart de calcul sur 240 matchs) ; les erreurs restantes sont dans la LECTURE des fichiers et les phrases autour des chiffres.
- Tests : 5 fichiers ajoutés, aucun test existant modifié. Suite locale complète : 6 340 passés, 56 ignorés, 4 échecs d'environnement connus (moteur de lecture
  absent). CI GitHub VERTE sur `agent/p1-965` (c18b3fd) puis sur `agent/p1-973` (b672d94), chaque fois avant l'avance de main (identifiant de commit poussé, pas un nom de branche).
- `agent/fusion-match-complet` (P0-887) : `main` de ce passage y est fusionné sans conflit (d43aa1d), 170 tests ciblés verts en local, CI complète lancée, à lire au prochain passage
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; feuilles PAR JOUEUSE « Q1.csv » … « Q4.csv » sans période
  déclarée : la règle P2-516 garde le 1er quart comme score du match, avec un avertissement seulement (à revoir : ne pas afficher de score) ; « Temps de jeu » par quart (minutes) non additionné.


### 2026-12-21 ~20:40–21:40 UTC (passage 441)
- Audit : CI de main verte (b672d94), CI de `agent/fusion-match-complet` verte (d43aa1d). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : priorité du passage 440 (temps de jeu par quart), puis sonde « faux silencieux » sur le TEMPS DE JEU et les écritures de cases (formats, coches, Excel).
- **P1-976**, **P1-977**, **P2-978**, **P2-979**, **P1-980** à **P1-983** : voir les items. Les plus graves : P1-981 (Excel : temps de jeu au format heure lu 0,017 min sans un mot),
  P1-980 (« 24'35 » : joueuse refusée, buts compris), P1-982 (« ✓✓ » lu comme case vide).
- Décision NON prise (laissée) : feuilles PAR JOUEUSE « Q1.csv » … « Q4.csv » sans période déclarée. Les additionner contredirait 2 tests explicites (P2-516 : « p1.csv » sans
  déclaration jamais additionné ; P0-944 : « une seule feuille du match » dit) ; refuser l'import les contredirait aussi. Le point à vérifier le dit déjà. À trancher par un humain
  (piste : additionner seulement les noms stricts « Q1 »…« Q4 », comme les onglets P2-804, et mettre ces deux tests à jour).
- LEÇON : un test existant (`is_box_score("equipe,joueur,minutes")` faux) interdit une feuille de temps de jeu SEULE ; l'avoir autorisée cassait aussi la lecture de tableaux empilés
  (exclusions perdues, trouvé par sonde avant le test). Temps de jeu seul : dit, jamais lu.
- Tests : 8 fichiers ajoutés, aucun test existant modifié. Suites ciblées locales (2 254 tests) vertes ; suite complète locale : seuls les échecs d'environnement connus.
  CI GitHub VERTE sur `agent/p1-976` (a4621bb) et `agent/p1-977` (ca87b4e), puis `agent/p1-981` (d52d145), `agent/p1-982` (b293c98) et `agent/p1-983` (e57a3a7) : chacun poussé sur main par identifiant après sa CI verte.
  Suite complète locale : 6 347 passés, 56 ignorés, 4 échecs d'environnement connus (moteur de lecture absent).
- `agent/fusion-match-complet` (P0-887) : e57a3a7 y est fusionné sans conflit (53735cf), 99 tests ciblés verts, CI lancée.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; décision Q1.csv … Q4.csv ci-dessus ; « Tirs subis Q1 … » et « Penalties Q1 » (non lus, dits) ; même sonde de formats de
  cases sur les JOURNAUX (chrono « 7'15 », « 7 min 15 », heure de tableur « 0:07:15 » en CSV).


### 2026-12-21 ~21:40–22:50 UTC (passage 442)
- Audit : CI de main verte (b293c98). Passage 441 encore en cours au départ (journal pas encore écrit) : angle choisi loin du sien (feuilles par quart) et item
  P1-990 marqué « EN COURS » puis poussé tout de suite. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : ESSAI DIFFÉRENTIEL sur la LECTURE DU TABLEAU (entrées 1/2/3) : 300 matchs tirés au hasard, lectures bruitées (3 % d'erreurs isolées), en une vidéo ou en
  2 à 4 vidéos (`aggregate_captures`), buts proposés comparés à la vérité.
- **P1-990**, **P1-991**, **P2-992** : voir les items. Le plus grave : P1-990 (b), un but adverse PERDU quand une lecture isolée le précédait ; P1-991 : un but jamais
  marqué COMPTÉ en fin de vidéo (deux pics pris pour un ralenti).
- LEÇON : sans bruit, l'agrégation de plusieurs vidéos était exacte (300/300) ; tout venait des lectures isolées. Un test existant (truth gate v7) a refusé la première
  version de P2-992 (fusion de la fenêtre) : ramenée à un simple renvoi, aucun test modifié.
- Tests : 1 fichier ajouté (8 tests), aucun test existant modifié. Suites ciblées (3 255 tests : tableau, buts, ralentis, parties YouTube) : seuls les 4 échecs
  d'environnement connus (moteur de lecture absent). CI GitHub VERTE sur `agent/p1-990` (81b0deb) puis `agent/p1-991` (4aa68e5) avant chaque avance de main ;
  P2-992 : CI lancée sur `agent/p2-992`, poussé sur main seulement si verte (sinon à reprendre au prochain passage).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; même essai différentiel avec d'autres bruits (chiffre « 1 » perdu → 11 lu 1, période mal lue, chrono figé,
  tableau masqué 30 s) ; motif ralenti / pic sans chrono (reste de P2-992) seulement avec une vraie vidéo annotée.

### 2026-12-21 ~22:40–23:15 UTC (passage 443)
- Audit : CI de main en cours au départ (4aa68e5, précédente verte). P1-990 marqué EN COURS par le passage 442 (encore actif) : angle différent pris (imports de feuilles).
- **P1-1000** (sonde des chronos et périodes de journal, CSV et Excel : 23 + 25 + 10 écritures) : seul défaut, « 00:07:15,3 », corrigé. **P1-1001** : décision « Q1.csv … Q4.csv »
  par joueuse (laissée par le passage 441) prise : additionnés comme les onglets ; « p1.csv » inchangé (P2-516). Sonde des fichiers voisins après cette lecture permissive (Q + total,
  Q + journal, Q + total contradictoire, journaux par quart sans colonne période sous 4 nommages) : aucun écart.
- « Tirs subis Q1 … », « Penalties Q1 … », « Exclusions subies », « Fautes provoquées » : non lus, et dits — comme les colonnes uniques du même nom (ambiguës) : laissé.
- Tests : 2 fichiers ajoutés ; 1 assertion de P0-944 remplacée par une plus forte (totaux additionnés). 834 tests d'import ciblés verts en local. CI GitHub VERTE sur `agent/p1-1000`
  (9ef9bff) et `agent/p1-1001` (491e66d) ; rebasés sur c8ff9af (P2-992, code sans rapport : backlog seul en conflit), 23 tests ciblés verts, poussés par identifiant (93479fd).
- `agent/fusion-match-complet` (P0-887) : main (4aa68e5) fusionné, conflit sur le backlog seul (version de main gardée), 85 tests ciblés verts, CI lancée (a3a2aa8).
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; les feuilles et journaux d'import sont maintenant très robustes aux sondes (plusieurs passages sans défaut grave) :
  préférer des sondes différentielles sur la VIDÉO (fichier unique, plusieurs fichiers vidéo) et sur les sections avancées du rapport (supériorités, possessions).

### 2026-12-21 ~23:40 – 2026-12-22 ~00:40 UTC (passage 444)
- Audit : CI de main verte (93479fd). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : suite de l'essai différentiel du tableau (passage 442) avec d'AUTRES bruits, en une vidéo et en 3 vidéos (100 matchs chacun) : chiffre perdu (12 lu 2) ou
  ajouté (2 lu 12), période mal lue (5 %), chrono figé, tableau masqué 30 s / 1–4 min, confusions 1↔7 / 3↔8 / 5↔6, scores inversés, rafale fausse de 3 images, mélange.
- **P1-1010** (périodes mal lues de près : but perdu), **P1-1011** (même but compté deux fois quand le démenti tombe dans la vidéo suivante), **P2-1012** (but adverse
  perdu après une rafale fausse en fin de vidéo), **P1-1013** (vidéos qui se recouvrent : but compté deux fois). Voir les items.
- Sans défaut : chiffres perdus / ajoutés, chrono figé ou lu, tableau masqué (un masque jusqu'à la fin de la vidéo cache le but : rien à lire, normal), inversions et
  confusions (fenêtres à vérifier seulement). Restes connus et voulus (P0-867) : rafale fausse suivie seulement de l'ancien score jusqu'à la fin de la vidéo = but compté.
- Tests : 2 fichiers ajoutés (11 tests), aucun test existant modifié. Suites ciblées locales (4 400 à 5 000 tests) : seuls les échecs d'environnement connus.
  CI GitHub VERTE sur `agent/p1-1010` (8dc39bd) puis `agent/p2-1012` (8475684), poussés sur main par avance rapide ; P1-1013 : CI VERTE sur `agent/p1-1013` (05279f5), poussé
  sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; reste de P1-1013 (recaler les instants d'une vidéo qui recouvre la précédente par le chrono lu) ; sondes
  différentielles sur les sections avancées du rapport (supériorités, possessions) à partir de journaux d'événements tirés au hasard.

### 2026-12-22 ~00:40–01:10 UTC (passage 445)
- Audit : CI de main verte (8475684), 05279f5 en cours au départ (vert sur sa branche). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : priorité du passage 444 — essai différentiel sur les sections avancées (supériorités, infériorités, contre-attaques, transitions, moment du tir, exclusions
  suivies d'un but, fautes graves, feuilles par joueuse, phrase « x/y supériorités » du rapport) : 250 matchs tirés au hasard × 4 formes de codage (complet, sans
  possessions, tirs sans situation, possessions sans issue), avec rebonds 6c5, exclusions simultanées, fautes offensives, supériorité écoulée sans tir, exclusions de
  fin de période jouées à la période suivante, contre-attaques après perte.
- **P1-1020** (63 % des matchs codés avec possessions : occasions de supériorité gonflées), **P2-1021** (but à égalité après la fin de l'exclusion compté en
  supériorité), **P1-1023** (passe décisive perdue). Les deux P1 ont la même cause : possession adverse triée avant le tir / but de la même seconde.
- Le générateur est gardé en test (`tests/test_powerplay_differential_p1_1020.py`, 40 matchs × 4 formes, 3 s) : il échoue sur main d'avant ce passage.
- LEÇON : la plupart des écarts du premier tirage venaient du GÉNÉRATEUR (possession de 43 s, tir hors fenêtre d'exclusion codé 6c5) : vérifier chaque écart à la
  main avant de corriger le code.
- Tests : 4 fichiers ajoutés, aucun test existant modifié. Suite complète locale : 6 437 passés, 24 ignorés (les 4 échecs d'environnement connus désélectionnés).
  CI GitHub VERTE sur `agent/p1-1020` (fc3f0f5) et `agent/p1-1023` (4e0e707, contient les 4 commits) ; 4e0e707 poussé sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; même essai différentiel étendu aux passes (réseau, plaque tournante), au temps de jeu / +/- avec entrées et
  sorties, et à la durée moyenne de possession ; reste de P1-1013 (recaler une vidéo qui recouvre la précédente par le chrono lu : champs `period` /
  `clock_seconds` des observations ; risque de décalage faux si le chrono est arrêté, à faire avec plusieurs lectures concordantes).

### 2026-12-22 ~01:40–02:30 UTC (passage 446)
- Audit : CI de main verte (4e0e707). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : priorité du passage 445 — essai différentiel du temps de jeu et du +/- (entrées / sorties) puis de la durée moyenne de possession.
- **P1-1030** (+/- de la remplaçante qui marque à la seconde de son entrée), **P1-1031** (durée de possession avec une seule équipe codée : 35 s au lieu de 20 s),
  **P1-1032** (bonnets « #7 » / « 07 » / « 7 » = trois joueuses dans le codage de la page : réseau de passes éclaté).
- LEÇON (confirmée) : 4 des 6 premiers écarts venaient du générateur (remplaçante « dans l'eau » avant son entrée différée, entrée et sortie de la même joueuse à la
  même seconde) : vérifier chaque écart à la main.
- Tests : 2 fichiers ajoutés (8 tests), aucun test existant modifié ; suites ciblées locales (lineup / consistency / possession : 1 384 tests) vertes.
  Suite complète locale : 6 444 passés, 24 ignorés (échecs d'environnement connus désélectionnés). CI GitHub VERTE sur `agent/p1-1031` (c908d7b, contient P1-1030)
  et `agent/p1-1032` (b43bc64), poussés sur main par avance rapide. La CI prend maintenant ~20 min par exécution : la lancer tôt.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; essai différentiel des passes (réseau, plaque tournante, passes ratées / interceptées) ;
  reste de P1-1013 (recaler une vidéo qui recouvre la précédente par le chrono lu) ; moyenne de saison des durées (P1-1031 RESTE).

### 2026-12-22 ~02:40–03:30 UTC (passage 447)
- Audit : CI de main en cours au départ (b43bc64, verte ensuite). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : priorités du passage 446 — essai différentiel des passes, moyenne de saison des durées (reste de P1-1031), recouvrement de vidéos (reste de P1-1013).
- **P1-1040** (passes : 60 matchs × 7 formes, AUCUN écart ; générateur gardé en test), **P2-1041** (réseau dessiné limité à 14 liaisons sans le dire),
  **P1-1042** (durée moyenne de saison pondérée par les possessions mesurées), **P1-1043** (recouvrement de deux vidéos mesuré par le chrono lu, dit dans le
  rapport ; instants non déplacés : ils servent à rejouer la vidéo).
- Vérifié sans défaut : une vidéo importée en plusieurs fichiers qui se recouvrent (vidéo assemblée) : le moteur d'une vidéo compte déjà le but une seule fois.
- Tests : 3 fichiers ajoutés, aucun test existant modifié. Suite complète locale : 6 463 passés, 24 ignorés, 4 échecs d'environnement connus (moteur de lecture absent).
  CI GitHub VERTE sur `agent/p1-1040` (a9d49e7 puis 6c30ad3), chacun poussé sur main par identifiant.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; lecture directe des PDF officiels (World Aquatics / FFN, P2-110 : refusés avec marche à suivre) dès qu'un vrai
  PDF de test est disponible ; essai différentiel des gardiennes (arrêts par situation / zone, relances) et des exclusions définitives (3e faute, brutalité).
- `agent/fusion-match-complet` (P0-887) : main (2e78019) y est fusionné sans conflit, 26 tests ciblés verts en local, CI complète lancée, à lire au prochain passage.

### 2026-12-22 ~03:40–04:35 UTC (passage 448)
- Audit : CI de main verte (6c30ad3), CI de `agent/fusion-match-complet` verte (47b52b0). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : priorité du passage 447 — essai différentiel des gardiennes (arrêts d'équipe, par gardienne, par situation, par zone, relances) et des exclusions définitives
  (3e faute, brutalité, remplaçante), avec temps de jeu et +/- ; puis suite des temps morts.
- **P1-1050** (brutalité lue en deux lignes = deux fautes personnelles : « 3 ⛔ » et « 3e faute personnelle » à tort), **P1-1051** (temps mort « suivi d'un tir » avec
  une attaque adverse entre les deux, codage sans possessions). Le reste du générateur (5 formes, 200 matchs) : AUCUN écart.
- Tests : 2 fichiers ajoutés ; 1 test existant ajusté (P2-34 : tir adverse déplacé après le tir compté, assertions inchangées, voir P1-1051). Suite complète locale
  (P1-1050) : 6 462 passés, 24 ignorés (échecs d'environnement connus désélectionnés) ; tests ciblés temps morts : 251 verts. CI GitHub VERTE sur `agent/p1-1050`
  (7a05cbf) et `agent/p1-1051` (56d8a27), chacun poussé sur main par identifiant.
- `agent/fusion-match-complet` (P0-887) : main (56d8a27) fusionné sans conflit, 63 tests ciblés verts, CI lancée, à lire au prochain passage.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; règle « exclusion + penalty » (P1-743 : une ou deux fautes personnelles ?) à confirmer dans le règlement WA ;
  essai différentiel des contres / interceptions / sprints par période et des prolongations (durée non réglée = 8 min supposées, dite dans la méthode).

### 2026-12-22 ~04:40–05:40 UTC (passage 449)
- Audit : CI de main verte (56d8a27). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : priorités du passage 448 — essai différentiel des contres / interceptions / sprints avec prolongations, règle « exclusion + penalty », puis séance de
  tirs au but.
- **P1-1060** (aucun écart, générateur gardé en test ; contrôles de cohérence : aucune fausse alerte sur 1 000 matchs valides), **P1-1061** (exclusion + penalty =
  une faute personnelle, règle WA vérifiée), **P2-1062** (séance de tirs au but incomplète / tirs en trop).
- LEÇON (confirmée) : les premières alertes de cohérence venaient du GÉNÉRATEUR (prolongations sans égalité) : vérifier chaque écart à la main.
- Tests : 3 fichiers ajoutés ; 1 test existant ajusté (P1-55 : données d'une séance non terminée remplacées, assertion inchangée). Tests ciblés (fautes, séances :
  400 tests) verts en local ; CI GitHub VERTE sur `agent/p1-1061` (12a9b1f) et `agent/p2-1062` (7fabd76, 1re exécution rouge : pluriel « tir(s) » refusé par le contrôle P3-22, corrigé), poussées sur main par avance rapide ; suite complète locale (P1-1061, 22 min en tâche de fond : plus de 10 min, la lancer avec nohup) : 6 471 passés, 24 ignorés.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; interceptions sans perte adverse codée (une interception = un ballon perdu par l'adversaire ? à trancher
  avec les définitions des feuilles WA avant de toucher aux pertes) ; format de séance réglable (3 tireuses chez les jeunes) si une feuille réelle le montre.

### 2026-12-22 ~05:40–06:30 UTC (passage 450)
- Audit : CI de main en cours au départ (12a9b1f, puis 7fabd76 du passage 449 qui finissait sans marque « EN COURS » : rebase avec conflit sur le backlog seul,
  les deux versions gardées). P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : essai différentiel MULTI-FICHIERS (entrée 2) : le même match tiré au hasard découpé en 17 formes (recouvrement Q1-3 / Q2-4, tiers, CSV + Excel, onglets doublés,
  lettres A/B inversées déclarées, équipe × quart, quart_équipe, équipe × mi-temps, classeur par équipe, onglets équipe × quart, sans colonne équipe, « nous / adversaire »,
  noms de quart variés « 1er quart » / « Période 1 » / « QT4 » / « 1st quarter », sans colonne quart, journaux sans temps par quart / équipe) comparé au fichier unique ou
  au fichier par équipe.
- **P1-1070** (feuilles d'une équipe découpées : situations fausses dans les deux sens), **P2-1071** (même feuille, colonnes dans un autre ordre / synonymes),
  **P2-1072** (mode « Ajouter » quart par quart ≠ import en une fois : NON corrigé, ambigu sans la forme d'origine, piste notée).
- Sans défaut : tout le reste. Comportements voulus revus : deux staffs à ±1 s = signalé « peut-être N buts de trop », rien retiré ; « Temps » seul refusé (P2-357).
- Tests : 1 fichier ajouté (17 tests), aucun test existant modifié ; ciblés (analytics + P1-963 + P0-918 : 1 227) verts. Suite complète locale : 6 480 passés, 24 ignorés (échecs d'environnement connus désélectionnés). CI GitHub VERTE sur `agent/p1-1070` (375e929 puis a6b5214), poussé sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P2-1072 (garder la forme des feuilles avec le codage) ; essai différentiel des fichiers de stats + feuille de
  totaux par joueuse / par équipe importés ensemble (box score + actions), et de l'effectif (noms) importé à côté.

### 2026-12-22 ~06:40–07:30 UTC (passage 451)
- Audit : CI de main verte (7fabd76). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
- Angle : priorités du passage 450 — P2-1072 (forme des feuilles gardée avec le codage), puis essai différentiel actions + feuille de totaux par joueuse +
  effectif, et « Ajouter » fichier par fichier (quarts, mi-temps, équipe × mi-temps, feuilles par joueuse d'un quart, ordre d'import des noms).
- **P2-1072** (corrigé), **P2-1080** (nom de la provoqueuse), **P2-1081** (noms selon l'ordre d'import), **P1-1082** (2e mi-temps seule fondue dans Q1/Q2),
  **P1-1083** (feuille d'un quart lue comme le match sans un mot).
- Sans défaut : comparaison feuille / codage (200 matchs, 17 colonnes), quarts / mi-temps ajoutés un par un après correction (200 matchs, tous ordres).
- LEÇON (confirmée) : le premier « défaut » des noms venait du GÉNÉRATEUR (« Joueuse A8 » : un chiffre n'est pas un nom) ; et une réécriture du codage par
  une feuille seule cassait P3-524 → corriger à la lecture plutôt qu'en réécrivant des données enregistrées.
- Tests : 4 fichiers ajoutés, aucun test existant modifié. Suite complète locale (P2-1072) : 6 509 passés, 24 ignorés (échecs d'environnement connus
  désélectionnés) ; ciblés de chaque item verts (1 000 à 2 000 tests). CI GitHub VERTE sur `agent/p2-1072` (469cc14), `agent/p2-1080` (2565422), `agent/p1-1082` (5e7cf66, contient P2-1081) et `agent/p1-1083` (c7eea6e), chacune poussée sur main par avance rapide.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~97 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; piste P1-1083 (période des feuilles par joueuse gardée pour additionner les quarts ajoutés un par un) ;
  même essai « Ajouter » pour les tableaux de totaux PAR ÉQUIPE par période (P2-798) ; interceptions sans perte adverse codée (définition à trancher).

### 2026-12-22 ~07:40–08:40 UTC (passage 452)
- Audit : CI de main en cours au départ (c7eea6e, verte ensuite). Aucun item marqué EN COURS. P0-886 / P0-887 / P1-530 / P1-534 / PR #111 : décisions humaines.
  Le dépôt a été renommé `azertyuiop95200/aquametric-Waterpolo` (majuscule) : l'ancien nom redirige, `gh api` et `git push` marchent.
- Angle : priorités du passage 451 — piste P1-1083 (périodes ajoutées une par une), même essai pour les tableaux PAR ÉQUIPE, puis interceptions sans perte.
- **P1-1090** (feuilles par joueuse d'un quart / d'une mi-temps ajoutées une par une : additionnées quand toutes sont là ; dit tant qu'il en manque, à l'import,
  dans le bandeau et dans la section « Feuille de match importée »), **P1-1091** (même chose pour les tableaux d'équipes ; « MT1.csv » seul désormais dit),
  **P2-1093** (interceptions avec / sans perte adverse mélangées : signalé, rien d'ajouté). **P1-1092** essayé puis retiré (contredit un test voulu, décision
  humaine notée).
- Sondes : 40 matchs × ordre au hasard (feuilles par joueuse) et 40 (tableaux d'équipes) : résultat identique à l'import ensemble.
- Tests : 3 fichiers ajoutés, aucun test existant modifié. Suite complète locale (P1-1090) : 6 572 passés, 24 ignorés (échecs d'environnement connus
  désélectionnés) ; ciblés (feuilles, tableaux, cohérence : 1 000 à 2 100 tests) verts. CI GitHub VERTE sur `agent/p1-1090` (d52308e) et `agent/p1-1091`
  (bb09f30), poussés sur main par avance rapide ; `agent/p2-1093` (1142ab9 puis a165e7c), poussés sur main.
- Avancement estimé (dépôt) : fichier unique ~97 % · multi-fichiers ~98 % · YouTube ~96 % (images SYNTHÉTIQUES ; en ligne : bloqué par P0-886 / P1-530).
- Prochaines priorités : P0-886 / P0-887 (humain) ; P1-1092 (humain) ; feuilles « équipe × quart » ajoutées une par une (« Granville Q1.csv » : seulement
  avec période déclarée aujourd'hui) ; note « partie du match » aussi pour les feuilles par joueuse importées AVEC des actions (chemin `sources`).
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
