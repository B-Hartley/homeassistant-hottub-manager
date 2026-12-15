# Current implementation status

Updated **13 December 2026** for the dev.46 explicitly opted-in automatic acceptance workflow. Current packaged preview: **0.1.0-dev.48**. The earlier [first-release scope](design-review-2026-12-05.md) remains the product boundary; its baseline findings are not a current feature inventory.

**Normal operation remains observation-only with editable planning state. The administrator-only supervised test options and automatic thermostat acceptance opt-in are disabled by default. The optional Telegram planner replies only to explicitly authorized requests and is disabled by default. There is no automatic lighting writer.** An accepted booking, a feasible forecast or a passing diagnostic checklist does not authorize a physical command. Existing heating automations remain responsible for operation.

## Connected behavior and remaining limits

| Area | Implemented and connected | Verification and remaining acceptance work |
| --- | --- | --- |
| Planner | Fourteen weekly slots with visible use checkboxes, per-slot targets, dated overrides, persisted sessions, revision-checked edits and separate active/next records | Pure schedule, retention, overlap, DST and card tests. Complete ordinary household permissions, browser/home-timezone behavior and one-off/skip-undo journeys before release. |
| Frontend package | The component includes its JavaScript and an admin sidebar dashboard. Storage-mode resources are registered/migrated automatically; unrelated resources are retained. YAML resources need the documented manual URL. | Resource, failure-isolation and package tests. Real-browser rendering and HA frontend lifecycle acceptance remain. |
| Thermal estimates | Opted-in live collection, bounded stored calibration, explicit Recorder import, fallback estimates and prospective validation | Live collection prefers physical packet water and heater evidence; legacy validation and switching records are preserved separately from packet cohorts. Live collection requires fresh matching High-range physical evidence. Isolated coordinator tests exercise real collectors/stores. Imported assumptions, temperature quantization/mixing and validation residuals still limit confidence. |
| Economic forecast | Native/repeating/fixed rates, confirmed power events, unused-night guard, arrival limits and constraints through session ends; exact checkpoint duty and late-heating refinement within constant-price periods | Mixed-price regression covers evening and next-morning sessions. Refinement preserves boundary temperatures and continuous comfort, without moving heat between prices or across blocked periods. Ideal-duty mode remains a model estimate. With sufficient switching evidence, thermostat mode uses sustained booked, storage or Power Down preparation setpoints. Bounded search can still miss a feasible or cheaper path. |
| Ordinary session comfort | Thermostat forecasts retain the fixed session policy target; comfort bounds apply inside active intervals as well as at their ends | Infeasible maintenance is reported instead of assuming a higher occupied setpoint. Power Down remains higher priority. Pulse and boost intents are still outside this forecast. |
| Shadow decisions | Read-only policy/economic/pulse suggestions, comparison with physical setpoint, rolling audit and precise withheld causes | Started temperature objectives are retained within an eligible tariff/booking phase; thermostat forecasts constrain matching commitments. Ideal-duty estimates, temporary pulses and infeasible forecasts can still differ from shadow intent. Confirmed Power Down is advanced five minutes in observer planning and policy; original event timestamps are preserved. No transport is invoked. Full forecast/shadow/actuator consistency remains a commissioning requirement. |
| Physical observation | Supported Spa Client snapshot validation, freshness/range/setpoint agreement and recovery after replacement of the same source entry; optional runtime-version and connection-health diagnostics in the card and planner snapshot | Frame and actual-coordinator regressions preserve a continuity break. Default control-provider identity remains pinned. Older Spa Client builds report unavailable diagnostics. Counters and outage labels never authorize control. Hardware/network outages still suppress observation. |
| Actual control | Journal, actuator, pinned transport, commissioning gate, shared runtime, dormant HA lifecycle ownership, independent supervised evidence and read-only dashboard diagnostics | An explicitly opted-in, actor-bound supervised action supports one downward half-degree test. Default observation mode still has zero writes. The observer now produces an immutable revision-bound target program, and the shared actuator supports an internal simulated automatic acceptance path. The HA automatic gate still denies all arming; no scheduler calls it. Configure reviewed writer inventory; validate genuine source freshness and installed HA lifecycle before supervised physical acceptance. An optional pinned Frigate 0.18.2 source patch and atomic MQTT evidence reader now support genuine frame timestamps; custom source deployment, camera/model acceptance and source mapping are still outstanding. |
| Manual gestures and pulse | Pure ownership/session rules and observer diagnostics | Exclusive-controller attribution, durable restoration and live adapter wiring remain. A setpoint-associated transition does not satisfy natural-switching evidence. |
| Telegram, lights, maintenance | Pure parsing, authorization/replay and lighting foundations; local maintenance log, read-through of existing acknowledgement helpers, explicit migration, opt-in record service and dashboard | The optional bot-specific /htm planner adapter implements explicit chat/sender authorization, short-lived menu callbacks, and durable receipts. It is disabled by default; live bot acceptance, legacy namespace cutover, lighting adapter, reminder routing and ownership cleanup remain before removing old automations. Maintenance logging does not press existing helpers. |
| Filtration | Intentionally remains with firmware and Spa Client | No manager scheduler or pump control is added. Shower control remains excluded. |

