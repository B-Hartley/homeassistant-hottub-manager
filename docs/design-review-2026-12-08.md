# Code and design review — 8 December 2026

Baseline: [`cac16bf`](https://github.com/B-Hartley/homeassistant-hottub-manager/commit/cac16bf541f25f04595aafb6b46d2b3a4b4219d9), preview `0.1.0-dev.19`. Corrections are packaged as `0.1.0-dev.20`. This follows the [5 December scope review](design-review-2026-12-05.md) and updates the [current implementation status](development-status.md).

The review found reproducible defects in planning, source recovery, learning qualification and frontend behavior. It also found a forecast/policy mismatch that must not be hidden by collecting more diagnostic samples. The changes preserve observation-only operation and existing commissioning thresholds. Household entities, runtime coefficients, tariff/account data and raw historical observations are not published here; numerical examples below are synthetic test fixtures.

## Corrections

### 1. Temperature bucketing could discard the only feasible plan

Both economic searches kept only the cheapest trajectory in a temperature bucket. Sharing a bucket does not make two trajectories interchangeable: slightly warmer water may be essential to meet a deadline, while slightly cooler water may be essential to respect a later upper comfort limit.

The regression suite reproduces three failures: a short first heating interval needed for a near deadline, a free-power tie that discards the cooler coast-only path, and thermostat trajectories with the same bucket and heater state but different later reachability. The original search reports no plan although a valid modeled trajectory exists.

The ordinary inexpensive search is retained. If it finds no plan, one bounded refinement retains the cheapest, coolest and warmest trajectories per bucket, still separating thermostat on/off state. Returned temperatures are actual simulated values, not bucket edges. A blocked interval cannot be made feasible by inventing permitted heat, and no temperature constraint is relaxed.

This remains approximate: intermediate trajectories can be discarded, so failure does not prove physical impossibility and success does not prove global optimality. A long unsuccessful thermostat forecast is materially more expensive when both passes run. See [precision limits](optimizer-precision.md).

### 2. An active-session forecast could use a different policy from shadow

The thermostat optimizer could request a raised target during an ordinary active session while shadow requested the fixed session target. Its cost and temperature curve therefore did not describe the stated policy.

A synthetic example starts at 38.2°C with a 38.5°C session, a model with loss 0.01/hour and gross gain 3°C/hour, outside temperature 8°C, and a hypothetical 1°C switch-on differential. The old forecast can choose a higher setpoint to enter the comfort band; replaying the actual fixed target instead leaves the heater off and finishes below the model's lower comfort bound. This is a mismatch between repository components, not a measured thermostat threshold.

Thermostat forecasts now constrain ordinary active intervals to the same fixed session target used by policy. During a blocked interval the permitted target remains standby. Comfort is checked within active intervals as well as at their endpoints, so an intervening excursion cannot be hidden by recovery before the next graph point. If the fixed policy cannot maintain comfort, the result says so; the occupied target is not silently raised.

The card receives the forecast method and maintenance result. It labels ideal-duty forecasts as estimates while switching remains unestablished, displays infeasible session comfort, and shows thermostat heating as an interval amount rather than inventing a late switch-on time. An active session no longer lets infeasible maintenance pass the advisory commissioning checklist's forecast check. This improves honesty; it does not commission a controller. Pulse/boost intents and committed ideal-duty preheat blocks still need explicit reconciliation with the forecast before physical control.

### 3. Read-only observation could stay stuck after a source reload

The frame provider pinned the first Spa Client object forever. A legitimate reload replaced it, after which every observation returned unavailable until the manager also reloaded.

Only the observer now follows a replacement from the same configured source entry. It emits one unavailable sample first, resets the frame sequence epoch and then applies ordinary decoding/freshness checks. This breaks partial learning and decision continuity. Rebinding the entity to another source entry still requires manager reload/reconfiguration. The default provider used by control foundations stays pinned, so a replacement cannot acknowledge an old uncertain command.

This defect is distinct from the source itself becoming unavailable. If the source cannot obtain a packet, the manager must continue withholding observation. Replacing a reference does not repair the device or network.

### 4. Calibration accepted evidence rejected by other learners

Prospective validation and thermostat learning required fresh matching physical readback, but live calibration accepted climate polling alone. A synthetic run could persist a heating episode with missing, stale, mismatched or Low-range physical evidence.

Live calibration now requires the same verified High-range snapshot and matching target. Unverified periods feed `None` to the collector and break the episode. Existing stored/imported evidence is retained. Tests run the actual coordinator refresh and real collectors/store wrappers, proving rejection of invalid evidence, persistence of a verified episode and recovery after source replacement without HA service writes.

Fresh status packets do not prove every reported temperature is a newly mixed bulk-water measurement. The snapshot contract supplies communication and setpoint freshness; water and heater activity still come from HA source semantics. Quantization, sensor lag and circulation effects remain model limitations.

### 5. Heating state was lost before reaching the card

The coordinator knew whether heating was on or off, but the telemetry allowlist omitted that boolean. The card consequently showed Unknown. It now preserves exact booleans and keeps absent, invalid or failed-refresh evidence unknown. The coordinator also reuses its strict `heat`/`off` interpretation instead of reporting unsupported available modes as not heating.

### 6. Frontend setup could affect unrelated resources or backend setup

Matching URL pathname alone could rewrite/delete a resource on another origin with the same path. Migration now owns only the two documented root-relative card URLs. Absolute, protocol-relative and malformed external URLs are preserved.

A static-route registration failure previously escaped through integration setup. It is now logged without blocking observation; the registration flag stays unset so a later setup attempt can retry. Tests cover retry and idempotency after success. Package checks keep Python/card versions and both JavaScript copies synchronized.

## Historical interpretation and source reliability

A historical difference between a current shadow suggestion and a recalculated forecast is not automatically an early-heating bug. Ideal-duty `EconomicBlocks` intentionally commits only the current interval, for at most 15 minutes, unless a safety, source, booking or price boundary invalidates it. A later replan can move while that commitment remains. Before actuation, the displayed plan and owned command program must be reconciled. A comparison against another automation is not a counterfactual cost/savings experiment.

Setpoint-associated starts are not natural thermostat starts. A changing-target automation can prevent ordinary operation from producing enough unchanged-target switch-on evidence. More heating episodes do not establish the switching law. Pooled validation errors describe predictions made with their contemporaneous models, not independent certification of the newest parameters.

Official Spa Client v3.4 uses second-scale I/O/reconnect timers, not a one-hour backoff. It also has a conditional reconnect weakness: a newly opened socket is not sent a request until the next keepalive pass, while a silent reader can time out first. A loopback gateway waiting for a request can therefore fail to recover. This is a separate dependency finding, not proof of any household outage's cause; the dependency is unchanged by this patch. See [the reviewed transport](https://github.com/plmilord/Hass.io-custom-component-spaclient/blob/6a2077e2a9cb173c211c88e05f170430381093c8/custom_components/spaclient/spaclient.py).

When source entities disappear together, useful distinguishing evidence is TCP connection failure versus a connected-but-silent reader, correlated with gateway reachability. Empty warning/error summaries do not rule out these failures because the reviewed transport logs them at DEBUG. Do not weaken manager freshness checks to conceal an upstream outage.

## Verification and release boundary

Baseline verification passed 386 Python tests and eight Node card tests despite these defects. The corrected candidate passes **411 Python tests and 10 Node card tests**, compilation, JavaScript syntax checks and deterministic package construction. Added regressions exercise the failures rather than only mirroring implementation.

The observer tests replace HA boundaries and run the real coordinator logic. They are not a complete installed HA setup/unload/service test. The matching target runtime package was unavailable in the review environment; substituting an older release would not establish compatibility. Browser layout and supervised physical command/readback acceptance remain separate gates.

No live thermostat, range, pump, existing automation, learned history or commissioning threshold is changed. The preview remains an observer/planner. The next control milestone requires one serialized, durable target program through planning, shadow, acknowledgment, manual takeover and restart recovery, plus the established legacy behavior parity.
