# Floor Plan Ventilation

## Purpose

Prepares a reusable airflow network from a finalized `FloorPlan`. This phase
establishes pressure nodes, exterior boundaries, physical opening connections,
hallway passages, dimensions, and scenario availability. The single-direction
solver calculates wind pressure and steady airflow; the metrics operation derives
air renewal, mean air age, and upstream source attribution. Scoring remains out of
scope.

## Public API

```python
from fpg_core.floor_plan_ventilation import (
    VentilationConfig,
    VentilationScenario,
    WindDirection,
    prepare_airflow_network,
    solve_airflow_network,
    calculate_physical_metrics,
)

network = prepare_airflow_network(floor_plan, VentilationConfig())
solution = solve_airflow_network(network, WindDirection.FRONT, VentilationConfig())
metrics = calculate_physical_metrics(network, solution)
```

`prepare_airflow_network` returns `PreparedAirflowNetwork` and raises
`VentilationPreparationError` when geometry or opening associations are missing
or ambiguous. `solve_airflow_network` consumes that network, one building-relative
wind direction, and optional physical and numerical configuration. Neither the
input plan nor prepared network is modified. Stable node and connection IDs are
retained, and separate physical openings remain separate connections.

## Defaults and units

Coordinates and opening widths use project units, with 10 project units per metre
by default. Areas and volumes in the network use square metres and cubic metres.
Heights, wind speed, and density are SI values. Defaults are a 2.8 m ceiling,
2.1 m door and cased opening, 1.2 m general window, 0.6 m bathroom window, and
2.4 m open garage entrance. Environmental defaults are 2.0 m/s reference wind
speed and 1.2 kg/m³ air density. The preparation phase stores these inputs; the
single-direction solver applies them to calculate exterior pressure.

`VentilationScenario.NORMAL_USE` is the default. Availability factors are:

| Category | Normal use | Open house |
| --- | ---: | ---: |
| General or bathroom window; internal door | 0.50 | 1.00 |
| Bathroom or attached bathroom door | 0.02 | 1.00 |
| Cased opening; open garage entrance; virtual hallway passage | 1.00 | 1.00 |
| Main or secondary entrance | 0.00 | 1.00 |

Physical openings use 0.60 discharge coefficient for windows and 0.65 for doors,
cased openings, and the garage entrance. A connection's effective area is its
physical width times configured height times its availability factor. Virtual
hallway passages have separate passage and bend resistance settings and no door
discharge coefficient. The solver reevaluates physical opening availability from
the scenario in its `VentilationConfig`, so prepared geometry can be reused across
normal-use and open-house solves. The solver defaults to the configuration used to prepare the network. Geometry-changing overrides require preparing the network again; scenario, environmental and resistance settings may be changed at solve time.

`PressureSolverConfig` defaults to 100 Newton iterations, absolute residual
tolerance `1e-5 m³/s`, relative tolerance `1e-4`, and pressure regularization
`1e-4 Pa`. At each enclosed node the convergence test is
`|residual| <= absolute_tolerance + relative_tolerance * sum(abs(incident flows))`.
`minimum_damping` defaults to `1/1024` and bounds backtracking.
The Newton system is symmetrically diagonally scaled before each linear solve
to reduce conditioning problems when incident opening conductances vary greatly.
If a component fails numerically, its reported maximum conservation residual
includes the last evaluated residual for that component.

`PhysicalMetricsConfig` defaults to a stagnant-flow threshold of `1e-10 m³/s`
and a pressure conservation residual threshold of `1e-4 m³/s`.

## Network interpretation

Ordinary rooms are single well-mixed pressure nodes with volume equal to finalized
floor area times configured ceiling height. Verandas are exterior boundary nodes
without enclosed volume and retain their analyzed cardinal exposure directions.
The garage remains an enclosed room and receives a
synthetic, front-facing exterior connection based on its analyzed south wall.
This synthetic connection exists only in the network.

Rectangular hallways remain one node. Non-rectangular rectilinear hallways are
partitioned deterministically at their existing boundary coordinates into
non-overlapping rectangular sections. Adjacent sections receive virtual passage
connections. Section geometry and passage lengths are retained for resistance
calculations; the original `RoomId` is retained on every section. Physical
openings are assigned to the section with greatest line overlap, with section index breaking ties.

`PreparedAirflowNetwork.nodes`, `.connections`, and `.diagnostics` are immutable
tuples. Exterior node volume and area are `None`; enclosed node dimensions are
positive. A zero effective opening area is retained for diagnostics and scenario
inspection and is intended to be omitted from a later active solver graph.

