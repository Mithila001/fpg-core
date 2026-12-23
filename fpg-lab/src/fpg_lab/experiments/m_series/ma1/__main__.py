"""Launch M-A-1 or run a named preset headlessly."""

from ..cli import main


if __name__ == "__main__":
    raise SystemExit(main(__package__, "M-A-1", 8081))
