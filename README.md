# Hot Tub Manager for Home Assistant

A Home Assistant custom integration in development for booking hot-tub sessions and managing thermostat demand through **Spa Client**.

**Version 0.1.11 · Adaptive preheating**

New entries start in observation mode. On a reviewed native installation, [enable scheduling once](docs/actions.md#resume-a-live-native-controller). The manager remembers this setting through restarts, reloads and Power Down until you cancel. It rechecks current conditions before controlling the spa.

[Install, configure or remove the integration](docs/observer-install.md) · [Action reference](docs/actions.md) · [Quality review and Silver progress](docs/quality-review.md)

Start with the [current implementation status](docs/development-status.md), [8 December bug review](docs/design-review-2026-12-08.md) and [first-release scope](docs/design-review-2026-12-05.md). They distinguish connected behavior, test evidence and remaining release blockers. Older preview notes describe intermediate milestones and are not a cumulative list of completed features.

## Purpose

The manager makes the tub ready for booked sessions, learns its heating and cooling behavior, and compares the cost of overnight stored heat with later top-ups. Spa Client retains responsibility for communicating with the equipment. The manager operates through Home Assistant's public entity/action interfaces. Prefer upstream Spa Client v3.7.1 functionality; keep the fork narrowly focused on physical readback and connection evidence. See the [upstream-first control contract](docs/implementation.md#spa-client-compatibility).

The proposed dashboard provides:

- Two editable slots for each day, with start, finish, use checkbox and an independent target temperature.
- A repeating usual week, dated exceptions and a **Use now** action.
- Actual water temperature, predicted readiness, next heating time and an explanation of the current decision.
- Heating times calculated from the next booking and estimated warm-up time.
- Octopus Power Up/Power Down support and a bounded **40°C, 120-second** session-start thermostat pulse.
- Persistent manual session cancellation and pause, with the notification, lighting-feedback and maintenance behavior needed to replace existing local automations.

Normal session temperature and the existing manual-finish threshold are imported or entered during local setup. They are not public repository defaults. Each slot receives its own copy of the selected initial temperature and remains independently editable.

## Water changes and cold-water recovery

Before draining, use **Begin water change** in the maintenance panel. This pauses the manager’s automatic commands and learning across restarts. Isolate the spa separately as required by the manufacturer; the manager cannot turn off or make equipment safe. Once the tub is full, primed and ready for normal operation, use **Finish water change**. Automatic scheduling may then resume under its existing authorization.

Cold-water heating is learned separately from normal operation using settled circulation and actual heater activity. Optionally configure a measured whole-spa power sensor in the integration options. Readiness predictions use a conservative heating-rate allowance rather than treating the median observed rate as guaranteed. See [calibration](docs/calibration-method.md).

## When the native schedule starts heating

The scheduler works backwards from the booked time using the estimated water temperature, conservative net heating rate, preparation time and confirmed Power Down intervals. It recalculates while waiting and during preheat. It uses ten minutes of preparation with a learned closed-cover model and qualified warm-water evidence or a conservative cooling estimate; otherwise it retains fifteen minutes. A substantially learned model whose independent prediction errors meet the provisional limits can use five minutes and a 5% heating-rate allowance for verified warm water (30°C and above) or its continuously retained lower cooling estimate. The configured rate ceiling and any separately learned slower recovery rate still apply. Uncertain water and the advisory forecast retain their conservative rates. Neither the overnight tariff nor an extra Intelligent slot starts heating by itself. Heating may continue at the standard rate if needed for readiness.

For example, with the fifteen-minute preparation allowance, a planning temperature of 35°C and a net gain of 2°C per hour give a 04:00 start for 38.5°C at 06:00. The planning temperature includes an allowance for uncertainty. A colder estimate moves the start earlier.

If the water reading is unreliable, the scheduler can use a conservative 28°C assumption. A settled, closed-cover circulation reading can move a provisional or ordinary preheat back to standby when the revised plan has at least 15 minutes of useful coasting time after accounting for additional cooling. Ordinary preheat must have run for at least ten minutes; at most two deferrals are permitted per booking within one runtime. Near the target, ordinary preheat is not interrupted: thermostat hysteresis may delay reheating. Before the model is learned, the original one-off fallback correction still requires 30 minutes of headroom. The scheduler retains the last qualified reading with conservative cooling during a coast, and resumes early if the estimate worsens or becomes uncertain. The card shows the continuously revised start, timing rate, preparation margin and deferral count. Grid checks, pause, manual holds and spa readback checks still apply; an active booking is never deferred. This is a readiness estimate, not a guarantee of arrival within ten minutes.

## Requested usual week

| Day | First slot | Use | Target | Second slot | Use | Target |
| --- | --- | --- | --- | --- | --- | --- |
| Monday | 06:00–06:30 | Yes | Local default | 19:00–19:30 | Yes | Local default |
| Tuesday | 06:00–06:30 | Yes | Local default | 19:00–19:30 | No | Local default |
| Wednesday | 06:00–06:30 | Yes | Local default | 19:00–19:30 | Yes | Local default |
| Thursday | 06:00–06:30 | Yes | Local default | 19:00–19:30 | No | Local default |
| Friday | 06:00–06:30 | No | Local default | 19:00–19:30 | Yes | Local default |
| Saturday | 10:00–10:30 | Yes | Local default | 19:00–19:30 | No | Local default |
| Sunday | 06:00–06:30 | No | Local default | 19:00–19:30 | Yes | Local default |

This template has **14 visible slots and 9 enabled sessions**. Unticking a slot preserves its time and temperature. If a date has no enabled booking, its preceding overnight window is not used for routine preheating.

## Documents

| Document | Contents |
| --- | --- |
| [Current implementation status](docs/development-status.md) | What is connected, what is tested, and what remains before live control |
| [8 December bug review](docs/design-review-2026-12-08.md) | Reproduced planning, recovery, calibration and frontend defects; corrections and remaining design limits |
| [Design and code review](docs/design-review-2026-12-05.md) | Reproduced defects, intuitive UI requirements, first-release scope and acceptance gates |
| [Product and control design](docs/design.md) | Planner behavior, electricity policy, manual actions and operational priorities |
| [Implementation contract](docs/implementation.md) | Modules, data validation, APIs, persistence, lifecycle and acceptance gates |
| [Calibration method](docs/calibration-method.md) | Thermal model, learning quality, cost comparisons and validation limits |

## Scope and local configuration

The requested High-range operational Off setting is **28°C**, validated against the selected device. This reduces thermostat demand; it does not switch off mains power or promise zero native heater consumption. Other range settings are configured locally. The manager never changes temperature range automatically.

Instance entity mappings, tariff/account information, historical observations, learned coefficients, notification destinations and migration inventories remain local and are not versioned in this public repository. Public examples describe interfaces and algorithms rather than a household's runtime configuration.

The explicit supervised test is separate and disabled by default. Control is enabled only after the selected device capabilities, existing writers and recovery behavior have been checked. Native filtration remains with spa firmware and Spa Client schedules. Shower control and water-flow inference are outside the first-release scope.
