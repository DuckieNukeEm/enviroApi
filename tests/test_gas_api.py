import time

import pytest
from fastapi.testclient import TestClient

from enviroApi.api import app
from enviroApi.config import retrieve_config
from enviroApi.hardware import gas_heater
from enviroApi.hardware.gas_heater import GasHeater
from enviroApi.hardware.sensors import Sensors


@pytest.fixture
def client(drivers):
    with TestClient(app) as test_client:
        yield test_client


def test_gas_starts_off(client, drivers):
    assert drivers.heater == [False]
    body = client.get("/gas").json()
    assert body["on"] is False and body["readings"] == []


def test_turn_on_defaults_to_a_day(client, drivers):
    body = client.post("/gas").json()
    assert drivers.heater[-1] is True
    assert body["on"] is True and body["warm"] is False
    assert body["off_in_seconds"] == pytest.approx(86400, abs=5)
    assert body["warm_up_remaining_seconds"] == pytest.approx(6000, abs=5)
    readings = {r["name"]: r["value"] for r in client.get("/gas").json()["readings"]}
    assert readings == {"nh3": 200.0, "oxi": 40.0, "redux": 450.0}


@pytest.mark.parametrize("duration", ["0", "-1", "abc", "99999999999"])
def test_invalid_duration(client, drivers, duration):
    assert client.post(f"/gas?duration={duration}").status_code == 422
    assert True not in drivers.heater


def test_turns_off_after_duration(client, drivers):
    client.post("/gas?duration=1")
    time.sleep(1.3)
    assert drivers.heater[-1] is False
    assert client.get("/gas").json()["on"] is False


def test_turning_on_again_restarts_duration_but_not_warm_up(monkeypatch):
    states = []
    heater = GasHeater(states.append)
    heater.turn_on(0.2)
    started = heater._on_since
    heater.turn_on(60)
    time.sleep(0.4)
    assert heater.is_on and False not in states
    assert heater._on_since == started
    monkeypatch.setattr(gas_heater, "GAS_WARM_UP_SECONDS", 0.3)
    assert heater.status()["warm"] is True
    heater.turn_off()
    assert states[-1] is False


def test_heater_turns_off_with_server(drivers):
    with TestClient(app) as test_client:
        test_client.post("/gas")
    assert drivers.heater[-1] is False


def test_gas_unavailable(drivers):
    drivers.enviroplus.gas.available = lambda: False
    with TestClient(app) as test_client:
        assert test_client.post("/gas").status_code == 503
        assert test_client.get("/gas").status_code == 503


def test_all_sensors_skip_gas_while_off(drivers):
    names = {v.name for v in Sensors(retrieve_config()).observe_sensors()}
    assert not names & {"nh3", "oxi", "redux"}
    assert "temperature" in names
