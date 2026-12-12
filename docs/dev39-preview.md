# Hot Tub Manager dev.39: physical light observation

The companion Spa Client 3.7.1.dev4 exposes the two fitted-light channels directly from the immutable received status packet. It does not change any setter, equipment command or upstream light entity behavior. The manager preserves true, false and unknown distinctly, rejects stale/disconnected/incompatible packets, and displays the sampled channels. Older clients remain supported with unknown light readback.

The administrator planner snapshot additionally checks the existing activity-light binding against the same Spa Client config entry and device registry identity. The light channel is taken from the source's unique ID suffix, never inferred from a name. A group or unrelated light cannot qualify. The card compares the sampled physical state with the HA entity state for diagnostics only; this is not a command acknowledgement, source timestamp, or ownership permit. A match does not prove that no other writer acted. The planner view is imported during service setup rather than for the first time in a snapshot call.

## Lighting cutover boundary

The legacy rollover convention is two one-second flashes on Friday and one on other days. Preserve it if still wanted, but do not force an already-on or occupied spa off to signal a booking. The physical readback is a prerequisite for a bounded flash adapter, not the adapter itself. Spa Client's current toggle setter optimistically changes cached state; a cache update must never be accepted as a physical acknowledgement.

The patio exit timer must not own a shared group that is also used by garden motion, manual controls or other automation. Review group membership, all member writers and the existing manual override. Prefer a single local garden-light owner with an explicit timed exit request rather than an independent five-minute turn-off from Hot Tub Manager. Keep existing lighting and heating workflows active until this is reviewed and commissioned. No flash, patio timer, automatic heating or other physical command is added here.

## Installation

Use the matching dev.39 integration/card; dev4 is needed only for the new physical light fields. Fully restart HA after replacing integration files. An options reload or manifest on disk is not proof that the new Python modules are executing. Check the live version sensor and planner snapshot after restart. Back up configuration and session storage before upgrading.
