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
    if any(not isinstance(p, str) or not p.strip() or not Path(p).is_absolute() for p in selected):
        raise ValueError('Chemin local indisponible : utilisez la sélection native.')
    return list(dict.fromkeys(str(Path(p)) for p in selected))


def dropped_video_paths(event):
    """Extract trusted pywebview DOM drop paths; reject incomplete batches."""
    paths = []
    for file in event.get('dataTransfer', {}).get('files', []):
        path = file.get('pywebviewFullPath')
        if not isinstance(path, str) or not path.strip() or not Path(path).is_absolute():
            raise ValueError('Chemin local indisponible : utilisez la sélection native.')
        paths.append(str(Path(path)))
    return list(dict.fromkeys(paths))
