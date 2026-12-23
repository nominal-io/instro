"""Launch the terminal explorer with ``python -m instro.opcua.explorer``."""

from .app import ExplorerApp


def main() -> None:
    """Launch the OPC UA explorer in the current terminal."""
    ExplorerApp().run()


if __name__ == "__main__":
    main()
