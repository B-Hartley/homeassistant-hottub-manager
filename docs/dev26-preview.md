# Hot Tub Manager 0.1.0-dev.26

Coordinated preview of PRs #27–#30: the observer now generates immutable short-lived target programs, the shared actuator has a simulated automatic acceptance path, maintenance records can be imported/preserved and logged explicitly, the optional Telegram bot adapter supports a separate /htm planner namespace, and an optional Frigate 0.18.2 source patch plus atomic frame reader support source-timestamped occupancy/lid evidence.

## Install and verify

Use the verified main workflow's observer-preview ZIP. Install the component and bundled card together; restart and confirm Python/card version 0.1.0-dev.26. The already verified Spa Client fork 3.6.1.dev1 is compatible. Do not install the upstream v3.6 over that fork. Existing dev.25 schedule, calibration, packet validation and switching histories are retained. An in-progress thermal validation window restarts after reload; install at a convenient point between windows. No new options are required for ordinary observation.

## Optional migration features

- [Serialized target program](serialized-target-program.md): actual observer-to-actuator contract, independent revision, source and freshness checks. Internal automatic acceptance methods remain disconnected from HA arming/scheduling.
- [Maintenance migration](maintenance-migration.md): map existing input buttons, compare and explicitly import dates; local record writes are opt-in and do not press legacy helpers.
- [Telegram adapter](telegram-adapter.md): default-off bot-specific /htm controls, explicit local chat/sender allowlist, expiring menu buttons and atomic replay receipts. Live bot delivery and legacy namespace cutover still require acceptance.
- [Frigate source evidence](frigate-frame-evidence.md): source patch for exact v0.18.2, separate from Manager ZIP. Source-contract and consumer tests are not a built/running Frigate image. The existing Frigate installation is not modified. Deploy only after separate source build/rollback review and camera/model/zone acceptance.

## Not commissioned

Keep existing heating automations running, supervised option disabled, and no physical automatic control. Live writer inventory review, Frigate deployment/alternative timestamped sensors, lighting adapter, reminder migration, credible physical thermal/switching validation and supervised physical acceptance remain. No thresholds were weakened. The next release must not silently enable any of those actions.
