# FPG Training

Reinforcement learning framework for improving automated floor-plan generation through learned solver hint points.

## Architecture

FPG Training is an independent Python package within the FPG repository.

Dependency direction:

FPG Training → FPG Lab (MA2) → FPG Core

Core and Lab must not depend on Training.

## Technology Stack

- Python 3.13
- Gymnasium
- Stable-Baselines3 (SAC)
- PyTorch (CPU)
- NumPy
- TensorBoard

## Project Structure

- `fpg_training/` — Training implementation.
- `configs/` — Training and experiment configurations.
- `tests/` — Training-specific tests.
- `runs/` — Generated logs, models and training artifacts.
- `requirements-windows.txt` — Verified Windows dependency snapshot.

## Current Status

The project foundation is complete. Dependencies, package imports, SAC training and TensorBoard have been successfully verified.

MA2 exposes prepared generation and execution with room-centre hints. In debug
mode, solver attempt details include time to the first feasible solution. See
`../fpg-lab/docs/experiments/ma2-architecture.md` for the integration contract.
Scenario generation and the training environment remain to be implemented.

The initial configuration is available at `configs/default.toml`. Configuration semantics and MA2 integration remain to be implemented.

## Development

Use the dedicated `.venv` environment. Core and Lab are installed as editable dependencies.

Generated training artifacts must remain under `runs/` and must not be tracked by Git.
