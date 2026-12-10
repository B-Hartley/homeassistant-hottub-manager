# Hot Tub Manager 0.1.0-dev.27

Cumulative preview of dev.26 with stronger packet-temperature continuity, diagnostics and automatic acceptance guards.

## Changes

- A fresh spa packet may contain an explicit unknown temperature or heater state. The observer now distinguishes these from a disconnected or stale source.
- The dashboard shows the last packet reporting numeric water temperature, and its age, separately from current water. This diagnostic is volatile, resets on a detected source break, and is never substituted into forecast, calibration or physical commands.
- Readiness includes current packet thermal evidence. The dormant automatic acceptance path rechecks numeric water, known heater state, native Ready mode and fresh source at arming, execution, after durable intent, and at final transmission. A missing field after a plan was created prevents the command; the journal resolves a definitely unsent intent. An already uncertain transmission still requires explicit recovery review.
- Numeric status fields are not proof that a new physical temperature measurement was taken. Firmware sampling cadence and any proposed independent temperature source or bounded missing-data estimator must be validated separately.

## Install and verify

Install the verified main-branch observer-preview ZIP, including the bundled card, and restart Home Assistant. Check Python and card version 0.1.0-dev.27. Existing Spa Client fork 3.6.1.dev1, booking data, options and learned cohorts are retained. No new setup or history replacement is required.

Keep the existing heating automations and filtration in operation. Do not enable supervised testing or automatic control simply because the dashboard reports a healthy connection. The explicit supervised downward test is unchanged. HA still denies automatic arming, and no scheduler invokes automatic physical writes.

## Verification boundary

The regression tests cover the real observer refresh with simulated HA boundaries, the shared automatic runtime and durable intent, final transport rejection, read-only readiness, and card rendering. These are not an installed HA lifecycle test or physical commissioning. Genuine occupancy/lid evidence, reviewed competing-writer inventory, validated thermal switching, missing-temperature policy and supervised physical acceptance remain required.
