# Observation-mode preview installation
This package is a development preview, not a released or commissioned controller. Back up Home Assistant first. Keep all existing hot tub automations enabled.
1. Extract custom_components/hottub_manager into the HA configuration directory. Copy www/hottub-manager-card.js into config/www.
2. Restart HA, add Hot Tub Manager in Devices & services, select the existing Spa Client climate entity and outdoor Celsius sensor. Set desired normal target and finish threshold. Only enable mode-based learning after verifying the source mode reflects actual heating.
3. In Configure map lid, jets, people and optional motion/doors, rate and grid protection entities. Keep automatic adjustments disabled initially. Verify units are currency/kWh, not pence/kWh.
4. If desired, run hottub_manager.history_import with entry_id and days: 3 before live learning accumulates. An empty import is not proof of missing history; conservative freshness filtering may exclude stable values.
5. Find your config entry ID in Settings > Devices & services > Hot Tub Manager (or inspect the entry ID in the integration diagnostics/config-entry listing). Add /local/hottub-manager-card.js as a JavaScript module resource. Add a manual card with type: custom:hottub-manager-card and entry_id: YOUR_ENTRY_ID.
6. Check integration logs and sensor values, compare estimates and schedules to existing behaviour. No spa commands, pumps, lights or notifications are registered by the observer.
7. For rollback remove the card and integration, restart if removing component files. Existing automations should remain untouched.
## Octopus mapping
Existing Octopus installations may expose Power Up and Power Down calendars and event entities, along with current tariff sensors. The current implementation accepts a normalized confirmed event feed, not arbitrary native calendar attributes. Verify event payloads, confirmation and actual household rate before mapping. A current rate sensor is not automatically a future cheap or standard rate. Never infer free electricity from event names. Leave the optional feed unmapped until the source contract is verified. Do not expose account-specific identifiers in this public repository.
## Limitations
HA runtime, browser, Recorder and source freshness compatibility have not been validated on the actual installation. The preview is generated as a CI artifact, not a HACS release or merge. Automatic adjustment options are default-off and affect planning only. Physical status provider and control commissioning remain separate.

## Physical status check
Install the compatible Spa Client fork revision containing PR 2 first. The planner should report fresh_high_range, a physical packet age below ten seconds, and matching physical and HA setpoints. Snapshot unavailable is expected with older Spa Client. This is diagnostic only: do not disable existing automations. If restarting Spa Client independently, reload Hot Tub Manager to rebind its read-only provider.

## Preview 0.1.0-dev.3
Update both the component and dashboard JavaScript from the same package; restart Home Assistant and refresh the browser resource. The card entry_id is optional for a single loaded manager. Existing settings remain valid. Optional second pump and inverted grid status are in Configure. Native Octopus mappings must refer to the same import meter; leave all three empty for fixed tariff mode. If replacing existing calibration after correcting pump mappings, use the history_import action with replace_existing: true. This replaces only on a successful nonempty replay. The graph is advisory, through the last scheduled start within 24 hours, and requires a learned model and valid tariff coverage. No existing thermostat automations should be disabled yet.
