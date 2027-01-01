"""Presentation styles scoped to the T-04-A experiment manager and monitor."""

from nicegui import ui


def experiment_launch_prompt(experiment_id: str) -> str:
    return (
        f"Run FPG floor plan experiment {experiment_id} using the trusted FPG experiment environment. "
        "Produce an architecturally accepted plan that meets its configured quality target. "
        "Explore and refine candidates as needed; report genuine blockers and exhausted budgets accurately. "
        "Complete only when the runtime confirms that the target is achieved."
    )


def target_achievement_label(status: str, achieved: object) -> str:
    if status == "prepared":
        return "Target not evaluated"
    if achieved is True:
        return "Target achieved"
    if achieved is False:
        return "Target not achieved"
    return "Target unavailable"


def workspace_style() -> None:
    ui.add_css("""
    .t04-root {
        --t04-bg: #1e1e1e; --t04-panel: #252526; --t04-line: #3c3c3c;
        --t04-muted: #aeb5bf; --t04-accent: #75beff;
        --t04-good: #83d6a4; --t04-bad: #ff9397; --t04-warn: #e5c07b;
        width: 100%; min-width: 0; color: #e4e7eb;
    }
    .t04-root .q-btn { text-transform: none; letter-spacing: 0; }
    .t04-muted { color: #aeb5bf; font-size: 12px; }
    .t04-good { color: #83d6a4; }
    .t04-bad { color: #ff9397; }
    .t04-warn { color: #e5c07b; }
    .t04-status { font-size: 12px; white-space: nowrap; }
    .t04-manager { max-width: 1500px; margin: 0 auto; padding: 4px 2px; }
    .t04-manager-grid { display: grid; grid-template-columns: minmax(280px, 350px) minmax(0, 1fr);
        gap: 14px; align-items: stretch; width: 100%; }
    .t04-panel { background: #252526; border: 1px solid #3c3c3c; border-radius: 6px;
        min-width: 0; padding: 16px; gap: 12px; align-items: stretch; }
    .t04-history { min-height: 360px; max-height: 68dvh; overflow: auto; scrollbar-gutter: stable; }
    .t04-history-row { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(100px, 1fr) 78px 28px;
        align-items: center; gap: 10px; padding: 10px 12px; width: 100%; min-width: 0;
        color: inherit; text-decoration: none; border-bottom: 1px solid #3c3c3c; transition: background 150ms ease; }
    .t04-history-row:hover { background: #313941; }
    .t04-history-row:focus-visible { outline: 2px solid #75beff; outline-offset: -2px; }
    .t04-history-new { animation: t04-arrive 280ms ease-out both; }
    @keyframes t04-arrive { from { opacity: 0; transform: translateY(-5px); } to { opacity: 1; transform: none; } }
    @media (prefers-reduced-motion: reduce) { .t04-history-new { animation: none; } }
    .q-page:has(.t04-monitor) { height: 0; }
    .nicegui-content:has(> .t04-monitor) { height: 100%; min-height: 0; padding: 0 12px 12px; gap: 0; }
    .t04-monitor { height: var(--t04-height, calc(100dvh - 66px)); min-height: 0; flex: 0 0 auto; display: flex; flex-direction: column; gap: 8px; overflow: hidden; }
    .t04-toolbar { min-height: 44px; flex: 0 0 auto; width: 100%; gap: 8px; align-items: center;
        padding: 4px 0; border-bottom: 1px solid #3c3c3c; justify-content: space-between; }
    .t04-toolbar .q-btn { min-height: 28px; padding: 3px 7px; }
    .t04-grid { display: grid; flex: 1 1 auto; min-height: 0; width: 100%;
        grid-template-columns: minmax(0,1fr) clamp(315px, 30vw, 430px); gap: 10px; }
    .t04-canvas-area { min-width: 0; min-height: 0; position: relative; overflow: hidden; }
    .t04-canvas-area .v3-canvas-shell { height: 100%; min-height: 0; }
    .t04-canvas-actions { position: absolute; right: 12px; top: 12px; gap: 5px;
        background: #252526; border: 1px solid #424a56; padding: 4px; border-radius: 5px; z-index: 2; }
    .t04-side { min-height: 0; min-width: 0; background: #252526; border: 1px solid #3c3c3c;
        border-radius: 5px; display: flex; flex-direction: column; overflow: hidden; }
    .t04-side .q-tabs { flex: 0 0 auto; border-bottom: 1px solid #3c3c3c; }
    .t04-side .q-tab { padding: 0 8px; min-height: 42px; }
    .t04-side .q-tab__label { font-size: 12px; text-transform: none; letter-spacing: 0; }
    .t04-side .q-tab-panels { flex: 1 1 auto; min-height: 0; background: transparent; overflow: hidden; }
    .t04-side .q-panel { height: 100%; overflow: auto; overscroll-behavior: contain; }
    .t04-side .q-tab-panel { padding: 14px; min-width: 0; }
    .t04-metrics { display: grid; grid-template-columns: 1fr 1fr; gap: 16px 12px; width: 100%; }
    .t04-value { font-size: 22px; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 1.2; }
    .t04-score { font-size: 36px; font-weight: 600; line-height: 1.1; font-variant-numeric: tabular-nums; }
    .t04-candidate { width: 100%; border: 1px solid #414141; background: #28292b; border-radius: 5px;
        padding: 7px 9px; min-height: 43px; text-align: left; }
    .t04-candidate .q-btn__content { width: 100%; justify-content: space-between; }
    .t04-candidate-selected { background: #293b4d; border-color: #75beff; }
    .t04-rule { width: 100%; padding: 10px 0; border-bottom: 1px solid #3c3c3c; gap: 4px; }
    .t04-dialog { width: 80vw; max-width: 1200px !important; height: 80dvh; max-height: 80dvh;
        background: #252526; display: flex; flex-direction: column; padding: 0; gap: 0; overflow: hidden; }
    .t04-dialog-head { flex: 0 0 auto; padding: 12px 18px; border-bottom: 1px solid #3c3c3c; }
    .t04-dialog-grid { display: grid; grid-template-columns: 190px minmax(0, 1fr); flex: 1; min-height: 0; width: 100%; }
    .t04-dialog-nav { padding: 10px; background: #202020; border-right: 1px solid #3c3c3c; overflow: auto; gap: 4px; }
    .t04-dialog-body { padding: 16px 20px; overflow: auto; min-height: 0; min-width: 0; gap: 12px; }
    .t04-dialog-nav .q-btn { justify-content: flex-start; text-transform: none; }
    .t04-dialog-nav .q-btn__content { justify-content: flex-start; text-align: left; }
    .t04-dialog .q-btn { text-transform: none; }
    @media (max-width: 1000px) {
        .t04-grid { grid-template-columns: minmax(0,1fr) 315px; }
        .t04-toolbar { gap: 4px; }
    }
    @media (max-width: 800px) {
        .q-page:has(.t04-monitor) { height: auto; }
        .nicegui-content:has(> .t04-monitor) { height: auto; }
        .t04-monitor { height: auto; overflow: visible; }
        .t04-grid, .t04-manager-grid { grid-template-columns: 1fr; }
        .t04-canvas-area { height: 58dvh; min-height: 320px; }
        .t04-side { min-height: 420px; max-height: 75dvh; }
        .t04-history-row { grid-template-columns: minmax(0,1fr) 90px 55px 18px; gap: 6px; }
        .t04-dialog { width: 94vw; }
        .t04-dialog-grid { grid-template-columns: 125px minmax(0,1fr); }
        .t04-dialog-body { padding: 12px; }
    }
    """)


def status_class(status: str) -> str:
    if status in {"valid", "completed", "accepted"}:
        return "t04-good"
    if status in {"invalid", "failed", "execution_error", "input_error", "unacceptable"}:
        return "t04-bad"
    if status == "active":
        return "lab-accent"
    if status == "prepared":
        return "lab-accent"
    return "t04-warn"


def readable(value) -> str:
    return str(value if value is not None else "Unavailable").replace("_", " ").capitalize()


def score_text(value) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") if isinstance(value, (int, float)) and not isinstance(value, bool) else "—"


def duration_text(value) -> str:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return "—"
    seconds = max(0, int(value))
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}m {seconds:02d}s" if minutes else f"{seconds}s"
