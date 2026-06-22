# tests/unit/menubar/test_models_pickers.py
from trbc_menubar import models

CATALOG = [
    {"id": "es_ES-sharvard-medium", "language": "Spanish", "code": "es",
     "quality": "medium", "size_bytes": 60_000_000},
    {"id": "es_MX-claude-medium", "language": "Spanish (Mexican)", "code": "es",
     "quality": "medium", "size_bytes": 61_000_000},
    {"id": "fr_FR-siwis-medium", "language": "French", "code": "fr",
     "quality": "medium", "size_bytes": 62_000_000},
]


def test_catalog_languages_excludes_used_codes():
    langs = models.catalog_languages(CATALOG, exclude_codes={"fr"})
    assert {"code": "es", "name": "Spanish"} in langs
    assert all(l["code"] != "fr" for l in langs)
    # distinct by code, first name wins, sorted by name
    assert [l["code"] for l in langs] == ["es"]


def test_catalog_voices_for_code():
    voices = models.catalog_voices_for_code(CATALOG, "es")
    assert [v["id"] for v in voices] == ["es_ES-sharvard-medium", "es_MX-claude-medium"]
