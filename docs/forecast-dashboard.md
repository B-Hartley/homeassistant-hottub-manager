# Forecast dashboard
The card can omit entry_id when exactly one manager is loaded; the administrator-only snapshot service resolves that entry and returns its ID. All mutations still require an explicit resolved ID and the existing revision check. Multiple entries require an explicit ID. Existing card configurations remain supported. The temperature curve, tariff bars and heating shading use the actual optimizer result, bounded to the final relevant session end within 24 hours. They are not actual heater activity or a full-day prediction beyond the final checkpoint. No chart is shown for missing, paused, blocked or infeasible forecasts. Fixed ambient and rounded model estimates remain provisional.

The forecast method distinguishes ideal heater-duty estimates from a
thermostat simulation using a provisional learned band. During ordinary
active use, the thermostat simulation holds the same comfort target as the
shadow policy; infeasible maintenance is reported even while the session
remains active. A session being active is not evidence of measured readiness
or a feasible maintenance forecast. Temporary pulse/boost effects and fixed
preheat commitments remain outside the complete forecast program.
