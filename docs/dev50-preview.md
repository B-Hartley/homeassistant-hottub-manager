# Hot Tub Manager dev.50 — native morning readiness and restart review

Includes the native full-target strategy, verified Power Down pause/resume and bounded preheat compensation from dev.49.

- New read-only control-health sensor distinguishes active control, verified grid pause, disarm awaiting acceptance, and recovery or review. It never grants physical authority.
- After initial successful native commissioning, a private source/configuration-bound receipt supports a separate explicitly confirmed standby-only reacceptance. The current physical 28°C target, acknowledged standby history, clear journal, current program and all safety checks remain necessary. No automatic startup, replay or elevated-target adoption.
- For a booking in the hour after 05:30 local time, the native planner may advance preheat to aim for the ordinary cheap window's end. It requires known contiguous rate intervals from the proposed start through the cutoff, a dearer known booking rate, and adequate time within that overnight window. It uses the existing 15-minute margin and confirmed Power Down allowance, never raises the booked setpoint and never overrides grid or actuator checks. No claim of guaranteed readiness or realized savings; rates and water estimates may change. Missing tariff coverage falls back to the existing time-based plan. Evening-only optimization is not part of this change.
- The planner reports the overnight completion aim separately from temperature evidence.

The earlier [dev.49 notes](dev49-preview.md) detail commissioning, restart and rollback boundaries. Install both matching integration and dashboard copies. Keep existing thermostat writers enabled until supervised handover. The optional [Frigate source-frame evidence](frigate-frame-evidence.md) is not deployed automatically. A restart leaves the controller disarmed; the health sensor can support a local alert.

This preview does not establish physical readiness, savings, unattended commissioning or automatic restart recovery.
