# Hot Tub Manager dev.42: recovery and reload reliability

This release closes defects in interrupted-command recovery, cancellation and integration reloads. The normal observer remains read-only; the existing separate thermostat and lighting test opt-ins retain their commissioning requirements.

## Thermostat command recovery

Every new durable thermostat intent records a hash of the selected Spa Client registry identity: config entry, unique entity identity and device. Recovery checks that identity before reading or accepting a review. Selecting another spa cannot clear an older spa's unresolved command. No physical command is replayed during recovery.

An existing journal with no pending operation upgrades normally. A legacy pending operation without an identity is retained and reports `recovery_source_unbound`; a different identity reports `recovery_source_changed`. These cases need manual assessment of the original command and device. Do not delete the record or treat the currently selected spa as proof of its origin. Neither status clears the record or enables control.

An interrupted or failed disk save may have committed before the error. Such a journal now refuses further work until a fresh runtime reloads it, preventing stale in-memory state from being used as a successful completion.

## Cancellation and transmission

An authenticated thermostat cancellation and owner shutdown revoke the current permission before waiting for an action lock. A final synchronous check immediately before the Home Assistant climate service also verifies that the runtime, pinned options and permit expiry remain valid. This closes the interval in which cancellation or reload could occur during the last packet read. Cancellation cannot retract a command already handed to Home Assistant.

The thermostat and light bridges distinguish a final rejection before any service call from a potentially transmitted command. A definitely unsent first command can be recorded as unsent. A service error after entry, or rejection of a later light edge after an earlier successful edge, still leaves unresolved intent. There is no automatic retry or compensating light-off command.

## Reload and accepted planning work

The observer retires as soon as unload begins. New requests, requests waiting for its mutation lock, and services encountering a retired-but-still-loaded HA entry are rejected. Previously accepted durable saves finish before a replacement observer can read the same stores. Current target programs become unusable immediately.

A Recorder query does not hold up retirement. Its result must obtain a new active-operation check at the save boundary, so it cannot replace calibration after its observer has retired. Telegram source validity also includes observer retirement, suppressing new handling and stale replies before the optional adapter finishes closing. Initial-refresh failures and later setup failures attempt cleanup, and optional adapter cleanup cannot prevent controller revocation or observer draining.

## Future booking display

The economic forecast covers the next 24 hours. Previously a real booking beyond that horizon could be shown as `no_booking`, including a zero-cost result. It is now labelled `outside_forecast_horizon`, explained in the display reason, and has no claimed forecast cost. A genuinely empty plan still reports no booking. Unknown/held water and the independent commissioning restrictions remain visible and unchanged.

## Verification and installation

Focused regressions cover source changes and unbound old records, ambiguous journal persistence, cancellation during final readback, definitely unsent and uncertain light commands, accepted/queued saves during shutdown, late Recorder queries, service rejection after retirement, initial setup failure and optional cleanup failure. Forecast tests cover the exact 24-hour boundary, measured/estimated water, unknown water and an empty schedule.

These tests exercise actual integration modules with isolated HA boundaries. They do not certify physical actuation or replace acceptance in the installed Home Assistant runtime. Install the matching component and bundled card and restart Home Assistant to load **0.1.0-dev.42**. The existing Spa Client **3.7.1.dev4** remains compatible. Existing heating/lighting controllers remain responsible until genuine source freshness, supervised physical acceptance and the reviewed ownership handover are complete.
