# 0.1.0-dev.24 preview

This preview improves connection diagnosis and corrects an early-heating artifact in mixed-price ideal-duty forecasts. It remains observation-only; no physical command service is registered.

## Changes

- The planner snapshot and dashboard show the optional Spa Client runtime version, TCP/status state, connection attempts, failed opens, status losses, current outage duration and bounded last-error/reason fields. Values are validated before serialization; configuration, network addresses and exception messages are not copied into these fields.
- Missing diagnostics on older Spa Client versions are explicit. They do not become a zero-failure result and do not change physical freshness or commissioning checks.
- A feasible ideal-duty forecast can move heat later within each constant-price period, retaining the original boundary temperatures and checking every continuous comfort limit. It preserves cheap-period storage and blocked heating periods. The full mixed-price regression includes evening and next-morning sessions.
- The full ideal-duty horizon is validated before search, so an infeasible early checkpoint cannot hide an invalid later interval.
- Documentation now describes sustained shadow temperature objectives rather than the obsolete per-row target behavior.

## Installation and verification

Install the integration and bundled card together. Storage-mode resources are registered or updated by the integration; use the [documented resource](lovelace-preview.md) if Lovelace resources are managed in YAML. Both the integration and card must report `0.1.0-dev.24`.

The companion development Spa Client build `3.4.1.dev1` adds immediate read-only reconnect probes, corrected outage accounting and downloadable diagnostics. After restarting Home Assistant, its running version should appear in the manager diagnostics. HACS's downloaded-release label is not proof of which Python build is running.

Check physical packet freshness, connection counters after ordinary operation, and the forecast when the next booking falls inside its 24-hour horizon. Counters reset when Spa Client is recreated or Home Assistant restarts. A successful reconnect test does not establish the cause of long real gateway outages.

## Verification boundary

Regression coverage includes loopback Spa Client transport tests in the companion repository, manager provider/telemetry/card tests, full mixed-price forecast replay, and deterministic preview-package construction. The Home Assistant boundaries in the local tests use stand-ins; these are not a complete installed-runtime or physical acceptance test.

Connection reliability, thermal model residuals, natural thermostat-switching evidence, Frigate source timestamps and the reviewed writer inventory remain commissioning work. Keep existing heating automations enabled while those gates remain unresolved.
