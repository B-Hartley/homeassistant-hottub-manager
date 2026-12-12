# Hot Tub Manager dev.37: complete future booking journeys

Ready By now sends a local date/time to the server, resolved using the configured Home Assistant timezone. The phone's timezone is irrelevant. Daylight-saving gaps and repeated local times are rejected; the API's original timezone-aware start field remains supported.

The seven-day grid now shows which skipped slots can explicitly be restored. Future one-off bookings (including those created through Telegram) can be edited or cancelled by their exact identity. One-offs beyond the seven-day grid appear in the Later one-off bookings section. The edit dialog retains the original session and schedule revisions, and the server refuses stale revisions, collisions, invalid half-degree temperatures or an elapsed booking. Active sessions use their existing Extend/End controls.

Only a cancellation explicitly recorded while the occurrence was in the future is restorable. Its original start must still be in the future and match the current occurrence. Legacy cancellations without that provenance remain cancelled; ended, automatically finished and already-started sessions cannot be restored. Restoring never creates a pulse/boost or changes the ordinary weekly slot. Paused planners do not accept edit or restore requests.

The existing session store saves the new cancellation metadata atomically with the revision and booking state. Older stores load without migration. Back up the HA configuration and local session store before upgrading: once the new restorable metadata is persisted, older manager versions cannot decode that store. Roll back by restoring the pre-upgrade session storage backup with the prior integration (which will discard intervening planner changes). Empty metadata is omitted to preserve the original format where possible.

No changes to thermostat authorization, Spa Client, thermal calibration or existing automations are required. Normal operation remains observation-only.
