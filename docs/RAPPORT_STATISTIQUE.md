# Rapport statistique AquaMetric (R8)

## Pourquoi le rapport R7 ne contenait aucune statistique

1. **Le pipeline s'arrêtait à la détection.** R1 → R7 ont amélioré la détection de têtes
   (36/43 → 41/43 repères) mais aucun module ne transformait ces détections en statistiques.
   Tous les services renvoient `statistical_use_allowed=False` : le rapport ne pouvait que
   lister des audits de détection.
2. **Aucune conversion image → bassin.** Les coordonnées restent en pixels normalisés, et la
   caméra fait des panoramiques : sans calibration ni compensation de mouvement, zones,
   distances et vitesses sont impossibles.
3. **Pas d'équipes fiables.** Les classes `cap_dark / cap_light / cap_red` sont des seuils fixes :
   sur les 4 images de contrôle, `cap_red` trouve 3 à 9 objets (peau, bras) pour 2 gardiennes, et
   `ball_candidate` sature à 12/12 à chaque image (bruit).
4. **Aucun événement de jeu.** Buts, tirs, exclusions, supériorités, possessions, temps de jeu :
   rien de tout cela n'est détectable de façon fiable par la vidéo actuelle (720p, caméra mobile).
   C'est pourtant le cœur des feuilles de stats (World Aquatics, LEN) attendues par un staff.
5. **Les agents horaires tournaient sans la vidéo** (`Q1_00.mp4`/`Q1_01.mp4` absents de l'archive,
   téléchargement Drive bloqué) : ils ne pouvaient que retravailler les mêmes 12 images.

## Ce que R8 ajoute

| Module | Rôle |
|---|---|
| `static/codage.html` | Codage vidéo rapide (raccourcis clavier, clic sur le demi-bassin pour la position du tir, export CSV). La vidéo reste en local. |
| `analytics/events.py` | CSV d'événements → stats équipe / joueuse : réussite par zone et par situation, supériorité/infériorité, possessions, contre-attaques, gardiennes, temps de jeu, +/-. |
| `analytics/pool.py` | Bassin réglementaire (25×20 femmes, 30×20 hommes), lignes 2/5/6 m, zones de tir, homographie image → mètres. |
| `analytics/camera_motion.py` | Compensation du panoramique (homographie de rotation estimée hors de l'eau) : **une seule** calibration manuelle de 4 points suffit pour toute la séquence. |
| `analytics/teams.py` | Équipes par k-moyennes des couleurs de bonnet (remplace les seuils fixes). |
| `analytics/spatial.py` | Bloc d'équipe (largeur, profondeur, surface), surnombre dans les 6 m, marquage, cartes d'occupation, vitesses/sprints (filtrage des sauts > 3 m/s). |
| `analytics/report.py` | Rapport HTML autonome : points clés automatiques, comparatif, score, cartes de tirs, situations, possessions, défense, joueuses (tableau triable), occupation, qualité des données. Clair/sombre. |
| `web_routes.py` | Blueprint Flask : `GET /codage`, `POST /rapport`. |

## Dans l'appli

- Page match → **Coder le match** (`/matches/{id}/codage`) : vidéo du match (ou fichier local), raccourcis clavier,
  clic sur le demi-bassin pour la position du tir, enregistrement automatique en base (table `match_stat_codings`)
  avec copie de secours dans le navigateur et contrôle de révision.
- Page match → **Rapport statistique** (`/matches/{id}/statistiques`) : rapport complet. Sans codage, il est construit
  à partir des événements vérifiés déjà saisis (chronologie approximée, signalée en bandeau).
- Export CSV : `/matches/{id}/statistiques.csv`.

## Ligne de commande (analyse vidéo avec calibration)

```bash
cd source
python -m analytics.cli --evenements match.csv --video Q1.mp4 --calibration calibration.json --sortie rapport.html
```

Format CSV : en-tête de `source/analytics/events.py`. Calibration : en-tête de `source/analytics/pipeline.py`.

## Consigne pour les agents horaires

Ne plus optimiser la détection de têtes isolément. Priorité : (1) coder un match complet et produire le rapport ;
(2) calibrer une image clé et lancer le suivi vidéo pour la section « Occupation » ; (3) n'améliorer la détection
que si la section « Qualité des données » montre un problème mesuré.

## R9 — les 12 familles statistiques

Le rapport ouvre sur un tableau de couverture (Mesuré / Partiel / Non mesuré) des 12 familles de la revue V3.1 :
buts ; tirs, cadrage, conversion ; passes, réussite, réseau ; possessions, pertes, durée ; gardiennes, arrêts,
relances ; défense, duels, pression ; fautes, exclusions, penalties ; supériorité, infériorité, transitions ;
temps de jeu, rotations ; distances, vitesses, charge ; jeu sans ballon, espaces ; choix de tir, alternatives, 3D.

Nouveaux codes : `passe` (reussie / ratee, joueur2 = receveuse), `duel` (gagne / perdu), `relance` (gardienne,
reussie / ratee), `faute` (faute ordinaire). Page de codage : bonnet de la passeuse, touche A, puis bonnet de la
receveuse (elle devient la passeuse suivante) ; Z passe ratée, D / X duel, R relance, O faute.

Nouvelles sections : dynamique par période, réseau de passes, choix de tir (buts réels vs taux de réussite du
match dans les mêmes zones), transitions (buts encaissés juste après une perte, contre-attaques), moment du tir
en 3D avec partenaires plus proches et libres (nécessite le suivi vidéo calibré et `video_s` sur les tirs).
