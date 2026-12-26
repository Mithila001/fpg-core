# Lab UI standards

## Required

Keep interaction states legible, including selection, focus, disabled controls,
errors and progress. Distinguish room categories with consistent colors and
readable labels or a legend. Give destructive actions a consistent danger style.
Use the shared button roles for primary, secondary and destructive actions.
Use the [shared floor-plan canvas](../workspaces/v1/infrastructure/visualization/README.md)
for plan geometry and follow its interaction and orientation conventions.

## Starting points

Use a dominant left workspace with narrower right context, compact top or view
controls, and a readable legend where useful. Adapt the layout to non-canvas
experiments and configuration pages. Keep the object of inspection prominent.
Show frequently selected records directly when space permits. Use secondary
dialogs or menus for uncommon actions. Use short labels, remove redundant
explanations, and put detailed guidance close to the decision it supports.

## Examples and review

Use elements appropriate to each workspace, such as the M-series plan views
or the T-series analysis canvases. Check edited pages at typical desktop widths
such as 1440 and 1280 pixels. Review the primary action, selection and feedback,
visible room distinctions where applicable, and whether text earns its space.

Use `ResultWorkspace`, `shell`, and `action_button` before adding new page
primitives. Room colors come from `infrastructure.figures.ROOM_COLORS` by room
type; labels distinguish instances. Keep status and diagnostic colors independent.
Visible selection rows are useful for repeated choices; bound long lists.
Existing screens are examples to adapt, not mandatory layouts.
