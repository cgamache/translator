from trbc_menubar.__main__ import chosen_mode


def test_pipeline_mode_when_flag_set():
    assert chosen_mode({"TRBC_RUN_PIPELINE": "1"}) == "pipeline"


def test_menubar_mode_when_flag_absent():
    assert chosen_mode({}) == "menubar"


def test_menubar_mode_when_flag_empty():
    assert chosen_mode({"TRBC_RUN_PIPELINE": ""}) == "menubar"
