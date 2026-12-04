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

## Preview 0.1.0-dev.4
For a repeating Octopus two-rate tariff, select the current-day import rates event and enable the repeating tariff option. Leave the current-rate and next-day selectors empty in this mode. The current local day must be fully covered and the ordinary 23:30–05:30 and daytime bands must each have one consistent price. Intelligent adjustments are not repeated tomorrow. Tomorrow's rates are provisional. Optionally map the native Octoplus Power Up and Power Down event entities from the same account. Only joined events are considered; Power Up marginal electricity is not assumed free. Stale event data suppresses the economic forecast. Existing fixed rate mode remains available by clearing native tariff mappings and disabling repeating mode. No physical heating control or event enrollment is enabled. Update both integration and card together.

## Preview 0.1.0-dev.5
Update the integration and card together. No new configuration required. Re-run history_import with replace_existing: true (up to 14 days) to apply the longer historical cover/pump validity period. Review the returned qualified cooling/heating counts and loss/gain, and the dashboard's stored count, calibration profile and forecast protection reason. Historical stable-state persistence is an assumption, not proof of device availability. Existing protections remain unchanged. Keep legacy heating automations enabled.

## Preview 0.1.0-dev.6
Includes dev.5 calibration improvements, shadow setpoint diagnostics and exact-temperature optimizer trajectories. Install integration and card together; no new configuration. If upgrading directly from dev.4, repeat the historical import as described above. Shadow suggestions are never sent to the spa and may be withheld when required evidence is missing. Existing automations remain responsible for physical control. The optimizer is approximate and the shadow setpoint conversion is experimental.

## Preview 0.1.0-dev.7
Includes all dev.6 features and version reporting. The Hot Tub Manager version sensor reports the running Python release. The card displays its own executing JavaScript release and compares it with the expected version returned by the integration. Each browser may cache a different card version; the backend cannot infer the executing JavaScript version without browser telemetry. No browser reporting or new permissions are introduced. Packaging checks all three release markers match. Update both files and use a new resource query string.

## Preview 0.1.0-dev.8
Includes local branding, historical and live qualified thermostat switching evidence, asymmetric hysteresis hypotheses and experimental bounded candidate comparison. Reimport history after updating both integration and card. Treat switching offsets as observations, not proof of thermostat thresholds. Keep all existing heating automations enabled. No physical control commissioning is included.
