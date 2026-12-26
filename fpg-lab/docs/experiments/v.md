# V-series — Visualization experiments

The V-series contains visualization playgrounds that inspect existing FPG-Lab
results. V-series experiments own their experimental browser rendering code and
read saved data through the producing experiment's supported storage API. They
must not regenerate or modify source results.

V-01-A is the initial V2 Three.js playground. It loads saved P-03-A cases,
adapts final plans through the V2 shared `floor_plan_payload()` function and
transfers the payload to an experiment-local viewer. It currently verifies
module loading, camera interaction and data delivery; it does not render
architectural geometry. See the [V-01-A guide](../../workspaces/v2/experiments/v_series/v01a/README.md).
