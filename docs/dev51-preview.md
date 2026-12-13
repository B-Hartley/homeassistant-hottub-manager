# Hot Tub Manager dev.51 — local commissioning and evening tariff comparison

Includes dev.50 native full-target scheduling, overnight morning preheat, Power Down compensation, control health and explicitly confirmed standby restart review.

## First physical commissioning

The native controller supports a separately confirmed local downward test when ordinary occupancy and lid sensors corroborate in-person observation but lack source timestamps. The administrator must actually be beside the empty tub with its lid closed throughout the test. No remote or automatic attestation. The preview shows the remaining checks if witnessed, not permission to write.

1. Update the matching integration and card. Keep the existing controller operating until the test window. Review every competing thermostat writer, including indirect paths, dashboard actions, scripts and external clients. Preserve the legacy target calculation for comparison if it is isolated from physical commands.
2. During a normal elevated thermostat target, suspend all reviewed competing writers and verify they are idle. Enable the supervised-test and automatic-acceptance options, leaving lighting commissioning disabled. Do not raise the thermostat to create a test candidate.
3. Inspect the controller commissioning screen. Check local prerequisites, normal Ready mode, physical target agreement and the half-degree downward candidate. If any non-witnessable check fails, stop.
4. While physically present, call hottub_manager.supervised_test from Home Assistant developer tools with the entry ID, command prepare_local, the displayed downward target, and confirm true. Use the returned token within 60 seconds with execute_local and confirm true. Verify acknowledgement. This is not automatic control.
5. Recheck the current native schedule and explicitly start automatic acceptance using hottub_manager.automatic_control with command start, the entry ID and confirm true. Observe the first complete session. If acceptance fails, do not leave the legacy controller disconnected.
6. For rollback, cancel automatic control, check the journal and physical target, then restore the previously suspended legacy writer(s). Never operate both controllers at the same time.

Native scheduled setpoint control after commissioning uses the current booking, independent physical packet, grid and writer checks. It does not require the optional timestamped camera source. Camera-based extensions/early finishes and the existing standby restart-resume path still require qualified source evidence. Restart does not automatically rearm the controller.

## Evening-only comparison

A read-only model compares late heating with overnight heat storage, including the booked setpoint and 40°C cutoff. Displays provisional heater cost and energy estimates, rate projection status and assumptions. It does not introduce an automatic 40°C overnight target.

See [dev.50](dev50-preview.md), [dev.49](dev49-preview.md) and [Frigate evidence](frigate-frame-evidence.md) for further commissioning and recovery boundaries.

## Local standby restart reacceptance (development after dev.51)

After successful initial commissioning and a previously acknowledged 28°C standby, the same administrator may explicitly use `hottub_manager.automatic_control` with `command: resume_local` and `confirm: true` while actually beside the empty, closed tub throughout reacceptance. This uses the same narrow corroboration of ordinary sensors as the local downward test. It still requires the private source/configuration-bound receipt, clear journal, independently verified 28°C physical target, current program, suspended competing writers, clear grid, Ready mode and physical jet pumps off. It cannot adopt an elevated target or replay a saved command; normal scheduler writes remain subject to current checks. The ordinary resume path remains unchanged. No automatic startup, remote attestation or synthetic camera evidence. Until this change is packaged and installed, dev.51 does not expose the local resume action.
