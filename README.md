# AquaMetric Water-Polo Intelligence — V12.1

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/azertyuiop95200/aquametric-Waterpolo)

AquaMetric is a FastAPI web application for water-polo analysis, scouting, player and coach intelligence, tactical preparation, competition planning, match simulation, and evidence-assisted video review.

## V12.1 highlights

- Responsive desktop/mobile interface with iPhone regression coverage, outside-tap menu closing and horizontally scrollable workspaces.
- Interface language support for English, French, Italian, Spanish and Russian with persisted preference.
- My Team workspace, calendars, competitions, matches, players, scouting and national-team intelligence.
- Unified Player Intelligence linking identity, transfers, match evidence, ratings, stats, shot preferences, video and provenance.
- Coach Intelligence profiles and team-dossier coach/transfer integrations.
- Transfer Watch grouped by year and transfer window, with arrivals/departures surfaced in team dossiers.
- France Intelligence, advanced metrics and evidence-based shot maps with minimum-sample safeguards.
- Tactical Chess / knowledge synthesis as a neutral tactical learning and reference module.
- Match Simulation with level hierarchy, historical-results weighting, home/away context, roster continuity and transfer/signing context.
- Deep Match Intelligence with role-aware player evaluations, tactical phases, evidence clips and confidence labels.
- Video Vision Lab with OpenCV pre-scan, scoreboard ROI/OCR, whistle candidates, autonomous candidate interpretation and evidence-linked reporting.
- Production security middleware, hidden public API documentation, origin checks, auth rate limiting and secure deployment settings.
- Multi-user isolation for private clubs, teams, match-derived player evaluations and latest-run autonomous reports.
- CI validation aligned across Python, Docker smoke and mobile/browser regression before integrated source is published.

## Video-analysis status

The current release can perform visual pre-scans, scoreboard OCR, audio whistle-candidate detection, quarter evidence and score-change/goal candidates on uploaded local video. These outputs remain evidence candidates until verified.

Reliable player identity, cap-number recognition, ball tracking, possession, passes, shot attribution, foul/exclusion classification and full tactical-shape recognition still require dedicated model layers. AquaMetric does not present those missing capabilities as verified AI results.

The legacy `/analysis/start` placeholder remains intentionally non-fabricating; the active workflow for owned video is **Vision Lab → automatic interpretation → verified events/report**.

## Saved coaching video sessions

In **Séances vidéo**, coaches can add analysis sequences or manually timestamped passages,
combine matches, reorder extracts, annotate each passage, save and reopen private sessions,
and present them with one player. Local video playback pauses at the selected endpoint;
YouTube embeds receive start/end timestamps. Export downloads the session plan as JSON,
not the video files. Selecting an extract does not verify an AI candidate.

Sessions are stored in the application database, with owner checks on every operation and
revision checks preventing stale updates. Media references are resolved from owned matches,
never from client-supplied playback URLs. Missing sources are reported in presentation mode.
The existing free Render configuration still uses temporary storage: sessions and uploads
are not guaranteed to survive redeployments until persistent storage is configured.

Validation: 326 Python tests passed, including new session CRUD, ownership, timestamp,
concurrent-update, export and template rendering tests. JavaScript syntax checked. Visual
browser verification was blocked by the browser environment's localhost restriction.

## Data and privacy model

- User-created clubs, teams, matches, uploads, generated evidence and match-derived evaluations are private to their owner.
- Shared scouting, official-data, transfer, coach and intelligence catalogues are application-wide reference data.
- Unified public/reference player profiles may combine shared scouting evidence with the signed-in user's own private match evaluations only.
- Historical/provisional rosters must not be silently presented as current confirmed rosters.
- Synthetic/demo data must remain clearly labelled. Missing information remains unavailable or provisional rather than being fabricated.

## Validation and delivery

GitHub Actions validates the integrated source before publication:

- full Python test suite;
- V12 route/security smoke checks;
- production Docker build and runtime smoke test;
- iPhone/mobile browser regression;
- live Render release-marker verification.

