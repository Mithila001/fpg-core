# T series

Self-contained, optional Lab trials. See the [T-series policy](../../../../docs/experiments/t.md)
for ownership, discovery and removal.

Add a separate package for each trial. A package named like `t01a` provides
a lightweight `register_pages(runtime)` returning (title, description).
Keep the implementation and dependencies out of package initialization.
The Lab catalogue discovers these packages automatically on startup.
