"""Native selection adapter for a trusted local pywebview window."""
from pathlib import Path


def choose_video_paths(window, webview):
    """Return confirmed paths, or an empty list on cancellation; never read bytes."""
    try:
        dialog = getattr(webview, 'FileDialog', None)
        mode = getattr(dialog, 'OPEN', None)
        if mode is None:
            mode = webview.OPEN_DIALOG
        selected = window.create_file_dialog(
            mode, allow_multiple=True,
            file_types=('Vidéos (*.mp4;*.mov;*.m4v;*.webm;*.mkv;*.avi)',),
        )
    except (AttributeError, RuntimeError, OSError) as exc:
        raise ValueError('Sélection native impossible : réessayez ou utilisez le glisser-déposer.') from exc
    if selected is None:
        return []
    if isinstance(selected, str):
        selected = (selected,)
    if not isinstance(selected, (list, tuple)):
        raise ValueError('Chemin local indisponible : utilisez la sélection native.')
    if any(not isinstance(p, str) or not p.strip() or '\x00' in p or not Path(p).is_absolute() for p in selected):
        raise ValueError('Chemin local indisponible : utilisez la sélection native.')
    return list(dict.fromkeys(str(Path(p)) for p in selected))


def dropped_video_paths(event):
    """Extract trusted pywebview DOM drop paths; reject incomplete batches."""
    error = "Chemin local indisponible : utilisez la sélection native."
    if not isinstance(event, dict):
        raise ValueError(error)
    transfer = event.get("dataTransfer")
    if not isinstance(transfer, dict):
        raise ValueError(error)
    files = transfer.get("files")
    if not isinstance(files, (list, tuple)):
        raise ValueError(error)
    paths = []
    for file in files:
        if not isinstance(file, dict):
            raise ValueError(error)
        path = file.get('pywebviewFullPath')
        if not isinstance(path, str) or not path.strip() or '\x00' in path or not Path(path).is_absolute():
            raise ValueError('Chemin local indisponible : utilisez la sélection native.')
        paths.append(str(Path(path)))
    return list(dict.fromkeys(paths))
