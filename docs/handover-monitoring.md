# Supervised handover and local control-health alert

Use this alongside the current commissioning guide. Neither example commands nor the alert grant write authority.

## Retain a meaningful legacy comparison

If the legacy system has an independent numeric helper containing the final requested temperature, including its grid, boost, free-electricity and schedule decisions, select that helper as the read-only legacy benchmark instead of the schedule-only sensor. It must report Celsius and a valid value between 28 and 40. Low-range standby below 28 is excluded from comparison rather than rounded into a different objective. Changing the source starts a separate comparison history. A benchmark does not authorize the native controller or control the spa.

Keep the old target calculation running only if its final physical thermostat writer is isolated. Review any other direct writers, physical-panel controls, dashboard actions, temperature-change gestures, and scripts before signing off the inventory. A template-only comparison cannot demonstrate heating readiness.

## Alert when neither controller is in charge

From dev.53, the control-health sensor also checks the reviewed writer inventory and publishes a local persistent notification after a sustained two-minute loss-of-control indication or possible writer conflict. A normal grid pause is not a loss of control. It does not monitor an unreviewed inventory, and unverified evidence does not clear a warning. This built-in monitor is best effort and requires the integration and its polling sensor to be functioning. The independent automation below remains useful if the integration itself is unavailable, and can be extended to send a phone notification.

Before suspension of the old writer, configure a Home Assistant notification using the Manager's read-only control-health sensor. The following example is intentionally manual and uses placeholder entity IDs: replace them with the actual old thermostat-writing automation and control-health sensor. For multiple legacy writers adapt the condition to the reviewed inventory. Do not enable this until the entity mapping and notification destination are checked.

```yaml
alias: Spa heating controller attention
description: Notification only; never sends a thermostat command or rearms control
triggers:
  - trigger: template
    id: attention
    value_template: >-
      {{ is_state('automation.legacy_spa_thermostat_writer', 'off')
         and states('sensor.hot_tub_manager_control_health')
             not in ['active', 'grid_paused', 'releasing', 'draining'] }}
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
  - choose:
      - conditions:
          - condition: template
            value_template: >-
              {{ is_state('automation.legacy_spa_thermostat_writer', 'off')
                 and states('sensor.hot_tub_manager_control_health')
                     not in ['active', 'grid_paused', 'releasing', 'draining'] }}
          - condition: template
            value_template: "{{ trigger.id in ['attention', 'check'] }}"
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: spa_controller_attention
              title: Hot tub controller needs attention
              message: >-
                The legacy thermostat writer is disabled and the Manager is
                not reporting active control or an expected transition.
                Check the actual thermostat and command journal before
                resuming or restoring the legacy writer.
      - conditions:
          - condition: template
            value_template: >-
              {{ is_state('automation.legacy_spa_thermostat_writer', 'on')
                 or states('sensor.hot_tub_manager_control_health')
                     in ['active', 'grid_paused', 'releasing', 'draining'] }}
        sequence:
          - action: persistent_notification.dismiss
            data:
              notification_id: spa_controller_attention
mode: queued
max: 3
```

This creates or updates one persistent HA notification (not a phone push). Optionally use a locally approved notification service on the attention transition; avoid repeated push notifications from the periodic check. The periodic check covers restart or a missed transition; it may notify during a lengthy supervised handover. A missing Manager health sensor is treated as needing attention if the legacy writer is disabled. The alert is not a proof of physical control; an active controller can still encounter faults. An unavailable legacy writer is not treated as verified enabled or disabled. Check separately that the writer is available.

## Rollback

Cancel automatic acceptance using the Manager's confirmed controller interface. Verify no scheduler or command is in flight and inspect the journal and actual physical setpoint. If there is an unresolved command, investigate before allowing another writer. Only after control is revoked and the current target is understood should the previously reviewed legacy writer be re-enabled. Verify the old target helper, observe physical agreement, and confirm that the old controller responds to its next legitimate request. Never automatically enable a competing thermostat writer merely because the Manager health sensor is unavailable.
