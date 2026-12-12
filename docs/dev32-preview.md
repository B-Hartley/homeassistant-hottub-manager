# Hot Tub Manager dev.32 preview

## Temperature sampling independently of calibration

The manager now tracks physical circulation and pump status separately from the cooling model. A numeric report during at least 20 seconds of observed flow is a plausible measurement opportunity, not a firmware probe timestamp. A changed numeric report within 60 seconds of the last settled flow observation is also marked as a plausible post-flow report. Unchanged idle, unsettled or unverified-flow readings remain visible as raw values but are excluded from water-dependent learning and heating programs. This protection is independent of weather, the fitted heat-loss coefficient, occupancy/cover mappings and cooling-estimate expiry. Duplicate packets cannot advance the settling interval; stale packets, source discontinuities, mode changes and gaps over 90 seconds break continuity. Older clients with no packet circulation field retain previous behavior, explicitly marked as not reported.

The dashboard reports sampling status and age of the last flow-associated sample. The cooling estimate is still advisory. No temperature value is manufactured, no pump or mode is commanded, and no automatic physical controller is enabled. Evaluate natural circulation and observed sampling in the installed system before commissioning. Do not infer actual flow or water sensor precision from the label alone.

## Connection compatibility

The companion Spa Client 3.7.1.dev3 adds a physical status heartbeat watchdog to the existing reader/reconnect loop; the manager recognizes its status_timeout diagnostic. It does not solve a persistently unreachable gateway. The manager remains compatible with dev2; the companion fork change is separately packaged.

Install the matching component and bundled dashboard from the successful dev.32 main-branch package. No history reset or new configuration is required. Keep existing heating automations enabled.
