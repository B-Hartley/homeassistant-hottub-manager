# Implementation contract

Proposed domain: `hottub_manager`. This is an implementation specification, not executable configuration or a supported-release claim.

Read the [current implementation status](development-status.md) and [first-release review](design-review-2026-12-05.md) alongside this contract. The review narrows optional product scope; physical ownership, acknowledgement, recovery and native protection requirements remain mandatory before control.

## 1. Architecture and boundaries

One config entry manages one selected Spa Client thermostat. Reject duplicate management of the same source through registry identity. All device writes pass through one serialized actuator; planners, event handlers, UI actions and pulse callbacks cannot write independently.

| Module | Responsibilities |
| --- | --- |
| Configuration | Entity selectors, capabilities, local defaults and optional-source mappings |
| Occurrence engine | Weekly slots, dated exceptions, one-offs, completion and timezone handling |
| Input adapters | Temperature, heater state, range/modes, weather, cover, occupancy, power, tariff and events |
| Thermal learner | Bounded fitting, sample quality and confidence |
| Pure planner | Candidate simulation and cost/comfort selection from immutable inputs |
| Policy arbiter | Deterministic holds, priorities and feasibility |
| Actuator | Durable intent, quantized commands, acknowledgment, retries and pulse cleanup |
| Runtime | Subscriptions, deadlines, reconciliation and lifecycle |
| Entities/API/card | HA controls, status, authenticated edits and responsive planner |

The planner and learner perform no I/O. At dispatch, recheck the current mode, source, range, manual ownership and plan revision. A computed plan alone does not authorize its stale command.

### Spa Client compatibility

Prefer the unmodified upstream Spa Client, currently v3.7.1, for configuration, TCP transport, entity updates, temperature conversion, thermostat commands, native heating modes, filtration and equipment controls. The Manager writes through public HA climate actions; it must never open a second spa socket, recreate protocol commands or maintain a competing actuator. The narrow fork extension supplies immutable packet evidence and connection diagnostics that the stock integration does not yet expose. Remove each extension when upstream provides an equivalent tested contract.

