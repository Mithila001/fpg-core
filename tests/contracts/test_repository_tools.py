from __future__ import annotations

import tomllib
import zipfile
from pathlib import Path

import pytest
from tools import check_docs
from tools.check_distribution import check_archive


def test_documentation_roots_skills_and_local_artifact_exclusion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    for name in (
        "AGENTS.md",
        "fpg-lab/AGENTS.md",
        "fpg-lab/docs/guide.md",
        "fpg-lab/GLOSSARY.md",
        ".agents/skills/example/SKILL.md",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# Guide\n", encoding="utf-8")
    local = tmp_path / "fpg-lab/.venv/irrelevant.md"
    local.parent.mkdir(parents=True)
    local.write_text("[ignored](missing.md)", encoding="utf-8")
    assert check_docs.check() == []
    (tmp_path / "GLOSSARY.md").write_text("# Misplaced\n", encoding="utf-8")
    assert check_docs.check() == [
        "GLOSSARY.md: non-README Markdown belongs under docs/"
    ]
    (tmp_path / "GLOSSARY.md").unlink()
    (tmp_path / "fpg-lab/docs/guide.md").write_text(
        "[broken](missing.md)", encoding="utf-8"
    )
    assert any("missing link target" in issue for issue in check_docs.check())


def test_distribution_checker_rejects_lab_content_and_dependencies(
    tmp_path: Path,
) -> None:
    version = tomllib.loads(
        (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text(
            encoding="utf-8"
        )
    )["project"]["version"]
    wheel = tmp_path / f"fpg_core-{version}-py3-none-any.whl"
    for extra, requires, valid in (
        (None, "optuna>=3.6", True),
        ("fpg_lab/main.py", "optuna", False),
        (None, "nicegui", False),
    ):
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr("fpg_core/py.typed", "")
            archive.writestr(
                f"fpg_core-{version}.dist-info/METADATA",
                f"Name: fpg-core\nVersion: {version}\nRequires-Dist: {requires}\n",
            )
            for resource in (
                "generation_defaults.toml",
                "requirements.default.toml",
                "requirements.average.toml",
            ):
                archive.writestr(f"fpg_core/{resource}", "[sample]\nvalue = 1\n")
            if extra:
                archive.writestr(extra, "")
        if valid:
            check_archive(wheel)
        else:
            with pytest.raises(AssertionError):
                check_archive(wheel)
