# Forecast precision

Each candidate carries its exact modeled temperature rather than repeatedly
flooring it to the bucket edge. All temperature limits and checkpoints are
checked against the actual retained trajectory.

Both searches first retain one lowest-cost trajectory per bucket, preserving
the ordinary observer refresh cost. Thermostat buckets also separate the
heater's on/off state. If that search finds no feasible plan, it runs one
bounded refinement with up to three trajectories per bucket: lowest modeled
cost, coolest and warmest. Keeping only the cheapest path discarded small but
essential early heating, producing a false infeasible result near a deadline.
Keeping only a warmer equal-cost path could also discard the coast-only path
needed to respect an upper comfort limit during free power. The refinement
preserves both kinds of headroom without increasing the bucket count or
relaxing a bound. It is a feasibility recovery, not a new claim that every
successful initial search has found the cheapest possible plan.

This bounded search is still approximate: intermediate paths can be pruned,
so failure to find a plan is not a proof that no possible physical plan
exists, and a returned plan is not a proof of global optimality. Returned
trajectories satisfy the modeled constraints; the thermal model and learned
thermostat response remain estimates. The model assumes constant ambient
within each interval. Ideal-duty heating occurs at the end of the interval;
the thermostat search simulates its explicit target for the whole interval.
No thermostat commands are sent.

## Active-session policy

When a provisional thermostat band is available, active-session intervals use
the same fixed comfort target as the ordinary active shadow policy. They do
not search for a higher setpoint to compensate for the deadband. Power Down
still forces standby. If that fixed target cannot maintain the modeled
comfort band, the forecast reports infeasible maintenance and no modeled
cost; the requested session target and physical policy stay unchanged.

Active comfort limits apply throughout an allowed interval. The ideal-duty
search checks the starting temperature, the minimum after coasting, and the
ending temperature. The thermostat search checks every existing simulation
step of at most one minute. An endpoint recovery cannot hide an earlier dip
or overshoot. This remains subject to the simulator's time resolution and
unmodeled physical switching delays.

Without a provisional thermostat band, ideal-duty forecasts remain estimates
of controlled heater minutes, not a promise that the active thermostat
target will deliver those minutes. Fixed-boundary preheat commitments,
temporary pulses, boosts and other higher-priority intents are not fully
represented in this forecast; matching the ordinary active target does not
complete the eventual single controller program.
