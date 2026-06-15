from trbc.transcript import TranscriptWriter


def test_writes_english_and_per_language_translation(tmp_path):
    w = TranscriptWriter(directory=str(tmp_path))
    w.english("hello")
    w.english("world")
    w.translation("es", "hola")
    w.translation("es", "mundo")

    english = (tmp_path / "english.txt").read_text(encoding="utf-8").splitlines()
    spanish = (tmp_path / "es.txt").read_text(encoding="utf-8").splitlines()

    assert english[0].startswith("# --- session")  # header once at top
    assert english[1:] == ["hello", "world"]
    assert spanish[0].startswith("# --- session")
    assert spanish[1:] == ["hola", "mundo"]
