# Hot Tub Manager dev.49 — native thermostat acceptance

The native strategy now requests the full booked setpoint in one step. Qualified water, a provisional lower cooling estimate, or the conservative 28°C standby assumption determine when to start, not the thermostat target itself. The 15-minute allowance and 12-hour preheat limit remain. A booking commitment prevents changing water estimates from repeatedly delaying a started objective. The spa firmware regulates heater cycling. Native mode does not require a fresh numeric water reading to issue a verified booked thermostat target.

The strategy is explicitly selectable; the optimized strategy remains the default. Native control uses the same serialized actuator, durable journal, current administrator and writer inventory checks, physical source identity, and packet-confirmed setpoint acknowledgement. No automatic control starts on setup, restart or reload.

Confirmed planned Power Down can reduce the still-owned target to 28°C once and retain the same volatile acceptance epoch after physical acknowledgement. Clearance permits only a newly verified current objective. Actual grid loss, uncertain evidence, external target changes, failed release or restart cannot grant automatic resumption. Repeated autumn clock hours are compared as real instants.

## Handover checklist

- Update the complete integration and bundled card; verify both running versions. Spa Client 3.7.1.dev7 remains the intended compatible fork.
- Select native control in the integration options and optionally map the read-only legacy target template. Keep its helper inputs and calculations if useful, but separate any side effects or physical thermostat writers.
- Review the complete local inventory, including indirect writers, manually triggered scripts, dashboards, physical panel gestures and external clients. Do not publish instance-specific details.
- Verify booking times/targets and compare readiness and consumption, not just target differences. The native and legacy schedules may differ.
- With the tub locally supervised and a suitable elevated existing setpoint, suspend competing physical writers, enable the explicit acceptance options, perform the permitted downward test, and explicitly start automatic acceptance after current diagnostics pass. A target already at 28°C has no downward candidate.
- Keep a rollback route. After stopping the manager and checking any uncertain journal operation, restore the prior controller. A restart disarms the manager; do not assume its prior authority returns. If communication fails, the spa may retain its last acknowledged setpoint.

This preview is not a completed physical commissioning or an unattended-release certification. Native economic optimization, physical gesture/lighting parity and restart/rollback acceptance still require separate validation. Do not disable the existing physical controller merely to install this preview.

## Operational visibility

The read-only **Hot Tub Manager control health** sensor polls the controller owner's status separately from thermal observations. `acceptance_required` indicates that automatic acceptance is enabled but no current controller is armed (including after restart); `recovery_required`, `review_required` and `unavailable` also require attention. `grid_paused` is a normal verified planned pause, not a loss of control. The sensor's `attention_required` attribute supports local notification automations. Check unavailable/missing sensor states too. The last confirmed setpoint attribute is historical, not a physical reading. This sensor does not grant permissions, send commands, rearm after restart or implement automatic fallback. For a handover, configure a local notification and verify rollback before suspending the old controller.

## Explicit standby reacceptance after restart

A successful first native automatic acceptance records a private, source- and configuration-bound commissioning receipt. It records the administrator identity and a configuration digest, not configuration secrets or current write permission. Ordinary schedule edits do not invalidate it; changing other runtime configuration or the spa source requires a fresh supervised test. No controller starts on HA restart or reload.

After a restart, the same administrator can explicitly call `hottub_manager.automatic_control` with the manager entry ID, `command: resume`, and `confirm: true`. This is a new acceptance, not continuation of the old execution. It requires the native strategy, both commissioning opt-ins, the reviewed writer inventory, current grid, lid and occupancy evidence, a clear command journal, a recorded acknowledged 28°C target for this physical source, a fresh independent matching 28°C physical reading and a current native program. No temperature command is sent as part of preparation or review. A subsequently armed scheduler may follow the new current program, not a saved heating request. Any failed check leaves it disarmed. An elevated physical or previously acknowledged target is not adopted; use the normal supervised recovery procedure instead. An initial physical commissioning is still required. The control-health sensor can alert when explicit acceptance is needed; this does not implement automatic restart or fallback.
