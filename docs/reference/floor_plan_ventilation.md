# Floor Plan Ventilation

## Purpose

Prepares a reusable airflow network from a finalized `FloorPlan`. This phase
establishes pressure nodes, exterior boundaries, physical opening connections,
hallway passages, dimensions, and scenario availability. The single-direction
solver calculates wind pressure and steady airflow. ACH, air age, and scoring
remain out of scope.

## Public API

```python
from fpg_core.floor_plan_ventilation import (
    VentilationConfig,
    VentilationScenario,
    WindDirection,
    prepare_airflow_network,
    solve_airflow_network,
)

network = prepare_airflow_network(floor_plan, VentilationConfig())
solution = solve_airflow_network(network, WindDirection.FRONT, VentilationConfig())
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
