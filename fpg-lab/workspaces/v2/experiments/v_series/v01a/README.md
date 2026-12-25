# V-01-A — 3D Floor Plan Visualization Playground

V-01-A is a small NiceGUI and Three.js playground for inspecting saved P-03-A
results. It renders saved floor plans with room, wall, opening and foundation
geometry, plus adaptive room-name and area labels where they fit.

## Files

- `experiment.toml` registers the UI experiment with the Lab catalogue.
- `__init__.py` and `ui.py` register the page, read saved P-03-A runs, build the
  shared floor-plan payload and send it to the browser.
- `traffic.py` reuses P-03-A evaluation extraction and prepares display-only
  walking routes, including modest offsets for shared route segments.
- `quantities.py` adapts the saved P-03-A opening-generation result to the
  workspace Core quantity API; configuration and results remain session-only.
- `quantity_payload.py` serializes Core physical geometry for the existing
  viewer while Quantities is active.
- `ventilation.py` owns Phase 6's session-local analysis cache and configuration.
- `ventilation_payload.py` serializes Core metrics, hallway sections and signed
  connection flows for the viewer.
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
`update(container, payload)`, `transitionTo(container, payload, duration)`,
`setProjection(container, projection)`, `setVentilationOverlay()` and its
settings/selection/clear operations, `reset(container)` and
`disposeViewer(container)`. Python sends JSON-safe payloads through
`ui.run_javascript`; `update()` asynchronously builds the scene and resolves with
the case, room count and opening count as confirmation. It yields between geometry
batches so larger saved plans do not monopolize the browser event loop. Room names
and areas appear on rooms with usable label space, including verandas; hallways
remain unlabeled.

## Viewer controls

The header contains global appearance checkboxes. The fixed sidebar contains
saved-result selection, camera controls and wall height. The independently
scrollable context tabs include Evaluation, Traffic, Replay, Quantities and
Ventilation.
Quantities reads the saved opening-generation stage through P-03-A's existing
`export_stage()` adapter and recalculates when a case or session-only quantity
configuration changes. Configuration dialogs group building geometry, openings,
each tile category and skirting; physical values use millimetres and wastage uses
percent. Results include floor areas, wall surfaces, opening schedules, tile
counts and skirting lengths. The existing viewer uses the same Core wall,
opening and net room geometry while Quantities is active, and restores its saved
visualization when leaving the tab. Cases without completed generated openings
show an unavailable status. Traffic has a
**Show walking paths** checkbox (off by default), an all-routes or individual
source-to-destination selector, and route or evaluation-score coloring. Selecting
one route shows its saved walking distance and score when available. Score colors
run from red (0) through amber (50) to green (100).

The **Ventilation** tab evaluates the selected saved opening-generation floor
plan only when requested. It uses Core's `prepare_airflow_network()`,
`analyze_prepared_airflow_network()` and
`score_natural_ventilation_analysis()` APIs. Physical and scoring assumptions
are session-only; scoring edits reuse the cached physical analysis, while
physical edits reuse network preparation when its geometry assumptions remain
compatible. Run or case changes clear the displayed result. The panel shows
aggregate room performance, directional room metrics, hallway section metrics,
and findings and diagnostics. It does not change generation or saved scores.

Ventilation adds independent room-volume, connection-flow and wind-indicator
overlays. Volumes use eight translucent horizontal density slices per inset room
or hallway-section polygon, combined into one mesh with a small static edge-fade
texture. The vertical and boundary fades are styling, not spatial ventilation
calculations. Volume height follows the wall cutaway by default, capped at the
physical ceiling height; disable Follow wall cutaway for manual height control.
The layered approximation avoids ray marching but may show bands at shallow
viewing angles. Four-layer visual bridges at actual internal openings and virtual
hallway passages soften color transitions, weighted by opening availability and
capped at opening height. Bridge masks subtract existing room coverage to avoid
bright overlapping patches, with interpolated room colors across each opening.
Ventilation quality uses a red–orange–yellow–green scale, reversed for mean air
age. These bridges are illustrative, not local airflow
predictions. The default volume opacity is 0.72. Score and reliability colors use a fixed
0–100 scale, ACH uses a fixed 0–10 ACH scale, and mean air age uses a reversed
0–1800 second scale. Values outside a physical scale clamp to its color endpoint;
unbounded age is marked with the worst-performance red. Failed or excluded
values use neutral gray, and partial values are labelled and drawn more faintly.
Arrows show signed Core connection flows at their opening or passage. Flow
thickness uses a bounded square-root mapping referenced to 0.1 m³/s, while
direction and category use color. Select a wind direction to show signed arrows.
Click a volume or arrow to inspect its canonical identity or actual flow value.
Visualization settings affect only the viewer and do not rerun analysis.

The Quantities tab also provides optional coverage overlays for general and
bathroom floor tiles, bathroom wall tiles, interior and exterior paintable
surfaces, and skirting. The floor tile grid is clipped to Core's net room
geometry, including holes, and is illustrative; quantities remain calculated by
Core. Changing the overlay mode or grid visibility reuses the saved quantity
result and preserves the viewer camera.

