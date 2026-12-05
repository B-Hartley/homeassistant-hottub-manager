# Lovelace card preview
Copy www/hottub-manager-card.js from this repository into the Home Assistant config/www folder. Register /local/hottub-manager-card.js as a JavaScript module resource. Add a manual card:

```yaml
type: custom:hottub-manager-card
entry_id: YOUR_HOT_TUB_MANAGER_CONFIG_ENTRY_ID
```

The administrator-only card retrieves the planner snapshot through HA's service-response websocket API and submits revision-checked planning commands. It presents the seven-day schedule, disabled/cancelled slots, date overrides, recurring-week editing, one-off bookings and observer telemetry. Booking drafts survive background refresh, and current-session actions are enabled only when the server snapshot supplies an active session.

Ready By still uses browser-local time and sends an explicit UTC instant; the plan displays the configured HA timezone. This inconsistency is a first-release UI issue, not the intended final behavior. Direct visible slot checkboxes, complete one-off/undo flows, a simpler main status and actual browser/mobile testing also remain outstanding. The Node card tests cover input/service behavior with a small DOM harness, not visual layout.

The card does not issue climate commands. It is manually installed for this preview. See [current status](development-status.md) and the [UI review](design-review-2026-12-05.md) before interpreting planning actions as physical heater controls.
