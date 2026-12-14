# Supervised handover and local control-health alert

Use this alongside the current commissioning guide. Neither example commands nor the alert grant write authority.

## Retain a meaningful legacy comparison

If the legacy system has an independent numeric helper containing the final requested temperature, including its grid, boost, free-electricity and schedule decisions, select that helper as the read-only legacy benchmark instead of the schedule-only sensor. It must report Celsius and a valid value between 28 and 40. Low-range standby below 28 is excluded from comparison rather than rounded into a different objective. Changing the source starts a separate comparison history. A benchmark does not authorize the native controller or control the spa.

Keep the old target calculation running only if its final physical thermostat writer is isolated. Review any other direct writers, physical-panel controls, dashboard actions, temperature-change gestures, and scripts before signing off the inventory. A template-only comparison cannot demonstrate heating readiness.

## Isolate legacy temperature-change gestures and side effects

Some legacy systems interpret a changed climate setpoint as a manual "use now" or "finished" gesture. Native scheduling also changes the setpoint, so these automations may mistake a native transition for a human action. They can also alter the supposedly independent legacy comparison or flash lights during a supervised test.

Review every climate-triggered automation, not just the direct setpoint writer. For a legacy-only gesture automation, add a condition that its legacy thermostat writer is enabled. For example, using a placeholder entity ID:

```yaml
conditions:
  - condition: state
    entity_id: automation.legacy_spa_thermostat_writer
    state: "on"
```

Append this to existing conditions, rather than replacing them. A legacy rollover with separate time/bedtime triggers can retain those independent triggers for the read-only benchmark, but guard its climate-triggered branch and suppress any unwanted lighting actions during Manager ownership. A helper calculation can remain enabled as long as its physical writer and indirect physical actions are isolated. Test both legacy mode and the supervised handover; do not silently change live automations or rely on this condition as an actuator lock.

The comparison is a counterfactual only to the extent that its schedule inputs remain independent and comparable. Use native session controls once Manager owns the thermostat. Restore the legacy schedule/boost inputs and gesture behaviour intentionally if rolling back.

## Alert when neither controller is in charge

From dev.53, the control-health sensor also checks the reviewed writer inventory and publishes a local persistent notification after a sustained two-minute loss-of-control indication or possible writer conflict. A reviewed inventory with mixed, unavailable or unverified legacy writer states while Manager is inactive also raises a distinct uncertain-ownership warning; this does not assert that both controllers are off. A normal grid pause is not a loss of control. It does not monitor an unreviewed inventory, and unverified evidence does not clear a warning. This built-in monitor is best effort and requires the integration and its polling sensor to be functioning. The independent automation below remains useful if the integration itself is unavailable, and can be extended to send a phone notification.

Before suspension of the old writer, configure a Home Assistant notification using the Manager's read-only control-health sensor. The following example is intentionally manual and uses placeholder entity IDs: replace them with the actual old thermostat-writing automation and control-health sensor. For multiple legacy writers adapt the condition to the reviewed inventory. Do not enable this until the entity mapping and notification destination are checked.

```yaml
alias: Spa heating controller attention
description: Notification only; never sends a thermostat command or rearms control
triggers:
  - trigger: template
    id: attention
    value_template: >-
      {% set health = states('sensor.hot_tub_manager_control_health') %}
      {% set active = health in ['active', 'grid_paused', 'releasing'] %}
      {% set writer = states('automation.legacy_spa_thermostat_writer') %}
      {% set idle = writer == 'off' and
         state_attr('automation.legacy_spa_thermostat_writer', 'current') == 0 %}
      {{ (active and not idle) or (not active and writer != 'on') }}
    for:
      minutes: 2
  - trigger: time_pattern
    id: check
    minutes: "/5"
  - trigger: state
    id: changed
    entity_id:
      - automation.legacy_spa_thermostat_writer
      - sensor.hot_tub_manager_control_health
actions:
  - variables:
      health: "{{ states('sensor.hot_tub_manager_control_health') }}"
      active: "{{ health in ['active', 'grid_paused', 'releasing'] }}"
      writer: "{{ states('automation.legacy_spa_thermostat_writer') }}"
      idle: >-
        {{ writer == 'off' and
           state_attr('automation.legacy_spa_thermostat_writer', 'current') == 0 }}
  - choose:
      - conditions:
          - condition: template
            value_template: >-
              {{ (active and not idle) or (not active and writer != 'on') }}
          - condition: template
            value_template: "{{ trigger.id in ['attention', 'check'] }}"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: spa_controller_attention
              title: Hot tub controller needs attention
              message: >-
                {% if active %}
                  Manager reports active control but the legacy writer
                  is not confirmed disabled and idle.
                {% elif idle %}
                  The legacy writer is disabled and the Manager is not
                  reporting active control.
                {% else %}
                  The Manager is not reporting active control and the
                  legacy writer state is unverified.
                {% endif %}
                Check the physical thermostat and command journal before
                changing either controller.
      - conditions:
          - condition: template
            value_template: >-
              {{ (active and idle) or (not active and writer == 'on') }}
        sequence:
          - action: persistent_notification.dismiss
            data:
              notification_id: spa_controller_attention
mode: queued
max: 3
```

This creates or updates one persistent HA notification (not a phone push). Optionally use a locally approved notification service on the attention transition; avoid repeated push notifications from the periodic check. The periodic check covers restart or a missed transition and may notify sooner than the two-minute template trigger, including during a lengthy supervised handover. The example also warns on potential writer conflict and unverified legacy ownership, including if the Manager sensor is unavailable. Prolonged draining is not treated as active control. The alert is not proof of physical control. An unavailable legacy writer is not treated as verified enabled or disabled. This example assumes one reviewed direct writer; adapt it for a larger inventory and test with your actual entity IDs before relying on it.

## Rollback

Cancel automatic acceptance using the Manager's confirmed controller interface. Verify no scheduler or command is in flight and inspect the journal and actual physical setpoint. If there is an unresolved command, investigate before allowing another writer. Only after control is revoked and the current target is understood should the previously reviewed legacy writer be re-enabled. Verify the old target helper, observe physical agreement, and confirm that the old controller responds to its next legitimate request. Never automatically enable a competing thermostat writer merely because the Manager health sensor is unavailable.

## Dashboard and everyday controls after takeover

Use the Manager card's Use now, Ready by, Extend, End, Skip and Pause/Resume controls for planning. Native control uses the booked temperature and does not implement the temporary Boost override; selecting a desired temperature when creating a booking is the supported alternative. Use now starts the booking immediately, not when the water is measured ready. A short booking can therefore end before a cold spa is warm. The old thermostat widget and legacy schedule controls are no longer independent ways to adjust the Manager's plan. Preserve them as clearly labelled read-only references, or remove their write affordances during migration.

For a heater indicator, distinguish climate mode from actual heating: Ready/heat mode can be enabled while the heater is idle. If the climate integration exposes a reliable HVAC action, a button-card template can check `states['climate.example']?.attributes?.hvac_action === 'heating'` rather than `state === 'heat'`. Replace the placeholder and verify the action against the physical heater. Missing or unknown action is not proof of heating; do not substitute the mode. Keep independent circulation and jet indicators separate.

Telegram planner acknowledgements and status reports are not physical command receipts. The Manager's controller status and current physical packet must be checked separately. Native planned heating start is distinct from the estimated time the water might reach the booked temperature.
