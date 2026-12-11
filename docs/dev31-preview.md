# Hot Tub Manager dev.31 preview

## Compare history without replacing calibration

In Home Assistant Developer Tools > Actions, select **Hot Tub Manager: Import thermal history**. Supply the manager entry ID, a 1–14 day window and **Preview only** (dry_run: true). For example:

```yaml
action: hottub_manager.history_import
data:
  entry_id: YOUR_MANAGER_ENTRY_ID
  days: 14
  dry_run: true
```

The response includes the UTC query window, candidate count, both historical replay methods, historical switching diagnostics, and a comparison of the current stored and candidate closed-cover loss coefficient, gross heating rate and qualified episode counts. The difference is candidate minus existing. Missing coefficients have null differences. Warnings identify unavailable candidate coefficients and any coefficient that would be lost on replacement.

Preview does not save, reset the live collector, change settings, refresh the observer or send device commands. Even dry_run: true with replace_existing: true is read-only. Normal observation can continue during the Recorder query; the comparison uses the stored cohort at completion. The existing learning opt-in and source mapping prerequisites remain. Historical data are provisional, and a larger episode count does not establish better predictive accuracy.

## Applying an import

Existing service callers retain the previous defaults (dry_run: false, replace_existing: false). After reviewing the preview and backing up the calibration, an administrator may explicitly set replace_existing: true with dry_run: false to replace it. This recomputes the candidate; the preview is not a frozen transaction. A real import checks for changed bindings, observer replacement and concurrent changes to the stored cohort and refuses a conflicting write. Empty or failed queries leave the existing calibration alone. A failed save does not reset the collector. No automatic replacement is performed. Preview warnings are advisory, not a new replacement authorization.

Install the matching dev.31 component and bundled card from the successful main-branch package. No new configuration is required. Keep existing heating automations enabled; neither preview nor import enables physical commissioning.
