# Activity detection
Optional local entity selectors map cover classification, people detection, jets, circulation, lights, nearby door contacts and motion. No household IDs or camera images are needed. Normalize unknown and unavailable inputs to unknown; validate freshness using source-specific semantics, not time since last state change alone.

Usage profiles: automatic, half-open without jets, fully open without jets, fully open with jets. Profiles are independently configurable per occurrence or recurring slot and affect predicted usage losses, not physical controls. Actual cover and pump readings take precedence over expectations when learning.

Direct people detection confirms occupancy; indirect evidence can indicate preparation but cannot independently start heating. A closed cover, stopped jets and confirmed absence following occupancy suggests finishing. The eventual runtime must debounce absence, require sustained corroboration, avoid ending a session merely because detection drops briefly, and make inferred completion visible. Circulation alone is not occupancy.

Automatic extension is opt-in and bounded relative to the original session end, not a rolling unlimited extension. Manual finish, grid constraints, next session and maintenance inhibit it. Garage contact and outdoor motion may support an optional existing shower action, but must not trigger it independently; use a locally configured, explicitly enabled and rate-limited preparation rule. No camera footage or household history is uploaded.

This milestone supplies pure inference and extension functions and tests. Historical usage learning, persistence, sensor subscriptions, shower action, session completion debounce and runtime wiring remain future work.
