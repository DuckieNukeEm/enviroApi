import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from enviroApi import api
from enviroApi.api import app
from enviroApi.config import retrieve_config


def fail(error):
    def _fail(*args, **kwargs):
        raise error

    return _fail


class FakeSGP30:
    def __init__(self):
        self.started = False

    def command(self, name):
        if name == "init_air_quality":
            self.started = True
            return None
        assert name == "measure_air_quality" and self.started
        return 450, 12


@pytest.fixture
def client(drivers, monkeypatch):
    monkeypatch.setitem(sys.modules, "sgp30", SimpleNamespace(SGP30=FakeSGP30))
    config = replace(retrieve_config(), enable_eco2_tvoc=True)
    monkeypatch.setattr(api, "retrieve_config", lambda path: config)
    with TestClient(app) as test_client:
        yield test_client


SINGLE = [
    ("/cpu", "cpu", 45.0, "C"),
    ("/pressure", "pressure", 1013.0, "hPa"),
    ("/humidity", "humidity", 45.0, "%"),
    ("/light", "light", 120.0, "Lux"),
]
MULTIPLE = [
    ("/particles", {"pm1": 1, "pm2.5": 2, "pm10": 3}),
    ("/air-quality", {"co2": 450, "voc": 12}),
]
PATHS = [case[0] for case in SINGLE + MULTIPLE]


@pytest.mark.parametrize("path, name, value, unit", SINGLE)
def test_single_reading(client, path, name, value, unit):
    response = client.get(path)
    assert response.status_code == 200
    body = response.json()
    assert (body["name"], body["value"], body["unit"]) == (name, value, unit)
    assert body["timestamp"]
    assert len(app.state.sensor_data.history[name]) == 1


@pytest.mark.parametrize("path, expected", MULTIPLE)
def test_multiple_readings(client, path, expected):
    response = client.get(path)
    assert response.status_code == 200
    assert {r["name"]: r["value"] for r in response.json()["readings"]} == expected
    for name in expected:
        assert len(app.state.sensor_data.history[name]) == 1


@pytest.mark.parametrize("path", PATHS)
def test_unavailable_sensor(client, path):
    app.state.sensors.available.clear()
    response = client.get(path)
    assert response.status_code == 503
    assert "not available" in response.json()["detail"]


def test_air_quality_is_disabled_by_default(drivers):
    with TestClient(app) as test_client:
        assert test_client.get("/air-quality").status_code == 503


@pytest.mark.parametrize("path", PATHS)
def test_failed_read(client, drivers, path):
    sensors = app.state.sensors
    drivers.cpu_file.unlink()
    broken = fail(OSError("i2c"))
    sensors.bme280.get_pressure = sensors.bme280.get_humidity = broken
    sensors.ltr559.get_lux = sensors.pms5003.read = sensors.sgp30.command = broken
    response = client.get(path)
    assert response.status_code == 503
    assert "Failed to read" in response.json()["detail"]
    # The lock must be released, so later requests still work
    assert not app.state.sensor_lock.locked()
