# Activity detection
Optional local entity selectors map cover classification, people detection, jets, circulation, lights, nearby door contacts and motion. No household IDs or camera images are needed. Normalize unknown and unavailable inputs to unknown; validate freshness using source-specific semantics, not time since last state change alone.

Stored usage-profile values include automatic, half-open without jets, fully open without jets and fully open with jets. The current runtime does not use per-slot profiles in forecasts. The first-release review defers that selector and additional predictive profile models; actual cover and pump observations can still qualify learning samples.

Direct people detection confirms occupancy; indirect evidence can indicate preparation but cannot independently start heating. A closed cover, stopped jets and confirmed absence following occupancy suggests finishing. The eventual runtime must debounce absence, require sustained corroboration, avoid ending a session merely because detection drops briefly, and make inferred completion visible. Circulation alone is not occupancy.

Automatic extension is opt-in and bounded relative to the original session end, not a rolling unlimited extension. Manual finish, grid constraints, next session and maintenance inhibit it. Further autonomous usage behavior is deferred until the core controller is reliable. Shower control is excluded and water-flow inference is outside the first-release scope. No camera footage or household history is uploaded.

This is an implementation note, not the current release checklist. See [current status](development-status.md) and the [design/code review](design-review-2026-12-05.md) for connected behavior and acceptance gates.
