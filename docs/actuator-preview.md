# Temperature actuator preview

The integration remains observation-only. The actuator, physical frame transport, HA service bridge and single-command supervised harness are implemented as isolated foundations, not connected to a running HA writer.

## Command and recovery contract

- Serialize commands and reject redundant targets. Validate current physical Celsius readback, range and increment. Check policy authorization before durable intent and again before transmission.
- Persist one pending operation before transmission. Re-read the physical target after saving intent for every command; do not overwrite a competing change. A successful HA service return alone is not physical acknowledgement.
- Require fresh, matching post-send device readback. Uncertain write, cancellation, journal read failure or ambiguous save inhibits subsequent commands. Never blindly retry.
- On restart a pending record blocks writes. Read-only recovery inspection distinguishes matching, differing and unavailable physical targets without asserting causality.
- An explicit recovery review names the pending operation and expected observed target, checks independently authenticated administrator authorization before and after fresh readback, and persists the requested and observed targets, reviewer and reviewed outcome.
- Review does not rearm the running actuator or transmit a command. The next runtime must maintain an independently durable commissioning/arming gate across reloads and restarts. A cleared pending record is not permission to resume.
- The latest review is stored as the journal's last outcome, not as an unlimited audit history. Storage or identity failure must remain fail-closed.

## Remaining integration work

Connect a single serialized runtime, pin the source config entry and physical provider identity, supply an authenticated administrator and independent writer-suspension/grid/occupancy evidence, and ensure unload/reload cancels permits and prevents concurrent writers. Keep normal observer setup free of physical service calls. Initial supervised testing is a one-off downward half-degree change only. No automated heating is authorized by these tests.

A race remains between the final check and device transmission; native spa safety remains authoritative. Isolated tests use fake transport and journal objects; real HA storage, installed lifecycle and supervised physical acknowledgement require further acceptance.

## HA lifecycle preview

The manager owns a lazy, separate pinned control source and one runtime per entry. Ordinary setup never creates a writer. The administrator planner snapshot exposes read-only controller status; unavailable physical sources and journal errors do not prevent observation. Unload closes ownership before forwarding platform unload; a failed platform unload leaves the controller closed rather than rearming. No physical command service is registered. Independent evidence callbacks deliberately deny commissioning until the actual authorization and writer-suspension adapters are implemented.

## Supervised evidence diagnostics

The admin planner snapshot now reports the same six evidence checks used by the supervised authorization adapter, with individual writer and grid blockers. Physical readback uses a separate read-only diagnostic frame provider, which follows source reloads after a continuity break. No transport is constructed by the diagnostics. Passing diagnostics is not permission to send a command. Writer inventory remains explicitly reviewed; normal HA state publication time is not a source heartbeat. Existing source sensors lacking trusted timestamps must be verified before a supervised test. The installation must not disable competing automations or change source configuration automatically.

## Writer inventory configuration

Use the integration options to select all direct and indirect automation/script thermostat writers. An explicit inventory review checkbox defaults to false on each options edit; saving unrelated options cannot silently reaffirm the inventory. A reviewed list requires at least one automation; unknown entities and duplicates are rejected. Configuration does not suspend, trigger or modify the selected entities. The list cannot prove that manually invoked scripts, direct thermostat actions or external writers are absent. Keep the preview disarmed.

## Physical pump evidence

The optional pump1/pump2 fields are decoded from the same accepted physical status packet as the thermostat target. Legacy snapshots remain valid for observation, but cannot authorize supervised commands. Both pumps must explicitly report Off in a fresh, connected, Celsius High-range snapshot; stale, missing, malformed or active pump fields block commissioning. No HA cached pump state is substituted. Lid and occupancy continue to require independently fresh evidence.

## Final pre-transmission validation

The actuator passes its original verified target into the transport. The transport re-reads the pinned physical provider immediately before starting the HA service call and rejects a changed target, stale packet, disconnect or source replacement. A validation failure before entering send is explicitly not sent and can clear the pending intent; a failure after entering send remains uncertain and latches recovery. The HA service bridge checks registry identity synchronously at service entry. The external device/service dispatch is not atomic with our last check, so the remaining race cannot be eliminated by this adapter alone.

## Source freshness explanations

Commissioning snapshots identify each mapped occupancy, lid, outage and Power Down source and distinguish unavailable entities, missing/invalid timestamps, future timestamps and expired source evidence. These diagnostics use the same freshness function as authorization; recent HA state publication is never accepted as physical evidence. Source integrations that do not expose a trusted timestamp remain blocked. No source timestamps are fabricated.

## Powerwall direct evidence preview

The admin diagnostic path can make one bounded read-only grid-status request through the configured Powerwall entry's existing API instance. It validates the exact grid-status entity unique ID, loaded entry, unchanged API/coordinator identity, successful coordinator state, stable CONNECTED result and agreement with HA (ON means connected). It does not change grid settings, alter the coordinator or fabricate timestamps. Transitional statuses do not qualify. This is a diagnostic preview only: supervised authorization still requires the existing evidence path until the direct adapter is connected and verified on the installed HA release. The upstream integration implementation was inspected at 2026.10.0 and dev; live compatibility remains to be verified.
