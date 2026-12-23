"""Launch M-A-2 or run a named preset headlessly."""

from ..cli import main


if __name__ == "__main__":
    raise SystemExit(main(__package__, "M-A-2", 8082))
