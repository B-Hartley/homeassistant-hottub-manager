# Hot Tub Manager dev.45: completed observation dispatch

The observer now notifies its existing controller owner after a completed or failed observation. A single dispatcher coalesces subsequent observations while a command is running. Duplicate or backwards generations within an arm are ignored. No work is queued without an already armed runtime; observation never initializes the controller or grants permission. Requests carry the exact volatile arm identity, rechecked under the runtime lock. Shutdown drops queued work and drains an accepted command after synchronous revocation.

The automatic runtime records the gate generation at arming and verifies the same generation throughout asynchronous permission checks and at the final synchronous transmission guard. Disarming or independently replacing the gate cannot retain automatic authority. A command already sent can still be acknowledged after revocation; the acknowledged target is retained for review and does not rearm.

## Operating boundary

The installed HA commissioning gate still denies automatic arming. The dispatcher does not create an automatic worker in ordinary HA operation and does not enable heating, automatic lighting or standby cleanup. The next acceptance tasks are bounded post-command observation, ownership-aware standby recovery after plan loss, genuine source timestamps, supervised physical tests, and the reviewed legacy automation cutover. Spa Client 3.7.1.dev4 remains compatible.

## Validation

The Core tests workflow exercises the full Python and dashboard suites and package construction. New tests cover coalescing, stale work, gate revocation, superseded requests, shutdown readback and actual observer/owner notification boundaries with isolated HA doubles. Installed HA and physical acceptance remain separate.
