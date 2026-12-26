"""Filesystem locations shared by Lab entry points and stores."""

import os
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[3]
ROOT = Path(os.environ.get(
    "FPG_LAB_HOME",
    SOURCE_ROOT if (SOURCE_ROOT / "config" / "lab.toml").is_file() else Path.cwd(),
)).expanduser().resolve()
CONFIG_DIR = ROOT / "config"
LOCAL_CONFIG = CONFIG_DIR / "local"
DATA_DIR = ROOT / "data"


def workspace_local(workspace=None):
    return LOCAL_CONFIG / (workspace or os.environ["FPG_LAB_WORKSPACE"])


def workspace_data(workspace=None):
    return DATA_DIR / (workspace or os.environ["FPG_LAB_WORKSPACE"])
