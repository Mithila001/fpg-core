"""Start the Lab experiment catalogue."""

import os
import tomllib

from fpg_lab.foundation.settings import CONFIG_DIR, LOCAL_CONFIG


def main():
    settings = {}
    for path in (CONFIG_DIR / "lab.toml", LOCAL_CONFIG / "lab.toml"):
        if path.is_file():
            settings.update(tomllib.loads(path.read_text(encoding="utf-8")).get("ui", {}))
    host = os.getenv("FPG_LAB_HOST", settings.get("host", "127.0.0.1"))
    port = int(os.getenv("FPG_LAB_PORT", settings.get("port", 8080)))
    if not 1 <= port <= 65535:
        raise ValueError("Lab UI port must be between 1 and 65535")

    from nicegui import ui

    from fpg_lab.ui.pages import register_pages

    register_pages()
    ui.run(host=host, port=port, show=False, reload=False, title="FPG Lab",
           dark=True, fastapi_docs=False)


if __name__ == "__main__":
    main()
