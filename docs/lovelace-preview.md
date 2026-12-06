# Bundled planner panel

From dev.17 the integration serves its own frontend assets and registers an administrator-only Hot Tub Manager sidebar panel on setup. Restart after updating the integration; no manual resource registration is needed. The previous Lovelace card can remain on existing dashboards, but a manually copied legacy resource is not automatically updated. Remove that resource only if no dashboard uses it. The built-in panel does not modify existing dashboards or configuration YAML. If an unrelated panel occupies the URL, setup logs a warning and leaves the existing panel intact.

The planner remains observation-only. No device writes are enabled.
