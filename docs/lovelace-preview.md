# Lovelace card preview
Copy www/hottub-manager-card.js from this repository into the Home Assistant config/www folder. Register /local/hottub-manager-card.js as a JavaScript module resource. Add a manual card:

```yaml
type: custom:hottub-manager-card
entry_id: YOUR_HOT_TUB_MANAGER_CONFIG_ENTRY_ID
```

The administrator-only card retrieves the planner snapshot through HA's service-response websocket API and submits revision-checked planning commands. It presents the seven-day schedule, disabled/cancelled slots, date overrides, one-off bookings, and immediate or future session controls. Ready By input uses the browser's local timezone and sends an explicit UTC instant; the plan displays the configured HA timezone. The card does not issue climate commands. It is manually installed for this preview; automated resource registration, recurring schedule editing, telemetry summary, integration/browser tests and live installation remain outstanding. Do not interpret the planning buttons as physical heater controls.
