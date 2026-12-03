# Hot Tub Manager for Home Assistant

A proposed Home Assistant custom integration for booking hot-tub sessions and managing thermostat demand through **Spa Client**.

**Status: design specification, 3 December 2026.** This repository describes intended behavior and implementation gates. It does not contain an installable integration, released dashboard card or results from testing a particular installation.

## Purpose

The manager makes the tub ready for booked sessions, learns its heating and cooling behavior, and compares the cost of overnight stored heat with later top-ups. Spa Client retains responsibility for communicating with the equipment. The manager operates through Home Assistant's public entity/action interfaces.

The proposed dashboard provides:

- Two editable slots for each day, with start, finish, use checkbox and an independent target temperature.
- A repeating usual week, dated exceptions and a **Use now** action.
- Actual water temperature, predicted readiness, next heating time and an explanation of the current decision.
- Cheap-period planning ending at **05:30**, with the start obtained from local tariff configuration.
- Octopus Power Up/Power Down support and a bounded **40°C, 120-second** session-start thermostat pulse.
- Persistent manual session cancellation, pause/away/maintenance modes and optional notification, lighting-feedback and maintenance hooks.

Normal session temperature and the existing manual-finish threshold are imported or entered during local setup. They are not public repository defaults. Each slot receives its own copy of the selected initial temperature and remains independently editable.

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
| [Product and control design](docs/design.md) | Planner behavior, electricity policy, manual actions and operational priorities |
| [Implementation contract](docs/implementation.md) | Modules, data validation, APIs, persistence, lifecycle and acceptance gates |
| [Calibration method](docs/calibration-method.md) | Thermal model, learning quality, cost comparisons and validation limits |

## Scope and local configuration

The requested High-range operational Off setting is **28°C**, validated against the selected device. This reduces thermostat demand; it does not switch off mains power or promise zero native heater consumption. Other range settings are configured locally. The manager never changes temperature range automatically.

Instance entity mappings, tariff/account information, historical observations, learned coefficients, notification destinations and migration inventories remain local and are not versioned in this public repository. Public examples describe interfaces and algorithms rather than a household's runtime configuration.

The first implementation should begin in observation mode with zero device writes. Control is enabled only after the selected device capabilities, existing writers and recovery behavior have been checked.