## Packet-temperature continuity (dev.27)

A healthy TCP connection, fresh status frame and matching setpoint do not prove that a current numeric water temperature is available. The observer now distinguishes missing water, missing heater state, legacy fields and unavailable transport. The last packet reporting a numeric temperature is retained only for diagnostics, with packet age, and is cleared on a detected source break. It is never used for forecast, calibration, or a target program. Numeric packet fields do not independently prove a recent probe measurement. The advisory readiness checklist and the dormant automatic acceptance path now require the packet thermal fields; they are rechecked after the durable intent and at the final transport boundary. The explicitly supervised downward test is unchanged. No automatic arming or scheduler is enabled.

Native temperature-refresh cadence and the quality of water measurements must be verified before commissioning. Where the device has a period without temperature reports, a separate conservative advisory estimate or independently verified temperature source requires its own validation; never relabel a cached or estimated value as a fresh device measurement.

## Circulation-anchored advisory estimates (dev.28)

A bounded cooling estimator anchors to numeric water reported during observed circulation after at least 20 seconds of observed circulation, with no heating, jets or occupancy and a closed cover. It propagates the learned closed-cover loss coefficient through continuous outside-temperature observations for up to 150 minutes. A repeated idle numeric packet does not renew the anchor. It stops on changed conditions, setpoint, mode, stale packets, discontinuity or implausible change. Packet-derived circulation from Spa Client 3.6.1.dev2 is preferred; an explicitly mapped HA circulation entity is labelled separately for compatibility with dev1. Neither provides a firmware probe timestamp. The heuristic range is not a calibrated confidence interval. Comparison with the next eligible circulation-associated numeric report is recorded separately in memory and never fed back into thermal training.

If current reported water is missing, the manager may generate a separate, advisory-only heating-time/cost forecast from the lower provisional estimate. The raw water, shadow decisions, commissioning checks, automatic target program and training samples remain unchanged. This does not unlock physical control. A deliberate temperature adjustment may wake circulation on a particular spa; validate that behavior under separate supervised commissioning, with a reviewed writer inventory and native safety protections. Prefer normal circulation or a required, already-authorized setpoint change over additional temperature cycling. Any dedicated refresh mechanism needs a bounded request, fresh readback, evidence of circulation and settled numeric water, explicit ownership, and conservative restoration/recovery if interrupted. No such live probe or additional write is implemented here.

## Verification boundary

The fast suite includes Python logic tests, JavaScript behavior tests with a small DOM harness, compilation/syntax checks and deterministic package construction. The new observer tests run the actual coordinator refresh, stores and collectors while replacing HA boundaries; they assert no HA service writes.

