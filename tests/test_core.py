import json
from datetime import datetime

import pytest

from enviroApi.config import Compensation, Variable_Units, retrieve_config
from enviroApi.data import SensorData, Values
from enviroApi.math import sensor_calculation


def test_default_config():
    config = retrieve_config()
    assert config.enable_proxy_sensor is True
    assert config.altitude == 23


def test_config_from_path(tmp_path):
    settings = {
        "celsius_or_fahrenheit": "F",
        "temp_offset": 1,
        "altitude": 500,
        "enable_display": False,
        "enable_climate_and_gas_logging": False,
        "enable_particle_sensor": False,
        "enable_oxi_redux_nh3": False,
        "city_name": "Nowhere",
        "time_zone": "UTC",
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(settings))
    assert retrieve_config(str(path)).altitude == 500
    with pytest.raises(FileNotFoundError):
        retrieve_config(str(tmp_path / "missing.json"))


def test_variable_units():
    units = Variable_Units()
    assert units.Dict[units.pm025] == "ug/m3"
    assert (units.co2, units.co2_unit, units.voc_unit) == ("co2", "ppm", "ppb")


def test_values_timestamp_and_dict():
    before = datetime.now()
    reading = Values(value=1.5, unit="C", name="cpu")
    assert before <= reading.timestamp <= datetime.now()
    result = reading.to_dict()
    assert (result["name"], result["value"], result["unit"]) == ("cpu", 1.5, "C")


def test_history_drops_only_oldest_chunk():
    data = SensorData(limit_history=10, chunk=3)
    for value in range(11):
        data.add_data("cpu", value)
    assert [v.value for v in data.history["cpu"]] == list(range(3, 11))
    assert data.get_log("cpu").value == 10


def test_get_logs():
    data = SensorData()
    for value in range(10):
        data.add_data("cpu", value)

    def logs(**kwargs):
        return [v.value for v in data.get_logs("cpu", **kwargs)]

    assert logs() == [5, 6, 7, 8, 9]
    assert logs(history_length=0) == []
    assert logs(history_length=50) == list(range(10))
    assert logs(start_index=0, end_index=2) == [0, 1, 2]
    assert logs(start_index=4, end_index=2) == [2, 3, 4]
    assert logs(start_index=7, end_index=-1) == [7, 8, 9]
    assert data.get_logs("light") == []
    assert data.get_log("light").name == "No data available"


def test_adjust_temperature():
    calculation = sensor_calculation(retrieve_config())
    assert calculation.adjust_temperature(27.0, 45.0) == pytest.approx(19.0)
    assert calculation.adjust_temperature(27.0, [40.0, 50.0]) == pytest.approx(19.0)
    with pytest.raises(ValueError):
        calculation.adjust_temperature(27.0)


def test_adjust_temperature_with_compensation():
    factors = dict.fromkeys(Compensation.__dataclass_fields__, 0.0)
    factors.update(comp_temp_cub_c=2.0, comp_temp_cub_d=1.0)
    calculation = sensor_calculation(retrieve_config(), Compensation(**factors))
    assert calculation.adjust_temperature(10.0) == pytest.approx(21.0)
