import importlib


def test_main_module_imports_and_exposes_main():
    mod = importlib.import_module("trbc.__main__")
    assert callable(mod.main)
    # the new wiring helpers must be importable from the module's namespace
    assert mod.resolve_channels is not None
    assert mod.OutputMixer is not None
