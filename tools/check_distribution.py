"""Inspect built Core archives for application/agent content and dependencies."""

from __future__ import annotations

import argparse
import tarfile
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path, PurePosixPath


def _project_version() -> str:
    project = tomllib.loads(
        (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(
            encoding="utf-8"
        )
    )
    return project["project"]["version"]


def check_archive(path: Path, expected_version: str | None = None) -> None:
    expected_version = expected_version or _project_version()
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            metadata = archive.read(
                next(n for n in names if n.endswith(".dist-info/METADATA"))
            ).decode()
    else:
        with tarfile.open(path) as archive:
            names = archive.getnames()
            member = archive.extractfile(
                next(n for n in names if n.endswith("/PKG-INFO") and n.count("/") == 1)
            )
            assert member is not None
            metadata = member.read().decode()
        names = [name.partition("/")[2] for name in names]

    forbidden = {"fpg-lab", "fpg_lab", ".agents", ".venv", "personal", "data"}
    for name in names:
        assert not forbidden.intersection(PurePosixPath(name).parts), (
            f"{path}: unwanted content {name}"
        )
    assert any(name.endswith("fpg_core/py.typed") for name in names), (
        f"{path}: missing typed package"
    )
    message = Parser().parsestr(metadata)
    assert message["Name"] == "fpg-core", path
    assert message["Version"] == expected_version, path
    required_resources = {
        "generation_defaults.toml",
        "requirements.default.toml",
        "requirements.average.toml",
    }
    package_resources = {
        PurePosixPath(name).name: name
        for name in names
        if "fpg_core" in PurePosixPath(name).parts
        and PurePosixPath(name).name in required_resources
    }
    assert set(package_resources) == required_resources, (
        f"{path}: missing package configuration resources "
        f"{sorted(required_resources - set(package_resources))}"
    )
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            for member_name in package_resources.values():
                tomllib.loads(archive.read(member_name).decode("utf-8"))
    if path.suffix != ".whl":
        with tarfile.open(path) as archive:
            for member_name in package_resources.values():
                archive_name = next(
                    name for name in archive.getnames() if name.endswith(member_name)
                )
                member = archive.extractfile(archive_name)
                assert member is not None, f"{path}: unreadable {member_name}"
                tomllib.loads(member.read().decode("utf-8"))
    for requirement in message.get_all("Requires-Dist", []):
        assert not requirement.lower().startswith(
            ("fpg-lab", "nicegui", "plotly", "sqlalchemy")
        ), requirement


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=Path("dist"))
    args = parser.parse_args()
    expected_version = _project_version()
    wheels = list(args.directory.glob("fpg_core-*.whl"))
    sources = list(args.directory.glob("fpg_core-*.tar.gz"))
    if not wheels or not sources:
        parser.error("Build both Core wheel and source archive first: python -m build")
    for path in sorted(wheels + sources):
        check_archive(path, expected_version)
        print(f"Core-only distribution verified: {path.name}")


if __name__ == "__main__":
    main()
