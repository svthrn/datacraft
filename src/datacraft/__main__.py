from argparse import ArgumentParser
from importlib.metadata import version


def main() -> None:
    parser = ArgumentParser(
        prog="datacraft",
        description="DataCraft is in development. Only help and version are available.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('datacraft')}"
    )
    parser.parse_args()
    parser.print_help()


if __name__ == "__main__":
    main()
