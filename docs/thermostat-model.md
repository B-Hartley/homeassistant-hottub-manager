# Experimental thermostat model
A separate pure simulator predicts heater demand with an provisional 1.0 C start
differential and -0.5 C stop differential, preserving previous heater state
inside the deadband. These are hypothetical parameters, not measurements of
a specific spa. The default reflects a reported displayed-temperature behavior,
not verified continuous switching thresholds. Negative stop offset means heating
continues above the setpoint. The independent 40 C modeled water cap remains;
candidates that overshoot it are rejected. A one-minute numerical simulation evaluates half-degree
setpoints from 28 to 40 C and ranks candidates by modeled duty error,
then endpoint temperature error. No minimum on/off dwell, sensor lag,
circulation or native protection behavior is assumed. The advisory forecast
uses a learned band only when live evidence reaches provisional status;
this does not enable physical control. Compare against independently verified heater
transitions at unchanged physical setpoints before using it for control.

Historical import now also reports provisional observed heater transition offsets and counts. It requires continuous observations no more than 90 seconds apart and at least five minutes at an unchanged setpoint before each transition. Sparse Recorder data may yield no usable evidence; no artificial heartbeat is synthesized. Observed offsets are not exact switching thresholds, and may be confounded by circulation, native protection or temperature quantization. They are not persisted or used to alter the controller.

## Competing hypotheses
The simulator can evaluate 0.5 C and 1.0 C switch-on offsets, both with a -0.5 C switch-off offset. It ranks only setpoints whose simulated trajectories stay within bounds under every hypothesis, using worst-case heating-duration and endpoint errors. A prohibited interval excludes candidates with any simulated heater demand. Empty results are allowed and never trigger a fallback command. This short-horizon comparison is still experimental and is not connected to physical or shadow control. Display quantization, native protections and switching delay remain unmodeled.

Live learning now stores up to 100 start and 100 stop offsets locally, independently from imported history. It requires the existing learn-from-mode opt-in, closed cover, jets off, verified fresh matching physical setpoint and clear grid evidence. Restart resets continuity but retains accepted offsets. Signed offsets are target minus observed water, so a stop above target is negative. Climate water and heater state are still HA observations, not independently authenticated packet fields. Provisional offsets may inform the advisory forecast and preheat shadow; they are not commissioning approval or permission to send physical commands. Ordinary active-session forecasts hold the same comfort target as active shadow policy and report infeasible maintenance when the modeled deadband cannot meet its comfort bounds. See [forecast precision](optimizer-precision.md) for the remaining policy limitations.

## Commissioning diagnostics
Live, qualified heater transitions within 120 seconds of an observed directional setpoint change are counted separately as setpoint-associated starts or stops. Association does not prove causation. Unknown samples, gaps over 90 seconds and abrupt water changes cancel pending evidence. These persisted counts are diagnostic only and do not satisfy the natural switching gate. The shadow audit also exposes elapsed withheld minutes by cause over its existing rolling window, without changing the commissioning thresholds.
