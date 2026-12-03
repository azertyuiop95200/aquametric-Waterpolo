"""Exact byte deduplication for local batch intake, preserving first occurrence."""
import hashlib

def unique_video_paths(paths):
    seen = set()
    unique = []
    for path in paths:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        key = digest.digest()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique
