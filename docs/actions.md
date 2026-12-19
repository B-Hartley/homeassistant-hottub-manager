# Hot Tub Manager actions

Use **Developer tools → Actions** while signed in as an active administrator. Select the manager's config entry for `entry_id`. A Spa Client entry ID or a climate entity ID will fail. All eight actions check the caller before looking up the manager. Calls without an active admin user are rejected, including system and unattended automation contexts. This integration adds no custom triggers or conditions. Standard sensor state triggers and conditions can be used for monitoring.

Request a response for every action. Only `session_command` also works without a response. For YAML calls from a script, use a response variable. Refresh the plan after changes. If a revision is stale, review the latest data before submitting another change.

## Read the current plan

`hottub_manager.planner_snapshot` takes only `entry_id`. You can omit it when exactly one manager is loaded. This read-only action returns the manager ID, home time zone, weekly schedule, seven dated days, later bookings, active and next sessions, revision numbers, telemetry and controller, maintenance and lighting status.

With a single manager, the following call makes a useful first check.

```yaml
action: hottub_manager.planner_snapshot
data: {}
response_variable: tub_plan
```

Check `mode`, `controller.physical_commands_enabled` and `telemetry.available` independently. Estimated water temperatures and historical acknowledgements do not confirm current physical conditions.

## Edit bookings

`hottub_manager.session_command` takes `entry_id`, `command` and the snapshot's integer `session_revision` as `revision`. It returns the updated session revision. These commands change the plan. An already commissioned controller can act on plan changes.

| Command | Additional fields and effect |
| --- | --- |
| `use_now` | Book immediately. Optional `target` defaults to the normal temperature and `minutes` defaults to 30. |
| `ready_by` | Book for a specific time. Supply exactly one of `local_start` and `start`. The same defaults apply. |
| `edit_booking` | Change a future one-off booking. Supply `booking_id`, `schedule_revision`, `target`, `minutes` and one start field. |
| `cancel_booking`, `restore_booking` | Cancel or restore a future booking using `booking_id` and `schedule_revision`. No time, target or duration is accepted. |
| `end`, `extend`, `boost` | End, extend or request a bounded boost for the active session. Only `extend` accepts `minutes` (1–60, default 15). |
| `skip_next` | Skip the next booking. |
| `pause`, `resume` | Pause or resume the schedule. Resuming a schedule cannot arm the controller. |

Use the exact `booking_id` from the plan for a named action. Include `schedule_revision` whenever supplying a booking ID. Both are recommended on `end`, `extend`, `boost` and `skip_next` to prevent a stale display from affecting a successor booking. The schedule revision is also accepted as an additional freshness check on other session commands.

Use half-degree Celsius targets from the configured finish threshold through 40 °C. New and edited sessions last 5–360 whole minutes. Use `local_start` in `YYYY-MM-DDTHH:MM` in the Home Assistant time zone or `start` with an explicit UTC offset. Ambiguous or missing local times during daylight saving transitions are rejected. Future bookings must start within 14 days.

## Edit the recurring schedule

`hottub_manager.schedule_edit` takes all six fields below and returns the new schedule `revision`.

| Field | Meaning |
| --- | --- |
| `entry_id` | Manager config entry. |
| `scope` | `week` for a recurring change or `date` for an exception. |
| `day` | Weekday 0 (Monday) through 6 (Sunday), or an ISO date such as `2026-12-20`. |
| `index` | First slot 0 or second slot 1. |
| `revision` | Current `schedule_revision` from the snapshot. |
| `patch` | Changed fields only. For a dated slot, send YAML `null` to clear the override. |

A patch may include `enabled` (boolean), `start` and `end` (local HH:MM), `end_day_offset` (0 or 1 for overnight), `target` (°C) and `profile` (`auto`, `half_open_no_jets`, `open_no_jets` or `open_with_jets`). For example, `{"enabled": false}` preserves the remaining fields. Overlaps and unsupported durations are rejected.

## History and maintenance

- `hottub_manager.history_import` needs `entry_id`, Recorder history, verified thermal learning and mapped outdoor temperature, lid and jets. Set `days` to 1–14 (default 3). **Start with `dry_run: true`** to compare the candidate and current calibration. The default is false and can save a nonempty import. `replace_existing` defaults to false and must be true to replace existing observations. A preview never writes. The response reports status, dates, candidate and imported counts, comparison and quality diagnostics.
- `hottub_manager.maintenance_command` requires `entry_id`, the snapshot's `maintenance.revision` as `revision`, `command` and `confirm: true`. Use `import_legacy` without `kind` to copy available timestamps. With local logging enabled, `record` takes `kind` of `chlorine`, `filter` or `water`. The response contains the updated revision and records. Use `begin_water_change` before draining and `finish_water_change` only after the tub is full, primed and ready for normal operation. These commands take no `kind`. The pause survives restarts and suspends automatic commands, usage detection and learning without disarming existing automatic authorization. Finishing may allow existing automatic scheduling to resume. These actions never isolate equipment or dose chemicals; use the manufacturer’s electrical and plumbing procedures separately.

## Resume a live native controller

After installing **0.1.6**, restart Home Assistant and check the version sensor. As an administrator, open **Developer Tools → Actions** and switch to YAML mode. Use your own control health entity if you renamed it.

```yaml
action: hottub_manager.automatic_control
data:
  entry_id: "{{ config_entry_id('sensor.hot_tub_manager_control_health') }}"
  command: enable
  confirm: true
```

