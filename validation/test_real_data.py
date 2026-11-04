"""The GUI CSV reader on a real export (validation/data/test_data_harry.csv, Work Station 8, 2026-10-05)."""
import os

import numpy as np
import pytest

from validation import real_data

HARRY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "test_data_harry.csv")


@pytest.fixture(scope="module")
def tables():
    if not os.path.exists(HARRY):
        pytest.skip("validation/data/test_data_harry.csv not present")
    return real_data.load(HARRY)


def test_all_five_tables_are_read(tables):
    assert set(tables) == {"temperature", "extruder", "cooling", "diameter", "spooler"}
    info = real_data.summary(tables)
    assert info["temperature"]["rows"] == 318
    assert info["spooler"]["rows"] == 219
    assert info["cooling"]["rows"] == 1208
    assert 0.5 < info["temperature"]["median_dt"] < 0.7


def test_signals_use_twin_names_and_units(tables):
    T = tables["temperature"]
    assert list(T.columns)[:6] == ["t", "dt", "temperature_raw", "measured_temperature", "temperature_setpoint", "heater_duty"]
    assert T["heater_duty"].between(0, 100).all()
    assert (T["temperature_setpoint"] == 93).all()
    assert tables["spooler"]["measured_rpm"].max() < 65


def test_merge_holds_commands_and_interpolates_measurements(tables):
    df = real_data.merge(tables, dt=0.1)
    assert np.allclose(np.diff(df["t"]), 0.1)
    assert df["t"].iloc[0] == pytest.approx(tables["temperature"]["t"].iloc[0])
    assert df["heater_duty"].notna().all()
    assert df["fan_duty"].eq(30).all()
    assert df["measured_rpm"].isna().iloc[0] and df["measured_rpm"].notna().iloc[-1]
    assert abs(df["measured_temperature"].iloc[-1] - tables["temperature"]["measured_temperature"].iloc[-1]) < 0.5


def test_empty_table_gives_empty_frame(tmp_path):
    path = tmp_path / "only_cooling.csv"
    path.write_text("COOLING DATA\nTimestamp (s),dt (s),Fan Duty Cycle %\n0.1,0.1,30\n0.2,0.1,30\n", encoding="utf-8")
    tables = real_data.load(str(path))
    assert len(tables["temperature"]) == 0 and len(tables["cooling"]) == 2
    assert real_data.merge(tables)["fan_duty"].eq(30).all()
