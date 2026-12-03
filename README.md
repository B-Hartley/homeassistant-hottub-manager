# Hot Tub Manager for Home Assistant

A proposed Home Assistant integration that makes a Spa Client hot tub ready for booked sessions, learns how it heats and cools, and chooses when to buy the heat.

**Status: design specification, 3 December 2026.** This repository does not yet contain an installable integration or a released dashboard card. The design was informed by a read-only audit of the existing installation and primary integration sources. No live controls were changed.

## What it will do

- Show the next seven days with two editable sessions per day: start, finish, enabled tick and a separate target temperature.
- Keep a repeating usual week, with exceptions for individual dates and one-off **Use now** bookings.
- Begin heating early enough to meet each session's target; learn actual heating and cooling against outside temperature and cover state.
- Compare overnight storage temperatures, including 38°C, 39°C and 40°C, against the cost of later top-ups. Aim to finish cheap heating near 05:30.
- Use the 23:30–05:30 cheap window only when the following usage day has a booking. Explicit current-use sessions remain available.
- React to eligible Octopus Power Up / free-power events and preheat around Power Down / Saving Sessions.
- Treat a genuine manual thermostat target **below 35.5°C** as ending the session, retaining the existing threshold. **28°C is operational Off in high range**; 10°C is the inherited low-range standby when supported.
- Set 40°C for a bounded two-minute pre-session heater-trigger pulse, then restore that session's own temperature.
- Preserve existing scripts, voice/Telegram routes, light acknowledgements, exit lighting, status and maintenance controls through a deliberate migration.

Spa Client remains the only connection to the tub. The manager uses Home Assistant's `climate.set_temperature` action and verified source telemetry. It does not replace the spa's pumps, filtration, protections or native controls.

## Default repeating week

Every target starts at the current normal setting of **38.5°C** and can be edited independently, including disabled slots.

| Day | First session | Use | Target | Second session | Use | Target |
|---|---|---|---|---|---|---|
| Monday | 06:00–06:30 | Yes | 38.5°C | 19:00–19:30 | Yes | 38.5°C |
| Tuesday | 06:00–06:30 | Yes | 38.5°C | 19:00–19:30 | No | 38.5°C |
| Wednesday | 06:00–06:30 | Yes | 38.5°C | 19:00–19:30 | Yes | 38.5°C |
| Thursday | 06:00–06:30 | Yes | 38.5°C | 19:00–19:30 | No | 38.5°C |
| Friday | 06:00–06:30 | No | 38.5°C | 19:00–19:30 | Yes | 38.5°C |
| Saturday | 10:00–10:30 | Yes | 38.5°C | 19:00–19:30 | No | 38.5°C |
| Sunday | 06:00–06:30 | No | 38.5°C | 19:00–19:30 | Yes | 38.5°C |

There are **14 visible slots and 9 enabled sessions**. With this default there is some use every day; unticking both sessions on a day removes its routine overnight preheat eligibility.

## Design documents

| Document | Purpose |
|---|---|
| [Product design](docs/product-design.md) | Planner, user actions, temperature choices, electricity policy and suggested features |
| [Control and learning](docs/control-and-learning.md) | Thermal model, cost comparison, priorities, manual overrides and restart recovery |
| [Integration contract](docs/integration-contract.md) | Backend architecture, entities, actions, persistence and implementation sequence |
| [Migration and acceptance](docs/migration-and-acceptance.md) | Audited current behavior, compatibility work, rollout and acceptance scenarios |
| [Sources](docs/sources.md) | Primary references, pinned upstream revisions and compatibility limitations |
| [Historical analysis](docs/historical-analysis.md) | Initial heating/cooling calibration and the 38/39/40°C evening comparison |
| [Verification](docs/verification.md) | Completed design/calculation checks and remaining implementation gates |
| [Default plan example](examples/default-plan.yaml) | Machine-readable design example with all 14 slots |
| [Offline comparison](examples/compare_evening_targets.py) | Reproduce the representative evening calculation without connecting to Home Assistant |

## Key decisions

1. **The booking time means ready to use.** It is not the time heating begins.
2. **Choose the cheapest feasible plan, including standing heat loss.** Heating to 40°C overnight may be best, but it is a candidate to evaluate rather than an unconditional nightly target.
3. **Keep each occurrence separate.** Ending Monday morning does not cancel Monday evening or the repeating Monday slot.
4. **Keep one thermostat writer.** Old automations, wrappers and outage handling must be migrated so they do not fight the manager.
5. **Make uncertainty visible.** Predicted ready, measured ready, actual heating and a successful command are different facts.

The implementation should start in observation mode, complete the acceptance cases, and then progress to a controlled cutover. The documents distinguish verified existing behavior from proposed behavior and from checks that still require real hardware.
