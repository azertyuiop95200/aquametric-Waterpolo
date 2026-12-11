"""P1-344 : message français quand l'analyse d'une vidéo échoue parce qu'aucune image ne se décode.

Avant, la tâche gardait le texte anglais brut de ``vision_baseline`` (« Video metadata is present but frames cannot be
decoded/searched reliably… ») ou « Le traitement s’est interrompu… relance l’analyse » (relancer ne sert à rien)."""
from __future__ import annotations

_UNREADABLE_MARKERS = ("cannot be decoded", "video file does not exist", "could not open", "cannot open",
                       "moov atom")

UNREADABLE_VIDEO_FR = ("Fichier vidéo illisible : aucune image n’a pu être décodée (fichier corrompu, export incomplet "
                       "ou format non vidéo). Réexporte la vidéo en MP4 (H.264) puis importe-la de nouveau.")


def unreadable_video_message(exc) -> str | None:
    """Message français si l'erreur signifie « vidéo illisible », sinon None (l'appelant garde son message)."""
    text = str(exc or "").lower()
    return UNREADABLE_VIDEO_FR if any(m in text for m in _UNREADABLE_MARKERS) else None