The independent **Show traffic heatmap** overlay is off by default. It uses the
original evaluated routes to accumulate relative route density in a smooth,
floor-aligned field, masked by foundation and ground-level wall footprints. Its
opacity defaults to 85% and its world-space heat spread defaults to 0.3 m
(adjustable from 0.1 to 0.8 m). The legend runs from low blue through teal, green
and amber to high red; the field describes relative route reuse, not measured
occupant traffic. Opacity changes reuse the rendered density texture; changing
spread or saved cases rebuilds it.

The **Replay** tab steps through successful saved stages with first/last,
previous/next, play/pause and a selectable timeline. Playback defaults to 1.5 s
per stage. Selecting a case still opens its final usable plan; replay replaces
geometry while retaining the camera and a consistent case origin. **Animate
transitions** is enabled by default. Compatible rectangular rooms interpolate
over about 500 ms; added and removed rooms fade, while merged or incompatible
room polygons crossfade. The transition from post-processing to opening
generation fades the wall geometry to reveal the saved doors and windows.
Traffic overlays are available only on the exact stage used for the saved
evaluation, not during an animated transition.

The overlay uses the saved `architectural_floor_traffic_quality` visualization
payload. P-03-A's existing evaluation-row and route extraction helpers also allow
independently collected diagnostics to supply a skipped score result. Missing,
failed, skipped or incomplete route data disables the controls and shows a short
status. Display separation affects only visualization points; evaluated route
coordinates, distances and scores remain unchanged. Flat, unlit mesh strokes provide a consistent 4 cm world-space width, rounded
joins and endpoints, and retain scene depth testing. The display centerline and
existing clearance-aware separation are unchanged.

The **Mute room colors** control reduces floor saturation while either traffic
overlay is visible and room colors are enabled; it defaults on. **Highlight
selected route** retains other routes at reduced opacity while emphasizing the
selected route and defaults off. Selecting All routes disables highlighting.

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
6. Open the Traffic tab. If the saved case has detailed traffic diagnostics,
   enable **Show walking paths** and inspect **All routes** and individual routes.
   Change **Color by** to Evaluation score and confirm the red-to-green legend.
   Select an individual route and check its distance and score. Try a case with
   multiple routes sharing a corridor; the lines should appear beside one another
   where space allows. Orbit the scene to check that walls occlude paths normally.
7. Change traffic controls while the camera is moved; the camera and other viewer
   controls should remain in place. Select another saved case and confirm old
   paths disappear or are replaced. Cases without diagnostics should show an
   unavailable message and disabled controls.
8. Resize the window; the canvas should fill the viewport and retain a valid
   camera projection.
9. Navigate away and reopen V-01-A; expect one responsive viewer with no stale
   canvas or duplicate controls.
10. Open **Replay** for a saved case. Step or play through successful stages and,
    when saved debug diagnostics include them, changed post-processing results.
    Toggle **Animate transitions**; compatible rectangular rooms should move and
    resize smoothly, while incompatible stages replace immediately. Historical
    runs without processor snapshots continue to show their saved stages.
11. Open **Quantities** for a case with successful opening generation. Check the
    grouped measurements and opening counts, edit a setting in each dialog,
    cancel one edit, apply another and reset settings. Check centered walls,
    open veranda/garage boundaries, floor thresholds, and the wall cutaway range.
    Switch cases while the tab stays active; replay should pause, traffic overlays
    should be disabled, and the viewer camera should remain in place.

If the viewer reports an initialization error, confirm the Lab environment has
NiceGUI installed and that the ignored Three.js installation exists at
`assets/node_modules/three`. If no runs appear, first verify that P-03-A runs
exist in the V2 workspace data. Browser WebGL support is required.

## Current limitations

Detailed evaluation visualization payloads currently depend on debug/diagnostic
execution and may be unavailable in some saved results. Missing data is handled
without automatically recomputing evaluation. Shared-segment detection currently
matches route segments with the same endpoints (allowing small coordinate
rounding differences); partial collinear overlaps with different segmentation
may remain overlapped. Offsets are bounded and may still overlap in narrow spaces.

Replay does not morph arbitrary polygon vertices or infer undocumented room
relationships. Room additions, removals and processor redirects use saved room
IDs and identity redirects when available; ambiguous or larger scene changes
use a whole-scene fade. Room floors may transition while surrounding walls stay
at the source state; the complete architectural model snaps to the exact saved
destination when each transition completes. Interpolated geometry is
illustrative, not a generated intermediate solution. Opening transitions reveal
the completed wall/opening geometry without replaying individual placement order.
Processor snapshots are optional debug diagnostics, so historical saved runs
without them replay their available saved stages only.

Display paths use local quadratic corner transitions where the floor and wall
footprints permit the full stroke width. Tight corners retain their original
bend when no safe curve fits. Saved evaluation coordinates remain unchanged.

Replay retains successful generation stages even when their geometry is unchanged.
When the final processor snapshot matches the completed post-processing plan,
the combined frame retains the processor name and marks post-processing complete.

Garage nodes remain in the physical airflow network and source attribution, but
are excluded from room-level ventilation assessment and volume overlays.
