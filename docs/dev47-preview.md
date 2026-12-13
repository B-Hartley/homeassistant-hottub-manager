# Hot Tub Manager dev.47 — passive circulation observation

The spa may circulate for only about a minute and return a refreshed numeric temperature shortly after circulation stops. A 30-second observation cadence can miss the qualifying part of that cycle.

The new five-second cache reader shares the existing qualification and display-only cooling estimator. No additional network polls or physical commands are issued. Full planning still runs at its normal 30-second cadence. The reader retires on unload and drains in-flight observations before runtime replacement.

A single changed numeric report after a settled circulation cycle may qualify; repeated idle values, changed targets or modes, incomplete evidence, and a new unsettled burst cannot renew the previous cycle. An advisory cooling estimate can therefore retain an actual flow-associated anchor even when the next planner refresh sees an unqualified idle report. This is not a fresh measurement or a control-authority substitute.

New read-only sampling, flow sample age, passive poll count, cooling-estimate status and natural switching candidate sensors expose evidence. The strict thermostat switching and thermal validation cohorts and all commissioning thresholds remain unchanged. The extra timer does not itself persist learning observations; improving qualified natural transitions and validating real installed sampling remain outstanding.

Upgrade from dev.46 or dev.45 using the complete component and matching bundled card. No stored-data migration. Spa Client dev7 remains compatible. Keep existing automations in charge during observation. Do not enable acceptance until the readiness blockers and reviewed exclusive-writer handover have been resolved.
