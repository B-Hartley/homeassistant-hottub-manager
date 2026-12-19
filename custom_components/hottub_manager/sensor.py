"""Read-only temperature and planning sensors."""

import asyncio
import logging
from time import monotonic

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .control_health import control_health
from .entity import HotTubEntity
from .handover_monitor import MESSAGES, HandoverMonitor
from .writer_inventory import writer_report

# Coordinator updates are serialized, and health has its own read-only poll.
PARALLEL_UPDATES = 0
_LOGGER = logging.getLogger(__name__)

SENSORS = (
    ("validation_status", "Thermal validation status", None),
    ("validation_cooling_count", "Thermal cooling validation windows", None),
    ("validation_heating_count", "Thermal heating validation windows", None),
    ("validation_cooling_mae", "Thermal cooling mean absolute error", None),
    ("validation_heating_mae", "Thermal heating mean absolute error", None),
    ("validation_cooling_bias", "Thermal cooling prediction bias", None),
    ("validation_heating_bias", "Thermal heating prediction bias", None),
    ("hysteresis_status", "Thermostat learning status", None),
    ("hysteresis_start_count", "Qualified thermostat starts", None),
    ("hysteresis_stop_count", "Qualified thermostat stops", None),
    ("hysteresis_start_offset", "Observed heater start offset", None),
    ("hysteresis_stop_offset", "Observed heater stop offset", None),
    ("integration_version", "Version", None),
    ("water", "Water temperature", "temperature"),
    ("estimated_water", "Predicted water temperature", "temperature"),
    ("upcoming_start", "Upcoming session start", "timestamp"),
    ("requested", "Requested temperature", "temperature"),
    ("outside", "Outside temperature", "temperature"),
    ("next_target", "Next session target", "temperature"),
    ("next_session", "Next session", "timestamp"),
    ("estimated_heat_start", "Estimated heat start", "timestamp"),
    ("estimated_ready", "Estimated ready time", "timestamp"),
    ("reason", "Planning reason", None),
    ("activity", "Observed activity", None),
    ("usage_profile", "Observed usage profile", None),
    ("lid", "Observed lid", None),
    ("raw_lid", "Raw lid classification", None),
    ("usage_confidence", "Usage confidence", None),
    ("usage_support", "Usage supporting signals", None),
    ("usage_inferred_count", "Inferred usage count", None),
    ("loss", "Learned closed cover loss coefficient", None),
    ("gain", "Learned gross heating rate", None),
    ("planning_gain", "Conservative planning gross heating rate", None),
    ("recovery_gain", "Cold recovery gross heating rate", None),
    ("recovery_heating_count", "Qualified cold recovery episodes", None),
    ("recovery_power_kw", "Cold recovery measured power kW", None),
    ("heating_power_kw", "Ordinary heating measured power kW", None),
    ("measured_power_kw", "Measured whole spa power kW", None),
    ("water_change_status", "Water change status", None),
    ("stored_calibration_count", "Stored calibration episodes", None),
    ("calibration_profile", "Calibration profile", None),
    ("forecast_blocking_reason", "Forecast blocking reason", None),
    ("cooling_count", "Qualified cooling episodes", None),
    ("heating_count", "Qualified heating episodes", None),
    ("tariff_status", "Tariff forecast status", None),
    ("forecast_cost", "Estimated heating cost", None),
    ("forecast_heat_start", "Tariff forecast heat start", "timestamp"),
    ("scheduled_pulse_shadow", "Scheduled pulse shadow", None),
    ("gesture_observation", "Manual gesture observation", None),
    ("commissioning_status", "Commissioning readiness", None),
    ("commissioning_blockers", "Commissioning blockers", None),
    ("shadow_audit_minutes", "Shadow audit observed minutes", None),
    ("shadow_match_minutes", "Shadow audit matching minutes", None),
    ("shadow_change_minutes", "Shadow audit differing minutes", None),
    ("shadow_withheld_minutes", "Shadow audit withheld minutes", None),
    ("shadow_mean_difference", "Shadow audit mean setpoint difference", None),
    ("shadow_max_difference", "Shadow audit maximum setpoint difference", None),
    ("shadow_top_reason", "Shadow audit main reason", None),
    ("session_readiness_status", "Last booking temperature assessment", None),
    ("session_readiness_start", "Last assessed booking start", "timestamp"),
    ("session_readiness_sample_at", "Last booking qualified sample time", "timestamp"),
    ("session_readiness_target", "Last booking requested temperature", "temperature"),
    ("session_readiness_water", "Last booking qualified water temperature", "temperature"),
    ("session_readiness_shortfall", "Last booking measured temperature shortfall", "temperature"),
    ("session_readiness_offset_seconds", "Last booking sample offset seconds", None),
    ("session_readiness_prior_water", "Last booking earlier qualified water report", "temperature"),
    ("session_readiness_prior_at", "Last booking earlier qualified report time", "timestamp"),
    ("session_readiness_prior_offset_seconds", "Last booking earlier sample offset seconds", None),
    ("measurement_preheat_status", "Preheat measurement opportunity", None),
    ("measurement_preheat_at", "Preheat measurement preview starts", "timestamp"),
    ("measurement_booking_status", "Booking measurement opportunity", None),
    ("measurement_booking_at", "Booking measurement preview starts", "timestamp"),
    ("measurement_observation_status", "Last measurement experiment outcome", None),
    ("measurement_observation_at", "Last measurement experiment observation time", "timestamp"),
    (
        "measurement_observation_target",
        "Last measurement experiment unchanged target",
        "temperature",
    ),
    (
        "measurement_observation_flow_seconds",
        "Last measurement experiment first circulation seconds",
        None,
    ),
    (
        "measurement_observation_flow_span_seconds",
        "Last measurement experiment observed circulation span",
        None,
    ),
    ("measurement_observation_water", "Last measurement experiment qualified water", "temperature"),
    (
        "measurement_observation_sample_seconds",
        "Last measurement experiment qualified report seconds",
        None,
    ),
    ("native_schedule_target", "Native schedule target", "temperature"),
    ("native_schedule_reason", "Native schedule reason", None),
    ("native_program_status", "Native control program status", None),
    ("control_strategy", "Selected control strategy", None),
    ("native_schedule_start", "Native scheduled heating start", "timestamp"),
    ("native_overnight_finish", "Native overnight completion aim", "timestamp"),
    ("native_schedule_basis", "Native heating timing basis", None),
    ("evening_comparison_status", "Evening heating comparison status", None),
    ("evening_cutoff", "Advisory evening overnight cutoff", "temperature"),
    ("evening_saving", "Advisory evening heating saving", None),
    ("legacy_target", "Legacy calculated target", "temperature"),
    ("native_legacy_difference", "Native minus legacy target", "temperature"),
    ("native_legacy_compared_minutes", "Native legacy compared minutes", None),
    ("native_legacy_mean_difference", "Native legacy mean absolute difference", "temperature"),
    ("shadow_target", "Shadow setpoint", "temperature"),
    ("shadow_reason", "Shadow decision reason", None),
    ("shadow_comparison", "Shadow setpoint comparison", None),
    ("policy_target", "Advisory policy target", "temperature"),
    ("policy_reason", "Advisory policy reason", None),
    ("cheap_rate", "Resolved overnight rate", None),
    ("standard_rate", "Resolved standard rate", None),
    ("power_down", "Power Down input", None),
    ("outage", "Outage input", None),
    ("session_revision", "Session revision", None),
    ("session_status", "Session status", None),
    ("usage_advice", "Usage recommendation", None),
    ("observed_minutes", "Observed session minutes", None),
    ("lid_warning", "Lid warning", None),
    ("event_feed_status", "Electricity event feed status", None),
    ("confirmed_event_count", "Confirmed electricity events", None),
    ("spa_status", "Physical spa communication", None),
    ("spa_packet_age", "Physical spa packet age", None),
    ("spa_physical_target", "Physical spa setpoint", "temperature"),
    ("spa_target_agreement", "Physical setpoint agreement", None),
    ("spa_water_sampling", "Spa water sampling status", None),
    ("spa_last_flow_sample_age", "Spa flow sample age", None),
    ("spa_passive_polls", "Spa passive packet polls", None),
    ("cooling_estimate_status", "Spa cooling estimate status", None),
    ("cooling_last_reset_reason", "Spa cooling last continuity reset", None),
    ("cooling_last_anchor_loss_reason", "Spa cooling last anchor loss reason", None),
    ("cooling_anchor_loss_count", "Spa cooling anchor losses", None),
    ("switch_candidate_start_count", "Natural switching start candidates", None),
    ("switch_candidate_stop_count", "Natural switching stop candidates", None),
    ("mode", "Mode", None),
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the observation and control health sensors."""
    async_add_entities(ObservationSensor(entry, *description) for description in SENSORS)
    async_add_entities([ControlHealthSensor(entry)], True)


class ObservationSensor(CoordinatorEntity, HotTubEntity, SensorEntity):
    """Expose a single field of the latest observation."""

    def __init__(self, entry, key, label, kind):
        super().__init__(entry.runtime_data)
        self._set_identity(entry, key, label)
        self.key = key
        if kind == "temperature":
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            if key in ("water", "outside"):
                self._attr_state_class = SensorStateClass.MEASUREMENT
        elif kind == "timestamp":
            self._attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self):
        return self.coordinator.data.get(self.key)


class ControlHealthSensor(HotTubEntity, SensorEntity):
    """Poll only the owner's read-only status; never initialize an actuator."""

    _attr_should_poll = True

    def __init__(self, entry):
        self.entry = entry
        self._set_identity(entry, "control_health", "Control health")
        self._attr_native_value = None
        self._attr_extra_state_attributes = {"attention_required": True}
        self.handover_monitor = HandoverMonitor()

    async def async_update(self):
        observer = None
        try:
            observer = getattr(self.entry, "runtime_data", None)
            owner = getattr(observer, "controller_owner", None)
            if owner is None or observer.closed:
                raise RuntimeError("Controller unavailable")
            status = await owner.status()
            if getattr(self.entry, "runtime_data", None) is not observer or observer.closed:
                raise RuntimeError("Controller replaced")
            value, attrs = control_health(status)
        except Exception:  # noqa: BLE001 - any polling failure makes health uncertain.
            value, attrs = "unavailable", {"attention_required": True}
        available = value != "unavailable"
        if not available and self.available:
            _LOGGER.warning("Hot Tub Manager control health unavailable for %s", self.entity_id)
        elif available and not self.available:
            _LOGGER.info("Hot Tub Manager control health recovered for %s", self.entity_id)
        self._attr_available = available
        self._attr_native_value = value if available else None
        self._attr_extra_state_attributes = attrs
        # Monitoring must never affect the physical authority or sensor state.
        # A retired observer cannot publish a fresh handover notification.
        if (
            observer is not None
            and not observer.closed
            and getattr(self.entry, "runtime_data", None) is observer
        ):
            try:
                report = writer_report(self.hass.states, self.entry.options)
                action = self.handover_monitor.update(monotonic(), value, report)
                if action is None:
                    return
                notification_id = f"hottub_manager_handover_{self.entry.entry_id}"
                data = {"notification_id": notification_id}
                if action != "clear":
                    data.update(
                        title="Hot Tub Manager handover attention", message=MESSAGES[action]
                    )
                await asyncio.wait_for(
                    self.hass.services.async_call(
                        "persistent_notification",
                        "dismiss" if action == "clear" else "create",
                        data,
                        blocking=True,
                    ),
                    5,
                )
                self.handover_monitor.delivered_action(action)
            except Exception as err:  # noqa: BLE001 - notification failures must not alter health.
                _LOGGER.debug("Handover notification deferred (%s)", type(err).__name__)
