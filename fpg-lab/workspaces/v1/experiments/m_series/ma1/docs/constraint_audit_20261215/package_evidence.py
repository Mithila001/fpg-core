"""Package finished benchmark evidence; never copy runtime/dependency state.

Run after final analysis, original-model verification and report completion.
The archive is extracted at this directory to restore its runs/ and logs.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    summary = json.loads((HERE / "results_summary.json").read_text())
    assert all(not row["missing"] for row in summary["expected_batches"].values())
    assert "TRANSFER_RESULTS_PENDING" not in (HERE / "README.md").read_text()
    frozen = json.loads((HERE / "frozen_candidate_hashes.json").read_text())
    for name, expected in frozen.items():
        assert sha256(HERE / name) == expected, f"Frozen candidate changed: {name}"
    files = set((HERE / "runs").glob("*/result.json"))
    files.update((HERE / "runs").glob("*/solver.log"))
    files.update(HERE.glob("*.ledger.jsonl"))
    files.update((HERE / "regression_runs").glob("*/pytest.log"))
    files.update((HERE / "regression_runs").glob("*/junit.xml"))
    manifest = {
        "scope": "All native run outputs, logs, batched command ledgers and selected existing-test logs. No runtime databases or dependencies.",
        "source_commit": summary["source_commit"],
        "result_records": summary["records"],
        "entries": {str(path.relative_to(HERE)): {"bytes": path.stat().st_size,
                    "sha256": sha256(path)} for path in sorted(files)},
    }
    manifest_text = json.dumps(manifest, indent=2) + "\n"
    (HERE / "evidence_manifest.json").write_text(manifest_text)
    archive = HERE / "evidence.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=9) as stream:
        for path in sorted(files):
            stream.write(path, str(path.relative_to(HERE)))
        stream.writestr("evidence_manifest.json", manifest_text)
    with zipfile.ZipFile(archive) as stream:
        assert stream.testzip() is None
        for name, metadata in manifest["entries"].items():
            assert hashlib.sha256(stream.read(name)).hexdigest() == metadata["sha256"]

    # Keep current reports, reusable scripts, declared manifests and frozen inputs.
    # Earlier partial summaries are intentionally retained only in the local work
    # folder, not presented as the completed deliverable.
    exclude = {"README_DRAFT.md", "development_summary.json", "layout_verification.json",
               "structure_manifest.json", "quality_analysis.log", "deliverables.json",
               "ma1_constraint_audit_20261215.zip", "publication_manifest.json"}
    selected = [path for path in HERE.iterdir() if path.is_file()
                and path.suffix in {".md", ".py", ".json", ".csv", ".zip"}
                and path.name not in exclude]
    selected.extend((HERE / "inputs").glob("*.json"))
    delivery = {
        "scope": "Only files beneath this audit directory may be published.",
        "archive_sha256": sha256(archive),
        "files": [{"path": str(path.relative_to(HERE)), "bytes": path.stat().st_size,
                   "sha256": sha256(path)} for path in sorted(selected)],
    }
    (HERE / "deliverables.json").write_text(json.dumps(delivery, indent=2) + "\n")
    print(json.dumps({"archive_entries": len(manifest["entries"]),
                      "archive_bytes": archive.stat().st_size,
                      "delivery_files": len(selected) + 1,
                      "archive_sha256": delivery["archive_sha256"]}))


if __name__ == "__main__":
    main()
