# Physical thermal validation cohorts

The pre-packet climate entity treated the heater-waiting flag as heat. Keep all historical calibration episodes and old validation/switching offsets, but do not mix the older entity-derived validation or natural-switching evidence into the new packet-derived cohort.

The validation and hysteresis stores preserve their original root records and add separate packet records. Partial windows reset at a source change or unavailable reading. The current source determines the displayed validation counts and thresholds; the legacy counts remain available for comparison. The packet cohort must independently satisfy the existing thermal-error and natural-switching thresholds before commissioning readiness. A lower count after upgrading is not data deletion or a threshold change. A rollback reads the original legacy root data. No calibration coefficients are manually adjusted.

Automatic session changes also require a fresh matching High-range packet in native Ready, use both physical pump fields (never substitute an off switch for an unknown packet pump), and recognize a fresh native joined Power Down event source as valid clearance when no separate binary sensor is configured. Occupancy and lid still require genuine source timestamps. The five-minute event margin, active-session restriction and extension cap are unchanged.
