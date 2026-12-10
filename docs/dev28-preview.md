# Hot Tub Manager 0.1.0-dev.28

## Two approaches to missing temperature reports

**Routine:** learn a provisional closed-cover cooling estimate from an observed, circulation-associated numeric packet. The observer must see at least 20 seconds of circulation before anchoring; unchanged numeric packets while idle cannot renew the anchor. Use the fitted loss coefficient and outside temperature observations for up to 150 minutes. Known heater-off state, closed cover, idle jets and clear occupancy readings, matching native Ready status and an unchanged physical setpoint are required. A gap, condition change, unsupported source or unexpected numeric change invalidates the estimate. The margin is an engineering allowance, not a validated confidence interval.

The dashboard shows reported water and estimated water separately, along with anchor age, source and provisional range. When the reported water is missing, a separate forecast may use the lower allowance to estimate heating time and cost. It is not used in learning, readiness certification, shadow-control commitments or target programs. Comparisons with the next eligible circulating reading are kept in a separate volatile diagnostic cohort. No existing history is replaced.

**When accuracy is important:** prefer the next natural circulation cycle or an already-needed, independently authorized setpoint change. The owner reports that changing temperature generally wakes circulation on this spa. This is a hardware hypothesis to verify, not an assumed protocol guarantee. A future dedicated verification request should be infrequent, triggered by meaningful uncertainty near a heating decision, and only after control commissioning. Its actuator would require the same exclusive ownership, explicit authorization, fresh physical state, durable intent, bounded wait and verified readback as other commands; confirm that circulation really began and a plausible settled numeric reading returned. Do not blindly retry, pulse or restore a target after an uncertain command. This preview performs no deliberate changes and does not implement an autonomous refresh action.

## Installation

Install Hot Tub Manager dev.28 from the verified main-branch package. Spa Client 3.6.1.dev2 provides the additional physical circulation bit; older dev1 remains compatible if a circulation entity is explicitly mapped, with the estimate labelled as mapped rather than packet circulation. No history replacement, automatic arming or live device configuration change is required. Normal legacy heating and native filtration remain in charge.

## Validation

Pure estimator and isolated coordinator/card tests cover anchor aging, cooling, missing reports, reset conditions, comparison, source distinctions, display forecasts, and separation from physical control. Actual circulation cadence, mixing, measurement quality and prediction accuracy still need live validation before using estimates to authorize physical heating.