Long straight hallways remain single nodes by default. Set
`max_straight_hallway_section_length_m` to a positive value to opt into equal
segments along an unusually long rectangular passage; the setting defaults to `None`.

## Current assumptions

The current hallway partition uses coordinate-aligned rectangles and does not add
cuts inside a rectangle. Exterior opening orientation follows the analyzed wall
side. Veranda boundary nodes retain source identity, geometry, and cardinal
exposure directions.
The quantity estimator's `wall_height` default is also 2.8 m; its door, cased
opening, and window heights match these ventilation defaults. Door/window width
defaults belong to opening generation, while this network always measures width
from finalized opening endpoints.

## Pressure and airflow solver

The eight `WindDirection` values describe where wind originates. `FRONT` is the
front edge at low `y`, `BACK` is high `y`, `LEFT` is low `x`, and `RIGHT` is high
`x`; diagonal values follow the same building-relative directions. For outward
normal `n` and source direction `s`, let `c = n dot s`. The solver interpolates
`Cp` continuously from side-facing to wind-facing when `c >= 0`, and from
side-facing to opposite-facing when `c < 0`, using configured coefficients.
Exterior gauge pressure is `0.5 * rho * wind_speed**2 * Cp`.

For a veranda boundary, the solver takes the arithmetic mean of `Cp` across its
analyzed cardinal exposure directions. Phase 1 retains exposure sides but not
their lengths, so this is a deliberate equal-weight approximation. Garage and
ordinary exterior connections use their analyzed wall orientation.

Positive connection flow is from `start_node_id` to `end_node_id`. Physical
connections use the configured discharge coefficient and effective opening area.
Virtual hallway connections use the signed quadratic loss relationship:

```text
K = f * length / hydraulic_diameter + bend_coefficient * bend_count
Q = A * sign(dP) * sqrt(2 * abs(dP) / (rho * K))
hydraulic_diameter = 2 * width * height / (width + height)
```

The provisional friction coefficient is `f = 0.08`; bend loss is `0.5` per
detected direction change. These are engineering placeholders, not calibrated
values.

The square-root relationship is regularized as
`Q = C * dP / sqrt(hypot(dP, epsilon))`, where `epsilon` is
`pressure_regularization_pa`. This odd function is exactly zero at equal pressure
and approaches the requested square-root flow outside the small regularization
range. The analytical derivative is used in damped Newton-Raphson. Internal
pressures start at the mean boundary pressure and backtracking bounds them between
the component's lowest and highest exterior pressures.

Components without an exterior pressure reference return zero flow and `None`
for undetermined internal pressures. Components with equal exterior pressures,
and all components at zero wind speed, return equilibrium pressures and zero
flow without Newton iterations. Zero-area connections are inactive and report
zero flow. A numerical failure returns `ScenarioStatus.FAILED`; unconverged
internal pressures and active connection flows are `None`, with diagnostics
identifying affected nodes and connections. This remains distinct from valid
zero-flow results.

## Physical airflow metrics

`calculate_physical_metrics(network, pressure_solution, config=None)` consumes a
matching prepared network and one completed directional pressure solution. It
does not rerun preparation or pressure solving. The result retains the pressure
solution and its numerical diagnostics. Positive `DirectedAirflow` values follow
the pressure connection's signed start-to-end convention; zero, closed, and
effectively stagnant connections are omitted. An active connection with an
unavailable flow makes its active component unavailable rather than being treated
as zero.

For each enclosed room or hallway section, incoming and outgoing flow are sums of
the retained directed relationships. Outdoor inflow includes exterior and
veranda boundary nodes; enclosed-room inflow is reported separately. The metrics
are:

```text
total_ach = 3600 * total_incoming_m3_s / volume_m3
direct_outdoor_ach = 3600 * direct_outdoor_incoming_m3_s / volume_m3
age_based_ach = 3600 / mean_air_age_s
```

Total ACH includes air from other rooms. Direct outdoor ACH includes only air
entering directly from an exterior or veranda boundary. Neither is an
architectural score.

### Mean air age and stagnant nodes

The operation finds nodes reachable by positive directed flow from an outdoor
boundary, then solves each connected renewed component with NumPy using
`Qout(i) * age(i) - sum(Q(j -> i) * age(j)) = volume(i)`. Exterior inflow has
age zero. This keeps upstream room volumes in the downstream age. The
`stagnant_airflow_tolerance_m3_s` default is `1e-10`; flows at or below it do not
form directed relationships.

Nodes without a sustained outdoor path are valid stagnant results: mean age is
`None`, age-based ACH is zero, and status is `MetricAvailability.STAGNANT`.
Numerical failures use `MetricAvailability.FAILED` and leave unavailable metrics
as `None`. A conservation residual above the configured tolerance invalidates
the affected active component. No NaN or infinity is returned as a valid metric.

