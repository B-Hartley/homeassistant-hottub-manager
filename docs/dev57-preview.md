# Hot Tub Manager dev.57 — clearer commissioned-control feedback

Includes dev.56 cooling-anchor diagnostics, short-booking audit and the uncertain-ownership warning from PR #83.

## Everyday control

The native controller uses the booked temperature and does not implement a temporary Boost override. The card now disables that action in native mode; the corresponding service rejects it before changing planner state. Use normal booking and session actions instead. Optimized advisory planning retains its previous behaviour. No new heating objective or write permission has been added.

Native planned heat start is visible in the main card, separately from estimated readiness. The card distinguishes a planned grid pause, release, draining and recovery-required status. Telegram responses no longer claim the legacy controller remains in charge after a planner mutation and mark potentially retained water readings. Planner responses are not receipts for physical commands.

## Handover

The [handover guide](handover-monitoring.md) explains isolation of legacy thermostat-change gestures, independent notification examples and correct heater indicators. Keep the old calculation as a comparison only if its physical writer and indirect side effects are isolated.

Follow the [local commissioning procedure](dev51-preview.md). Keep the existing writer active until the supervised test window. Do not use the diagnostic status as a permit, and verify the journal and physical target before restoring the legacy writer. Install matching integration and card versions. Physical takeover and the optional measurement experiment are not yet validated.
