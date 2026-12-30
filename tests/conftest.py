"""Replaces the hardware drivers with fakes, so the tests run without an Enviro+"""

import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from enviroApi.hardware import sensors as sensors_module


class FakeBME280:
    def __init__(self, i2c_dev=None):
        self.readings = 0

    def get_temperature(self):
        # Like the real one, the first reading is junk
        self.readings += 1
        return 99.0 if self.readings == 1 else 27.0

    def get_pressure(self):
        return 1013.0

    def get_humidity(self):
        return 45.0


class FakePMS5003:
    """Like the real one, sends readings all the time, which queue up until read"""

    def __init__(self):
        self.failures = 1
        self.resets = 0
        self.queue = [(0, 0, 0)] * 5  # from while it started
        self._serial = SimpleNamespace(reset_input_buffer=self.queue.clear)

    def reset(self):
        self.resets += 1

    def read(self):
        if self.failures:
            self.failures -= 1
            raise RuntimeError("timeout")
        self.queue.append((1, 2, 3))
        values = dict(zip((1, 2.5, 10), self.queue.pop(0)))
        return SimpleNamespace(pm_ug_per_m3=values.__getitem__)


class FakeInputStream:
    """A microphone that hears a steady tone"""

    amplitude = 0.01
    frequency = 1000

    def __init__(self, callback, samplerate, **settings):
        self._callback = callback
        self._rate = samplerate

    def start(self):
        times = np.arange(self._rate) / self._rate
        tone = self.amplitude * np.sin(2 * np.pi * self.frequency * times)
        for chunk in np.split(tone.astype("float32"), 100):
            self._callback(chunk.reshape(-1, 1), len(chunk), None, None)

    def abort(self):
        pass

    def close(self):
        pass


@pytest.fixture
def drivers(monkeypatch, tmp_path):
    heater = []  # every state the heater pin has been set to
    lines = SimpleNamespace(set_value=lambda offset, value: heater.append(value))
    line_module = SimpleNamespace(Value=SimpleNamespace(ACTIVE=True, INACTIVE=False))
    gas = SimpleNamespace(
        _heater=(lines, 24),
        available=lambda: True,
        read_all=lambda: SimpleNamespace(
            reducing=450000.0, oxidising=40000.0, nh3=200000.0
        ),
        read_reducing=lambda: 450000.0,
        read_oxidising=lambda: 40000.0,
        read_nh3=lambda: 200000.0,
    )
    fakes = {
        "smbus2": SimpleNamespace(SMBus=lambda bus: None),
        "bme280": SimpleNamespace(BME280=FakeBME280),
        "ltr559": SimpleNamespace(
            LTR559=lambda: SimpleNamespace(get_lux=lambda: 120.0)
        ),
        "gpiod": SimpleNamespace(line=line_module),
        "gpiod.line": line_module,
        "enviroplus": SimpleNamespace(gas=gas),
        "sounddevice": SimpleNamespace(
            InputStream=type("Stream", (FakeInputStream,), {}),
            PortAudioError=type("PortAudioError", (Exception,), {}),
            check_input_settings=lambda **settings: None,
        ),
        "pms5003": SimpleNamespace(PMS5003=FakePMS5003),
    }
    for name, fake in fakes.items():
        monkeypatch.setitem(sys.modules, name, fake)
    # It keeps the driver it was first imported with
    monkeypatch.delitem(sys.modules, "enviroApi.hardware.mic", raising=False)

    cpu_file = tmp_path / "cpu_temp"
    cpu_file.write_text("45000\n")
    monkeypatch.setattr(sensors_module, "CPU_TEMP_PATH", str(cpu_file))
    monkeypatch.setattr(sensors_module, "BME280_SETTLE_SECONDS", 0)
    monkeypatch.setattr(sensors_module, "PMS5003_WARM_UP_SECONDS", 0)
    return SimpleNamespace(cpu_file=cpu_file, heater=heater, **fakes)


@pytest.fixture
def make_client(drivers, monkeypatch):
    """Starts the API with the given Options"""
    from fastapi.testclient import TestClient

    from enviroApi.api import app
    from enviroApi.options import Options

    monkeypatch.setattr(app.state, "options", None, raising=False)

    def make(**options):
        app.state.options = Options(**options)
        return TestClient(app)

    return make


@pytest.fixture(scope="session")
def certificates(tmp_path_factory):
    """Throwaway certificates and keys. Each one is a (certificate, key) pair"""
    folder = tmp_path_factory.mktemp("certificates")

    def openssl(command):
        subprocess.run(
            ["openssl", *command.split()], cwd=folder, check=True, capture_output=True
        )

    curve = "-newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -subj /CN=pi.test"
    openssl(f"req -x509 {curve} -nodes -days 2 -keyout good.key -out good.pem")
    openssl(f"req -new {curve} -nodes -keyout old.key -out old.csr")
    (folder / "index").touch()
    (folder / "ca.cnf").write_text(
        "[ca]\ndefault_ca=c\n[c]\ndatabase=index\nnew_certs_dir=.\nserial=serial\n"
        "default_md=sha256\npolicy=p\n[p]\ncommonName=supplied\n"
    )
    openssl(
        "ca -batch -config ca.cnf -create_serial -selfsign -keyfile old.key "
        "-in old.csr -out old.pem -startdate 20200101000000Z -enddate 20200102000000Z"
    )
    openssl("pkey -in good.key -aes256 -passout pass:secret -out locked.key")
    good, old = str(folder / "good.pem"), str(folder / "old.pem")
    return SimpleNamespace(
        good=(good, str(folder / "good.key")),
        expired=(old, str(folder / "old.key")),
        mismatched=(good, str(folder / "old.key")),
        locked=(good, str(folder / "locked.key")),
        missing=(good, str(folder / "none.key")),
        not_pem=(str(folder / "ca.cnf"), str(folder / "good.key")),
    )