These are integration-boundary regressions, **not a complete installed Home Assistant environment**. Full setup, service permissions, storage failure, options reload, unload and restart tests on the supported HA version remain required before commissioning. The exact target HA package was unavailable in the review environment, so an older runtime was not substituted as evidence of current compatibility. No browser-layout or physical-actuation certification is claimed.

The diagnostic checklist remains advisory. More samples cannot resolve a policy mismatch, source outage or missing runtime wiring. No threshold was weakened in this review, and existing calibration/history was not replaced.

## Upstream-first direction (11 December 2026)

Spa Client v3.7.1 now implements native Ready/Rest control, event-driven entities, corrected heater activity and a realistic emulator. The fork's climate implementation matches upstream; the Manager already uses the public climate set-temperature service. Keep packet evidence and bounded connection recovery as narrow extensions, not alternative thermostat or pump logic. The [updated compatibility contract](implementation.md#spa-client-compatibility) defines the intended reuse and conditional Rest strategy.

Current automatic target programs still require verified Ready, and the HA mode-transition writer is not implemented. Do not enable automatic Rest or return-to-Ready merely from an advisory forecast. Verify native filter heating, circulation/temperature-report cadence, idle energy and physical mode readback on the actual spa; only add a mode transition to the existing serialized actuator if it demonstrably improves ordinary operation. No new physical commands or commissioning permissions are introduced by this design update.

## Next acceptance work

1. Validate the corrected preview in the installed HA runtime, including frontend registration and source reload/recovery. Separate device/network outages from manager lifecycle failures.
2. Establish credible thermal and thermostat-switching evidence during ordinary operation; distinguish changing setpoints from natural switching and fresh packets from reliable water measurements.
3. Connect one approved target program through shadow, durable writer and physical acknowledgment, then exercise interruption, manual override, restart and uncertain-write recovery under supervision.
4. Complete the required Telegram/light/maintenance parity and a private disable/retain/rollback inventory before making the manager the sole controller.

Keep the scope on these operating requirements. Additional analytics, predictive profiles, battery dispatch, shower control or filtration management do not close the existing acceptance gaps.

## dev.29 idle-temperature evidence

Repeated reads of the same fresh packet do not advance or reset the cooling estimate. An unchanged idle water report following an eligible circulation anchor is flagged as potentially held and excluded from learning and new water-dependent heating programs. Its raw value remains available for display; the lower cooling estimate is advisory only. See [dev.29 preview notes](dev29-preview.md). No physical commissioning is included.

## dev.30 native heater activity

Spa Client 3.7 Ready/Rest mode is distinct from actual heater action. Live entity fallback and Recorder normalization now prefer native `hvac_action`; physical packets remain authoritative. Missing modern action does not authorize legacy mode inference once the newer semantics are known. Historical replay and thermostat switching distinguish legacy and native evidence and exclude native mode changes from natural switching. Stored calibration is retained; review any imports that used the obsolete mode interpretation. See [dev.30 preview notes](dev30-preview.md). No physical commissioning is included.

## dev.31 thermal history preview

Administrator-requested history import supports `dry_run: true`, a non-mutating candidate comparison even when calibration already exists. It reports the currently stored and candidate loss, gain and qualified episode counts with warnings when replacement would lose a fitted coefficient. Live calibration remains unlocked during the bounded Recorder query. Real imports refuse changed source bindings, a replaced observer or concurrent changes to the stored cohort; empty results leave storage untouched. See [dev.31 preview notes](dev31-preview.md). Historical evidence remains provisional; no automatic replacement or physical commissioning is included.

## dev.32 passive water sampling

Physical circulation and pump evidence now qualifies numeric water reports independently of the cooling model. Idle, unsettled or unverified flow reports are not water-dependent learning or heating-program evidence. A changed post-flow report can be plausible shortly after settled flow. The dashboard exposes sampling status and last flow-associated sample age. No forced sampling, Rest-mode automation or physical commissioning is enabled. See [dev.32 preview notes](dev32-preview.md).

## dev.33 prospective cooling validation

