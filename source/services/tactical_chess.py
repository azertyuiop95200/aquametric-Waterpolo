DEFENCE_PLAYBOOK = {
    "press": {
        "label":"Défense pressing",
        "defensive_goal":"Fermer les lignes de passe propres, retourner les réceptrices dos au but et consommer le temps de possession.",
        "attack_counters":["Utiliser des démarquages disciplinés pour forcer les changements et créer la séparation.","Attaquer le duel individuel le plus faible après une circulation contrôlée d'un côté à l'autre.","Servir le centre par une passe mouillée quand la position avant est gagnée ; ne pas forcer de passe sèche sous pression.","Lâcher le ballon tôt quand une défenseure s'engage trop et jouer la passe suivante plutôt que de garder le ballon."],
        "defence_reply":["Maintenir la pression sur la porteuse avant d'aider : une aide sans pression ouvre la passe de sortie.","Annoncer les changements sur les démarquages et protéger d'abord le côté ballon.","Si le duel au centre se dégrade, passer volontairement au repli choisi plutôt que de s'effondrer en retard."],
        "video_evidence_needed":["orientation du corps de la réceptrice","pression sur la ligne de passe","position avant du centre","moment des changements"]
    },
    "drop_2_4": {
        "label":"Repli 2–4 / sur le centre",
        "defensive_goal":"Protéger le centre et concéder des décisions choisies au périmètre plutôt que des entrées au centre à forte valeur.",
        "attack_counters":["Déplacer le ballon avant que le repli soit en place et attaquer la défenseure qui revient.","Utiliser les mouvements de l'arc 2/3/4 et les passes latérales pour décaler le repli et ouvrir une ligne de tir.","Démarquer dans le dos de la défenseure qui se replie pour punir celle qui regarde le ballon et forcer un changement.","Se servir du centre comme écran / point de fixation même quand l'entrée directe est impossible."],
        "defence_reply":["Se replier à temps, pas après que le centre a déjà pris position.","Garder le tir de périmètre concédé sous un plan contrôlé de contre et de gardienne.","Récupérer pendant le vol du ballon ; ne pas rester enfoncée quand le ballon change de côté."],
        "video_evidence_needed":["origine du repli","prise de position du centre","espace côté faible","ligne de tir concédée"]
    },
    "m_zone": {
        "label":"M-zone",
        "defensive_goal":"Garder une défenseure qui protège le centre pendant que les défenseures écartées contrôlent trois attaquantes du périmètre et les lignes de tir.",
        "attack_counters":["Étirer les défenseures écartées par la largeur et des renversements rapides ; éviter la possession statique au périmètre.","Démarquer dans l'espace créé quand une défenseure écartée se tourne vers le ballon.","Monter au poste haut ou ressortir pour obliger la défenseure en zone à choisir entre protéger le centre et fermer la ligne de passe."],
        "defence_reply":["La défenseure en zone reste disciplinée ; les défenseures écartées coulissent (piston) avec le ballon.","Les défenseures extérieures prennent les démarquages hauts et annoncent l'échange tôt.","Orienter le dernier tir vers le côté prévu par la gardienne."],
        "video_evidence_needed":["écartement des défenseures écartées","moment du piston","prise des démarquages","orientation vers la gardienne"]
    },
    "zone_3_4": {
        "label":"Zone à deux 3–4",
        "defensive_goal":"Deux défenseures coopèrent pour interdire l'entrée au centre et fermer les lignes de tir centrales tout en pressant le ballon.",
        "attack_counters":["Renverser vite entre 3 et 4 pour déplacer la zone à deux.","Attaquer par l'aile ou démarquer quand les deux défenseures en zone se resserrent.","Créer une réceptrice à double menace pour que la défenseure ne puisse pas à la fois contrer et interdire l'entrée."],
        "defence_reply":["Piston : la défenseure côté ballon avance pendant que sa partenaire protège le centre.","Ne pas laisser les deux défenseures en zone sauter sur la même feinte.","Retrouver un écartement équilibré après chaque renversement."],
        "video_evidence_needed":["écartement des deux défenseures","avancée côté ballon","interdiction du centre","exposition de l'aile"]
    },
    "5v6_cluster": {
        "label":"Infériorité 5 contre 6 compacte",
        "defensive_goal":"Protéger les espaces proches du but à forte valeur, étager les contres et orienter les tirs vers la gardienne.",
        "attack_counters":["Changer le point d'attaque plus vite que la rotation des contres.","Ne jouer poteau à poteau ou en diagonale que si la ligne est vraiment ouverte ; préférer la passe de plus à un tir forcé de mauvaise qualité.","Passer du 4-2 au 3-3 selon les joueuses présentes et la réponse des défenseures."],
        "defence_reply":["Tourner pendant le vol du ballon, pas après la réception.","Garder les doubles contres prévus et ne pas ouvrir le poteau sans nécessité.","La gardienne et les contres doivent s'accorder sur le côté concédé."],
        "video_evidence_needed":["retard de rotation","double contre","exposition du poteau","champ de vision de la gardienne"]
    },
}

CONFIDENCE_LABELS = {"LOW": "Confiance faible", "MODERATE": "Confiance moyenne", "HIGH": "Confiance élevée"}


def recommend_counter_plan(defence_key, evidence=None):
    p=DEFENCE_PLAYBOOK.get(defence_key) or DEFENCE_PLAYBOOK["press"]
    evidence=evidence or {}
    confidence="LOW"
    facts=sum(bool(v) for v in evidence.values())
    if facts>=4: confidence="HIGH"
    elif facts>=2: confidence="MODERATE"
    return {**p,"key":defence_key,"confidence":confidence,"confidence_label":CONFIDENCE_LABELS[confidence],"observed":evidence,"principle":"À lire comme un arbre de décision, pas comme un schéma garanti : choisir la branche soutenue par l'écartement, les joueuses présentes, le chrono et le score du moment."}
