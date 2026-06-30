from trbc_menubar import models

FAKE_INDEX = {
    "es_ES-sharvard-medium": {
        "key": "es_ES-sharvard-medium", "quality": "medium",
        "language": {"name_english": "Spanish", "code": "es_ES"},
        "files": {"es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx":
                  {"size_bytes": 63000000},
                  "es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx.json":
                  {"size_bytes": 5000}},
    },
    "fr_FR-siwis-medium": {
        "key": "fr_FR-siwis-medium", "quality": "medium",
        "language": {"name_english": "French", "code": "fr_FR"},
        "files": {"fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx":
                  {"size_bytes": 60000000}},
    },
}


def test_list_catalog_parses_and_sorts_by_language():
    cat = models.list_catalog(loader=lambda: FAKE_INDEX)
    assert [c["id"] for c in cat] == ["fr_FR-siwis-medium", "es_ES-sharvard-medium"]
    fr = cat[0]
    assert fr["language"] == "French"
    assert fr["quality"] == "medium"
    assert fr["size_bytes"] == 60000000


def test_list_catalog_size_sums_only_onnx():
    cat = models.list_catalog(loader=lambda: FAKE_INDEX)
    es = next(c for c in cat if c["id"] == "es_ES-sharvard-medium")
    assert es["size_bytes"] == 63000000  # .onnx only, excludes .onnx.json


FAKE_INDEX_REGIONAL = {
    "es_ES-sharvard-medium": {
        "quality": "medium",
        "language": {"name_english": "Spanish", "code": "es_ES",
                     "country_english": "Spain"},
        "files": {"es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx":
                  {"size_bytes": 1}},
    },
    "es_MX-claude-medium": {
        "quality": "medium",
        "language": {"name_english": "Spanish", "code": "es_MX",
                     "country_english": "Mexico"},
        "files": {"es/es_MX/claude/medium/es_MX-claude-medium.onnx":
                  {"size_bytes": 1}},
    },
}


def test_list_catalog_captures_country():
    cat = models.list_catalog(loader=lambda: FAKE_INDEX_REGIONAL)
    es_es = next(c for c in cat if c["id"] == "es_ES-sharvard-medium")
    assert es_es["country"] == "Spain"


def test_catalog_languages_disambiguates_colliding_names():
    cat = models.list_catalog(loader=lambda: FAKE_INDEX_REGIONAL)
    langs = models.catalog_languages(cat)
    names = {l["code"]: l["name"] for l in langs}
    assert names == {"es_ES": "Spanish (Spain)", "es_MX": "Spanish (Mexico)"}
