"""Native selection adapter for a trusted local pywebview window."""
from pathlib import Path


def choose_video_paths(window, webview):
    """Return confirmed paths, or an empty list on cancellation; never read bytes."""
    dialog = getattr(webview, 'FileDialog', None)
    mode = dialog.OPEN if dialog is not None else webview.OPEN_DIALOG
    selected = window.create_file_dialog(
        mode, allow_multiple=True,
        file_types=('Vidéos (*.mp4;*.mov;*.m4v;*.webm;*.mkv;*.avi)',),
    )
    if not selected:
        return []
    if isinstance(selected, str):
        selected = (selected,)
    return list(dict.fromkeys(str(Path(p)) for p in selected))
