# Experimental thermostat model
A separate pure simulator predicts heater demand with an assumed 0.5 C start
differential and zero stop differential, preserving previous heater state
inside the deadband. These are hypothetical parameters, not measurements of
a specific spa. A one-minute numerical simulation evaluates half-degree
setpoints from 28 to 40 C and ranks candidates by modeled duty error,
then endpoint temperature error. No minimum on/off dwell, sensor lag,
circulation or native protection behavior is assumed. The model is not
wired to shadow setpoints or physical control until validated; the current
observer remains unchanged. Compare against independently verified heater
transitions at unchanged physical setpoints before using it for control.
