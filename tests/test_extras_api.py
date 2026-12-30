import pytest

from enviroApi.api import app
from enviroApi.config import retrieve_config
from enviroApi.math import sensor_calculation
from enviroApi.options import Options, hash_key, parse_options


def fail(*args, **kwargs):
    raise OSError("i2c")


def values(readings):
    return {r["name"]: r["value"] for r in readings}


def test_sensors_lists_status_without_reading(make_client, drivers):
    drivers.pms5003.PMS5003 = fail
    with make_client() as client:
        sensors = {s["device"]: s for s in client.get("/sensors").json()["sensors"]}
        assert app.state.sensor_data.data == {}
    assert {name: s["status"] for name, s in sensors.items()} == {
        "CPU": "ok",
        "BME280": "ok",
        "LTR559": "ok",
        "MICS6814": "ok",
        "PMS5003": "failed to start",
        "SGP30": "disabled in config",
        "Microphone": "disabled in config",
    }
    assert all(s["available"] == (s["status"] == "ok") for s in sensors.values())
    assert sensors["BME280"]["endpoints"] == ["/temperature", "/pressure", "/humidity"]
    assert sensors["Microphone"]["endpoints"] == ["/noise"]


def test_listed_endpoints_exist(make_client):
    with make_client() as client:
        paths = client.get("/openapi.json").json()["paths"]
        for sensor in client.get("/sensors").json()["sensors"]:
            assert set(sensor["endpoints"]) <= set(paths)


def test_all_readings(make_client):
    with make_client() as client:
        body = client.get("/readings").json()
        assert body["failed"] == []
        assert values(body["readings"]) == {
            "cpu": 45.0,
            "temperature": 27.0,
            "pressure": 1013.0,
            "humidity": 45.0,
            "light": 120.0,
            "pm1": 1,
            "pm2.5": 2,
            "pm10": 3,
        }
        client.post("/gas")
        assert "nh3" in values(client.get("/readings").json()["readings"])


def test_all_readings_with_one_failure(make_client):
    with make_client() as client:
        app.state.sensors.ltr559.get_lux = fail
        body = client.get("/readings").json()
    assert body["failed"] == ["LTR559"]
    assert "light" not in values(body["readings"])
    assert values(body["readings"])["pm10"] == 3


def test_turn_off_gas(make_client, drivers):
    with make_client() as client:
        client.post("/gas")
        for _ in range(2):  # it's safe to repeat
            response = client.delete("/gas")
            assert response.status_code == 200 and response.json()["on"] is False
            assert drivers.heater[-1] is False
        assert client.get("/gas").json()["readings"] == []


def test_climate(make_client):
    with make_client(altitude=500) as client:
        body = client.get("/climate").json()
    assert body["altitude"] == 500
    assert body["temperature"]["value"] == pytest.approx(19.0)
    # 27C at 45% holds the same water as 19C at about 73%, with a dew point near 14C
    assert body["humidity"]["value"] == pytest.approx(73.0, abs=0.5)
    assert body["dew_point"]["value"] == pytest.approx(14.1, abs=0.2)
    assert body["sea_level_pressure"]["value"] == pytest.approx(1074, abs=1)


def test_climate_never_returns_uncorrected_values(make_client, drivers):
    with make_client() as client:
        drivers.cpu_file.unlink()
        assert client.get("/climate").status_code == 503


def test_climate_with_impossible_humidity(make_client):
    with make_client() as client:
        app.state.sensors.bme280.get_humidity = lambda: 0.0
        assert client.get("/climate").status_code == 503


def test_known_climate_values():
    calculation = sensor_calculation(retrieve_config())
    assert calculation.saturation_vapor_pressure(20) == pytest.approx(23.39, abs=0.05)
    assert calculation.water_vapor_pressure(20, 50) == pytest.approx(11.7, abs=0.05)
    assert calculation.absolute_humidity(20, 50) == pytest.approx(8.65, abs=0.05)
    assert calculation.dew_point(20, 50) == pytest.approx(9.3, abs=0.1)
    assert calculation.adjust_humidity(20, 50, 20) == pytest.approx(50)
    assert calculation.adjust_humidity(30, 90, 10) == 100


def test_api_key(make_client):
    with make_client(api_key_hash=hash_key("s3cret-é")) as client:
        assert client.get("/").status_code == 200
        assert client.get("/openapi.json").status_code == 200
        for headers in ({}, {"X-API-Key": "wrong"}):
            assert client.get("/readings", headers=headers).status_code == 401
            assert client.post("/gas", headers=headers).status_code == 401
    with make_client(api_key_hash=hash_key("s3cret")) as client:
        headers = {"X-API-Key": "s3cret"}
        assert client.get("/readings", headers=headers).status_code == 200


def test_every_route_but_root_needs_the_key(make_client):
    with make_client(api_key_hash=hash_key("s3cret")) as client:
        for path, methods in client.get("/openapi.json").json()["paths"].items():
            for method in methods:
                expected = 200 if path == "/" else 401
                assert client.request(method, path).status_code == expected, path


def test_api_key_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("ENVIROAPI_API_KEY", "s3cret")
    assert parse_options([]).api_key_hash == hash_key("s3cret")
    assert "s3cret" not in repr(Options())
    monkeypatch.setenv("ENVIROAPI_API_KEY", "")
    assert parse_options([]).api_key_hash is None
