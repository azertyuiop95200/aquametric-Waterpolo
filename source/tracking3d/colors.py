"""Couleurs connues des bonnets et du ballon (plages HSV OpenCV : [hmin, smin, vmin, hmax, smax, vmax])."""

CAP_COLORS = {
    # Plages élargies sur un vrai match (balance des blancs chaude, bonnets à l'ombre) :
    # blanc peu saturé dès V=115 ; foncé = toute teinte sombre (V<=100), en plus du bleu marine classique.
    # P2-308 : la teinte 63-95 (turquoise) reste exclue pour le blanc PEU saturé (reflets de l'eau), sauf blanc
    # quasi pur (S <= 25, V >= 150) : un petit bonnet blanc entouré d'eau prend la teinte de l'eau à la compression
    # (chrominance sous-échantillonnée) — banc P2-305 : 8 % des bonnets blancs perdus sans cette plage.
    "blanc": [[0, 0, 115, 62, 62, 255], [96, 0, 115, 179, 62, 255], [63, 0, 150, 95, 25, 255]],
    "bleu": [[100, 120, 60, 128, 255, 255]],
    "bleu_fonce": [[100, 80, 25, 130, 255, 140], [0, 0, 0, 59, 130, 100], [96, 0, 0, 179, 130, 100]],
    "noir": [[0, 0, 0, 179, 255, 55]],
    "vert": [[40, 80, 60, 76, 255, 255]],
    "jaune": [[18, 80, 110, 35, 255, 255]],
}
COLOR_LABELS = {"blanc": "Blanc", "bleu": "Bleu", "bleu_fonce": "Bleu foncé", "noir": "Noir", "vert": "Vert", "jaune": "Jaune"}
# Couleur du ballon : jaune (classique), rose/magenta (ballons récents), orange ; « autre » = couleur inconnue ou
# ballon multicolore : repérage par contraste avec l'eau (tout objet compact qui n'est ni l'eau ni un bonnet),
# le tri appris du match (ball_learn) faisant ensuite le choix.
BALL_COLORS = {"jaune": [[18, 110, 120, 34, 255, 255]], "rose": [[145, 50, 90, 165, 255, 255]],
               "orange": [[5, 130, 130, 17, 255, 255]],
               # ballon tricolore blanc / rouge-rose / bleu (type Mikasa, GWP–CNM) : on cherche les panneaux
               # rouge-rose (teinte 160-180 ou 0-6) et bleu marine ; le blanc seul se confond avec les bonnets.
               "tricolore": [[150, 40, 60, 179, 255, 255], [0, 90, 80, 6, 255, 255]],
               "autre": []}
BALL_LABELS = {"jaune": "Jaune", "rose": "Rose / magenta", "orange": "Orange", "tricolore": "Blanc / rouge / bleu (tricolore)",
               "autre": "Autre / inconnue (contraste avec l'eau + tri appris)"}
