"""Launch the V-01-A playground independently."""

import argparse

from nicegui import ui

from . import register_pages


def main():
    parser = argparse.ArgumentParser(description="V-01-A 3D visualization playground")
    parser.add_argument("--port", type=int, default=8084)
    args = parser.parse_args()

    register_pages(standalone=True)

    @ui.page("/")
    def home():
        ui.navigate.to("/experiments/v01a")

    ui.run(host="127.0.0.1", port=args.port, reload=False, show=False,
           title="V-01-A · 3D Floor Plan Visualization Playground", dark=True,
           fastapi_docs=False)


if __name__ == "__main__":
    main()
