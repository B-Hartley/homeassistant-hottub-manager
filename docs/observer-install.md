# Install or remove Hot Tub Manager

Hot Tub Manager reads a spa thermostat provided by [Spa Client](https://github.com/B-Hartley/Hass.io-custom-component-spaclient). It provides a local booking calendar, temperature and cost estimates and read-only sensors. Observation is the default. **Leave physical commissioning off and existing controllers in place during evaluation.** Physical control has not been commissioned.

## Before installing

- Back up Home Assistant, including the configuration and local storage. The declared minimum is Home Assistant 2026.10.0.
- Install Spa Client separately. Check that its registered climate entity is available and Home Assistant uses Celsius. Advanced physical evidence requires a compatible Spa Client snapshot provider. Basic observation can load without a live water measurement.
- Choose an optional outdoor sensor with a numeric reading in °C. Recorder, Telegram, MQTT evidence and tariff feeds are optional. The manager needs no device password, Telegram token or external account credentials.
- On upgrade, review pending thermostat and lighting operations before restarting. Existing native installations can opt into [clean restart continuity](actions.md#resume-a-live-native-controller). A prior target can remain set on the spa.

## Install and verify

1. In Marketplace, open **Hot Tub Manager** and select **0.1.5**. If missing, add `https://github.com/B-Hartley/homeassistant-hottub-manager` as a custom **Integration** repository. If you previously selected the `main` branch, switch to the numbered release. For manual installation, download [the release ZIP](https://github.com/B-Hartley/homeassistant-hottub-manager/releases/download/v0.1.5/hottub-manager-0.1.5.zip) and copy the complete `custom_components/hottub_manager` folder into the Home Assistant configuration directory. The card and dashboard are bundled. Replace the previous component folder as a unit and leave `.storage` intact.
2. Restart Home Assistant. In **Settings → Devices & services → Add integration**, choose **Hot Tub Manager**. Select the Spa Client thermostat and optional outdoor sensor.
3. Set the normal target in 0.5 °C increments from 28 to 40 °C. Set the manual finish threshold from 28 °C through the target. This is also the lower limit for bookings. Enter the initial net warming rate (0.1–10 °C per hour). Leave thermal learning off until the heater indication and cover and pump inputs have been verified.
4. Submit and open **Configure** for additional activity, tariff, maintenance or other mappings. Prices must use whole currency units per kWh. Start with automatic adjustments and commissioning disabled. Clear an optional source to remove its mapping. Saving does not rewrite existing slot targets.
5. Open **Hot Tub Manager** in the sidebar as an administrator. Storage-mode Lovelace resources are managed automatically. For YAML resources, add `/hottub_manager_static/hottub-manager-card.js` as a JavaScript module and use a `custom:hottub-manager-card` card. Set the card's `entry_id` for multiple managers.
6. Verify that the Python version sensor and card both report **0.1.5**, the planner reports the expected control state and the water and target readings agree with the source. The observer refreshes every 30 seconds. Every 5 seconds it also samples the already received Spa Client packet cache without requesting another device poll. A separate health sensor checks ownership on Home Assistant's sensor polling schedule.
7. If importing history, start with a read-only preview. Review the [action reference](actions.md) before making changes. The integration adds no custom automation triggers or conditions.

An unavailable thermostat causes Home Assistant to retry setup. Restore the source or correct its Celsius settings before reloading. A registry rename follows the same source on reload. An unrelated device reusing the old name cannot inherit that source's authority. Keep backups and review unresolved journal entries before replacing a spa.

## Configuration options

Go to **Settings → Devices & services → Hot Tub Manager → Configure**. Each manager follows one registered thermostat. Clear an optional mapping to stop using it. The initial values below apply to a new entry. Native thermostat settings retain their values in the form. Review the selected writers and permissions before saving. Changes to the reviewed configuration invalidate the stored review. Lighting and Telegram opt-ins require reconfirmation.

Prices range from 0 to 10 currency units per kWh. Reminder intervals range from 0 to 730 days. Automatic session adjustments edit the plan. Enabling physical tests requires separate administrator actions described in the [action reference](actions.md).

### Source and temperature

| Setting | Initial value | Purpose |
| --- | --- | --- |
| Spa thermostat | Required | Keep the original thermostat. You can follow a rename when the entity registry ID still matches. |
| Outside temperature | Unset | Optional numeric outdoor temperature in °C. Leave blank to use only the configured warming rate. |
| Normal temperature | 38 °C | New bookings use this value. Existing slots and bookings keep their own targets. |
| Manual finish threshold | 35.5 °C | Minimum booking temperature and threshold for recognising a manual finish. Choose 28 °C or higher, up to the normal target. |
| Initial net warming rate | 1.8 °C/h | Estimated temperature rise per hour before enough history is available. Enter 0.1 to 10. |
| Enable thermal learning | Off | Leave off until you have verified heater activity and the cover and pump mappings. Ready mode alone does not indicate heating. |

### Activity and verified observations

| Setting | Initial value | Purpose |
| --- | --- | --- |
| Lid classification | Unset | Select a sensor reporting closed, half open or open. Unknown classifications cannot confirm closure. |
| People detection | Unset | Select a binary source reporting on when someone is in the tub. |
| Jet pump 1 active | Unset | Select the first jet pump. On means the pump is running. |
| Tub lights | Unset | Map the spa light for activity detection. Commissioning also requires a verified Spa Client channel on this spa. |
| Patio motion | Unset | Select the patio motion source used to recognise possible session preparation. |
| Outside garage motion | Unset | Select the outside motion source used to recognise possible session preparation. |
| Conservatory door | Unset | Choose the door contact that reports on while open. |
| Garage door | Unset | Choose the garage door contact that reports on while open. |
| Circulation pump | Unset | Choose the circulation pump for advisory sampling if packet circulation is unavailable. |
| Jet pump 2 active | Unset | Map the second jet pump if installed. Both mapped pumps must report off for idle use. |
| Optional source-frame occupancy JSON sensor | Unset | Choose a dedicated MQTT sensor with timestamped occupancy data alongside the ordinary people sensor. |
| Optional source-frame lid classification JSON sensor | Unset | Choose a separate timestamped MQTT source alongside the ordinary lid sensor. |
| Automatically extend advisory bookings | Off | Allow bounded booking extensions when fresh occupancy evidence and grid conditions permit. |
| Automatically finish advisory bookings | Off | Allow early booking completion only with fresh evidence that use has ended. |

### Prices, grid and events

| Setting | Initial value | Purpose |
| --- | --- | --- |
| Overnight price | 0 | Enter the overnight import price in whole currency units per kWh. |
| Standard price | 0 | Enter the daytime import price in the same currency units per kWh. |
| Heating power | 0 | Enter measured or rated heater power, up to 20 kW. Leave zero to skip cost optimisation. |
| Overnight rate sensor | Unset | Map a sensor reporting the overnight import price in currency units per kWh. |
| Standard rate sensor | Unset | Map a sensor reporting the standard import price in currency units per kWh. |
| Confirmed active Power Down binary sensor | Unset | On means import should be curtailed. Missing data cannot verify clearance. |
| Active outage binary sensor | Unset | Select the grid outage indicator. Check the inversion setting against the current grid state. |
| Tariff currency | GBP | Use the same currency as your tariff sensors. Prices are never converted between currencies. |
| Use explicitly configured fixed rates when no sensor is mapped | Off | Confirm the prices above before using them for a rate with no mapped sensor. |
| Normalized confirmed electricity event feed | Unset | Choose a normalised event feed with confirmation and expiry information. |
| Invert outage sensor | Off | Enable if the grid indicator is on when connected and off during an outage. |

### Octopus Energy

| Setting | Initial value | Purpose |
| --- | --- | --- |
| Octopus electricity import current rate | Unset | Select the current electricity import rate from the same meter as the rates events. |
| Octopus import current day rates event | Unset | Choose the current-day import rates event for the selected meter. |
| Octopus import next day rates event | Unset | Choose the next-day import rates event when using published rates for tomorrow. |
| Repeat normal Octopus day/night tariff tomorrow | Off | Use only the current-day event for a verified repeating two-rate tariff. Leave current rate and tomorrow empty. |
| Octoplus Power Down events | Unset | Use joined events to restrict demand before and during a Power Down period. |
| Octoplus Power Up events | Unset | Use joined Power Up events from this account. Check the actual marginal price. |

### Maintenance

| Setting | Initial value | Purpose |
| --- | --- | --- |
| Existing chlorine acknowledgement input button | Unset | Optional input button whose last press recorded a chlorine addition. |
| Existing filter-change input button | Unset | Optional input button whose last press recorded a filter change. |
| Existing water-change input button | Unset | Optional input button whose last press recorded a water change. |
| Chlorine reminder interval in days | 3 days | Days between reminders for a chlorine addition. Set to zero to disable reminders. |
| Filter reminder interval in days | 0 days | Days between reminders for a filter change. Set to zero to disable reminders. |
| Water reminder interval in days | 0 days | Days between reminders for a water change. Set to zero to disable reminders. |
| Enable local maintenance logging after reviewing legacy reminder migration | Off | Allow manual local records after reviewing existing reminders. No input buttons are pressed. |

### Telegram planner

| Setting | Initial value | Purpose |
| --- | --- | --- |
| Enable separate /htm Telegram planner commands | Off | Enable only after reviewing bot permissions and allowed senders. Commands can change the plan. |
| Telegram bot event or notify entity | Unset | Choose the event or notify entity belonging to the trusted bot. |
| Allowed chat_id | Unset | Enter one numeric `chat_id:sender_id` per line, up to 32 pairs. Never paste a bot token. |

### Comparison and commissioning

| Setting | Initial value | Purpose |
| --- | --- | --- |
| Competing thermostat automations and scripts | Unset | Include scripts and automations that can directly or indirectly change this thermostat. |
| I have reviewed the complete list of direct and indirect thermostat writers | Off | Review every competing writer before checking this box. Nothing is suspended automatically. |
| Allow explicitly confirmed supervised commissioning tests | Off | Leave off for observation. A separate confirmed action can physically change the thermostat. |
| Allow separately confirmed automatic heating acceptance after successful commissioning | Off | Leave off for observation. Requires supervised testing, writer review and separate administrator acceptance. |
| Existing Celsius target sensor or numeric helper | Unset | Choose an existing numeric temperature target for read-only comparison. |
| Automatic acceptance strategy | Optimized | Native uses full scheduled targets. Optimized uses the thermal and tariff forecast. |
| Competing spa light automations and scripts | Unset | List all automations and scripts that can change the spa light. |
| I have reviewed all light writers and will prevent external/manual light changes during testing | Off | Confirm the complete lighting inventory independently of any thermostat review. |
| Enable explicit supervised one-flash test | Off | A confirmed test can flash the mapped light. Disable thermostat testing before selecting this. |

## Remove the integration

1. If control was commissioned, cancel it, inspect any pending operations and verify the physical setpoint and light state before handing back control. Cancellation and removal send no reset command. Check which controller is responsible for heating.
2. In **Settings → Devices & services → Hot Tub Manager**, open the entry menu and choose **Delete**. Repeat only for entries you intend to remove. This leaves Spa Client, its equipment and other integrations installed.
3. After removing the last manager, remove any manually added cards and the dedicated Hot Tub Manager JavaScript resource from your dashboard resources or YAML. Leave unrelated resources alone. Remove the component folder (or uninstall through HACS if used) and restart Home Assistant to clear the managed panel and static path. Remove the older standalone card under `www` only if unused.
4. Entry-specific local history, calibration, session and recovery files may remain in Home Assistant storage. Re-adding creates a new entry ID. Keep the backup and avoid deleting unresolved journals. No upstream service account needs to be closed.

## Earlier preview notes

The information below describes individual preview milestones. Follow the current instructions above for installation and commissioning defaults.

## Octopus mapping
Existing Octopus installations may expose Power Up and Power Down calendars and event entities, along with current tariff sensors. The current implementation accepts a normalized confirmed event feed, not arbitrary native calendar attributes. Verify event payloads, confirmation and actual household rate before mapping. A current rate sensor is not automatically a future cheap or standard rate. Never infer free electricity from event names. Leave the optional feed unmapped until the source contract is verified. Do not expose account-specific identifiers in this public repository.
## Limitations
The observer preview is available on `main`; a version marker is not a commissioned release. Automated checks cover pure logic and isolated HA boundaries, including the actual coordinator refresh, but do not certify setup/unload inside every HA release or browser layout. Automatic adjustment options are default-off and affect planning only. Physical status provider and control commissioning remain separate. See [current status](development-status.md) for the latest verification boundary.

## Physical status check
Use the matching Spa Client fork 3.6.1.dev1 or a later verified compatible revision, not the stock upstream v3.6 release. The planner should report fresh_high_range, a physical packet age below ten seconds, and matching physical and HA setpoints. Snapshot unavailable is expected with older Spa Client. This is diagnostic only: do not disable existing automations. The read-only observer follows a reloaded client for the same configured Spa Client entry after one unavailable sample. An entity rebound to a different config entry requires manager reconfiguration/reload; unavailable or stale device data still blocks observation. This recovery applies only to the observer, not an in-flight control command.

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

## Preview 0.1.0-dev.9
Re-run history_import with days: 14 and replace_existing: true after installing both files. The response now includes episode profiles, qualification reasons, independent heating candidates, strict and bounded historical model results, and separate provisional historical thermostat switching evidence. Bounded segments use actual temperature endpoints, up to three hours of historical state persistence, and reject explicit unknown states, changed heater/cover conditions and rapid disturbances. Half-degree cooling observations require at least 90 minutes. The importer selects one replay method rather than pooling overlapping episodes. Historical assumptions are provisional; live freshness requirements remain unchanged. Keep existing heating automations enabled.

## dev.22 commissioning preview

The bundled dashboard reports individual commissioning blockers. Integration options can record the reviewed competing automation/script inventory, but saving it does not suspend anything or enable physical commands. Existing heating automations must remain in operation until a separately authorized commissioning procedure. Missing source timestamps remain blockers. After upgrading, check planner snapshot, matching Python/card versions, schedule retention and normal physical observation. No new manual JS resource is needed for the managed storage-mode dashboard.

## dev.26 migration preview

Upgrade the integration and bundled card together from the verified package. Existing dev.25 settings, bookings and calibration storage remain intact. Spa Client 3.6.1.dev1 already meets the packet contract; no Spa Client reinstall is needed if that is running. Keep all existing heating automations and the supervised test disabled. The new target-program path remains dormant and cannot arm from HA. Maintenance timestamps can be compared and explicitly imported after mapping the existing input buttons. Local maintenance logging and the separate Telegram /htm planner are opt-in; keep the existing maintenance and Telegram handlers during comparison. The optional Frigate source patch is a separate source build, not installed by this ZIP. Do not map frame sensors until that source is verified. See the dev.26 notes and migration docs in the repository.

## dev.27 packet-temperature continuity preview

Upgrade the component and bundled dashboard together. No new options, Spa Client reinstall or history replacement are required for this preview. If the spa is connected but reports unknown water temperature, the dashboard explains why the current water-dependent forecast is withheld. Any last numeric packet report is display-only with its age, not the current temperature or a heating authorization. The automatic acceptance path remains dormant and requires current thermal fields at each command boundary. Keep existing heating automations enabled; no physical commissioning is included.

## dev.28 circulation cooling estimate

Install the bundled dev.28 card and component together. Spa Client 3.6.1.dev2 adds packet-derived circulation evidence; dev1 can use the explicitly mapped circulation-pump entity under Configure for advisory estimation only. Wait for a normal eligible circulation cycle to anchor an estimate. Estimates are volatile and do not replace water reports or training/actuation evidence. They may inform a provisional forecast between numeric reports. No new device commands or forced circulation are introduced. Keep existing automations enabled.

## dev.29 temperature-evidence continuity

Upgrade the component and bundled card together from the successful dev.29 preview ZIP. No new configuration or history replacement is required. The dashboard labels an unchanged idle report as potentially held after a qualified circulation anchor; a valid lower cooling allowance can inform display forecasts only. No physical commissioning or deliberate circulation changes are included. Keep existing heating automations enabled.

## dev.30 native heater activity compatibility

Upgrade the component and bundled card from the successful dev.30 preview ZIP. No additional Spa Client fork modification or new configuration is needed for this fix. Existing calibration is retained. Review any historical imports made after the Spa Client 3.7 upgrade with an older manager before explicitly replacing calibration. Native heater action is preferred over climate mode, and physical packet evidence remains authoritative. Keep existing heating automations enabled.

## dev.31 thermal history preview

Upgrade the component and bundled card together. Before replacing existing calibration, run `hottub_manager.history_import` with the manager `entry_id`, `days: 14` and `dry_run: true`. This returns a current/candidate comparison without changing calibration. Review the warnings and model quality before requesting a real replacement; the apply step re-queries history and rejects concurrent calibration/source changes. See [dev.31 preview notes](dev31-preview.md). No new configuration or automatic control is enabled.

## dev.32 passive water sampling

Upgrade the component and bundled card together. No calibration replacement is required. Observe the sampling status, raw water, advisory estimate and last flow-associated age during ordinary circulation. Compatible with Spa Client 3.7.1.dev2; the separately packaged dev3 fork adds a physical-status heartbeat recovery deadline. Neither package enables automatic physical control. Keep existing heating automations enabled.

## dev.33 flow-endpoint cooling validation

Upgrade the integration and bundled card together. No configuration or calibration replacement is required. The diagnostics report completed cooling validation windows spanning idle water gaps; these require actual qualified flow-associated start/end temperatures and continuous condition evidence. The existing calibration is not modified by these checks. Keep existing heating automations enabled.

## dev.34 commissioning preflight

Upgrade the component and bundled card together. The Controller commissioning disclosure now lists the configured writers with their live execution status and a possible supervised downward test setpoint. This is read-only, not authorization. The separate repository-local audit script helps locate candidate references in a private configuration checkout, without declaring an inventory complete. Keep legacy automations running while reviewing mixed outage/notification workflows and source timestamps. See [dev.34 preview notes](dev34-preview.md).

## dev.35 switching candidates

Install the integration and bundled card together. A separate diagnostic reports possible natural starts/stops after idle-water gaps with bounded sampling delay. Existing calibration and thermostat-learning cohorts are unchanged; the candidates do not authorize heating. No new configuration is needed. Keep existing heating automations enabled. See [dev.35 preview notes](dev35-preview.md).

## dev.36 independent planning status

Upgrade the component and bundled card together. An empty schedule can describe standby without measured water; current grid/native-mode/pause statuses remain visible. All planner services require an active administrator. No new settings or controller permissions. See [dev.36 preview notes](dev36-preview.md).

## dev.37 booking journeys

Back up HA configuration and session storage before installing the matching integration and card. Future booking cancellation may add metadata that older versions cannot load; restore the original session backup if downgrading after such changes. Ready By and Edit booking use the HA timezone, not the phone timezone. Cancel or restore a specific future booking without changing the weekly schedule. See [dev.37 preview notes](dev37-preview.md). Keep existing heating automations active.

## dev.38 long-running reliability

Install the matching component and card. Accepted planning mutations retire old dated records; backup any historical planning records you wish to retain. Old dashboard actions cannot silently affect a successor booking after a session boundary. No new options or physical permissions. See [dev.38 preview notes](dev38-preview.md). Keep existing heating and lighting automations active.

## dev.39 physical lighting evidence

Install the matching component and card. A full Home Assistant restart is required after replacing Python files; verify the running version sensor and planner snapshot, not merely the manifest. Spa Client dev4 adds the optional physical light channels; dev3 remains compatible with unknown readback. No lighting commands or new permissions. See [dev.39 preview notes](dev39-preview.md).

## dev.40 bounded flash adapter

This release packages the tested but unconnected flash transport, receipt journal and runner. There is no new lighting service or automatic callback, and no changes to your existing controls. See [dev.40 preview notes](dev40-preview.md). Spa Client dev4 supplies the optional physical light fields.

## dev.41 supervised light commissioning

Separate opt-in, explicit administrator preparation and confirmed execution, with source-bound unresolved journal and no-write review. Keep disabled during ordinary observation. See [dev.41 preview notes](dev41-preview.md). Installed physical acceptance and automatic lighting remain outstanding.

## dev.42 recovery and reload reliability

Install the component and its matching bundled card, restart Home Assistant, and verify runtime version **0.1.0-dev.42**. Spa Client **3.7.1.dev4** remains compatible; this Manager update does not require a new Spa Client build. Existing planning and calibration stores need no conversion. Newly pending thermostat commands contain a source identity; a pending record from an older version without that identity remains blocked for manual assessment. Do not delete or reassign uncertain intent to another spa. An empty/completed actuator journal upgrades normally.

Reload now rejects stale or queued planner changes and waits for accepted saves before replacing the observer. Late history-query results are rejected after retirement. The 24-hour forecast window is explained explicitly for later bookings. Default observation and supervised opt-ins are unchanged; keep the existing heating and lighting controllers responsible until the reviewed handover. See [dev.42 preview notes](dev42-preview.md).

## dev.43 control readiness and activity evidence

Install the component and matching bundled card, restart Home Assistant and verify runtime version **0.1.0-dev.43**. Spa Client **3.7.1.dev4** remains compatible; no new Spa Client build or stored-data migration is required. This update adds final current-program validation, permits only already-owned non-increasing 28°C standby objectives without numeric thermal fields, and requires advancing source observations for optional automatic session durations. It does not enable automatic heating, alter existing automations or deploy the optional Frigate evidence source. See [dev.43 preview notes](dev43-preview.md).

## dev.44 bounded refreshes and command history

Install the component with its matching bundled card, restart Home Assistant and verify **0.1.0-dev.44**. Spa Client **3.7.1.dev4** remains compatible. Existing schedules, sessions and calibration do not require migration. New optional journal history records only acknowledged target/source information and never restores permission after restart; older versions may discard this diagnostic history when saving. The card now explains retained targets and uncertainty. Normal observer refreshes use a bounded completed-observation handoff, and authorized light-test cancellation revokes before waiting for locks. Automatic heating and lighting remain disabled; existing controllers stay responsible. See [dev.44 preview notes](dev44-preview.md).

## dev.45 standby-release acceptance and cancellation

Install the component with its matching bundled card, restart Home Assistant and verify **0.1.0-dev.45**. Spa Client **3.7.1.dev4** remains compatible; existing schedules, sessions, calibration and journal format do not need migration. This release adds a simulated/internal one-attempt standby release with independent permission, alongside read-only release diagnostics. The installed owner still denies automatic arming and provides no release callbacks or scheduler. Cancellation now also invalidates queued or initializing thermostat and lighting requests; thermostat shutdown drains even after lighting cleanup failure. Existing controllers remain responsible for operation. See [dev.45 preview notes](dev45-preview.md).

## dev.46 explicit acceptance workflow

Install the component with its matching bundled card, restart Home Assistant and verify **0.1.0-dev.46**. Spa Client **3.7.1.dev7** is the tested live communication baseline; no new Spa Client build is needed. Existing stores require no migration. Leave automatic acceptance and supervised tests disabled during normal observation. A read-only status action and a separately confirmed, gated automatic start are available for commissioning, not ordinary operation yet. Existing controllers remain responsible. See [dev.46 preview notes](dev46-preview.md) before attempting physical commissioning.

## dev.47 passive water observation

Install the component and bundled card, restart Home Assistant and verify **0.1.0-dev.47**. Spa Client **3.7.1.dev7** remains compatible. No store migration or change to legacy automations. The five-second sampling callback reads the local packet cache only, while the planner remains on its existing interval. New sampling and natural-switching diagnostic sensors can be exposed to Assist for inspection. Automatic acceptance remains opt-in and requires the existing physical readiness and supervised checks.

## dev.48 comparison preview

Install the complete component and matching bundled card; verify **0.1.0-dev.48** after restart. In Manager options select the existing calculated temperature sensor for **Existing target-temperature template sensor (read-only comparison)**. Leave the automatic acceptance option off and existing heating controller in charge while comparing. Keep the same planned session dates and targets in both planners. No changes to Spa Client or prior learned data are required. See [dev.48 preview notes](dev48-preview.md).

## Dashboard sensors

**Predicted water temperature** exposes the current closed-cover cooling estimate in °C. It uses the learned heat loss, outside temperature and a recent water reading from circulation. It becomes unknown when the estimate is no longer valid, including after restart until fresh circulation data arrives. The estimate expires after 150 minutes. Use **Water temperature** for reported readings. The prediction is for display and does not replace physical readings.

**Upcoming session start** shows the first booking strictly after now. During a session it shows the following booking. It is unknown when paused or when no further booking is scheduled. The existing **Next session** sensor still includes a session in progress.
