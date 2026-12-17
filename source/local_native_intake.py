"""Trusted local orchestration: no settings and no submission on cancellation."""
from local_native_picker import choose_video_paths, dropped_video_paths


def submit_native_selection(window, webview, submit):
    """Call the trusted batch consumer once, only after confirmation."""
    paths = choose_video_paths(window, webview)
    return submit(paths) if paths else None


def submit_native_drop(event, submit):
    """Validate the entire drop before invoking the trusted batch consumer."""
    paths = dropped_video_paths(event)
    return submit(paths) if paths else None
