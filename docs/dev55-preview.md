# Hot Tub Manager dev.55 — measurement readiness preview and settled observation

Includes the supervised same-target measurement experiment from dev.54 and advisory measurement windows from PR #79.

The moving preheat window opens five minutes before a conservative standby-assumption preheat deadline, and closes two minutes before that deadline. The booking window opens three minutes before the booking and closes two minutes before. Existing usable timing evidence, a qualified report within the booking audit window, ongoing heating or circulation, and unverified physical/grid/activity evidence suppress unnecessary or unsuitable candidates. The preview is not an authorization, timer, or task queue. It never delays preheat.

The local experiment requires at least 55 seconds of observed dedicated circulation in a single cycle before recording a qualified water report. The longest observed flow span and elapsed time since readback completion are recorded separately; neither is an exact firmware timestamp. A qualifying report can occur during settled flow or following it. Short bursts are not added together. An observation that cannot meet the stricter test is inconclusive, even if the spa actually refreshed its water reading.

The threshold is deliberately scoped to experiments, based on approximately one-minute circulation cycles and five-second sampling. The ordinary thermal model, native scheduler and booking assessment qualification are unchanged.

Follow the [local experiment guide](measurement-experiment.md) and the separate [dev.51 commissioning guide](dev51-preview.md). No unattended measurement request, temperature spike, pump control or automatic retries are introduced. Physical efficacy still requires a local test. Install matching integration and dashboard versions.
