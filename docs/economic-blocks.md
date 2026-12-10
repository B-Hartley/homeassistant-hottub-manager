# Stable shadow heating objectives

The economic observer commits to a temperature objective for an eligible tariff or booking phase. The optimizer still divides its forecast into short intervals, but an active objective does not expire at every forecast row. It is observation-only: no spa transport or Home Assistant control service is called.

## Target and lifetime

An ordinary preheat objective uses the full booked session target from the moment heating is due. The shadow does not ramp that target through smaller intermediate temperatures. A storage or confirmed Power Down preparation objective can use an eligible higher target, subject to its modeled limits. The spa's native thermostat would own the actual heater cycling if control is later commissioned.

A phase ends at the relevant booking, price, heating-permission or Power Down boundary. Its identity includes the booking, booked target, boundary, tariff, forecast method and event details. Once begun, a matching objective is retained until that boundary, including when the water reaches its target or a fresh forecast has zero duty. This supports a stable thermostat target instead of repeatedly switching it on and off to imitate fractional heater minutes.

Closed-cover and explicit unoccupied evidence, both mapped jet pumps off, suitable physical readback and clear grid evidence remain prerequisites. Losing eligibility, changing a relevant booking or tariff, or an observation gap above 90 seconds discards the commitment. A pending start may advance if a fresh forecast calls for earlier heating, but cannot be postponed within its matching phase. An earlier forecast may revise the associated storage or preparation objective before starting; a started objective remains fixed. Reaching a target is not itself an instruction to discard a started objective.

## Forecast accuracy and limits

The ideal-duty search includes exact checkpoint duty as well as quarter-interval candidates. This reduces discrete rounding errors at required temperatures. When the whole forecast has one price and thermal model, an analytic latest-heating candidate is also compared with the search result.

Since dev.24, a feasible mixed-price plan is refined separately within each eligible constant-price period. The refinement keeps the chosen temperature at every price, permission, ambient/loss and required-checkpoint boundary, including stored heat selected for a later expensive or blocked period. It moves heat later only if replaying every original interval satisfies endpoint and continuous comfort bounds and does not increase modeled cost or heating time. An occupied interval that needs earlier heat to avoid cooling below its comfort limit retains that heat.

The regression covers a full evening session and a next-morning session with overnight cheap pricing. This catches the earlier defect where a small initial interval could attract an unnecessary morning heat pulse. The whole-horizon flat-rate candidate alone could not correct that mixed-price case.

The thermostat optimizer is unchanged by the ideal-duty refinement. Both modes remain advisory, and the bounded search is not a proof of global optimality. Stable shadow targets, modeled heater duty, measured switching and eventual actuator behavior still need to agree during commissioning. Existing heating automations remain responsible for the physical tub.