Use `enable` once for persistent scheduling on a previously reviewed native installation. The response `schedule_enabled` means the preference was saved. Check `automatic_controller.persistent` and `running` separately. The setting survives restarts and reloads, including while waiting for Power Down. The manager rechecks the current plan and safety conditions on observer updates. A blocked check shows `schedule_waiting` with the reason in control health. No previous thermostat command or local confirmation is replayed. A different device, changed control configuration, missing administrator or an unresolved command prevents operation until resolved.

When persistent control starts from acknowledged 28 °C standby, an existing verified lower target does not start a new 30-minute hold. The manager evaluates the current plan immediately. A new adjustment detected while running still starts a hold.

Use `command: cancel` to turn off automatic control across restarts. This leaves the physical target unchanged. Pausing bookings is separate.

### Optional single-session resume

For temporary control, replace `enable` with `resume`. A successful call returns `automatic_started`. Check `automatic_control` with `command: status` for the scheduler, write permission and last cycle. If ordinary lid and occupancy sensors lack source timestamps, use `resume_local` **only while beside the empty spa with the lid closed, staying there until the action returns**. Check for other writers and unresolved operations first. Never automate this confirmation.

Add `wait_for_power_down: true` under `data` for either resume command. With the grid clear, resume works immediately. If a confirmed Power Down alone blocks a verified standby resume, the action returns `waiting_for_power_down`. The scheduler stays stopped and cannot write. The manager remembers confirmed extensions and waits for fresh grid clearance. It then checks the current plan, administrator, spa, lid, occupancy and command history again. It never repeats a local confirmation. Time observed at the same lower manual target counts toward the hold.

The request expires after three hours. Cancel, reload or restart clears a pending request. A changed target or failed final check requires a new request. `keep_running` applies once control starts.

- The saved native review must match the administrator, thermostat and configuration. Resume checks the journal, physical packet, grid, writer inventory and current schedule. It sends no test command. A matching elevated target must be due to return to standby or match the active plan.
- A lower physical target from 26.5 to 28 °C can start a 30-minute manual hold. The manager only requests 28–40 °C. It respects further verified manual changes for another 30 minutes, then evaluates the latest plan, which may restore standby or heat for a booking. During a temporary packet gap at standby, the scheduler can wait without writing.
- With `keep_running: true`, clean shutdown or reload of an active native scheduler records a single-use request, valid for 15 minutes. The next startup checks the administrator, original source, unchanged review, last acknowledged operation, journal, grid, competing writers and new plan. For ordinary sensors with no source timestamp, continuation checks current empty and closed indications and fresh physical confirmation that both jet pumps are off. It does not repeat a local confirmation. A missing state, contradictory reading, unresolved operation or failed check blocks continuation. Inspect the last outcome and resume manually if blocked.
- A crash produces no clean handover. `command: cancel` stops the scheduler and cancels continuation without resetting the physical thermostat. Confirm the actual setpoint. Schedule pause and controller cancellation are separate actions.

## Initial setup and recovery

**Keep commissioning off during observation.** These actions can change physical equipment. Automatic control is experimental. Prepare a handover and recovery plan with the responsible operator. Never automate a confirmation or a locally witnessed action. Confirm the tub is empty, the lid is closed and you will remain beside it throughout any locally witnessed procedure. Do not share permits or paste responses into public issues.

| Action | Inputs, commands and responses |
| --- | --- |
| `hottub_manager.supervised_test` | Requires `entry_id` and `command`. See the [supervised procedure](supervised-command.md). `prepare` takes the verified downward test `target` in °C. `prepare_local` and `prepare_probe` additionally require local `confirm: true`. A probe uses the unchanged target. Preparation returns the prior and requested target, a single-use `token` and its 60-second lifetime. The matching `execute`, `execute_local` or `execute_probe` takes that token and explicit confirmation. The response reports status and operation. `cancel` revokes permission. `inspect_recovery` checks pending state. `review_recovery` requires the pending `operation`, independently observed `target` and confirmation. |
| `hottub_manager.automatic_control` | Requires `entry_id` and `command`. `status` reads current state. `enable`, `start`, `resume` and `resume_local` require `confirm: true`. Start requires separate opt-in, writer review, a successful supervised test in the current runtime and current readiness. Resume requires a saved native review and renewed checks. Optional `keep_running` defaults to false and applies only to native resume commands. Local resume also requires in-person witnessing. The result reports whether acceptance succeeded or was blocked. `cancel` revokes authority without sending a new thermostat target. Verify the actual setpoint before handing over. |
| `hottub_manager.lighting_test` | Requires `entry_id` and `command`. After a separate lighting review, `prepare` returns a 60-second single-use `token`. `execute` takes the token and `confirm: true` for one flash. The response includes status and, when applicable, the event ID. `cancel` revokes the permit. `inspect_recovery` checks a pending event. `review_recovery` requires its `event` ID, independently verified `observed` state (true for on) and confirmation. |

Recovery reviews record evidence without issuing another command. If a call times out, inspect the physical state and pending journal before deciding what to do. An error can occur after transmission.

## Editable next session card

[Download next-session.yaml](next-session.yaml) for a compact card that shows the next future booking even during an active session. It requires one Hot Tub Manager entry, a Home Assistant administrator and custom button-card 7. Use the card YAML in a manual card, or save it beside your views directory and include it from a view with `- !include ../next-session.yaml`.

Select **Change time**, choose the new local start time and press **Save**. A one-off booking keeps its target and duration. A recurring session gets an exception for that date only. If the plan changes during editing, cancel and reopen the editor. The card refreshes every 30 seconds when you are not editing.
