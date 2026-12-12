# Hot Tub Manager dev.44: bounded refreshes and retained command history

This release completes the bounded observer-to-controller refresh contract, retains acknowledged thermostat commands for recovery diagnostics, and fixes cancellation of supervised light tests. It does not enable automatic thermostat scheduling, automatic lights or recovery writes. The HA automatic gate remains closed and the existing separate supervised options remain disabled by default.

## A refresh is distinct from a failed plan

Observer updates are serialized. Starting an update immediately withdraws the previous target program; a pending refresh never supplies an executable program. A replacement becomes current only after the entire observation completes successfully within a strict **15-second** window.

The dormant controller can retain its existing permission and physical baseline during that bounded wait. It sends no stale target while waiting. A failed, cancelled, late or retired observation is not deferrable. Changed source/configuration/revisions, uncertain storage and unavailable physical input also prevent a refresh from being used as a reason to keep waiting.

If the old command has already reached the durable-intent stage, it can defer only when it is definitely unsent and the failure is explicitly attributable to withdrawal or replacement of the observer program. Independent permission and the current physical baseline are checked again. A physical native-mode, packet or source rejection cannot be relabelled as an ordinary refresh. A command that may have entered the HA service remains uncertain and cannot be retried this way.

Consecutive updates do not renew the first wait deadline. A later ready result arriving after that original deadline cannot silently revive permission, including when no controller call happened at the expiry instant. Explicit revocation and external target changes remain authoritative.

## Preserve what was acknowledged

The thermostat journal now saves the last physically acknowledged command as its operation, target and original source identity. Acknowledgment and removal of pending intent happen in one storage save. Starting another command, rejecting it before transmission or reviewing an ambiguous outcome preserves that older acknowledged record.

Old stores without this optional history remain valid and return no historical target. Existing outcome/review metadata is not used to invent one. Malformed history blocks new work; an ambiguous save still requires reload and review. The retained source is never reassigned to a different spa.

This history is not a current thermometer reading, a current thermostat reading, a statement that the heater is running, or permission to resume. After restart it remains read-only history. A standalone supervised half-degree test does not create an automatic demand claim.

Within the same runtime, successful explicit automatic arming adopts the verified baseline. Subsequent acknowledged automatic targets update a separate record that survives permission revocation. Acknowledgment received after cancellation still records the target that was actually sent, without rearming. A known external target is labelled separately, and an uncertain command leaves its requested value in the pending journal rather than promoting it to acknowledged history.

The administrator dashboard shows the last confirmed command, retained managed target, bounded wait, external takeover or need for review. It offers no automatic cleanup action. Safe removal of demand after a genuine failure, restarted ownership adoption and the physical handover remain separate work before autonomous operation.

## Immediate lighting cancellation

An authorized cancellation revokes the light test's generation before waiting for either the outer action lock or the flash execution lock. Cancellation during preparation cannot create a later permit.

The final light service boundary checks the current owner, generation, executing permit expiry, pinned configuration and active runner after the final awaited physical read. A definitely-unsent first edge can be completed as not sent. If an earlier edge was sent, the unresolved event is retained for review; no compensating Off command is issued. Cancellation cannot retract a command already handed to Home Assistant.

## Verification and installation

The candidate passed **866 Python tests and 31 dashboard tests**, including real observer/runtime/transport boundary tests with isolated Home Assistant dependencies. Independent reviews reproduced and corrected physical-failure misclassification, late-generation deadline renewal, cancellation uncertainty and failed-rearming diagnostics. Compilation, JavaScript syntax and deterministic preview package construction are also required before merge.

Install the integration with its matching bundled card, restart Home Assistant and verify **0.1.0-dev.44**. Spa Client **3.7.1.dev4** remains compatible. Existing schedules, sessions and calibration do not require migration. The optional journal history is additive; older builds may discard this extra diagnostic history when saving.

Existing heating, power-cut and shared Telegram automations remain responsible for operation. The automatic scheduler, genuine timestamped lid/person source acceptance, physical commissioning and reviewed legacy-controller handover are still outstanding. No live device settings or automations are changed by this development batch.
