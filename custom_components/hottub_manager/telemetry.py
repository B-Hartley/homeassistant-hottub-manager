"""Allowlisted, JSON-safe advisory telemetry for the planner card."""
from datetime import datetime,timezone
from math import isfinite
from .connection_health import telemetry_connection_health, unavailable

NUMBERS=("planning_gain","recovery_gain","recovery_heating_count","recovery_power_kw","heating_power_kw","measured_power_kw","cooling_anchor_loss_count","measurement_observation_target","measurement_observation_flow_seconds","measurement_observation_flow_span_seconds","measurement_observation_water","measurement_observation_sample_seconds","session_readiness_prior_water","session_readiness_prior_offset_seconds","session_readiness_target","session_readiness_water","session_readiness_setpoint","session_readiness_offset_seconds","session_readiness_shortfall","evening_no_overnight_cost","evening_no_overnight_kwh","evening_best_cost","evening_best_kwh","evening_saving","evening_cutoff","evening_coast_temperature","evening_overnight_hours","evening_topup_hours","evening_booked_cost","evening_max_cost","native_schedule_rechecks","native_schedule_net_rate","native_schedule_preparation_minutes","native_schedule_target","legacy_target","legacy_rounded_target","native_legacy_difference","native_legacy_compared_minutes","native_legacy_mean_difference","native_legacy_max_difference","spa_passive_polls","switch_candidate_start_count","switch_candidate_stop_count","switch_candidate_start_offset","switch_candidate_stop_offset","switch_candidate_start_lag","switch_candidate_stop_lag","switch_candidate_start_span","switch_candidate_stop_span","validation_cooling_endpoint_count","spa_last_flow_sample_age","estimated_water","estimated_water_low","estimated_water_high","estimated_water_age","cooling_estimate_checks","cooling_estimate_mae","spa_last_reported_water","spa_last_reported_water_age","legacy_validation_heating_count","legacy_validation_cooling_count","legacy_validation_heating_mae","legacy_validation_cooling_mae","legacy_hysteresis_start_count","legacy_hysteresis_stop_count","spa_physical_water","shadow_audit_minutes","shadow_match_minutes","shadow_change_minutes","shadow_withheld_minutes","shadow_mean_difference","shadow_max_difference","validation_cooling_count","validation_heating_count","validation_cooling_mae","validation_heating_mae","validation_cooling_bias","validation_heating_bias","hysteresis_start_count","hysteresis_stop_count","hysteresis_command_start_count","hysteresis_command_stop_count","hysteresis_start_offset","hysteresis_stop_offset","shadow_target","stored_calibration_count","spa_packet_age","spa_physical_target","confirmed_event_count","water","requested","outside","next_target","policy_target","forecast_cost",
         "usage_count","usage_total_minutes","usage_inferred_count","observed_minutes","cheap_rate","standard_rate","loss","gain","cooling_count","heating_count")
TIMES=("measurement_preheat_at","measurement_preheat_deadline","measurement_booking_at","measurement_booking_deadline","measurement_observation_at","session_readiness_prior_at","session_readiness_start","session_readiness_sample_at","evening_booking_start","evening_night_end","native_schedule_start","native_schedule_revised_start","native_overnight_finish","next_session","estimated_heat_start","estimated_ready","forecast_heat_start","observed_at")
BOOLEANS=("measurement_observation_heating_seen","evening_tariff_projected","native_schedule_committed","heating","spa_physical_heating","spa_physical_light1","spa_physical_light2","spa_circulation","spa_water_report_may_be_held","spa_sampling_uncertain")
LABELS=("water_change_status","cooling_last_reset_reason","cooling_last_anchor_loss_reason","measurement_preheat_status","measurement_booking_status","measurement_observation_status","session_readiness_status","evening_comparison_status","evening_comparison_basis","control_strategy","native_program_status","native_schedule_basis","native_schedule_current_basis","native_schedule_rate_basis","native_schedule_reason","native_schedule_comparison","legacy_target_status","native_legacy_comparison","spa_water_sampling","cooling_estimate_status","cooling_estimate_source","forecast_basis","spa_thermal_status","target_program_status","validation_source","hysteresis_source","spa_physical_pump1","spa_physical_pump2","spa_native_mode","spa_thermal_source","scheduled_pulse_shadow","gesture_observation","commissioning_status","commissioning_blockers","shadow_top_reason","validation_status","hysteresis_status","integration_version","expected_card_version","shadow_reason","shadow_comparison","forecast_blocking_reason","calibration_profile","spa_status","spa_target_agreement","event_feed_status","usage_advice","lid_warning","activity","usage_confidence","usage_support","usage_profile","lid","raw_lid","reason","policy_reason","tariff_status","rate_source",
        "power_down","outage","session_status","forecast_method","forecast_maintenance")
def telemetry(data,successful,currency="GBP"):
    data=data or {}
    result={"available":bool(successful),"currency":currency if currency in ("GBP","EUR","USD") else None}
    result["spa_connection"]=telemetry_connection_health(data.get("spa_connection")) if successful else unavailable()
    for k in NUMBERS:
        v=data.get(k)
        result[k]=v if successful and type(v) in (int,float) and isfinite(v) else None
    for k in TIMES:
        v=data.get(k)
        result[k]=v.astimezone(timezone.utc).isoformat() if successful and isinstance(v,datetime) and v.tzinfo is not None and v.utcoffset() is not None else None
    for k in BOOLEANS:
        v=data.get(k)
        result[k]=v if successful and type(v) is bool else None
    for k in LABELS:
        v=data.get(k)
        result[k]=v[:200] if successful and isinstance(v,str) else None
    reasons=data.get("shadow_withheld_reasons")
    result["shadow_withheld_reasons"]={}
    if successful and isinstance(reasons,dict):
        result["shadow_withheld_reasons"]={k:v for k,v in reasons.items() if isinstance(k,str) and 0<len(k)<=200 and type(v) in (int,float) and isfinite(v) and 0<=v<=1440}
    result["forecast_timeline"]=[]
    if successful:
        rows=data.get("forecast_timeline",[])
        if isinstance(rows,list) and len(rows)<=576:
            for row in rows:
                if not isinstance(row,dict): break
                if not all(isinstance(row.get(k),str) for k in ("start","end")): break
                if not all(type(row.get(k)) in (int,float) and isfinite(row[k]) for k in ("temperature","price","heating_minutes")): break
                result["forecast_timeline"].append({k:row.get(k) for k in ("start","end","temperature","price","heating_minutes","allowed","required_end","projected")})
            if len(result["forecast_timeline"])!=len(rows): result["forecast_timeline"]=[]
    return result
