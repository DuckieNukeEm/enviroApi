import json
from dataclasses import replace

import numpy as np
import pytest

from enviroApi.api import app
from enviroApi.config import retrieve_config
from enviroApi.hardware.sensors import Sensors


def tone(frequency, amplitude=0.01, seconds=0.5):
    times = np.arange(int(48000 * seconds)) / 48000
    return amplitude * np.sin(2 * np.pi * frequency * times)


def names(client):
    return {r["name"] for r in client.get("/readings").json()["readings"]}


@pytest.fixture
def level(drivers):
    from enviroApi.hardware.mic import sound_level

    return sound_level


def test_known_levels(level):
    # A tone with an amplitude of 0.01 is 0.00707 on average, or 77 dB over 0.000001
    reference = level(tone(1000))
    assert reference == pytest.approx(76.99, abs=0.1)
    assert level(tone(1000, 0.1)) - reference == pytest.approx(20, abs=0.01)
    # From the A-weighting standard, IEC 61672
    for frequency, weight in ((100, -19.1), (500, -3.2), (4000, 1.0), (10000, -2.5)):
        assert level(tone(frequency)) - reference == pytest.approx(weight, abs=0.2)
    # A constant offset can't be heard
    assert level(tone(1000) + 0.3) == pytest.approx(reference, abs=0.01)


def test_silence_is_a_fault(level):
    with pytest.raises(RuntimeError, match="silence"):
        level(np.full(24000, 0.1))


def test_offset(drivers):
    config = replace(retrieve_config(), enable_noise=True, noise_offset=-5)
    assert Sensors(config).observe_noise_sensor()[0].value == pytest.approx(72, abs=0.1)


@pytest.mark.parametrize("options", [{}, {"noise": False}])
def test_not_allowed_by_default(make_client, options):
    with make_client(**options) as client:
        for method in ("GET", "POST", "DELETE"):
            assert client.request(method, "/noise").status_code == 503
        assert "noise" not in names(client)


def test_allowed_in_config(make_client, tmp_path):
    settings = {"enable_noise": True}
    for name in ("temp_offset", "altitude", "city_name", "time_zone"):
        settings[name] = 0
    settings["celsius_or_fahrenheit"] = "C"
    for name in ("display", "climate_and_gas_logging", "particle_sensor"):
        settings[f"enable_{name}"] = False
    settings["enable_oxi_redux_nh3"] = False
    path = tmp_path / "config.json"
    path.write_text(json.dumps(settings))
    with make_client(config=str(path)) as client:
        assert client.get("/noise").json()["on"] is True


def test_on_and_off(make_client):
    with make_client(noise=True) as client:
        body = client.get("/noise").json()
        assert body["on"] is True and body["off_in_seconds"] is None
        (reading,) = body["readings"]
        assert (reading["name"], reading["unit"]) == ("noise", "dBA")
        assert reading["value"] == pytest.approx(77, abs=0.1)
        assert "noise" in names(client)

        def fail(**settings):
            raise AssertionError("listened while off")

        from enviroApi.hardware import mic

        stream, mic.sounddevice.InputStream = mic.sounddevice.InputStream, fail
        assert client.delete("/noise").json() == {"on": False, "off_in_seconds": None}
        assert client.get("/noise").json()["readings"] == []
        assert "noise" not in names(client)
        assert client.get("/readings").json()["failed"] == []
        mic.sounddevice.InputStream = stream

        remaining = client.post("/noise?duration=600").json()["off_in_seconds"]
        assert remaining == pytest.approx(600, abs=30)
        assert client.post("/noise").json() == {"on": True, "off_in_seconds": None}
        assert "noise" in names(client)
        for duration in ("0", "-1", "x", "99999999999"):
            assert client.post(f"/noise?duration={duration}").status_code == 422


def test_turns_off_after_duration(make_client):
    with make_client(noise=True) as client:
        client.post("/noise?duration=60")
        app.state.sensors.microphone._off_at -= 61
        assert client.get("/noise").json() == {
            "on": False,
            "off_in_seconds": None,
            "readings": [],
        }
        assert client.post("/noise").json()["on"] is True


@pytest.mark.parametrize("fault", ["silent", "stuck", "error"])
def test_faults(make_client, drivers, monkeypatch, fault):
    with make_client(noise=True) as client:
        from enviroApi.hardware import mic

        stream = drivers.sounddevice.InputStream
        if fault == "silent":
            stream.amplitude = 0
        elif fault == "stuck":
            monkeypatch.setattr(mic, "TIMEOUT_SECONDS", 0.05)
            stream.start = lambda self: None
        else:

            def broken(self):
                raise drivers.sounddevice.PortAudioError("unplugged")

            stream.start = broken
        assert client.get("/noise").status_code == 503
        body = client.get("/readings").json()
        assert body["failed"] == ["Microphone"]
        assert len(body["readings"]) == 8
        assert not app.state.sensor_lock.locked()


def test_no_microphone(make_client, drivers):
    def missing(**settings):
        raise ValueError("No input device matching 'adau7002'")

    drivers.sounddevice.check_input_settings = missing
    with make_client(noise=True) as client:
        sensors = {s["device"]: s for s in client.get("/sensors").json()["sensors"]}
        assert sensors["Microphone"]["status"] == "failed to start"
        assert client.get("/light").status_code == 200
