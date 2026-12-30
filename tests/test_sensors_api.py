import pytest
from fastapi.testclient import TestClient

from enviroApi.api import app
from enviroApi.config import retrieve_config
from enviroApi.hardware import sensors as sensors_module
from enviroApi.hardware.sensors import Sensors


def fail(error):
    def _fail(*args, **kwargs):
        raise error

    return _fail


def test_observe_all_sensors(drivers):
    sensors = Sensors(retrieve_config())
    sensors.gas_heater.turn_on(60)
    readings = {v.name: v.value for v in sensors.observe_sensors()}
    assert readings == {
        "light": 120.0,
        "temperature": 27.0,
        "pressure": 1013.0,
        "humidity": 45.0,
        "oxi": 40.0,
        "redux": 450.0,
        "nh3": 200.0,
        "pm1": 1,
        "pm2.5": 2,
        "pm10": 3,
        "cpu": 45.0,
    }
    assert sensors.pms5003.resets == 0  # one failure is only retried
    for name in ("light", "humidity", "temperature", "pressure", "reducing"):
        assert getattr(sensors, f"observe_{name}_sensor")()[0].value > 0
    assert sensors.observe_oxidising_sensor()[0].value == 40.0
    assert sensors.observe_nh3_sensor()[0].value == 200.0


def test_particles_are_not_from_the_queue(drivers):
    sensors = Sensors(retrieve_config())
    for _ in range(3):
        sensors.pms5003.queue.extend([(0, 0, 0)] * 100)
        assert [r.value for r in sensors.observe_particle_sensor()] == [1, 2, 3]


def test_particles_are_not_read_while_warming_up(drivers, monkeypatch):
    monkeypatch.setattr(sensors_module, "PMS5003_WARM_UP_SECONDS", 60)
    sensors = Sensors(retrieve_config())
    with pytest.raises(RuntimeError, match="warming up"):
        sensors.observe_particle_sensor()
    assert "pm10" not in {v.name for v in sensors.observe_available()[0]}

    # It warms up again after a reset
    sensors._particles_ready_at = 0
    sensors.pms5003.failures = 2
    with pytest.raises(RuntimeError, match="timeout"):
        sensors.observe_particle_sensor()
    assert sensors.pms5003.resets == 1
    with pytest.raises(RuntimeError, match="warming up"):
        sensors.observe_particle_sensor()


@pytest.mark.parametrize("error", [SystemExit("pin"), PermissionError("serial")])
def test_failed_sensor_does_not_stop_others(drivers, error):
    drivers.pms5003.PMS5003 = fail(error)
    drivers.enviroplus.gas.available = fail(error)
    sensors = Sensors(retrieve_config())
    names = {v.name for v in sensors.observe_sensors()}
    assert names == {"light", "temperature", "pressure", "humidity", "cpu"}


def test_temperature_endpoint(drivers):
    with TestClient(app) as client:
        assert client.get("/").json() == {"message": "What you want?"}
        response = client.get("/temperature")
        assert response.status_code == 200
        body = response.json()
        assert body["raw"]["value"] == 27.0
        assert body["cpu"]["value"] == 45.0
        assert body["cpu_corrected"]["value"] == pytest.approx(19.0)
        assert len(app.state.sensor_data.history["temperature"]) == 1


def test_temperature_without_cpu_reading(drivers):
    with TestClient(app) as client:
        client.get("/temperature")
        drivers.cpu_file.unlink()
        body = client.get("/temperature").json()
    assert body["raw"]["value"] == 27.0
    assert body["cpu"] is None and body["cpu_corrected"] is None


def test_temperature_sensor_missing(drivers):
    drivers.bme280.BME280 = fail(RuntimeError("no bme280"))
    with TestClient(app) as client:
        assert client.get("/temperature").status_code == 503


def test_temperature_sensor_fails_later(drivers):
    with TestClient(app) as client:
        app.state.sensors.bme280.get_temperature = fail(OSError("i2c"))
        assert client.get("/temperature").status_code == 503
