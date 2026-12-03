from local_batch_content import unique_video_paths

def test_content_not_name(tmp_path):
    a = tmp_path / "Q1.mp4"
    b = tmp_path / "copy.mp4"
    folder = tmp_path / "other"
    folder.mkdir()
    c = folder / "Q1.mp4"
    a.write_bytes(b"segment one")
    b.write_bytes(b"segment one")
    c.write_bytes(b"segment two")
    assert unique_video_paths([a, b, c]) == [a, c]
    assert unique_video_paths([c, b, a]) == [c, b]

def test_empty_batch():
    assert unique_video_paths([]) == []
