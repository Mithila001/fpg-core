import json
import logging
from pathlib import Path

import fpg_lab.experiments.m_series.ma2 as ma2
from fpg_lab.experiments.m_series.ma2 import generate

def main():
    # Enable execution logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    # Load existing MA2 profiles and presets
    root = Path(ma2.__file__).parent

    state = json.loads((root / "config" / "state.json").read_text(encoding="utf-8"))

    configuration = state["profiles"]["research-default"]
    requirements = state["presets"]["Full"]
    requirements["size"] = "medium"

    print("\nStarting MA2 headless generation...", flush=True)

    # Execute one generation run
    result = generate(
        requirements,
        configuration,
        configuration_id="research-default",
        hallway_mode="solver",
        hallway_min=1,
        hallway_max=3,
        refinement_rounds=4,
        refinement_choice="b",
        initial_time_limit=20,
        retry_until_feasible=True,
        maximum_attempts=3,
        random_seed=None,
        hint_points=None,
        collect_diagnostics=False,
    )

    # Display execution summary
    print("\n========== EXECUTION RESULT ==========")

    print("Execution ID:", result["execution_id"])
    print("Status:", result["status"])
    print("Error:", result.get("error"))

    print(
        "Floor plan available:",
        result["floor_plan"] is not None,
    )

    print("Opening status:", result["opening_status"])
    print("Opening error:", result["opening_error"])
    print("Evaluation status:", result["evaluation_status"])
    print("Evaluation error:", result["evaluation_error"])

    print("Attempts:", len(result["attempts"]))
    print("Total duration:", result["duration_ms"] / 1000, "s")

    snapshot = result.get("snapshot")
    if snapshot:
        print("Resolved seed:", snapshot["random_seed"])

    print("\n========== STAGE TIMINGS ==========")

    for stage in result["stages"]:
        print(
            stage["name"],
            round(stage["duration_ms"] / 1000, 2),
            "s",
        )

    print("\n========== SOLVER ATTEMPTS ==========")

    for attempt in result["attempts"]:
        print(attempt)

    print("\n========== EVALUATION ==========")
    print(result["evaluation"])


if __name__ == "__main__":
    main()
