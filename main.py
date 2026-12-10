"""Seleciona um único runtime de interface por execução."""
import sys


def main() -> None:
    if "--qt" in sys.argv:
        from src.ui.qt.main_window import run
        raise SystemExit(run([arg for arg in sys.argv if arg != "--qt"]))
    from main_desktop import main as run
    run()


if __name__ == "__main__":
    main()
