# dev.43: source continuity and commissioning preparation

The observer used to accumulate elapsed qualification time even if one or both inputs repeated the same still-fresh source timestamp. This could treat an isolated observation as one minute of confirmed use, or advance the finish timer without new observations. Both source streams must now span the applicable 60/180-second interval, alongside the existing observer-time interval, booking bounds and pump/grid/physical checks. Pre-booking sample time is not counted. Rollbacks, same-timestamp contradictory values, and gaps exceeding 90 seconds clear prior confirmed use. This is not a substitute for a functioning, correctly configured detector.

Use the read-only [loaded writer audit](writer-cutover-review.md) alongside the existing filesystem reference audit to prepare the migration. In particular, power-loss overrides and mixed Telegram/lighting automations cannot simply be disabled wholesale. Retain their unrelated or safety-critical behavior and explicitly migrate the relevant branches.

The default observation-only mode and existing supervised authorization gates are unchanged. No change to the Spa Client protocol, persisted formats, live HA settings or Frigate deployment is included. The actual source timestamps, installed runtime and supervised physical behavior remain acceptance work.
