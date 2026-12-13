# Full-target native thermostat schedule and legacy benchmark

The manager decides **when** to start preheating, not a sequence of intermediate setpoints. It requests the full booked temperature once preheat is due and leaves the Balboa Ready-mode thermostat to regulate heating. If Home Assistant communication fails after the acknowledged command, the spa may continue heating at that target. A failed end-of-session reduction could also leave it maintaining the comfort target longer than intended.

Timing uses the configured net heating rate and a 15-minute allowance. A qualified flow-associated water report is reduced by 0.5°C for planning; otherwise a recent provisional lower cooling estimate may be used. With neither, it assumes 28°C and may begin much earlier than necessary. These are planning inputs, not proof of measured water or physical control permission. The maximum preheat horizon remains 12 hours. The initial strategy does not guarantee energy or comfort parity and does not yet compensate for every future Power Down event.

The full-target planning commitment is tied to the booking ID, start and target. Once due, subsequent estimates cannot move the target back down. A planned grid constraint requests standby and an eligible booking can resume after clearance. Cancellation, pause, booking change and end retire the commitment. Temporary unverified observations withhold proposals, without inventing a measurement. The commitment is not a device acknowledgment and does not persist across restart.

The legacy template remains an independent, optional comparison source. The comparison audit uses a new full-target cohort, not the earlier ramp history. A large setpoint difference during preheat is expected; compare session readiness, energy, manual interventions and communication failures rather than treating target similarity as the sole success criterion.

This change is a preview only. Actual ownership, durable command acknowledgment, grid-pause resumption and explicit commissioning remain separate. No live automation is modified.
