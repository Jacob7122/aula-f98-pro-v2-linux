import sys


def main():
    if len(sys.argv) > 1:
        from .cli import main as cli
        return cli()
    from .ui.app import main as ui
    return ui()


if __name__ == "__main__":
    sys.exit(main())
