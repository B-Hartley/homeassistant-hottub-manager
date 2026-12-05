# Design and code review — 5 December 2026

## Conclusion

**The basic product and thermal approach are sound. The project now needs to finish and simplify its operating path before adding features.** The current branch is a useful observer and planning prototype. It is not yet a complete thermostat controller, and the card still reads more like a commissioning dashboard than the requested everyday weekly planner.

Reviewed baseline: [`7c7a03c2b3ea2d20768bf0882ef99f175abb9fb7`](https://github.com/B-Hartley/homeassistant-hottub-manager/commit/7c7a03c2b3ea2d20768bf0882ef99f175abb9fb7), `development/planner-core`, packaged as `0.1.0-dev.13`. Three parallel reviews covered product/UI, thermal/control behavior, and HA runtime/verification. The findings below distinguish reproduced defects, static inspection and proposed improvements. Household bindings and private history are intentionally absent.

The appropriate next step is **one working booking-to-completion path**: choose a session, plan achievable thermostat targets, authorize a command, verify physical readback, maintain the session, finish at standby, and recover correctly from a restart. Further independent algorithms, diagnostic entities or ancillary features should not displace that work.

## What is worth keeping

- The fixed two-slot week, independent temperatures and dated exceptions match the product well. The defaults contain fourteen visible slots and nine enabled sessions, including Saturday's later morning start.
- The thermal model accounts for greater loss as the water/outside temperature difference increases. It separates gross heating gain from cooling and qualifies learning episodes instead of treating every temperature change as useful training data.
- Pure schedule/session logic, revision checks and persist-before-publish changes are sensible boundaries.
- The actuator design records intent before sending and refuses blind retries after an uncertain command. Fresh physical readback is correctly distinguished from service-call completion.
- Spa Client remains the device transport. Native filtration, manual pumps and hardware protection are not reimplemented.
- Event handling gives Power Down precedence over discounts and does not silently enroll in an event or assume an unknown price is free.
- Observation mode clearly avoids physical writes. Keep this separation while completing the controller.

The problem is not the number of source files alone, and a wholesale rewrite would be a distraction. The problem is that several good components have not yet been connected into the operating behavior their tests are meant to support.

## Priority findings

### 1. Session temperature needs an upper comfort limit

**Release blocker; reproduced.** In [`tariff_plan.py`](../custom_components/hottub_manager/tariff_plan.py), a session checkpoint rejects temperatures below the target but accepts any temperature up to the general 40°C cap. The original design already asks for an upper arrival tolerance because the tub cannot actively cool.

Synthetic reproduction: start at 23:30 with water 37°C, outside 10°C, cooling coefficient 0.01/hour, gross heating 2.5°C/hour, heater power 3 kW, and prices of 7p overnight/35p daytime. Book 06:00 and 19:00 at 38.5°C. The advisory plan predicts **39.77°C for the 06:00 session** and 38.63°C for the evening, and accepts both checkpoints.

These are synthetic model results, not measured temperatures or a claim about a particular tub. They show that storing heat for the evening can defeat the morning's selected comfort temperature.

**Required correction:** evaluate lower and upper arrival limits for every session. Cost minimization must operate inside those limits. A 40°C overnight target can still be a good evening-only choice; it must not be a universal rule when an earlier, cooler session is booked. If an already-hot tub cannot cool in time, show that forecast explicitly rather than claim successful readiness.

### 2. Optimized heating minutes are not yet an achievable thermostat plan

**Release blocker; reproduced.** [`tariff_plan.py`](../custom_components/hottub_manager/tariff_plan.py) optimizes modeled heater duty. [`economic_blocks.py`](../custom_components/hottub_manager/economic_blocks.py) turns that into a provisional target, but does not use the repository's thermostat hysteresis simulation to verify the result.

For a block requesting 15 minutes of heat at water 38°C/session target 38.5°C, the generated setpoint is 38.5°C. With an existing modeled hypothesis requiring a 1°C target/water difference to start, [`thermostat_model.py`](../custom_components/hottub_manager/thermostat_model.py) predicts **zero heating minutes**, ending near 37.93°C. This is a mismatch between repository components, not a measurement of real thermostat behavior.

**Required correction:** one explicit target/window plan, validated against the supported thermostat response. The cost display, shadow decision and eventual actuator must use that same plan. Do not add another optimizer to compensate for this disconnect.

### 3. Power Up requires a bounded policy even when it has no price

**Requirement gap; reproduced.** Native Power Up events from [`event_inputs.py`](../custom_components/hottub_manager/event_inputs.py) have no marginal price. [`tariff_windows.py`](../custom_components/hottub_manager/tariff_windows.py) only applies an Up discount when a price is present. Adding a confirmed 12:00–13:00 price-less Up event to the synthetic evening-only example produces exactly the same plan as no event; heating still starts at 17:37:30. With no booking, [`advisory.py`](../custom_components/hottub_manager/advisory.py) returns standby immediately.

It is correct not to call unknown-price electricity free. The requested behavior nevertheless includes heating during a confirmed use-more-power event.

**Required correction:** distinguish a priced/free tariff interval from an explicit, locally enabled Power Up heating instruction. Bound it by device limits, occupancy/comfort policy, manual completion/pause and grid restrictions. Preserve the no-booking overnight rule. Do not silently join events.

### 4. The fallback and session horizon are incomplete

**Release blocker; static inspection.** [`coordinator.py`](../custom_components/hottub_manager/coordinator.py) calculates a fallback ready time from the configured net warming rate, but that result is only displayed. The economic forecast requires calibration, ambient temperature, tariffs and heater power; missing inputs leave the shadow heating plan withheld.

The forecast horizon also ends at the final session's **start**, and an already-active session returns immediately. It therefore does not yet demonstrate maintaining comfort through a session or avoiding a Power Down that begins during that final session.

**Required correction:** a conservative, explicit fallback that can actually prepare a session, plus constraints through the relevant session end. Impossible deadlines or unavoidable comfort loss must be reported. A constant current outside temperature is an acceptable provisional model if refreshed with sensible margins and honest status; a new weather-prediction subsystem is not a prerequisite unless measured errors justify it.

### 5. Persistence has bounds but no lifecycle cleanup

**Release blocker; reproduced.** [`session_state.py`](../custom_components/hottub_manager/session_state.py) retains expired one-offs while limiting the stored list to 100. The 101st sequential Use Now fails with `Invalid state bounds`, even when all 100 prior bookings have ended. Cancellation and consumed-pulse histories have similar larger caps without expiry pruning.

**Required correction:** bounded retention that removes completed history once it is no longer needed for replay protection, session display or an unresolved actuator operation. Do not remove entries merely to bypass a safety ledger's limit. This is normal operating reliability, not an analytics feature.

### 6. The real HA operating path needs integration tests

**Release blocker; verified by code/test inspection.** The baseline suite passed 339 tests, but does not execute the coordinator, config flow, service registration, entity setup, HA persistence or reload/unload inside Home Assistant. The existing workflows do not install the HA test environment. Compilation cannot catch runtime contract failures.

[`__init__.py`](../custom_components/hottub_manager/__init__.py) constructs the observer and sensors. The actuator, physical transport and supervised-command harness remain disconnected. Telegram/light foundations likewise have no live adapters. This is an intentional observer boundary, not evidence that all controller requirements are complete.

**Required correction:** a small pinned HA runtime suite covering setup, first refresh, unavailable/cleared mappings, ordinary actions, storage failure, options changes, source reload, unload and restart recovery. Use the [official HA testing guidance](https://contributors.home-assistant.io/core/development/tests/) and [matching test fixtures](https://github.com/home-assistant/core/blob/dev/packages/pytest-homeassistant/README.md). Keep the fast pure tests as the first layer.

### 7. Ordinary edits must not reset control continuity

**Before live control; static inspection.** Every `schedule_edit` writes entry options. The options listener reloads the entire integration, rebuilding in-memory learning, usage, pulse-shadow and economic-block trackers. A routine tick can therefore reset continuity and prevent a pulse from rearming near its window.

**Required correction:** apply schedule-only changes to the existing runtime under the mutation lock. Reserve full reloads for changes that require reconstruction. Verify this with an HA test, including an active session and a partially collected learning episode.

### 8. Input and ownership contracts need finishing

**Before live control.** The review aligns initial setup with options validation, but weekly/dated targets and one-off service inputs still need the same device-step contract. A browser `step=0.5` does not protect direct service calls. The card currently offers 28°C session temperatures even though the configured manual-finish threshold is the lower session bound.

The Spa Client snapshot dependency also needs an exact supported version and a clear compatibility message. A replaced Spa Client runtime object is currently withheld until the manager reloads; reconnecting and resuming control need an explicit tested lifecycle.

A physical status packet cannot prove which application or panel set a target. The practical manual-control contract should be: one automation controller after cutover, a journal of its own writes, and a fresh unmatched setpoint change treated as external user intent under that documented assumption. Do not infer user intent while old writers remain enabled or an own write is unresolved. Do not build an endless provenance subsystem to promise information the device does not supply.

## UI review and the intended everyday experience

The current card is a developer preview. Its most important remaining UI changes complete the original request rather than expand it.

### Main view

Show a compact status: **actual water**, **current/next target**, **heating/waiting/paused/blocked**, **ready now or predicted ready time**, and one plain-language explanation. Measured readiness must use credible current water evidence; a planner timestamp or acknowledged target is not sufficient.

When idle, make **Use now** the primary action. During a session, show **Extend 15 minutes** and **End session**. Keep **Ready by**, **Skip next** and **Pause** secondary. Use Now starts the request; it must still show an honest ready estimate when the water is cold.

Then show **the next seven local dates, two slots per date**, with a direct visible checkbox, retained start/finish and independent target. Disabled rows remain legible and editable. A friendly date such as “Mon 7 Dec” is easier to scan than an ISO date. Keep **Usual week** in a separate editor and clearly label date-only changes.

Put optional cost/temperature charts under “Heating plan.” Put version checks, calibration residuals, packet age, command audit and commissioning information under diagnostics. The current sensor platform creates 66 ordinary enabled sensors; most of those internals should be diagnostic or disabled by default, with the integration grouped as one device.

### Complete the booking journeys

- Use the Home Assistant/home timezone for every intended booking time. The present Ready By form uses browser-local time, which is confusing when travelling.
- Provide direct edit/cancel for a future one-off and an explicit undo for a future skipped occurrence. Restoring ordinary schedule fields must not appear to undo a cancellation when it does not. Do not revive completed sessions.
- Show only valid session temperatures using the same server-supplied range/step as backend validation; keep operational Off separate.
- Permit authorized ordinary household viewing/control in the finished product. Keep commissioning, ownership/configuration changes and sensitive imports administrative. The current all-admin preview restriction is not the intended final user experience.
- Hide the user-selected usage-profile setting until it has an implemented effect. It is currently stored but is lost when converted to `Slot`/`Occurrence`, and the runtime does not supply profile losses to the forecast.
- A separate long Boost action is not needed for the first-release main view. Per-session target, Use Now and the automatic two-minute start pulse already cover the established needs. Retain it only if a distinct user requirement is confirmed.

## Narrow fixes completed during this review

These changes repair existing behavior without enabling physical control:

| Defect | Correction | Regression evidence |
| --- | --- | --- |
| Refresh erased unfinished booking fields | Preserve target, duration, date/time and focused field, including blank edits | Node card input/refresh/service tests |
| Idle End cancelled a future booking | End requires an active occurrence; Skip next remains the future-booking action | Reducer test leaves future bookings intact |
| Skip next cleared an active temporary request | Clear pulse/boost only when owned by the cancelled occurrence | Tests preserve current pulse and boost |
| Card actions did not know the active occurrence | Snapshot supplies separate active/next records, including yesterday's overnight session | Snapshot and card-availability tests |
| Cleared outside sensor called `states.get(None)` | Optional-source reader handles absent/invalid/non-Celsius sources | Pure adapter tests |
| Setup accepted a target later rejected by options | Reuse preference validation during initial setup | Existing and added preference tests; HA flow runtime test still required |
| Card was checked only for syntax | Run the new behavior tests in the existing CI jobs | Seven Node tests; no extra scheduled workflow |

The new card tests fail against the old card for the targeted behaviors. After the fixes, **349 Python tests and 7 Node tests pass locally**; Python compilation, JavaScript syntax and observer-package construction pass. The Node tests use a small DOM harness. A browser executable was unavailable, so this review does **not** certify mobile layout, keyboard accessibility in a real browser or a running HA session. It also does not certify physical control.

## First-release scope

| Keep and finish | Boundary |
| --- | --- |
| Weekly/date planner | Fourteen slots, nine requested defaults, per-slot target, clear exceptions and complete one-off/skip flows |
| Immediate controls | Use Now, Ready By, Extend, End and Pause with coherent state and validation |
| Session heat management | Conservative fallback, learned heating/cooling against outside temperature, readiness and comfort limits |
| Overnight storage | Compare useful 38/39/40°C candidates, finish cheap heating by 05:30, and preheat overnight only for the relevant booked usage day |
| Power events | Confirmed Power Up, free-price intervals and Power Down/outage constraints with honest tariff semantics |
| Physical controls | Spa Client only, one serialized writer, readback, manual finish, 28°C High-range standby, supported local range behavior without automatic range switching |
| Start pulse/recovery | Bounded 40°C/120-second demand, persistent ownership/deadlines, interruption and reconnect/restart handling |
| Existing behavior parity | The hot-tub Telegram commands/status, existing light feedback/patio exit behavior and maintenance records/reminders required to remove old automations |
| Cutover | Exact local disable/modify/retain list, backup, observed control handover and rollback with one thermostat writer |

Existing behavior parity is **not** optional scope creep when the manager is to become the sole controller. Implement the required mappings and adapters without building a general messaging, lighting or household-automation platform. Preserve unrelated branches of shared automations. Import existing maintenance dates rather than reset them. Match the intended existing lighting semantics rather than silently invent new flash meanings.

### Defer

Defer autonomous occupancy-led session changes unless essential to an established behavior; multiple predictive cover/usage profiles; richer usage analytics; solar/battery dispatch economics; extra Away-mode variants; and further diagnostic dashboards. Keep already useful internal code without treating its existence as an obligation to expose or connect every feature.

**Shower control is excluded. Water-flow inference is outside the first release. Filtration stays in spa firmware and Spa Client schedules.** No manager filtration scheduler should be created.

## Acceptance gates and order of work

1. **Planner completion:** direct ticks; independent temperatures; one home timezone; full one-off and skip/undo journeys; honest status; supported bounds/steps; no lost drafts; no reset of an active session when editing another slot; bounded retention.
2. **One connected controller:** the same target/window plan drives cost, shadow and actuation. Prove an evening-only day, morning-plus-evening with different targets, no-booking night, midnight boundary, late Use Now, Power Up, Power Down during preparation/use, model/tariff outage, manual finish and a missed deadline. Include physical hysteresis and upper comfort limits.
3. **Recovery and handover:** prove no observation-mode writes, no duplicate competing writer, fresh acknowledgment, uncertain-write inhibition, pulse interruption/restart/disconnection, manual takeover, Spa Client reload, and durable storage failure behavior. Complete required Telegram/light/maintenance parity and the private migration/rollback document before sole-controller cutover.

Until these gates are satisfied, call the build an observer/planner preview. The next milestone should close one of these operating gaps, not add another disconnected feature foundation.
