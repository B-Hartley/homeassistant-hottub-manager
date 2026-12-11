# Hot Tub Manager dev.29 preview

## Temperature evidence continuity

Repeated reads of an identical, still-fresh physical packet no longer reset the cooling estimate, advance the anchor, or add another comparison. Inconsistent duplicates still invalidate continuity.

An idle report that repeats the last circulation-associated temperature is potentially held, not a verified fresh measurement. The raw reported value remains visible, but is excluded from water-dependent shadow decisions, thermal learning, and new heating programs. If the provisional cooling estimate remains valid, its lower allowance may be used only for the display forecast; after expiration the unchanged report remains uncertain. This is a conservative heuristic, not proof of the firmware's measurement behavior. A new eligible circulation sample clears the uncertainty.

## Upgrade and acceptance

Install the matching bundled component and dashboard from a successful dev.29 workflow. No history replacement or new configuration is required. Keep existing heating automations enabled. Automatic physical control and forced circulation remain disabled. Inspect the reported and estimated water values, estimate status, and commissioning blockers after ordinary circulation. Regression coverage includes duplicate packets, estimate expiration, uncertain idle readings, learning isolation, and planner/dashboard presentation. Live measurement validity still requires commissioning.
