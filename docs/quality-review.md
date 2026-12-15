# Hot Tub Manager quality review

This is a self-assessment of the custom integration against the [Home Assistant integration quality scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/). The [checklist](../custom_components/hottub_manager/quality_scale.yaml) covers the 20 Bronze rules and records higher-tier work separately. Home Assistant assigns official tiers to Core integrations. This custom integration makes no tier declaration in its manifest.

## Findings and changes

| Area | Risk in the previous preview | Change and verification |
| --- | --- | --- |
| Source identity | An unchanged entity name passed options validation even after another source took it over. A transport initially pinned whichever entity it found. | Bind new entries to a registered Spa Client thermostat, follow verified renames, and compare the saved registry ID at setup, during observation and at physical authority checks. Test replacement before transport creation and after reload. |
| Setup and options | Missing thermostats could leave an apparently loaded manager. Initial setup and edits validated the outdoor reading differently. The editor could race an unload. | Retry an unavailable thermostat. Raise a setup error on invalid units or identity. Validate optional numeric Celsius sources in both flows, check live bookings under the mutation lock and reject retired runtimes. |
| Actions | Repeated authorization and entry lookup could drift. Integer coercion silently truncated fractions, and low-level failures could expose private details. | Apply the same active-administrator check before any entry lookup. Keep command-specific confirmations and controller checks. Reject invalid revisions, irrelevant booking fields and unavailable managers. Suppress raw storage and adapter failures. |
| Forecasting | One long refresh handled multiple subtly different measurement rules and repeated checks for grid clearance. | Separate grid evidence, learning inputs and forecasts. Preserve the distinction between the absence of known blockers and confirmed clearance. Provisional cooling estimates enter the display path only. |
| Entity discovery | Unrelated sensors could have indistinguishable names in a multi-manager installation. | Group entities under a service device per entry. Retain registry unique IDs, user customisations and separate control-health polling. |
| Verification | The extensive unit suite used isolated Home Assistant boundaries. | Exercise the actual Home Assistant flow, service, device and entity registries in an additional CI job. Require full branch and line coverage of the setup and options flow. |

## Bronze evidence

- **Setup and uniqueness.** The user flow checks availability, Celsius units, registry platform and optional outdoor readings. The registry ID survives renames. Duplicate checks also account for older entity-name IDs. Startup validates the source before allocating an observer, then awaits the first coordinator refresh. Existing stored preferences remain readable. New entries keep editable preferences in options.
- **Lifecycle and polling.** Actions register during integration setup. A typed config entry holds the observer and its owned resources. The coordinator refreshes the local plan every 30 seconds. A separate five-second cache sample observes short packet changes without a new network request. The observer stops sampling before draining operations. Coordinator entities use Home Assistant's add/remove listener lifecycle.
- **Structure and naming.** `coordinator.py` owns refresh orchestration and `entity.py` supplies shared names, device context and unique IDs. All entities use contextual names. The health sensor continues to report handover problems independently of observation success.
- **Branding and dependencies.** The [custom integration branding convention](https://github.com/home-assistant/brands#readme) uses bundled icons. The 256 and 512 pixel PNGs ship in the archive. The Core rule refers to upstream brand assets. The manifest declares no separate Python packages. Spa Client and optional data providers are installed and managed independently.
- **Documentation.** The [installation guide](observer-install.md) covers prerequisites, setup, update behaviour and removal. The [action reference](actions.md) documents every action, field and response. No custom triggers or conditions are registered. Core publication would require upstream documentation and branding review.

## Silver progress in 0.1.0

- **Availability and logs.** Home Assistant's coordinator marks observation entities unavailable when the thermostat cannot be verified. A valid source with no water measurement gives an unknown reading. Control health polls separately and now uses Home Assistant availability. Each failure and recovery is logged once per outage without raw controller exceptions.
- **Lifecycle and actions.** Tests exercise reload, retirement during a health check, removal of short-lived door and lid listeners, authorisation, invalid parameters and recovery. The sensor platform declares its concurrency policy. Upstream integrations handle authentication.
- **Documentation.** The [options table](observer-install.md#configuration-options) covers the 56 setup and configuration fields. The manifest identifies the integration owner.
- **Coverage remains open.** The combined Python 3.14 runs measured 96.30% statement coverage and 95.32% with branches. Config flow and sensors reached 100%. Of 105 modules, 34 still measured 95% or less with branches. The [Silver coverage rule](https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/test-coverage/) applies to each module. Prioritise controller interruption and restart paths, economic scheduling, shadow decisions and forecast fallback cases. CI enforces the aggregate floor and prints missing lines and branches by module.

## Reproduce the checks

Run the fast suite from the repository root using Python 3.13 and Node.js.

```sh
python -m compileall -q custom_components/hottub_manager tests scripts
python -m unittest discover -s tests
node --check www/hottub-manager-card.js
node --test tests/test_card.js
python scripts/build_observer_preview.py
```

Use a separate Python 3.14 virtual environment for the Home Assistant tests. The pinned plugin installs Home Assistant 2026.10.4.

```sh
python -m pip install -r tests/ha/requirements.txt
bash scripts/check_coverage.sh
```

For the complexity comparison, run `radon cc -s custom_components/hottub_manager` on the baseline and this change. Radon measures decision paths per function. The main observation method fell from 270 to 48 and the options step from 49 to 10. The coordinator is still the largest orchestration point. Further work should separate session command handling and the tariff optimiser with dedicated behavioural tests.

## Verification limits

The tests use simulated local sources. They do not certify a physical thermostat, validate a home's wiring, prove writer exclusivity, or exercise an installed Telegram bot, live tariff account or actual Spa Client connection. The manager still depends on private Spa Client and optional Telegram interfaces, which may change upstream. Keep physical commissioning disabled during ordinary evaluation. There is no claim of Silver-level coverage across all modules.