A frozen-model cooling validation window can now span condition-only physical packets between qualified flow-associated numeric endpoints, for 30–150 minutes. Continuously verified Ready mode, stable target, heater off, closed cover, mapped occupancy/jet clearance, no jet pumps, ambient stability, and fresh packet continuity are required. Missing water does not start or complete a window, and estimated temperatures never enter validation or thermal training. Endpoint-spanning residuals are marked in the existing bounded packet validation cohort; old residuals remain distinguishable as unmarked. Readiness thresholds and physical control gates are unchanged. See [dev.33 preview notes](dev33-preview.md).

## dev.34 commissioning preflight

The administrator snapshot and bundled card now display the reviewed writer inventory with individual live state/execution counts, and the possible downward half-degree setpoint using the shared test eligibility rules. Neither the preview nor the local-only static reference audit creates a permit or asserts an exhaustive inventory. Review mixed workflows and external clients locally; real source timestamps and all existing independent safety checks remain required. See [dev.34 preview notes](dev34-preview.md). No live writer or automatic arming is enabled.

## dev.35 natural switching candidates

Continuously observed physical target/heater conditions may bridge unmeasured idle water for a separate diagnostic switching candidate. Require at least five minutes of the previous heater state, unchanged target, qualified conditions, and a real flow-associated measurement within 60 seconds of observing the change and 90 seconds of the preceding packet. Report bounded persisted counts, offsets and timing uncertainty independently from the strict thermostat-learning cohort. Do not treat candidates as thresholds or use them for readiness or controller forecasts. See [dev.35 preview notes](dev35-preview.md). No additional device commands or source deployment.

## dev.36 planning status and service authorization

Empty schedules no longer depend on a thermal or tariff estimate to describe standby. Uncertain water does not overwrite a more specific grid, pause, native-mode or unavailable tariff-source status. Missing packet water still blocks the physical program; no authorization thresholds changed. All six registered manager services use the shared active-administrator check. See [dev.36 preview notes](dev36-preview.md). The Frigate Docker overlay preparation kit is separately verified against pinned source and does not deploy or replace the running image.

## dev.37 complete future booking journeys

Ready By is interpreted in the configured HA timezone, with ambiguous and nonexistent local times rejected. Future one-offs can be edited or cancelled by identity with both revisions checked, including beyond the seven-day grid. Explicit future skips can be restored only before the original unchanged start; ended and legacy unclassified cancellations are not revivable. Stored cancellation metadata is optional for older stores; a downgrade after persisting it requires the original session backup. See [dev.37 preview notes](dev37-preview.md). No physical control permissions change.

## dev.38 long-running planner reliability

Completed canonical calendar records and consumed pulse markers are retired after a conservative retention period on successful mutations. Recent, future, ambiguous and currently owned records remain protected. Old dated exceptions are pruned on accepted schedule edits. The dashboard binds current/next commands to the exact displayed occurrence and both revisions. New slot target edits require half-degree increments. See [dev.38 preview notes](dev38-preview.md). Lighting parity remains pending live binding/configuration inspection; no lighting or physical controls enabled.

## dev.39 physical light observation

Optional Spa Client dev4 packet light fields preserve on/off/unknown, independent of optimistic setters. The administrator snapshot checks the existing light mapping against the same Spa Client entry/device and compares sampled physical and HA values. No authorization or light commands. Shared patio lighting should remain with one reviewed garden-light owner rather than competing timed off commands. See [dev.39 preview notes](dev39-preview.md). Import planner view at service setup and require a full HA restart after file replacement.

## dev.40 bounded lighting adapter

The dormant flash runner serializes one/two-flash requests, records durable event receipts and unresolved intent before transmission, checks current HA/physical/cache agreement and independently supplied authorization before each edge, and requires a later matching physical packet for each edge. On ambiguity or interruption it stops, retains pending intent and never blindly restores or replays. The HA bridge uses only the existing mapped, pinned Spa Client light service. No runtime, automatic callback, recovery-clear service or physical writer is registered. A reviewed lighting-specific ownership/authorization path and installed acceptance remain required. Shared patio requests must be coordinated by the existing garden owner. See [dev.40 preview notes](dev40-preview.md).

