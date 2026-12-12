# Hot Tub Manager dev.33 preview

The spa's native circulation can stop between water-temperature reports. A prospective validation window now bridges those periods using only observed physical heater-off, stable Ready/setpoint, closed cover, known clear occupancy and jets, ambient temperature, and fresh packet continuity. A qualified numeric flow-associated temperature is required at both ends. The model is frozen before the outcome and integrated with actual ambient observations, for a minimum 30 minutes and a maximum 150 minutes.

Unmeasured water does not start or finish a window. No estimated water is inserted into the observation or the thermal learner. Loss of continuity, changed conditions, abrupt measured changes, and stale or invalid packets break the window. Repeated packets do not advance it. A completed window contributes one residual to the existing non-overlapping packet validation cohort; a bounded marker identifies residuals spanning unmeasured water. Prior validation history is retained. This is sampled condition evidence, not proof that nothing changed between observations.

The dashboard shows how many current cooling validation windows span unmeasured water. Existing readiness thresholds are unchanged. The new validation is not commissioning authorization. Heating validation continues to require actual numeric readings. No changes to Spa Client, calibration, native modes or live heating controls are required.

Install the matching dev.33 component and bundled card from the successful main-branch package. Continue existing heating automations until supervised acceptance and cutover.
