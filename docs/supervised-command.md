# Supervised command commissioning harness

The optional `hottub_manager.supervised_test` response-only action is disabled for physical preparation/execution unless an administrator explicitly enables supervised testing in integration options. It does not enable automatic heating. Installing or updating this integration never enables the option; subsequent options edits default it to false.

The initial test permits only a 0.5 C downward adjustment from a fresh physical setpoint, within 28–39.5 C. Preparation and execution re-read independent administrator, writer inventory, grid, occupancy, cover, both physical pumps and physical target evidence. The direct Powerwall read, if supported, precedes the final physical frame read. A random actor-bound permit expires after 60 seconds and is consumed on execution. No restore, retry or boost is automatic.

## Local administrator workflow (only after explicit approval)
1. Review the complete direct and indirect writer inventory and confirm the rollback plan. Suspend competing automation writers and prevent manual script invocation. Verify the cover, people and pump evidence.
2. Enable the supervised test option and attest the reviewed inventory. The entry reloads; no permit survives a reload or restart.
3. Use Developer Tools > Actions, `hottub_manager.supervised_test`, with entry_id, command: prepare and target exactly 0.5 C below the verified physical setpoint. Read the returned before, target and token.
4. Only after deliberately approving that specific adjustment, call the same action with command: execute, token and confirm: true. It returns an operation status. No automatic follow-up command runs.
5. Cancel an unused permit with command: cancel. Disable supervised testing after the test and restore the agreed legacy configuration manually. Do not restore a target blindly if the physical outcome is uncertain.

`inspect_recovery` compares the pending journal with actual physical target and returns a match/difference status; `review_recovery` requires operation, independently observed target and confirm: true. Neither writes to the spa or rearms the actuator. A reviewed uncertainty retains the fault latch for the lifetime of that runtime. System/automation contexts without an active administrator are rejected. A restart always disarms automatic permission. The inventory is not an exclusive hardware lock; HA service dispatch and a concurrent external writer are not atomic. No live commissioning is authorized by this code change.

The supervised action is not called by any scheduler, observer, dashboard or timer. The actual installed-runtime path and physical command acceptance must be tested with explicit approval; unit and boundary tests do not establish that acceptance.