## dev.41 supervised lighting

The explicit two-step one-flash action, separate reviewed writer inventory, actor-bound expiring permit, serialized commissioning owner, source-bound journal and no-write recovery review are connected. No automatic session callbacks or patio timer. See [dev.41 preview notes](dev41-preview.md). Live acceptance requires genuine activity freshness and reviewed exclusive writer ownership.

## dev.42 recovery and reload reliability

New thermostat intents are durably bound to the selected Spa Client registry source. Interrupted commands cannot be reviewed against another device; older pending records without source identity remain unresolved for manual assessment. Cancellation and unload revoke permission before waiting for in-flight actions, with a final synchronous check immediately before the HA service. Storage errors latch the journal until reload. A first edge rejected before service entry is recorded as unsent, while an actual service failure or a refused later light edge retains uncertain intent.

Retiring an observer immediately blocks new and waiting planner requests. Accepted storage work drains before replacement, and a late Recorder query cannot import into the retired runtime. Controller cleanup precedes optional bot cleanup; all retirement stages are attempted even on setup/cleanup failure. These paths have focused integration-boundary regressions; installed HA lifecycle and physical acceptance remain outstanding.

A booking outside the economic forecast's 24-hour horizon is now described as outside the forecast window, with no zero-cost claim. Missing-water and control-readiness restrictions remain independent. See [dev.42 preview notes](dev42-preview.md). Normal operation remains observation-only, with existing controllers responsible for the spa.

## dev.43 current commands, owned setbacks and source continuity

The observer's exact current target program is revalidated synchronously at the final HA service boundary, including session/schedule revisions, source/options, lifecycle and age. An unavailable program revokes the dormant automatic permission. Explicit non-increasing 28°C standby/grid/pause programs can remove already-owned demand without a numeric water/heater report; initial arming, every heating objective, fresh Ready/source/target evidence, ownership, authorization and acknowledgment keep their existing requirements. Optional automatic session adjustments now measure dwell against advancing observations from both activity sources, so repeated frames cannot establish continuous use or finish. See [dev.43 preview notes](dev43-preview.md). No scheduler is connected, and the refresh/owned-demand cleanup contract plus installed physical acceptance and ownership cutover remain outstanding.

## dev.44 bounded observation handoff and retained commands

Normal observation refreshes now withdraw old programs and publish only after successful serialized completion within 15 seconds. The dormant owner can wait within that first deadline without sending a stale target; a proven-unsent program-withdrawal rejection can defer after independent permission and baseline checks. Physical rejection, uncertain transmission, genuine failure and late results still revoke. Journal acknowledgments retain their source and target across restart as read-only history, and a same-runtime managed target remains visible for review after permission is withdrawn. The administrator card distinguishes history, retained demand, uncertainty and external takeover. Supervised light cancellation revokes immediately before lock waits and at final transmission. See [dev.44 preview notes](dev44-preview.md). The bounded refresh contract is implemented; no automatic scheduler, cleanup writer or restarted ownership adoption is connected, and live acceptance/cutover remains outstanding.

## dev.45 bounded release of owned demand

The internal automatic acceptance runtime can now attempt one reduction to 28°C after losing its heating plan or readiness. It must still own the exact elevated, physically acknowledged target from this runtime. Separate current administrator, exclusive writer, configuration and registry-source evidence is required, including a synchronous authority check at the final transport boundary. Heating permission is revoked before the release, and the entire attempt has one 15-second limit. It uses the existing actuator, durable journal and later physical acknowledgment; missing numeric water alone does not prevent a downward release. Manual changes, hard cancellation, source mismatch, uncertain operations and restart never supply cleanup permission. Failed attempts are consumed and remain visible for review, without retry or adoption from journal history.

