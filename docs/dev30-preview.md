# Hot Tub Manager dev.30 preview

## Spa Client 3.7 compatibility

Spa Client 3.7 and later expose Ready/Rest as the climate mode and actual heater activity through `hvac_action`. The manager now uses the action for entity-based readings: heating means on; idle/off means not heating. Explicit unknown action never falls back to mode. Known modern client versions with missing action do not infer heater activity. Legacy mode inference remains available when explicitly enabled. Physical packet evidence takes precedence, including unknown packet fields.

Recorder replay uses actual heater actions when available, breaks the training interval at the observed legacy-to-native transition and refuses to infer legacy heater activity after the new API has appeared. Historical thermostat switching excludes native Rest and Ready-in-Rest transitions. Records without action before the first observed native action still rely on the previously verified legacy mode semantics; an ambiguous upgrade or incomplete Recorder history can limit historical inference.

## Installation and learning

Install the matching integration and bundled dashboard from the successful dev.30 workflow. No further Spa Client fork modification is required for this fix. The learning option retains its existing configuration key and now has clearer wording.

Existing calibration is preserved. If a historical import was performed after upgrading Spa Client to 3.7 with an older manager, review/reimport that calibration with the corrected interpreter. Do not automatically replace good stored calibration on installation. Back up Home Assistant first, and use the existing administrator history_import action with replace_existing only when a replacement is intended. Recorder-derived evidence remains provisional and is not physical commissioning.

No live temperature changes, automatic mode changes, forced circulation or new controller permissions are included. Keep existing heating automations enabled.
