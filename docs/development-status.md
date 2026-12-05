# Current implementation status

Reviewed **5 December 2026**, against `development/planner-core` at `7c7a03c2b3ea2d20768bf0882ef99f175abb9fb7`, with the narrow review corrections described below. Current packaged preview: **0.1.0-dev.13**. The review corrections are development changes, not a new commissioned release.

**This is an observation-only integration with editable planning state. It does not yet control the thermostat, lights or messaging.** An editable booking is not proof that a physical heating command will be sent.

This page and the [design/code review](design-review-2026-12-05.md) are the current status and scope references. Earlier milestone notes remain useful implementation context, but statements that something is still missing or is already complete must be checked against this table.

| Area | Implemented and connected | Verification so far | Remaining acceptance work |
| --- | --- | --- | --- |
| Weekly planner | Fourteen slots, nine enabled defaults, independent targets, recurring edits and dated overrides; card and revision-checked services connected | Pure schedule, overlap, DST and snapshot tests | Direct visible ticks; consistent home-time input; one-off edit/cancel and undo skip; mobile/browser validation |
| Session actions | Use Now, Ready By, Extend, End, Skip and Pause change persisted planning state | Pure reducer tests; new card behavior tests | Retention/pruning, uniform temperature validation, HA storage/service/lifecycle tests and ordinary-user permissions |
| Heat/cooling model | Qualified episode collection, stored calibration, history import adapter and provisional learned forecasts connected to observer | Pure thermal, episode, history-normalization and prospective-validation tests | Actual HA adapter tests, robust fallback and achievable thermostat-plan validation |
| Tariff planner | Native/fixed rates, event inputs, no-booking overnight eligibility and provisional cost timeline connected | Pure tariff/event tests; review reproductions | Upper arrival comfort limit; Power Up policy when no price is supplied; full-session constraints and setpoint-based planning |
| Physical observation | Fresh Spa Client snapshot provider used for read-only diagnostics | Simulated frame/freshness tests | Precisely supported Spa Client version/contract and reload/reconnection acceptance |
| Actual control | Policy, journal, actuator, transport and supervised-test components exist | Isolated simulated tests | A single connected runtime, current evidence checks, real HA tests, supervised command/readback and recovery validation |
| Manual gestures and start pulse | Pure recognition/session rules and observer diagnostics exist | Pure threshold, expiry and interruption tests | Exclusive-controller attribution, durable command ownership/restoration and runtime wiring |
| Telegram | Parser, authorization/replay reducer and status formatter exist | Pure tests only | Trusted HA event adapter, local allowlist, replies and exact legacy hot-tub command parity |
| Lights and maintenance | Lighting intentions, chlorine acknowledgement and due-status calculation exist | Pure tests only | Actual light ownership/cleanup, existing maintenance-date import and required reminders |
| Filtration | Intentionally remains with firmware and Spa Client | No manager write path | Retain native schedules in migration checklist |

## Corrections made during the review

- Booking drafts and focused input survive a card refresh.
- End applies only to an active session. Skip next selects a future booking and preserves the current session's temporary request.
- The snapshot supplies separate current and next sessions, including an active session that began yesterday. Card actions use those fields.
- Clearing the optional outside-temperature mapping is handled without calling HA with a null entity ID.
- Initial setup uses the same preference/half-degree-target validation as the options flow.
- Card behavior tests run in the existing CI jobs as well as JavaScript syntax checks.

The baseline suite passed **339 Python tests**. After these corrections, **349 Python tests and 7 Node card tests** pass locally. Compilation, JavaScript syntax and preview-package construction also pass. The card tests use a small DOM test harness; they do not certify visual layout. No real Home Assistant integration test suite or physical-control acceptance test was run as part of this review.

## Next work, in order

1. Complete the core planner experience and durable state: direct ticks, time/temperature validation, occurrence editing, retention and schedule updates without resetting the runtime.
2. Connect and test one controller path: an achievable thermostat plan, comfort bands, fallback, grid/events, manual finish, pulse recovery and physical acknowledgement.
3. Complete required legacy compatibility, produce the local disable/retain/rollback document, and perform supervised commissioning against the candidate revision.

Defer additional occupancy automation, advanced usage-profile models, usage analytics, battery/solar strategy and extra operating modes. Do not add shower control or water-flow inference. Keep the existing safety and recovery checks; they are necessary control behavior, not optional features.
