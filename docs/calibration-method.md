# Calibration and cost-comparison method

This document describes a proposed method. It contains **no measurements, fitted coefficients, tariffs or historical findings from a particular installation**. Calibration data and resulting parameter records belong in local runtime storage, not the public repository.

## 1. Explainable thermal model

Start with a simple model:

$$
\frac{dT}{dt}=h u-k_c(T-A)
$$

Here $T$ is water temperature, $A$ outside air temperature, $u$ observed heater duty, $h$ gross effective warming contribution in degrees per hour, and $k_c$ the heat-loss coefficient for the applicable cover state. A colder environment increases loss and reduces net warming without assuming that the electrical heater changes its rating.

For a constant-input interval of duration $\Delta t$ hours:

$$
T_{next}=A+\frac{hu}{k_c}+
\left(T-A-\frac{hu}{k_c}\right)e^{-k_c\Delta t}.
$$

Use the limit $T_{next}=T+hu\Delta t$ near zero loss. Validate finite inputs and plausible bounds. Integrate variable outside forecasts over short intervals with exact boundaries at sessions, tariff changes and events.

A locally imported **net** warming estimate is not the gross parameter $h$. Use that estimate directly during startup; subtracting loss from it again would double-count cooling. Convert to a gross estimate only when credible loss and reference conditions are known.

With heating off and constant ambient temperature, a proposed cutoff target for a later session is:

$$
T_{cutoff}=A+(T_{use}-A)e^{k_c\Delta t}.
$$

This is a candidate, not an exemption from the temperature ceiling. If the required value exceeds the supported maximum or 40°C, plan a top-up or disclose a shortfall. Likewise, reject storage that would leave the water too hot for a nearer, lower-target session.

## 2. Learning from ordinary operation

Record timestamped water/outside temperature, actual heater activity, requested target, range, cover state, availability and optional power/occupancy. A high thermostat target is not evidence that the heater ran. Verify the installed Spa Client heating-state semantics or use a suitable independent measurement.

Use stable closed-cover heater-off episodes to fit cooling, then appropriate heating episodes or a joint bounded estimator for heater gain. Separate open/half-open/occupied models only when sufficient reliable evidence exists. Otherwise label these periods separately and use wider prediction uncertainty. Cover classifications are sensor reports, not guaranteed facts.

Reject or flag refilling, sudden implausible jumps, unavailable sensors, uncertain heater duty, reconnects and unmodeled pump/mixing behavior. Check export coverage and truncation before fitting. Align statistics by the interval they represent; do not treat a five-minute average as an instantaneous observation.

Temperature quantization produces flat runs and jumps. Aggregate enough to capture meaningful changes instead of fitting each minute's derivative. Preserve explicit unavailable values. If fitting across a data gap using independently observed conditions, state that assumption; do not describe the gap as continuous water-temperature evidence. Compare with stricter gap-exclusion results.

Fit non-negative bounded coefficients using robust residuals. Store sample counts, valid conditions, model version, fit errors and confidence. Independent initial-temperature offsets may accommodate quantized observations but must not disguise poor fit. Apply gradual updates so one abnormal episode cannot rewrite the heating plan.

## 3. Validation and uncertainty

Separate in-sample fit from prediction. Hold out entire episodes or days, and refit every parameter that the validation claim covers. A test retaining a loss coefficient fitted from all data is conditional validation, not a fully independent test of the complete learning pipeline.

Use the first available held-out temperature without fitting its offset to later test observations. Prefer prospective time-ordered checks for operational readiness. Retrospective calculations using actual future air temperature do not test weather-forecast error.

Compare the ambient-dependent model with a simpler constant-cooling-rate baseline. A short run with a small residual improvement does not prove seasonal generalization. Report temperature and readiness-time errors at useful horizons, not just selected threshold endpoints. Quantization, missing readings and limited weather coverage set practical precision limits.

Prediction bands should include parameter, residual, starting-temperature and forecast uncertainty. Check slow-heating/fast-cooling extremes for under-temperature and opposite extremes for overheating. If both bounds cannot be satisfied, expose the uncertainty. Learn during normal use; do not schedule extra physical experiments merely to obtain training data.

## 4. Comparing 38°C, 39°C and 40°C overnight

Simulate every candidate from the **same initial water state**, through the same sessions, forecast, event blocks and comparison horizon. Include 38°C, 39°C and 40°C where supported, relevant intermediate steps and no extra overnight heat.

For each plan calculate warming and holding electricity, coast losses that determine later demand, and subsequent top-ups at their actual rates. Coast heat loss is not a separate electrical charge; it changes later required heating. Optimize heating timing so equal-price cheap runs finish as late as feasible.

With suitable power data, a simplified electrical model is:

$$
E=\int\left[P_{idle}+u(P_{on}-P_{idle})\right]dt.
$$

Account separately for variable filtration or other loads where they matter. Using whole-tub running power only during heating and omitting consumption at other times is a **warm-up estimate**, not a complete day/session bill. Do not label that number heater-only metering or measured savings.

Then calculate:

$$
C=\sum_i p_i E_i.
$$

Normalize currency and energy units, use coherent import rates, and disclose missing intervals. Event credits and eligibility remain separate from tariff charges. Optional solar/battery costing requires explicit marginal opportunity costs and constraints.

Hotter water loses heat faster, but additional cheap heat can still be worthwhile. Under the shared linear model, an extra cutoff temperature increment retains the fraction:

$$
R=e^{-\int k_c(t)dt}.
$$

Additional storage saves money when its extra cheap-period charge is less than the later charge avoided. With equal efficiency and negligible extra warm-up/holding losses, a screening condition is:

$$
\frac{p_{cheap}}{p_{later}}<R.
$$

The full simulation, not that approximation alone, chooses the plan. A wide price gap can favor 40°C despite higher total kWh; poor retention, a nearby lower-temperature booking or later cheap supply can favor less storage.

Until cooling is credible, show ranking as unavailable or provisional. Keep ordinary automatic storage bounded by the next eligible session's target and use measured-temperature top-up checks. A modeled candidate comparison is a forecast under stated assumptions, not an A/B measurement of actual overnight choices.

## Cold recovery and water changes

Mark a water change before draining and finish it only after filling and priming. The manager persists the maintenance interval, pauses automatic commands, and excludes the interval from live and historical calibration, validation and usage tracking. Finishing is a user assertion, not automatic proof of safe operation.

Physical packet temperatures between 5 and 42°C can be displayed, including cold water; these observation limits do not expand thermostat command limits. Below 28°C, five minutes of continuous circulation with jets off, a fresh physical report, a closed lid, known absence of people, outside temperature and actual heater-on evidence are required for learning. Recovery episodes must last at least 45 minutes with at least 1.5°C rise. Episodes within 24 hours after a marked water change and below 28°C are labelled refill; other cold episodes are labelled cold recovery. Neither cohort changes the ordinary thermal fit. The recovery summary combines qualified cohorts without erasing their labels in storage. Historical cold samples without circulation evidence are excluded.

When estimating readiness, the planning gain is 85% of the ordinary gross gain, capped at the qualified recovery estimate when available. This is an initial conservative allowance rather than a fitted confidence interval. Native scheduling also uses measured cold-water readings and does not exceed its existing twelve-hour preheat limit. A configured W/kW sensor can supply recent measured whole-spa electrical power; episode averages require complete evidence and do not isolate the heater from pumps.
