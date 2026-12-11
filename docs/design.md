# Product and control design

This document specifies proposed behavior. The [implementation contract](implementation.md) defines interfaces; the [calibration method](calibration-method.md) explains predictions and their limits.

The [5 December design/code review](design-review-2026-12-05.md) sets the first-release scope and priorities. Optional ideas below are not release requirements. Use [current status](development-status.md) to distinguish implemented behavior from proposals.

## 1. Planner and session experience

The main view shows today and the next six local dates. Every date has two rows with an enabled checkbox, start, finish and independent target temperature. A separate **Usual week** view edits the repeating Monday–Sunday template. The screen labels whether an edit affects a date or future recurring slots. Disabled slots remain editable.

Save all edited rows atomically. A dated exception takes precedence over the usual week without changing other dates. Resetting a date to usual settings previews what will revert. Completed or cancelled occurrences are not revived by an unrelated edit or restart.

The status section shows current water temperature, current/next session target, predicted ready time, actual heating, next planned action and reason. Distinguish measured readiness from predicted readiness and command acknowledgment. A timer finishing does not prove warm water. Show an upper as well as lower arrival tolerance because the tub has no active cooling actuator.

An expandable timeline combines recorded water temperature, predicted temperature and uncertainty, sessions, cheap periods and power events. A candidate comparison explains why a particular overnight temperature was selected. Missing prices or model confidence appear explicitly; unknown cost is not displayed as zero.

### Actions

| Action | Intended result |
| --- | --- |
| Use now | Immediate one-off booking, normally 30 minutes, using the explicitly selected or locally configured default temperature |
| Ready by | One-off booking with a chosen start, duration and temperature |
| Extend | Add 15 minutes by default, subject to duration/conflict validation |
| End session | Complete the applicable occurrence, cancel its pulse and return to operational Off |
| Skip next | Cancel one dated occurrence while preserving its recurring slot |
| Resume | Explicitly release the selected hold or reopen an occurrence |
| Pause / Away until | Suspend planned and event comfort heating while preserving the schedule |
| Maintenance | Relinquish management for servicing while leaving native controls accessible |

Use now cannot instantly heat cold water. Show the achievable ready time and offer extension when the selected duration is too short. A late session may continue recovering until its defined end, but does not hold comfort temperature indefinitely.

A one-off overlapping an active occurrence attaches to that occurrence under an explicit temperature/extension choice. Reject conflicting future bookings rather than silently taking the higher temperature.

## 2. Manual finishing and thermostat ownership

During setup, import or enter the existing **manual-finish threshold** locally. A genuine external thermostat target strictly below that threshold ends the current or preparing occurrence. Equality does not trigger this gesture. Validate session temperatures so they cannot overlap the finish gesture.

Persist the completion and manual hold. Return to **28°C in High range**, subject to supported capabilities; other range baselines are explicit local settings. The hold prevents an event or delayed callback from immediately restarting the finished session. It expires when the next distinct booking enters its legitimate preparation window, allowing that session to be ready on time.

If no occurrence is being prepared or used, manual turn-down creates a hold without deleting an unrelated future booking. End session remains effective even if the thermostat is already low and generates no state transition.

Ordinary external target changes during use affect that occurrence, not the whole usual week. Outside a session, an explicit manual target may create a visible bounded manual session under a configured policy. All actions respect range and event constraints.

An optional top-side turn-up gesture can start Use now using a locally configured threshold. Only genuine external intent qualifies: the manager's own high-temperature writes cannot trigger it. A separate explicit Boost action may create a bounded 40°C session; it is distinct from the two-minute heater-trigger pulse and still has a visible expiry.

The manager must distinguish its own writes from external control. Its standby command is not a manual cancellation, and its 40°C pulse is not an instruction to create another session. When provenance is uncertain, report uncertainty and rely on explicit Start/End actions instead of inventing intent.

## 3. Heating and electricity decisions

**Upstream-first, minimum complexity.** Let Spa Client and spa firmware manage communications, thermostat switching, pumps, circulation and filtration. The Manager decides when heat is useful and what temperature is needed; it does not independently regulate a heater or duplicate native firmware rules. Prefer one sustained setpoint per useful heating phase and avoid commands when the current physical target already matches. Keep the existing scheduler, planner and one serialized writer.

Ready is the ordinary preparation/use mode. Rest permits heating during filtration, so it is not a hard Off. Retain the validated 28°C demand floor for idle, session finish and Power Down. Evaluate native Rest for extended idle or Away only if reduced circulation losses or consumption outweigh poorer temperature visibility and do not harm readiness. A deliberate external Rest/Hold or unexpected Ready in Rest must inhibit control. Automatic mode changes require physical acknowledgment, exclusive ownership and supervised recovery tests before enabling them; do not create a separate mode scheduler. Use native behaviour instead of an additional probe or pulse when it demonstrably meets the same requirement; retain the requested session-start pulse until its necessity is tested.

