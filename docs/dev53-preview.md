# Hot Tub Manager dev.53 — handover warnings and final legacy target

Includes dev.52 booking-start water assessment and local standby reacceptance.

## Better legacy comparison

A read-only benchmark can use an explicitly selected sensor or input_number helper reporting Celsius in the supported 28–40°C range. A final legacy target helper can reflect the original controller's actual schedule and overrides, not just its schedule curve. Changing the benchmark source starts a separate comparison history. The benchmark never grants control authority.

## Handover warning

The polling control-health sensor checks the explicitly reviewed writer inventory. A continuous two-minute indication that all reviewed thermostat automations are disabled and the Manager is not reporting active control creates a local persistent notification. Active control with a competing writer enabled, running or unverified can also raise a warning. A verified planned Power Down pause is expected. Unknown inventory evidence does not dismiss a warning; a clear subsequent assessment can dismiss it.

Warnings are advisory, local and best effort; they require the integration and polling sensor to be working. They do not constitute a hardware interlock, guaranteed fault detection or a phone push notification. No automatic fallback, rearming or physical thermostat command is triggered. The independent [handover monitoring example](handover-monitoring.md) remains useful if the entire Manager is unavailable.

## Commissioning

Follow the [dev.51 commissioning instructions](dev51-preview.md) and [dev.52 restart procedure](dev52-preview.md). Keep the original thermostat writer operating until the in-person supervised test window. Verify the actual thermostat and journal before resuming or restoring the original controller. Do not run competing controllers simultaneously. The new release is software-tested, not yet physically commissioned.