The integration patch is idempotent. Validation workflows apply the same integrated source, while the finalization workflow is the single publisher and only commits generated integration changes after green tests.

## Web deployment

The repository is prepared for a free Render demo. `render.yaml` configures ephemeral `/tmp` storage for the demo database, uploads and evidence. A release marker under `source/static/release.json` is used by the live verification workflow to confirm that the current build has reached Render.

The free instance is intended for preview/testing: local data can disappear after restart/redeploy, and heavy long-video analysis should not be treated as production-scale hosting.

## Tracking 3D (v1, décembre 2026)

Nouveau module **Tracking 3D** (`/tracking-3d`, démo publique `/tracking-3d/demo`) pour une vidéo filmée par une caméra fixe :

- calibration du bassin dans le navigateur (6 à 10 repères cliqués → modèle caméra complet, erreur de reprojection affichée et grille de contrôle superposée) ;
- détection des bonnets (deux équipes + gardiennes rouges) et du ballon, suivi multi-joueuses en mètres (Kalman + association hongroise, recollage des fragments, coupure aux échanges d'identité) ;
- lecture des numéros de bonnet (Tesseract, vote temporel, aucun numéro attribué deux fois au même instant) ;
- temps de présence (entrées/sorties, remplacements, exclusions), distance, vitesses, sprints, zones, possession ;
- ballon : possession, reconstruction 3D balistique des passes et tirs (hauteur, distance, vitesse de lancer, cadré), classement passe / perte / tir ;
- rapport : indicateurs, événements cliquables, visionneuse 3D sans dépendance externe, cartes de chaleur, vidéo annotée H.264, CSV / JSON.

**Trois chemins d'analyse** (page `/tracking-3d`) :

1. **Lien YouTube → Gemini** : vidéo YouTube *publique* lue directement par l'API Gemini (aucun téléchargement par AquaMetric), par tranches de 60 s découpées côté Gemini (`start_offset`/`end_offset`, 4 images/s). Actions qualifiées (buts, tirs, passes, pertes, fautes, exclusions, bonnets proposés). Nécessite `AQUAMETRIC_VIDEO_ACTIONS=1` et `GEMINI_API_KEY` ; réutilise le moteur YouTube direct (`services/youtube_direct_actions.py` : rythme par minute, modèles de secours, format des bornes).
2. **Fichier → Tracking 3D** : mesures physiques (ci-dessus).
3. **Les deux** : fusion sans double comptage (`source/tracking3d/fusion.py`) — alignement des chronologies (décalage saisi ou estimé), appariement d'une action tracking et d'une action Gemini de même famille, d'équipes compatibles, à ±1,5 s : une seule ligne « les deux » (mesures du tracking + qualification Gemini). Les contradictions d'équipe ne sont jamais fusionnées ni comptées deux fois ; les actions peu fiables sont listées mais non comptées ; numéros proposés pour les joueuses « ? » à partir des bonnets lus par Gemini sur les actions communes.

Anti-doublons côté Gemini : chaque action n'est retenue que par la séquence qui possède son instant (contexte de 2 s ignoré), dédoublonnage `canonical_actions`, reprise limitée aux séquences manquantes.

Code : `source/tracking3d/` (moteur, `youtube.py`, `fusion.py`), `source/tracking3d_routes.py` (web), tests `source/tests/test_tracking3d_v1.py` et `test_tracking3d_fusion.py`.
Validation sur vidéo synthétique avec vérité terrain : position ≈ 0,3 m, ballon en vol ≈ 0,12 m (hauteur ≈ 3 cm), vitesse de lancer ≈ 1,3 km/h, 20/20 événements bien classés en plan large ; numéros lisibles seulement à partir d'environ 7 px de rayon de bonnet (1080p / plan serré).
Limites : caméra fixe requise (suivi de caméra mobile expérimental), couleurs de bonnets à choisir, échanges d'identité non corrigés sans numéros lisibles. Sur l'hébergement gratuit, le segment analysé est limité à 90 s (`TRACKING3D_MAX_SEGMENT_S`) et les résultats sont temporaires.