Booking start means **ready to use**, not start heating. Work backwards from the desired temperature, accounting for outside conditions, credible model uncertainty, cover state and blocked intervals. Replan when material inputs change.

The overnight window ends at **05:30 local time**. Its beginning comes from the configured tariff; the design does not assume a particular cheap-period start or price. Assign each cross-midnight window to its ending date. After midnight, test for bookings on that same date.

Only an enabled, non-cancelled booking on that usage date permits routine overnight storage. Both morning and evening bookings count. A turn-up event does not bypass an unused night's guard. Explicit current use or a session already spanning the boundary still receives its own session demand.

Evaluate candidate cutoff temperatures including **38°C, 39°C and 40°C**, other supported useful steps, and no extra overnight heat. Compare the complete heating cost, including warming/holding losses and later top-ups. Finish cheap heating as late as feasible near the cutoff. A hotter candidate may use more electricity yet cost less if it displaces expensive later heating. [Method](calibration-method.md)

The storage ceiling is the lower of 40°C and the currently supported maximum. If overnight heat cannot last until an evening booking within this limit, plan a later top-up and disclose it. If residual heat would make a lower-temperature session too hot, limit storage or report the infeasibility. Never assume active cooling.

### Power events

Consume eligible Power Up/free-power and joined Power Down intervals from configured sources. Prefer current Octopus Power Up/Down entity families; their documentation describes older Saving Session/Free Electricity names as transitional. Fetch the whole bounded planning interval rather than relying on the calendar's current/next attributes. [Octoplus documentation](https://bottlecapdave.github.io/HomeAssistant-OctopusEnergy/entities/octoplus/)

Power Up can request useful additional heat up to the ceiling, including daytime opportunities without a booking if configured. Preserve session comfort, manual holds, overnight eligibility and cooling feasibility. Preheat before Power Down when possible; during the event reduce demand to standby. If that causes a shortfall, show it rather than quietly reheating during the block.

Participation is separate from event discovery. No automatic enrollment is performed. A free-power label does not establish a zero tariff: show estimated tariff charges and potential credits separately. [Octopus services](https://bottlecapdave.github.io/HomeAssistant-OctopusEnergy/services/) and [pricing FAQ](https://github.com/BottlecapDave/HomeAssistant-OctopusEnergy/blob/91d0fd8d47aa18dafa6a343e812dcfdec100f533/_docs/faq.md)

## 4. Two-minute session-start pulse

For a scheduled session, request **40°C from two minutes before start until start**, then restore the current effective session target. For Use now, one eligible pulse begins immediately and ends after 120 seconds. Extending a session does not repeat it.

This is a thermostat request, not a guarantee of two minutes of physical heater operation. Skip the pulse if the session is ended, actual occupancy makes the increase inappropriate, a higher-priority block applies, the source is unavailable or 40°C is unsupported. A session already targeting 40°C has no additional headroom. Do not change range or exceed the ceiling.

An occurrence being marked active does not by itself block its immediate Use now pulse; actual occupancy is a separate input. Persist the restore deadline before issuing the raised target. Restore according to the latest policy, never over a newer manual instruction. A controller or connection outage can prevent physical restoration until recovery; expose that limitation.

## 5. Deterministic priorities

| Order | Governing condition | Result |
| --- | --- | --- |
| 1 | Observation / unloaded manager | Zero actuation, including optional lights and compatibility forwarding |
| 2 | Unavailable source, invalid critical data or active hard fault | No new comfort demand; bounded fallback only when safe communication and capabilities exist |
| 3 | Pause, Away, Maintenance or deliberate native inhibit | Suspend or relinquish management according to mode |
| 4 | Grid outage, configured grid unknown or active Power Down | Resolve owned demand to standby; suppress pulse and discretionary heat |
| 5 | Manual finish hold or cancelled occurrence | Stay inhibited until the next legitimate preparation or explicit resume |
| 6 | Unused-night guard | No automatic overnight storage or event-only heat |
| 7 | Actual occupancy | Cap an otherwise eligible request at the effective comfort target and skip pulses; occupancy alone neither creates heat demand nor extends an expired session |
| 8 | Owned start pulse | Apply its bounded temporary target |
| 9 | Active session | Maintain that occurrence's target |
| 10 | Feasible planned/event request, otherwise idle | Use the permitted plan or standby |

Range limits and the maximum apply to every write. These rules govern thermostat demand, not native freeze protection, filtration or mains power.

Optional useful features include readiness notifications, cost/energy summaries, prediction-error history, cover-open reminders, temporary lighting feedback, maintenance acknowledgments and generic messaging hooks. Solar/battery costing may be added later using explicit opportunity costs and constraints; it must not treat stored energy as free or silently change other equipment's settings.
