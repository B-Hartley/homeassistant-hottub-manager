# Supervised unchanged-setpoint circulation experiment

The spa may refresh its temperature after a setpoint command. This is unverified on the installed firmware. Normal control continues to suppress duplicate setpoints.

## Local experiment

Before initial commissioning, while actually beside the empty, closed tub, review and suspend competing thermostat writers, confirm no heating, no circulation and both physical jet pumps off, and enable supervised testing. Native Ready mode, independent grid clearance, fresh matching physical target and a clear journal are required. Do not disable existing writers until the in-person test window. Do not interrupt a person using the tub.

Use the read-only controller diagnostics to identify the existing target. Call `hottub_manager.supervised_test` with `command: prepare_probe`, the entry ID, exactly that existing `target`, and `confirm: true`. Use its single-use token within 60 seconds with `command: execute_probe`, the same entry ID, token and `confirm: true`. Both actions require the same active administrator. Do not confirm remotely.

The experiment sends the current target once, without raising or lowering it. A newer matching packet yields `setpoint_unchanged`. This confirms only observed unchanged physical state; it does not prove command reception, causality, circulation or a fresh water reading. From dev.54, the existing passive sampler observes the dedicated circulation state and qualified packet water for up to two minutes after the unchanged-state readback completes. The dashboard and sensors report the first observed circulation, first qualified water report, and elapsed times relative to readback completion. A changed target, lost evidence, occupancy/lid/jet changes or a long observation gap interrupts the assessment. The result is observational history, not an exact flow-start timestamp or causal acknowledgement. Compare with no-command baseline cycles; ordinary firmware polling may coincide with the experiment.

If any evidence changes before transmission, do not send. An uncertain operation requires the existing journal recovery process; never repeat blindly. The probe does not establish commissioning proof or modify the last acknowledged control history. Complete the ordinary downward test separately before arming. Restore the legacy writer only after verifying the journal, disarmed state and physical setpoint.

## Future automation

Only after physical validation should a booking-scoped, rate-limited, same-target request be considered. Use the normal authorized native control path, verified current conditions, a bounded observation window and no retries on ambiguity. Do not raise the target for a measurement or automatically operate jets. Do not change filtration or heat mode as a substitute for evidence. If the unchanged command is ignored, evaluate a separately supervised alternative. No automatic probe is implemented here.
