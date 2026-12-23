"""Launch P-03-A or run a named preset headlessly."""

from ..cli import main


if __name__ == "__main__":
    raise SystemExit(main(__package__, "P-03-A", 8083))
