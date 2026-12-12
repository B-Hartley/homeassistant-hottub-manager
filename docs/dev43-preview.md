# Hot Tub Manager dev.43: control readiness and activity continuity

This release fixes three gaps in the existing handover foundations. Normal operation remains observation-only. The separately opted-in supervised tests retain their existing authorization requirements; the HA automatic gate still denies arming and no autonomous scheduler is connected.

## Revalidate the current plan at transmission

The controller now checks the exact immutable observer program synchronously at the final Home Assistant service boundary. This closes the interval between the last asynchronous authorization and the final physical packet read: a session edit, schedule change, observer refresh, retirement, source/options change or expired program can no longer send an obsolete automatic target after that read returns.

The same validator checks the current observer record, both revisions, configuration, uncertain session storage and age. An absent, failing or non-boolean validator cannot authorize automatic control. Rejection before service entry records the intent as not sent and revokes automatic permission; the supervised path still checks its own permit. A successful service call is still insufficient: matching later physical readback is required.

## Removing owned demand when water is unknown

Some native idle packets provide a current setpoint and Ready mode without a numeric water-temperature report. A program to return an already-owned demand to **28°C** no longer needs a numeric water or heater field merely to remove that demand.

The exception is restricted to the existing `standby`, `manual_finish_or_pause` and `grid_constraint` reasons. Both the before and requested targets must be valid High-range half-degree values, the requested target must be exactly 28°C and it cannot increase the target. The runtime must already own the exact physical baseline. Fresh connected Celsius High-range Ready readback, matching selected source identity, current program, independent authorization, durable intent and physical acknowledgment remain mandatory. An external/manual change relinquishes ownership. There is no compensating command after an uncertain write.

Heating and maintaining a booked target continue to require qualified numeric packet water and heater evidence. Initial automatic arming also keeps its full thermal requirements. A scheduled target of 28°C does not acquire the standby exception just because the number is the same. A provisional cooling estimate never supplies control evidence.

An unavailable or stale program now revokes the dormant automatic permission instead of leaving it armed. Revocation itself sends no command and cannot change the spa's existing setpoint. Handling an in-progress observer refresh, longer source loss and removal of owned demand remains part of the unconnected scheduler/lifecycle acceptance work; these changes do not make it safe to turn on an autonomous controller.

## Source-based use and finish durations

Automatic session extension and early finish must be based on advancing source observations. Re-reading one still-fresh camera frame cannot accumulate the one-minute confirmed-use or three-minute confirmed-finish interval. The evidence reader retains the source identity and timestamp for both the lid and people observations; the continuity gate compares source progression as well as elapsed observation time.

Repeated unchanged samples can preserve an existing sequence while within the freshness limit, but cannot add evidence duration. Missing provenance or an unverified observation resets the current duration. Previously confirmed use survives a short uncertain classification within the same booking and source continuity, allowing a later complete three-minute finish interval. A source gap, regression, conflicting reuse of a timestamp, rebinding, blocked operation or booking change also invalidates that earlier use. Rebinding one source cannot lower the other source's timestamp watermark. Both required sources must support the claimed duration. Ordinary unverified activity displays and learning inputs are not promoted to commissioning evidence.

The existing Frigate entities without source timestamps still require an accepted timestamped evidence source. This release does not deploy the optional Frigate patch, configure MQTT sensors or synthesize timestamps from Home Assistant publication times.

## Verification and installation

Regression coverage exercises the actual observer, runtime and HA service bridge with isolated HA boundaries. It includes revision/expiry/revocation during the final packet read, unknown-water standby, loss of water after the durable intent, external target changes, native-mode changes, repeated source frames and source discontinuities. The full Python and dashboard suites, compilation and preview package construction are required before merge. These checks do not establish live physical commissioning or installed HA/browser acceptance.

Install the component with its matching bundled card, restart Home Assistant and verify **0.1.0-dev.43**. Existing schedule, session and calibration stores need no migration. Spa Client **3.7.1.dev4** remains compatible and does not need another update for this Manager build. Existing heating, shared power-cut and Telegram automations remain responsible until the separately reviewed ownership handover.