Queued thermostat and lighting requests now capture their owner's cancellation generation before waiting for the shared action lock. Cancelling during initialization or cancelling the cancellation task itself cannot leave an old request able to mint a permit. Thermostat shutdown drains even if optional lighting shutdown fails or is cancelled. The bundled card describes release progress and confirmed, withheld or uncertain outcomes without adding controls. See [dev.45 preview notes](dev45-preview.md). The installed owner supplies neither release-authority callback, still denies automatic arming and has no scheduler; installed source/physical acceptance and legacy-writer handover remain outstanding.

## dev.46 explicit automatic acceptance

The HA owner now connects the independent authority adapter and epoch-bound scheduler behind a separate default-off opt-in and an administrator-only, explicitly confirmed start. Status is read-only. The same-runtime downward test, complete competing-writer review, current readiness and final-boundary physical/grid checks are still mandatory. Cancel revokes permission and drains without issuing a new thermostat target; it is not a request for standby. Nothing arms on reload. See [dev.46 preview notes](dev46-preview.md). This is not a completed physical handover. Prior sections describe historical milestones rather than the current interface.

## dev.47 passive sampling

Five-second local cache sampling shares the water qualification and advisory cooling estimator with the 30-second observation cycle. A settled natural circulation burst can supply one delayed changed numeric report. Idle repeated reports remain unqualified. A changed target, mode, missing source, unsettled new burst or unknown off-state breaks qualification. The higher cadence does not perform physical writes, authorize heating, promote switching candidates or persist extra training observations. See [dev.47 preview notes](dev47-preview.md).

## dev.48 native schedule and independent legacy comparison

A read-only native thermostat ramp is evaluated independently of the optimized forecast and optional legacy target sensor. Both raw and rounded legacy targets, signed differences, and a separate source-specific 24-hour comparison audit are available in the card. No new writer is enabled. See [dev.48 preview notes](dev48-preview.md).

## dev.49 native thermostat acceptance

The selectable native strategy now uses full booked targets, conservative timing, booking-scoped commitment, and the shared explicitly commissioned actuator. A confirmed planned Power Down may pause a verified owned target and resume the current booking after clearance; unknown or lost grid evidence does not authorize resume. Native scheduling compares UTC instants across repeated clock hours. The optimized strategy remains the default. See [dev.49 preview notes](dev49-preview.md) for handover and rollback requirements. No automatic startup or physical commissioning is included.

## dev.50 native control health, explicit restart acceptance and morning tariff timing

The native schedule can target the verified overnight tariff end for eligible bookings within one hour afterwards, using contiguous known rate intervals and the existing Power Down compensation. Missing or dearer intervals retain ordinary timing. The full booked target remains unchanged. Includes the read-only control-health sensor and explicit standby-only reacceptance after initial commissioning. See [dev.50 preview notes](dev50-preview.md).

## Evening-only tariff comparison

The read-only evening comparison estimates the cost of late heating, reaching the booked temperature overnight, or storing additional heat up to 40°C before 05:30. It reuses the learned closed-cover thermal model and compares heater electricity and total heater kWh to the next booking start. It requires a qualified water sample or provisional lower cooling estimate, a next booking starting 16:00–22:00, a clear grid and closed/unoccupied standby conditions, and uninterrupted ordinary two-rate coverage. Projected tariff intervals are labelled. It excludes special events, missing inputs and cases that require native standby heat. It assumes constant ambient, no intermediate use and idealized continuous heating intervals; native hysteresis, pump electricity, weather changes and actual temperature attainment are not guaranteed. This comparison neither selects a physical control program nor changes the native target. Validate against physical observations before any automatic overnight-storage strategy.

## Local witnessed native commissioning

The first downward half-degree test can be prepared with `prepare_local` and executed with `execute_local` on `hottub_manager.supervised_test`, each explicitly confirmed by the same active administrator physically beside the closed, empty tub throughout the test. The permit is single-use and expires after 60 seconds. This is not a remote or automated confirmation mechanism. It substitutes direct human observation for ordinary lid/occupancy sources whose sole defect is missing source timestamps, and requires their ordinary states to corroborate that observation. All other checks, including idle physical jet pumps, writer suspension, grid, journal, temperature agreement and Ready mode, remain mandatory. Contradictory, unavailable, explicitly stale or malformed sources, including configured atomic feeds, cannot be substituted. No extra heat is requested. This does not enable automatic control by itself, grant fresh camera evidence, change automatic occupancy-based finish/extension, or weaken restart reacceptance checks. Normal automatic acceptance still needs a separately confirmed start after the successful test. If the current target is already 28°C, wait until an ordinary heating session provides a downward candidate; do not raise the target for testing. Keep the legacy controller intact until supervised handover and verify rollback.

