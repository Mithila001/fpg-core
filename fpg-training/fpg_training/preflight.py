"""Inspect a training run and verify checkpoint files without running the solver."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path

from fpg_lab.m_series.ma2 import prepare_generation
from stable_baselines3 import SAC

from .environment import FloorPlanEnv
from .experiments import settings as generation_settings
from .train import file_hash


def inspect(run, checkpoint=None):
    catalogue = json.loads((run / "catalogue.json").read_text(encoding="utf-8"))
    settings = json.loads((run / "run.json").read_text(encoding="utf-8"))
    env = FloorPlanEnv(catalogue, split="train")
    if list(env.room_ids) != settings["room_ids"] or env.normalization != settings["normalization"]:
        raise ValueError("Saved observation contract does not match catalogue")
    if getattr(env, "scenarios", None):
        row = env.scenarios[0]
        prepared = prepare_generation(row["request"], catalogue["profile"],
                                      **generation_settings(catalogue["config"], settings["seed"]))
        floor = prepared["input"]["specification"]["floor"]
        if (floor["width"], floor["length"]) != (row["width"], row["length"]):
            raise ValueError("Prepared floor differs from catalogue")
    checkpoints = sorted(p for p in (run / "checkpoints").glob("step-*") if p.is_dir() and p.name[5:].isdigit())
    if checkpoint is None:
        if not checkpoints:
            raise ValueError("No completed checkpoints")
        checkpoint = checkpoints[-1]
    checkpoint = checkpoint.resolve()
    if checkpoint.parent != (run / "checkpoints").resolve() or not checkpoint.name[5:].isdigit() or not checkpoint.name.startswith("step-"):
        raise ValueError("Checkpoint must be a completed checkpoint in this run")
    metadata = json.loads((checkpoint / "checkpoint.json").read_text(encoding="utf-8"))
    hashes = metadata.get("sha256")
    if hashes is not None:
        if set(hashes) != {"model.zip", "replay_buffer.pkl", "random_state.pkl"}:
            raise ValueError("Incomplete checkpoint manifest")
        if file_hash(run / "catalogue.json") != metadata["catalogue_sha256"]:
            raise ValueError("Catalogue hash mismatch")
        for name, digest in hashes.items():
            if file_hash(checkpoint / name) != digest:
                raise ValueError(f"Checkpoint hash mismatch: {name}")
    model = SAC.load(checkpoint / "model.zip", device="cpu")
    model.load_replay_buffer(checkpoint / "replay_buffer.pkl")
    if model.num_timesteps != metadata["step"] or model._n_updates != metadata["gradient_updates"]:
        raise ValueError("Checkpoint metadata does not match model")
    if model.observation_space != env.observation_space or model.action_space != env.action_space:
        raise ValueError("Checkpoint spaces do not match catalogue")
    installed = {name: importlib.metadata.version(name) for name in
                 ("stable-baselines3", "torch", "gymnasium", "numpy", "fpg-core", "fpg-lab", "fpg-training")}
    differences = {name: {"saved": version, "installed": installed.get(name)}
                   for name, version in metadata.get("versions", {}).items() if installed.get(name) != version}
    return {"checkpoint": f"checkpoints/{checkpoint.name}", "step": model.num_timesteps,
            "gradient_updates": model._n_updates, "replay_size": model.replay_buffer.size(),
            "integrity": "verified" if hashes is not None else "legacy checkpoint has no hashes",
            "saved_versions_available": "versions" in metadata,
            "version_differences": differences, "installed_versions": installed,
            "normalization": env.normalization, "room_ids": list(env.room_ids)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.run, args.checkpoint), indent=2))


if __name__ == "__main__":
    main()
