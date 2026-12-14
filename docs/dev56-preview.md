# Hot Tub Manager dev.56 — cooling evidence diagnostics and booking audit

Includes dev.55 supervised measurement experiment and read-only measurement opportunity preview.

## Cooling evidence

The dashboard and read-only sensors retain the latest evidence reset reason, last actual lost-anchor reason and count of lost cooling anchors since load. Startup or repeated resets without an established anchor do not increment the count. The existing physical, usage, thermal model and continuity checks are unchanged. Do not restore an unverified temperature across an outage or reload. These diagnostic values are in-memory history, not measurements or authority.

## Short bookings

The readiness assessment now finalizes a previously observed active booking at its known end even if the effective schedule has already removed it. A qualified passive report received before the known end may be retained. Reports at or after the end cannot be attributed to that booking. Cancelling before the known end or never observing the booking active does not produce an inferred assessment on expiry. The existing five-minute measurement window, earlier contextual report and distinction between before/after-start observations remain unchanged.

## Commissioning

The [dev.51 local commissioning procedure](dev51-preview.md) remains the entry point for first physical takeover. See the [measurement experiment](measurement-experiment.md) for the optional supervised same-target trial and [handover monitoring](handover-monitoring.md) for notification and rollback guidance.

Install matching integration and card versions. Keep the current thermostat writer in charge until the locally witnessed handover. Neither these diagnostic improvements nor the measurement preview enable automatic experiments, rearm control, or require a thermostat or pump command. Physical commissioning and experiment efficacy remain unverified.