Upstream v3.7.1 maps Ready to Heat, Rest to Off and Ready in Rest to Auto. `climate.turn_on` selects Ready; `climate.turn_off` selects Rest. Auto is a reported native state, not a mode the Manager should command. Read actual heater activity from `hvac_action` for ordinary display and the packet evidence for control and learning. A successful service call or optimistic entity change is not a physical acknowledgment. [Pinned upstream climate](https://github.com/plmilord/Hass.io-custom-component-spaclient/blob/e6027798fcc6b85b0e86770bdd20b2a9578f8211/custom_components/spaclient/climate.py)

Use the existing serialized setpoint actuator for the first commissioned release. Rest is an additional native option, not a substitute for low demand: filtration may still heat and pump use can initiate Ready in Rest. Keep the validated 28°C standby target for ordinary idle and grid/Power Down suppression, with Ready retained for normal temperature sampling. Evaluate Rest for extended idle/Away after verifying physical behaviour and net energy benefit. If justified, lower and confirm the standby target before selecting Rest; before authorised preparation select and confirm Ready. Reuse the same ownership and acknowledgment path; no new scheduler, parallel writer, repeated toggles, or automatic override of an externally selected mode. Until mode-transition acceptance is implemented and commissioned, Rest remains an external inhibit and the Manager must not switch it automatically.

Upstream provides half-degree Celsius setpoint steps, native temperature properties and a Stop Pumps button. Validate the installed range, units and resolution. Do not use Stop Pumps or Hold to manage ordinary heat demand. Native freeze protection, circulation and filtration remain the spa's responsibility. Exercise the upstream emulator for integration regression, especially Rest/Ready transitions, native filter heating, communication interruption and pump timeouts; validate actual spa-specific behaviour separately.

## 2. Setup and schema

Setup selects the existing thermostat, validates capabilities, imports or requests normal temperature and manual-finish threshold, selects optional sources, and previews the weekly template. Finish in **observe_only**. No household IDs, prices or learned coefficients are embedded in the package.

Validate 28°C as the requested High-range standby. Other range baselines are locally configured; never change range automatically. Optional bindings include heater activity, weather, cover/occupancy, energy, import rates, calendars/events, freshness diagnostics, grid status and ancillary hooks. Use registry-aware selectors and normalized units, not fixed entity names.

Each weekly slot stores stable ID, enabled state, local start/end, `end_day_offset` 0 or 1, and its own target. Require exactly two slots per weekday. Proposed bounds are 5 minutes–6 hours per session after extension and at most 100 future one-offs. Reject non-finite values, malformed times, duplicate IDs, unsupported temperatures and excessive payloads.

Compute elapsed duration from entered wall times plus the explicit day offset. Reject nonpositive or excessive durations; do not silently treat end-before-start as next day. Reject recurring overlaps across adjacent days, including Sunday–Monday. Effective dated exceptions and future one-offs are also conflict-checked. Adjacent half-open intervals may meet exactly.

Resolve starts in HA's timezone. Choose the first occurrence, fold 0, for autumn ambiguity; shift nonexistent spring starts by the gap and flag the adjustment. Add validated elapsed duration to the resolved start and show the resolved local end. Keep local fields for explanation and UTC instants for deadlines. A slot/date occurrence retains its identity when edited.

The UI defaults to seven days and may request up to fourteen. The planner normally evaluates 48 hours, extending up to fourteen days where preparation requires it. Bound recurrence expansion and calendar queries; do not materialize infinite schedules. [HA calendar interface](https://contributors.home-assistant.io/core/entities/calendar/)

## 3. APIs, entities and permissions

Actions cover Use now, Ready by, Extend, End, Skip next, Resume, Set slot, Set date override, Replace week, Set mode, Set normal temperature, Reset model and Export diagnostics. Defaults for Use now/Extend are 30/15 minutes. Normal-default changes affect future one-offs; existing slot targets remain unchanged.

Require `expected_revision` for schedule mutations. Validate the full edit before atomic commit and return the new revision and effective-plan summary. Request IDs and bounded persistent idempotency records prevent duplicate one-offs after retries. Conflicts return the latest revision without partial changes or automatic replay.

Expose mode selection, normal-temperature control, action buttons and a read-only session calendar. Sensors distinguish current water, target, next session/action, predicted readiness, measured readiness, actual heating, hold/reason, model confidence, energy/cost estimate and command failure. Detailed schedules/trajectories use bounded API responses rather than oversized state attributes.

Publish the actual water-temperature sensor with temperature device class, a supported temperature unit and measurement state class for long-term statistics when Recorder is enabled. Keep validated learning aggregates in versioned local storage so ordinary history purges do not erase the learned response. A device's electronics-temperature sensor must not be mistaken for water temperature.

Use the authenticated HA connection. Require read permission for disclosed manager/source data and control permission for ordinary session actions. Source rebinding, model reset and diagnostic export require administrative permission. Apply equivalent checks in API and custom action handlers; entry IDs alone grant no authority. Do not accept arbitrary entity/action names or executable templates from the card. Render user text safely. [HA WebSocket API](https://contributors.home-assistant.io/core/internals/websocket-api/)

## 4. Modes and degraded inputs

Observation mode has **zero actuation**, including lights, helper writes and compatibility forwarding. When leaving active control, resolve an owned demand before committing observation; a manager already observing never performs cleanup writes.

Paused/Away selects standby while retaining bookings; Away has a persisted expiry. Maintenance relinquishes control after resolving owned demand when possible. Deliberate native Hold/Standby/Rest inhibits management; do not reverse it. A newer external target must not be overwritten during relinquishment.

An unmapped optional grid sensor makes no outage claim. A configured but unknown grid source suspends discretionary heat and resolves owned demand to valid standby if communication remains available. A historical last-known fault alone is not an active hard fault.

Read the whole bounded event horizon. Track provider freshness separately from the time HA returned data. Fresh complete snapshots replace the source set, including cancellations; failed refreshes do not authoritatively remove events. Stale Power Up cannot start/prolong opportunistic heat. Cached confirmed Power Down lasts only until its recorded end unless a fresh update changes it. No automatic event enrollment occurs. [Octopus coordinator](https://github.com/BottlecapDave/HomeAssistant-OctopusEnergy/blob/91d0fd8d47aa18dafa6a343e812dcfdec100f533/custom_components/octopus_energy/coordinators/power_up_down_sessions.py)

Missing weather uses a conservative locally configured warming estimate and wider uncertainty. Missing credible cooling prevents confident storage ranking. Missing prices uses configured cheap-window/readiness fallback with cost unavailable. Unknown is never zero temperature, zero loss or free electricity.

## 5. Persistence and recovery

Use versioned HA-managed storage for schedule, one-offs, cancellations, holds, mode/expiry, model and command ledger. Validate migrations and write atomic snapshots. Canonical state never lives only in the browser.

Before dispatch, durably record operation ID, occurrence, plan revision, purpose, normalized target, acknowledgment expiry and any pulse restoration deadline. Coalesce identical demands and bound retries. Correlate readback with intent, but do not assume the device preserves HA context. Delayed echoes are not automatically new manual instructions.

Use transport/source availability and fresh reports to assess telemetry. `last_changed` alone cannot establish staleness: constant temperature is legitimate. On startup, read current state, expire old work, reconcile outstanding pulse cleanup and build a new plan. Never replay historical commands or overwrite newer manual ownership.

An expired owned pulse is restored to the current permitted target on recovery. Persist cleanup across disconnection. HA cannot enforce physical restoration while offline; an in-memory delay or restored timer alone is insufficient. [HA timer limitation](https://www.home-assistant.io/integrations/timer/)

Unload cancels timers/subscriptions and stops new commands, with bounded cleanup of an owned temporary target where possible. Storage failure prevents a new pulse lacking durable recovery. Re-enable any previous controller only after the manager has relinquished its write path. [HA lifecycle/event helpers](https://contributors.home-assistant.io/core/integrations/events/)

## 6. Packaging, migration and acceptance

Package a HACS-compatible integration with config flow, translations, action metadata, diagnostics and a bundled, versioned planner card. Serve assets locally using supported HA APIs; no external CDN, browser secrets or separate login. Optional provider ordering must not make Octopus mandatory for fixed-tariff use. Declare/test the supported HA versions before release. [Manifest guidance](https://contributors.home-assistant.io/core/integrations/manifest/), [custom cards](https://contributors.home-assistant.io/frontend/custom-ui/card/)

Keep source bindings, account/meter identifiers, histories, coefficients, notification destinations and migration inventories local and outside version control. Diagnostic exports are redacted by default. Existing local scripts, notification routes, temporary-light feedback and maintenance records can be mapped through documented compatibility hooks, with no competing thermostat writer.

Compatibility mappings must explain below-threshold temperature requests: an old finish preset maps to End session, while an invalid normal-default update returns a useful validation message. Import maintenance dates without resetting them. Temporary lighting effects must relinquish cleanup ownership after a newer manual change. Inventory every existing writer and caller locally before cutover, including any broader outage or messaging workflow, and preserve its unrelated actions.

Required implementation gates include exact 14/9 defaults; independent targets; date/overlap/DST validation; observer zero-write checks; simultaneous edits/retries; manual-threshold boundaries; cancellation persistence; immediate/scheduled pulse races; range/unit changes; stale events and grid failures; credible thermal/cost comparisons; source/readback failure; and rollback with one writer. Begin with a pure-engine test suite, then observe-only operation, then supervised physical checks. These are requirements, not completed tests.
