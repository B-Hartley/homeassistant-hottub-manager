# Hot Tub Manager dev.45: bounded standby release and cancellation reliability

This milestone implements the internal acceptance path for removing heating demand after an automatic plan or its readiness fails. It also fixes cancellation of queued commissioning requests and shutdown after optional lighting failures. Normal installed operation remains observation-only. The HA owner still denies automatic arming, provides no release-authority callbacks and has no automatic scheduler.

## One attempt to remove an owned heating target

Stopping a planner does not lower a thermostat it previously raised. The runtime now has an explicitly separate release path: it can request **28°C** once, after revoking ordinary heating permission, provided it still owns the precise elevated target it previously acknowledged in this runtime.

Release requires independent current administrator authority, reviewed exclusive writer ownership, unchanged configuration and the same physical source. Asynchronous evidence is checked repeatedly, and a separate synchronous guard must still approve after the final awaited device read. Both callbacks are absent by default. Heating readiness, a forecast or historical journal entries cannot grant this permission.

The whole attempt has a single **15-second** limit covering evidence, storage, transmission and acknowledgment. It uses the existing serialized actuator and durable journal. Fresh High-range Celsius/Ready evidence and the exact owned target are required; numeric water and heater fields may be missing because this command only lowers an existing target. The configured 28°C standby reduces thermostat demand and does not promise zero firmware heating or switch off mains power.

An ordinary bounded observer refresh continues waiting without a command. Expiry or an actual plan/readiness failure can trigger a release only with the separate authority. A changed physical target, including an external change to 28°C, relinquishes ownership. An uncertain command, pending journal, changed source, explicit cancellation or closed runtime cannot create release permission. Restarted history and a standalone supervised test cannot create it either.

Every attempt consumes its eligibility, including a definitely-unsent refusal. A timeout or ambiguous outcome remains for review, without retries or compensating writes. A genuine acknowledgment arriving after cancellation is retained against the original source and never rearms automatic control. The dashboard now distinguishes release progress, confirmed standby, a withheld release and uncertainty; these are read-only diagnostics.

## Cancellation remains effective while work waits

The entry owner now captures separate request generations before thermostat and lighting actions wait on the shared action lock. An authorized cancellation immediately invalidates older queued work, even if the relevant runtime has not been constructed. Cancellation during preparation cannot return a usable permit. This remains true if the caller cancels the cancellation request itself while it waits for the action lock. A new explicit request started after cancellation can still proceed.

Entry shutdown revokes both owners immediately and always drains the thermostat runtime, including when optional light cleanup raises or is cancelled.

## Verification and installation

The candidate passed **900 Python tests and 38 dashboard tests**. Regression coverage exercises plan failure with missing thermal fields, independent authority loss at the real transport's last awaited frame, source changes, manual targets, storage ambiguity, late acknowledgments, cancellation at awaited boundaries, concurrent callers and consumed attempts. Owner-level regressions reproduce the initialization/queue cancellation and shutdown failures. Dashboard tests cover the release outcomes and hostile diagnostic strings. Independent review reproduced the final-authority and queued-lighting races before their corrections. Compilation, JavaScript syntax and deterministic package construction also passed; the PR records the CI results.

Install the integration and matching bundled card, restart Home Assistant and verify **0.1.0-dev.45**. Spa Client **3.7.1.dev4** remains compatible. Existing schedules, sessions, calibration and journal format require no migration.

This batch changes no live device settings or legacy automations. Live automatic control still needs the independent installed evidence adapter, genuine source acceptance, supervised physical/lifecycle acceptance, a connected scheduler and the reviewed handover from existing heating and shared workflows.
