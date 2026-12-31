# Workspace V3

V3 is an independent, headless floor-plan evaluation workspace. It does not
import or package FPG Core. Its reusable evaluation code is in
`infrastructure/evaluation`; T-04-A owns its CLI, default inputs and fixtures.

Lengths use project units (10 units = 1 metre) and areas use square project
units (100 = 1 square metre). Coordinates increase rightward in X and toward
the back in Y. This is a geometric evaluator, not building-code certification.
