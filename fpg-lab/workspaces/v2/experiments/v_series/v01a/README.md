# V-01-A — 3D Floor Plan Visualization Playground

V-01-A is a small NiceGUI and Three.js playground for inspecting saved P-03-A
results. It renders saved floor plans with room, wall, opening and foundation
geometry, plus adaptive room-name and area labels where they fit.

## Files

- `experiment.toml` registers the UI experiment with the Lab catalogue.
- `__init__.py` and `ui.py` register the page, read saved P-03-A runs, build the
  shared floor-plan payload and send it to the browser.
- `__main__.py` supports independent launch.
- `viewer.js` owns the Three.js scene, cameras, controls, resize handling and
  disposal. It renders the floor-plan payload and reports room/opening counts.
- `assets/package.json` and `assets/package-lock.json` pin Three.js 0.180.0.
  `assets/node_modules/` is local, ignored and not served as a directory.

## Run

From the Lab checkout with its virtual environment active:

```powershell
python -m fpg_lab run v2/v01a
```

The standalone server uses `http://127.0.0.1:8084/` by default. Pass
`--port 8085` after the experiment ID to choose another port. To open it through
the existing Lab interface, start `python -m fpg_lab` and choose the V-01-A card
from the dashboard.

Three.js is installed under `assets/node_modules/three`; V-01-A serves only its
ES module, its `three.core.js` companion and OrbitControls. If the ignored local
installation needs to be restored, run `npm ci` from the `assets` directory;
this uses the committed lockfile and does not require a bundler.

## Saved results and browser communication

The run selector reads `Store.history(limit=50)` and loads selections with
`Store.read_run(run_id)`. Persisted records contain a top-level `cases` list;
each case stores ordered `stages`, and a stage plan is at
`stage["data"]["result"]["floor_plan"]`. V-01-A selects the last stage with a
plan, then reuses P-03-A's `export_stage()` to resolve the input document and
active specification. That helper preserves openings for the Openings stage
and strips them from earlier stages. The shared `floor_plan_payload()` then
adapts the exported plan for the browser. Cases without any saved stage plan
show an empty state.

`ui.py` loads the locally served `viewer.js` after the NiceGUI client connects.
The viewer exports `mount(container, controlsUrl, projection)`,
`update(container, payload)`, `setProjection(container, projection)`,
`reset(container)` and `disposeViewer(container)`. Python sends JSON-safe payloads
through `ui.run_javascript`; `update()` returns the case, room count and opening
count as confirmation. Room names and areas appear on rooms with usable label
space, including verandas; hallways remain unlabeled.

## Viewer controls

The header contains global appearance checkboxes. The fixed sidebar contains
saved-result selection, camera controls and wall height. The remaining sidebar
space is reserved for independently scrollable visualization tabs; the Evaluation
tab is currently an empty state until overlays are implemented.

## Manual editing

Keep UI controls, saved-result selection and Python/browser calls in `ui.py`.
Keep scene objects, camera behavior and resource cleanup in `viewer.js`. The
viewer is a single experiment-local module so it can be edited and refreshed
without changing shared visualization infrastructure.

## Manual verification

1. From `fpg-lab/`, run `python -m fpg_lab run v2/v01a`; expect the local server
   on port 8084. Alternatively start `python -m fpg_lab` and open the V-01-A
   dashboard card.
2. Confirm the selected saved plan renders with room fills, walls, foundation,
   and room labels where the label fits.
3. Drag to orbit, use the wheel to zoom, and use right-drag (or the configured
   OrbitControls pan gesture) to pan.
4. Switch between Orthographic and Perspective. The camera should retain its
   position and target. Press **Reset camera**; it should return to the default
   viewing position.
5. Select a run and a case that has a final floor plan. Expect a `Payload
   received` message with the saved room and opening counts. A run with no cases
   or a case with no final floor plan should show an explanatory empty state.
6. Resize the window; the canvas should fill the viewport and retain a valid
   camera projection.
7. Navigate away and reopen V-01-A; expect one responsive viewer with no stale
   canvas or duplicate controls.

If the viewer reports an initialization error, confirm the Lab environment has
NiceGUI installed and that the ignored Three.js installation exists at
`assets/node_modules/three`. If no runs appear, first verify that P-03-A runs
exist in the V2 workspace data. Browser WebGL support is required.

## Current limitations

Evaluation overlays will depend on detailed visualization payloads collected
during debug/diagnostic execution. Saved results without these details may not
support overlays. Future integration should consider making visualization data
collection independently configurable from debug mode. Missing data should be
handled without automatically recomputing evaluation.

There is no stage selection, refinement animation, export control or advanced
rendering configuration.
