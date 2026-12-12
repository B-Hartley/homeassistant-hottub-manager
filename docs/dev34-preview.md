# Hot Tub Manager dev.34: commissioning preflight

This release remains observation-only. The administrator-only planner snapshot and bundled card now show the reviewed writer inventory, each listed automation/script's enabled/running state and verified active execution count, and a possible single half-degree downward supervised test. The proposed setpoint is derived from fresh matching physical Ready-mode evidence and the same range/step rules used by the supervised test. It is not a permit. Test prerequisites and the opt-in option are shown independently. No command is sent, no writer is suspended, and no review is recorded by the preview.

## Local cutover review

Use the new standard-library script in a local Home Assistant configuration checkout or backup (not a public repository). For example:

```bash
python scripts/audit_writer_references.py /path/to/ha-config --thermostat climate.example_spa --related input_number.example_target --related input_boolean.example_boost
```

Repeat the related option for each legacy target, schedule/boost helper, mode switch and caller under review. The bounded scanner reports file paths, literal entity references, line numbers and possible broad climate-service selectors, not source contents. It skips secrets, component code and non-dashboard storage. Comments, read-only displays and unrelated actions can be reported. It cannot prove the absence of dynamic or external writers; the result deliberately never attests a complete inventory.

Inspect each candidate's actual actions, and trace indirect callers and device/area targets. Distinguish direct thermostat writers, upstream helper writers, manual controls, and mixed household workflows. Preserve unrelated outage actions, charging, messages, lighting and other safety functions; do not disable whole mixed automations merely because they reference the spa. Review external HomeKit/app controls and on-device changes separately. Keep the existing controller operating until a coordinated supervised procedure and rollback plan are ready.

Record the reviewed inventory in integration options only after manual review. The read-only preview cannot authorize commissioning. Disabled automations can still be manually triggered; idle scripts can be started. Real lid/occupancy timestamps and fresh grid/physical evidence remain mandatory. The existing test permit, durable journal, final readback and recovery checks are unchanged.

Install matching component/card from the successful dev.34 build. No configuration migration or Spa Client update is required by these changes.