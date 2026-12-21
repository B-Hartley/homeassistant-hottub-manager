# Hot Tub Manager for Home Assistant

A Home Assistant custom integration in development for booking hot-tub sessions and managing thermostat demand through **Spa Client**.

**Version 0.1.9 · Recheck provisional preheating**

New entries start in observation mode. On a reviewed native installation, [enable scheduling once](docs/actions.md#resume-a-live-native-controller). The manager remembers this setting through restarts, reloads and Power Down until you cancel. It rechecks current conditions before controlling the spa.

[Install, configure or remove the integration](docs/observer-install.md) · [Action reference](docs/actions.md) · [Quality review and Silver progress](docs/quality-review.md)

Start with the [current implementation status](docs/development-status.md), [8 December bug review](docs/design-review-2026-12-08.md) and [first-release scope](docs/design-review-2026-12-05.md). They distinguish connected behavior, test evidence and remaining release blockers. Older preview notes describe intermediate milestones and are not a cumulative list of completed features.

## Purpose

The manager makes the tub ready for booked sessions, learns its heating and cooling behavior, and compares the cost of overnight stored heat with later top-ups. Spa Client retains responsibility for communicating with the equipment. The manager operates through Home Assistant's public entity/action interfaces. Prefer upstream Spa Client v3.7.1 functionality; keep the fork narrowly focused on physical readback and connection evidence. See the [upstream-first control contract](docs/implementation.md#spa-client-compatibility).

The proposed dashboard provides:

- Two editable slots for each day, with start, finish, use checkbox and an independent target temperature.
- A repeating usual week, dated exceptions and a **Use now** action.
- Actual water temperature, predicted readiness, next heating time and an explanation of the current decision.
- Cheap-period planning ending at **05:30**, with the start obtained from local tariff configuration.
- Octopus Power Up/Power Down support and a bounded **40°C, 120-second** session-start thermostat pulse.
- Persistent manual session cancellation and pause, with the notification, lighting-feedback and maintenance behavior needed to replace existing local automations.

Normal session temperature and the existing manual-finish threshold are imported or entered during local setup. They are not public repository defaults. Each slot receives its own copy of the selected initial temperature and remains independently editable.

## Water changes and cold-water recovery

Before draining, use **Begin water change** in the maintenance panel. This pauses the manager’s automatic commands and learning across restarts. Isolate the spa separately as required by the manufacturer; the manager cannot turn off or make equipment safe. Once the tub is full, primed and ready for normal operation, use **Finish water change**. Automatic scheduling may then resume under its existing authorization.

Cold-water heating is learned separately from normal operation using settled circulation and actual heater activity. Optionally configure a measured whole-spa power sensor in the integration options. Readiness predictions use a conservative heating-rate allowance rather than treating the median observed rate as guaranteed. See [calibration](docs/calibration-method.md).

## Overnight heating on the native schedule

The first enabled, uncancelled booking on a date can use the preceding **23:30–05:30 local** cheap period, even for an evening-only booking. When heat is needed, preheating starts at the first available cheap interval from 23:30. Before a booking on the current local day, an extra confirmed import interval at or below the cheap rate also authorizes preheating. Projected daytime prices do not qualify. When the slot expires or is withdrawn, the normal readiness schedule takes over. If a very early session requires a start before the cheap period, the earlier deadline still applies.

For timing only, the scheduler can carry a qualified mixed-water reading forward for up to 12 hours under continuous, quiet, closed-cover observation using learned heat loss and a cooling allowance. The displayed prediction still expires after 150 minutes. A preheat started on the 28°C fallback can return to standby once per booking when a qualified sample leaves at least 30 minutes before the revised start. Overnight commitments and current Intelligent discounts remain eligible.

At the end of a cheap period the manager recalculates ordinary heating. It returns to standby when there is time to wait and tops up later as needed. The card shows the native scheduled start and overnight finish aim. These are plans. Use the physical setpoint and power readings to confirm actual operation.

With the repeating Octopus option selected, the native scheduler uses the ordinary local window if the rate table is temporarily unavailable. This prioritises the booking, and the actual price may differ during a feed failure. Accepted rate tables exclude expensive or uncovered intervals from optional preheat. Confirmed fixed two-rate installations can use the same window. Power Down, grid checks, pause, manual holds and fresh spa readback still apply. A changed Spa Client connection must pass the existing identity and command-history checks before persistent control can resume.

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
