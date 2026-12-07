"""Column names of a twin run as the app and the dashboards (twin/charts) read them, the same as the device logs."""

COLUMNS = {
    "measured_temperature": "temperature_filtered_C", "hot_end_temperature": "hot_end_temperature_C",
    "temperature_setpoint": "target_temperature_C", "heater_pwm": "heater_duty_pct",
    "temperature_kp": "temperature_kp", "temperature_ki": "temperature_ki", "temperature_kd": "temperature_kd",
    "heater_pwm_open": "heater_open_loop_pwm_pct",
    "measured_rpm": "spooler_rpm", "rpm": "spooler_rpm_true", "target_rpm": "motor_setpoint_rpm", "rpm_setpoint": "rpm_setpoint_input",
    "motor_pwm": "spooler_duty_pct", "motor_kp": "motor_kp", "motor_ki": "motor_ki", "motor_kd": "motor_kd",
    "motor_pwm_open": "dc_motor_open_loop_pwm_pct",
    "feed_rpm": "extrusion_motor_rpm", "fan_pwm": "fan_duty_pct", "diameter_setpoint": "target_diameter_mm",
    "measured_diameter": "diameter_mm", "fiber_diameter": "fiber_diameter_mm",
    "filament_temperature": "filament_temperature_C", "feed_speed": "feed_speed_mm_s", "flow_rate": "flow_rate_mm3_s",
    "take_up_speed": "take_up_speed_mm_s", "spool_radius": "spool_radius_mm", "melt_efficiency": "melt_efficiency",
    "m_diameter": "m_diameter", "m_temperature": "m_temperature", "m_heater": "m_heater", "m_motor": "m_motor", "HI": "HI",
}


def series(df) -> dict:
    """{column: list} of a FrEDTwin.run() frame under the app names, with the mode flags and the camera sample
    counter (n_diameter) of the device logs. Time is not included: df["t"] [s]."""
    out = {name: df[col].astype(float).tolist() for col, name in COLUMNS.items() if col in df}
    heater = df["heater_mode"].tolist()
    out["device_started"] = [1 if m == "closed" else 0 for m in heater]
    out["heater_open_loop_enabled"] = [1 if m == "open" else 0 for m in heater]
    motor = df["motor_mode"].tolist()
    out["dc_motor_close_loop_enabled"] = [1 if m == "closed" else 0 for m in motor]
    out["dc_motor_open_loop_enabled"] = [1 if m == "open" else 0 for m in motor]
    out["camera_feedback_enabled"] = [1] * len(df)
    out["n_diameter"] = df["measured_diameter"].ne(df["measured_diameter"].shift()).astype(int).cumsum().tolist()
    return out
