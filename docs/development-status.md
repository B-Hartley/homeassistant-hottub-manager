# Current implementation status

Reviewed **10 December 2026**, including the dev.25 packet-evidence and supervised commissioning changes. Current packaged preview: **0.1.0-dev.25**. The earlier [first-release scope](design-review-2026-12-05.md) remains the product boundary; its baseline findings are not a current feature inventory.

**Normal operation remains observation-only with editable planning state. The optional administrator-only supervised test is disabled by default; there is no automatic thermostat, lighting or messaging writer.** An accepted booking, a feasible forecast or a passing diagnostic checklist does not authorize a physical command. Existing heating automations remain responsible for operation.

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
| Actual control | Journal, actuator, pinned transport, commissioning gate, shared runtime, dormant HA lifecycle ownership, independent supervised evidence and read-only dashboard diagnostics | An explicitly opted-in, actor-bound supervised action supports one downward half-degree test. Default observation mode still has zero writes. Configure reviewed writer inventory; validate genuine source freshness and installed HA lifecycle before supervised physical acceptance. |
| Manual gestures and pulse | Pure ownership/session rules and observer diagnostics | Exclusive-controller attribution, durable restoration and live adapter wiring remain. A setpoint-associated transition does not satisfy natural-switching evidence. |
| Telegram, lights, maintenance | Pure parsing, authorization/replay, status, lighting and maintenance foundations | Trusted HA adapters, local allowlists, ownership cleanup, existing record import and legacy behavior parity remain before removing old automations. |
| Filtration | Intentionally remains with firmware and Spa Client | No manager scheduler or pump control is added. Shower control remains excluded. |

## Verification boundary

The fast suite includes Python logic tests, JavaScript behavior tests with a small DOM harness, compilation/syntax checks and deterministic package construction. The new observer tests run the actual coordinator refresh, stores and collectors while replacing HA boundaries; they assert no HA service writes.

These are integration-boundary regressions, **not a complete installed Home Assistant environment**. Full setup, service permissions, storage failure, options reload, unload and restart tests on the supported HA version remain required before commissioning. The exact target HA package was unavailable in the review environment, so an older runtime was not substituted as evidence of current compatibility. No browser-layout or physical-actuation certification is claimed.

The diagnostic checklist remains advisory. More samples cannot resolve a policy mismatch, source outage or missing runtime wiring. No threshold was weakened in this review, and existing calibration/history was not replaced.

## Next acceptance work

1. Validate the corrected preview in the installed HA runtime, including frontend registration and source reload/recovery. Separate device/network outages from manager lifecycle failures.
2. Establish credible thermal and thermostat-switching evidence during ordinary operation; distinguish changing setpoints from natural switching and fresh packets from reliable water measurements.
3. Connect one approved target program through shadow, durable writer and physical acknowledgment, then exercise interruption, manual override, restart and uncertain-write recovery under supervision.
4. Complete the required Telegram/light/maintenance parity and a private disable/retain/rollback inventory before making the manager the sole controller.

Keep the scope on these operating requirements. Additional analytics, predictive profiles, battery dispatch, shower control or filtration management do not close the existing acceptance gaps.
