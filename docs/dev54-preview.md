# Hot Tub Manager dev.54 — supervised measurement experiment

Includes dev.53 handover monitoring and the improved booking-start assessment from PR #76.

## Test whether resending the same target prompts circulation

The explicitly confirmed local `prepare_probe` and `execute_probe` commands resend the verified existing thermostat target once, only while the spa is idle in Ready mode. They require the reviewed and suspended writer inventory, current grid/source/physical evidence, a clear journal, a locally present administrator and the separate one-use permit. No raised setpoint, automatic retry or jet command is introduced. Normal duplicate suppression is unchanged.

A subsequent matching frame returns `setpoint_unchanged`. This is not proof of command reception, and does not replace the previous acknowledged control command or establish the downward-test commissioning proof.

## Observe the result

After that result, the existing passive sampler observes the next two minutes without sending commands. It reports the first observed dedicated circulation, any qualified water reading, elapsed seconds from completion of the unchanged-state readback and whether heating was also seen. A successful qualified observation finishes the trial early. With sufficient continuous observations, the result can distinguish circulation without a qualified report from no circulation observed in the window. Lost coverage, source discontinuity, conflicting target, jets, lid or occupancy change interrupts the trial instead of claiming a negative result.

Results are held in memory and exposed as read-only HA sensors/dashboard history; normal Recorder history can preserve sensor changes if configured. Reload clears the in-memory trial. Timing is not a true firmware probe timestamp and natural circulation can coincide with a command. Compare multiple supervised trials with ordinary no-command cycles before drawing conclusions.

See the [measurement experiment guide](measurement-experiment.md) for how to perform the local test and [dev.51](dev51-preview.md) for the separate physical takeover procedure. A qualified water observation does not grant actuator authority. No automatic measurement requests are enabled by this release. Install matching integration and card versions; this release is not yet physically tested.
