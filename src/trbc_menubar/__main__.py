import logging
import os


def chosen_mode(env) -> str:
    """Which process this launch should be: the menu-bar app, or — when the bundle
    is relaunched as the child pipeline — the 'pipeline' worker."""
    return "pipeline" if env.get("TRBC_RUN_PIPELINE") else "menubar"


def run() -> None:
    logging.basicConfig(level=logging.INFO)
    if chosen_mode(os.environ) == "pipeline":
        import asyncio
        from trbc.__main__ import main
        asyncio.run(main(transcripts=bool(os.environ.get("TRBC_TRANSCRIPTS"))))
    else:
        from trbc_menubar.app import TRBCApp
        TRBCApp().run()


if __name__ == "__main__":
    run()