### Upstream source attribution

The independent source categories are kitchen, bathroom, attached bathroom, and
garage. For each category, a dense linear mixing system calculates the fraction
of air arriving from enclosed nodes that previously passed through that category.
Outdoor inflow starts at zero. Outgoing air from a node in that category is
marked as one for that category, while that source node's own incoming fraction
remains the upstream mixture. Category fractions are independent and each is
bounded to `[0, 1]`; they need not sum to one. These fractions describe transfer
paths, not pollutant concentrations.

### Hallway room aggregation

`nodes` retains metrics for each hallway section. `rooms` also returns one metric
record per canonical room identity. Hallway room-level incoming and outgoing
flows exclude virtual passages between sections of that same hallway, while
direct outdoor inflow is summed across sections. Aggregate ACH uses aggregate
boundary inflow and summed volume. Mean age is volume weighted; if any positive
volume section is stagnant, aggregate age remains unbounded (`None`) and
age-based ACH is zero. Source fractions are airflow weighted across the hallway
boundary. `section_node_ids` preserves the section identities.

`PhysicalMetricDiagnostic` reports stagnant renewal, undefined age, significant
conservation discrepancies, single-opening exchange limitations, and numerical
metric failures. The model does not add an empirical correction for
turbulence-driven bidirectional exchange through one opening.

## Multi-direction analysis

`analyze_natural_ventilation(floor_plan, config=None, solver_config=None)` is the
high-level entry point. It prepares the finalized plan once, then runs pressure
solving and physical metrics sequentially for all eight values of
`WindDirection`. The returned `NaturalVentilationAnalysis` retains the prepared
network, effective configurations, selected operating scenario, configured
directional weights, every directional pressure and physical result, room
aggregates, diagnostics, and preparation/directional/total durations.

```python
from fpg_core.floor_plan_ventilation import (
    VentilationConfig,
    VentilationScenario,
    analyze_natural_ventilation,
)

analysis = analyze_natural_ventilation(
    floor_plan,
    VentilationConfig(scenario=VentilationScenario.OPEN_HOUSE),
)
if analysis.status.value == "complete":
    room_metrics = analysis.rooms
```

Use `analyze_prepared_airflow_network(network, config=None, solver_config=None)`
to rerun the eight directions without repeating geometry extraction, hallway
segmentation, or opening analysis. Solver configuration must retain the prepared
network's geometry-changing settings; compatible scenario, environmental,
availability, discharge, and passage-resistance settings can vary under the
single-direction solver's existing configuration rules. Each request selects
one scenario, so normal use and open house each run eight directions when
requested separately. Zero-weight directions are still solved and retained.

The default directional weights are equal (`0.125` each). A custom configuration
must define each `WindDirection` once, with finite non-negative weights summing
to one. Weighted means use those values without changing pressure calculations.
Aggregate records retain directional room metrics and provide weighted means,
finite minima and maxima, the directions of extrema, and the represented weight.
The order of directional results follows the `WindDirection` enum; equal extrema
select the first direction in that order.

Mean air age is represented without infinity: `weighted_mean_unbounded` is true
when any positive-weight direction is stagnant, and `maximum_unbounded` is true
when any direction is stagnant (including a zero-weight direction). Finite
minimum age remains available from renewed directions. Age-based ACH is
aggregated directly and is not derived from aggregated mean age. Stagnant
directions remain successful results with zero age-based ACH.

Source attribution summaries retain category-specific fractions, the conditional
weighted mean over directions where a fraction is defined, its maximum and
direction, and `coverage_weight`. A partial or unavailable summary does not mean
zero exposure. Directional results preserve the underlying room fractions.

`AnalysisStatus.COMPLETE` means all eight directions returned valid pressure and
physical results, including valid zero-flow and stagnant outcomes. A failed
direction remains in `directions` with its identity, pressure solution, and
diagnostics; remaining directions still run. Any failed direction makes the
analysis `INCOMPLETE` when at least one direction succeeded, or `FAILED` when
none did, even when its configured weight is zero. Aggregates retain finite
extrema and coverage, and do not renormalize a weighted mean across a failed
positive-weight direction. Preparation errors continue to raise
`VentilationPreparationError`.

Hallway room aggregates retain section node IDs and their geometry associations.
`hallway_sections` provides eight-direction metrics and geometry for each section.
Verandas remain exterior boundaries and do not receive room aggregates.
These physical summaries do not set ventilation targets or architectural scores.