## dev.51 commissioning readiness

Packages the evening-only advisory comparison and the explicitly witnessed downward native commissioning procedure. A separate read-only local test preview uses the same corroboration checks without claiming physical supervision or authorization. The original timestamped evidence requirements remain in force for automatic occupancy actions and the existing standby restart-resume path. See [dev.51 preview](dev51-preview.md).

## dev.52 booking-start assessment and local standby reacceptance

Adds a read-only latest booking assessment using only qualified physical packet water within five minutes either side of the booked start. The signed sample offset distinguishes a report before or after the booking; actual start temperature and controller attribution remain unproven. No sample is explicitly reported as unverified. Held water, model estimates and thermostat target are not temperature measurements. In-memory assessment resets on restart; ordinary HA sensor history may preserve prior observations. Also packages explicit `resume_local` after commissioned standby, subject to the same independent checks and local human observation. See [dev.52](dev52-preview.md).

## dev.53 handover warnings and final legacy target

Adds a reviewed-inventory, notification-only handover monitor to the control-health sensor. A sustained gap in control or potential writer conflict creates one local persistent notification; it never changes any writer, setpoint or permission. Also packages the final legacy numeric-helper benchmark. See [dev.53 preview](dev53-preview.md).

## Booking readiness context

Follow-up to dev.52: accept qualified passive observations during the booking assessment and retain earlier qualified water within 90 minutes as context, with a separate timestamp and signed offset. The original five-minute readiness result remains unverified when no suitable near-start sample exists. Read-only; no control or learning changes.

## Supervised same-setpoint measurement experiment

The administrator-only `prepare_probe` / `execute_probe` commands explicitly resend the verified existing setpoint once while the spa is in Ready mode, idle, and a locally present administrator confirms the empty, closed tub. The existing writer/grid/source, journal and permit checks remain mandatory. The result `setpoint_unchanged` records a subsequent matching physical state, not a causal acknowledgement or proof of circulation. It does not replace the last acknowledged control command or count as the downward test for automatic acceptance. No automated measurement requests or raised targets are introduced. See [measurement experiment](measurement-experiment.md).

## dev.54 measurement experiment and observation

Packages the unchanged-setpoint supervised experiment and earlier booking context. After a successful unchanged-state readback, the read-only passive sampler observes dedicated circulation and qualified water for up to two minutes. Timings are relative to readback completion, not command transmission or true flow onset. An interruption, source or setpoint change, usage change, or observation gap prevents a definitive no-flow result. Neither positive observation nor absence proves command causality. No automated measurement requests or target spikes. See [dev.54 preview](dev54-preview.md).

## Read-only measurement opportunity preview

Before preheat, preview a five-to-two-minute measurement window only when the timing calculation uses the conservative standby assumption. Before a booking, preview a three-to-two-minute window if no qualified report already exists within the booking assessment window. Show evidence blockers and expired windows, without adding commands, timers, retries or changing preheat timing. The locally witnessed same-target experiment must be physically validated before automation is considered.

## dev.55 bounded measurement opportunities and settled trial evidence

Packages the advisory measurement-window preview from PR #79 and a stricter measurement experiment observation. A numeric packet during early circulation no longer completes the trial; require at least 55 seconds between observed flowing packets in one cycle, plus the existing qualified sample rules. The longest observed span is advisory, not an exact flow duration. No change to ordinary water sampling, learned model or native control. See [dev.55 preview](dev55-preview.md).

## Cooling-anchor diagnostics

