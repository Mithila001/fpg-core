"""Launch only M-A-2, without initializing the shared Lab database."""
import argparse

from nicegui import ui

from . import register_pages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8082)
    args = parser.parse_args()
    register_pages()

    @ui.page("/")
    def home():
        ui.navigate.to("/experiments/ma2")

    ui.run(host="127.0.0.1", port=args.port, reload=False, show=False,
           title="FPG Lab · M-A-2", dark=True, fastapi_docs=False)


if __name__ == "__main__":
    main()
