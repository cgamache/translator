from trbc.transcript import TranscriptWriter


def test_rotates_to_backup_when_cap_exceeded(tmp_path):
    w = TranscriptWriter(directory=str(tmp_path))
    w._MAX_BYTES = 300  # tiny cap for the test
    for i in range(200):
        w.english(f"line number {i} with some words")
    main = tmp_path / "english.txt"
    backup = tmp_path / "english.txt.1"
    assert backup.exists()                       # rotated at least once
    assert main.stat().st_size <= w._MAX_BYTES + 200   # current file stays bounded


def test_only_one_backup_kept(tmp_path):
    w = TranscriptWriter(directory=str(tmp_path))
    w._MAX_BYTES = 200
    for i in range(300):
        w.english(f"another line {i}")
    # exactly english.txt and english.txt.1 (no .2)
    assert (tmp_path / "english.txt.1").exists()
    assert not (tmp_path / "english.txt.2").exists()


def test_no_rotation_under_cap(tmp_path):
    w = TranscriptWriter(directory=str(tmp_path))
    w.english("short line")
    assert (tmp_path / "english.txt").exists()
    assert not (tmp_path / "english.txt.1").exists()