Track the most recent cooling-evidence reset reason, the most recent actual lost-anchor reason, and the number of anchors lost since integration load. These are diagnostic history, not measurements or control inputs. Startup and repeated resets without an anchor do not count as lost anchors. Distinguish missing packet/target/mode evidence, usage and heater changes, model availability, continuity gaps, expiry and unexpected temperatures. Preserve the reason while waiting for the next qualified circulation sample. Existing estimation and qualification rules are unchanged. No persistent anchor restoration or relaxation of evidence requirements.

## dev.56 cooling-anchor diagnostics and short booking audit

Packages PR #81 cooling reset and anchor-loss diagnostics. Finalize the readiness assessment for a previously observed active booking when its known end passes, including the minimum five-minute booking. Retain qualified samples before end and earlier context, but do not infer use or readiness for cancelled or unobserved bookings. No changed heating, cooling-estimate or command policy. See [dev.56 preview](dev56-preview.md).

## Uncertain handover ownership warning

When the Manager does not report active control and the explicitly reviewed legacy writer inventory is mixed, unavailable or not confirmed idle, issue a distinct debounced uncertain-ownership notification. Preserve warnings while inventory review itself is unavailable; never claim an unavailable legacy writer is disabled. Align the independent notification example with conflict and unknown-state checks and document isolation of legacy temperature-change gestures from native transitions. No thermostat, automation or authority changes.

## dev.61 explicit reacceptance from the last acknowledged setpoint

The existing `resume_local` action can reuse the saved native review without a new test or a manual change to 28°C when fresh physical and HA evidence match the exact last journal acknowledgement. An elevated baseline must match the current native booking target or be due to return to standby. Unresolved operations, changed sources/configuration, unknown evidence, conflicting writers and manual overrides remain blockers. The existing status code remains compatible, with a reason field identifying the failed check. No unattended restart or automatic adoption of an unrelated physical setpoint.

## dev.62 door-first inferred usage

A real conservatory-door opening within five minutes must precede a closed-to-open/half-open lid transition. Twenty seconds of continuous open-family evidence establishes probable usage, with a separate twenty-second debounce of the open/half-open subtype. Person detections, jets, underwater lights and patio motion are supporting signals, not required entry evidence. The inferred session persists across brief unavailable reports and short false-closed classifications. Closing requires jets off and no positive person detection for three minutes with an exit door event, or five minutes without an exit event and no positive underwater-light evidence; intermediate uncertain closure is explicitly unknown. Raw lid classification and inference confidence are separately visible. Usage records distinguish inferred and confirmed observations. This is advisory only; no changes to automatic session mutation, commissioning, physical writes, or thermal qualification. No cached open lid can create a session after reload. The local Frigate classifier training remains a separate task.

## dev.63 native physical range, timed manual override and next-session scheduling

The native High-range physical baseline accepts 26.5–40°C in half-degree increments; Manager-requested targets remain 28–40°C. The normal standby remains 28°C. During an already-reviewed native automatic epoch, a distinct verified manual temperature adjustment starts a 30-minute no-command hold; another distinct adjustment restarts that interval. After expiry, only the fresh current plan for the actual baseline may be applied. A matching physical target does not create a fictitious command acknowledgement. Temporary loss of readback at acknowledged standby or during a manual hold, and a brief mismatch between HA and a changed physical setpoint, can suspend commands while independent administrator, configuration, writer, source and journal checks remain valid. Explicit cancellation, conflicting writers, changed source identity and unresolved writes remain blockers. Persistent automatic startup and arbitrary Spa Client replacement recovery are not included.

The new revision-bound `move_next` planner command replaces the exact next occurrence with a different future start, retaining its duration and target and rejecting overlaps. The repeating week is unchanged. A compact dashboard mode shows the next hot tub, a prefilled Change next session dialog and Use now; the full planner retains the weekly timetable, extra booking and diagnostic controls. Both packaged and standalone JavaScript resources are versioned together. Installing this version requires a normal integration update; an already-reviewed controller may still require explicit reacceptance after restart.
