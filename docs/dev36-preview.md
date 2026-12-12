# Hot Tub Manager dev.36: independent planning status and service authorization

An empty or expired booking list now produces a standby advisory independently of water measurement, calibration and tariff availability. It still requires the existing physical and grid checks to form a shadow suggestion; no new physical program eligibility or actuator authorization has been added. A missing water field continues to block the physical program.

With an upcoming session, a potentially held numeric water report is specifically identified as water measurement uncertainty instead of a generic economic plan failure. Temperature uncertainty no longer replaces the display of a blocked grid, native maintenance mode, paused planner, empty schedule, or unavailable rate source. A valid lower cooling estimate remains advisory only.

All six manager service handlers now share the existing active-administrator check, including planning snapshots, schedule edits and session commands. Inactive administrators and unauthenticated/system contexts are rejected before entry lookup. The planner continues to be read-only regarding physical equipment.

Install the matching bundled component and card if updating. No changes to stored calibration, schedule, source configuration, Spa Client or legacy automations are required. The separate Frigate overlay preparation tool is repository-local, not included in the manager ZIP, and does not modify the camera server.
