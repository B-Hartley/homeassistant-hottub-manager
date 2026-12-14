# Hot Tub Manager dev.52 — booking-start temperature assessment

Includes dev.51 local physical commissioning and evening-only tariff comparison, and the now packaged explicit local standby reacceptance from PR #72.

## Compare actual booking outcomes

A new read-only assessment records the latest qualified physical water report near a booking start. It selects the closest qualified pre-start report observed within five minutes, or the first qualified report up to five minutes afterwards if none was available before. The signed time offset, booked temperature, reported water, and non-negative temperature shortfall are separate fields. A later sample does not establish that the water was ready on time. A circulation-qualified packet is still a measurement opportunity, not a firmware probe timestamp.

If no qualified report is obtained within the window while the booking is observed, the assessment is unverified. Retained idle reports, cooling predictions, HA entity-only values and thermostat setpoints are not used as water measurements. The latest assessment is held in memory and exposed via read-only HA sensors; standard Recorder history can preserve observations if enabled. An integration restart clears the in-memory assessment. No retrospective claims about an unobserved session or attribution of the result to either controller. No heating or learning decisions consume these fields.

## Local restart resume

After initial commissioned acceptance and an acknowledged 28°C standby, the same administrator may use the explicit confirmed resume_local command while physically beside the closed, empty tub. Missing ordinary camera timestamps alone can be corroborated by local observation under the existing local evidence restrictions. The stored configuration/source/administrator receipt, current physical standby, clear journal, grid and competing-writer checks remain required. Never resume automatically on restart, attest remotely, adopt elevated targets, or replay saved commands.

Follow [dev.51 commissioning](dev51-preview.md) for first physical acceptance and rollback. Keep the original thermostat writer active until the supervised commissioning window. Install matching Python and dashboard versions. This preview has not been commissioned on physical equipment.

## Follow-up development: earlier qualified context

The passive sampler can contribute qualified packet reports for the currently pending booking. Keep the latest qualified earlier observation up to 90 minutes before its start, separately from the five-minute readiness window. A report more than five minutes earlier is contextual only: it does not populate the assessed water or temperature-shortfall fields. This does not retrospectively assess earlier bookings, change heating commands, or turn estimated or held water into a measurement.
