# Hot Tub Manager dev.46 — explicit automatic acceptance

Normal operation remains observation-only. The new service and option permit an administrator to undertake a controlled acceptance run, not unattended production operation. Automatic acceptance is **off by default**, including after an options edit. Restart, reload and diagnostic reads do not arm control.

## Changes

- Independent HA automatic authority and epoch-owned scheduler; same serialized physical transport and durable journal as the supervised test.
- New separate automatic-acceptance opt-in requires supervised testing and an explicitly reviewed writer inventory.
- Administrator-only `hottub_manager.automatic_control` supports `status`, `start` (requires `confirm: true`) and `cancel`. It accepts no target or authority override. Start requires a successful same-runtime supervised test, current readiness and verified source/grid/writer evidence. Status never initializes a writer. Cancel revokes and drains without transmitting a new target; inspect the thermostat before resuming legacy operation.
- Card and diagnostics distinguish option enabled, proof recorded, automatic scheduler armed, releasing, draining and disarmed. Diagnostic text does not constitute permission.
- At the 28°C standby floor the downward half-degree test is ineligible. Wait for an ordinary heating session to raise the setpoint; no artificial upward test or new pump-control mechanism has been added.

## Before physical commissioning

Resolve the reported readiness blockers; do not lower validation thresholds or use an estimated idle water temperature as a measured input. Review every competing direct and indirect writer, plan supervised physical acceptance at an unoccupied time, and suspend only the reviewed writers during that acceptance window. Existing automations remain responsible until the controlled handover. If control stops unexpectedly, verify the physical thermostat and any pending journal before restoring the legacy controller. No configuration or physical command is issued by installing the preview.

Upgrade from dev.45 with the component and matching bundled card; no store migration. Verify runtime identity after restart. Spa Client dev7 remains the live communication baseline.
