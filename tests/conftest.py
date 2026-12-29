"""Replaces the hardware drivers with fakes, so the tests run without an Enviro+"""

import sys
from types import SimpleNamespace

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
    def __init__(self):
        self.fail_next = True
        self.resets = 0

    def reset(self):
        self.resets += 1

    def read(self):
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("timeout")
        return SimpleNamespace(pm_ug_per_m3={1: 1, 2.5: 2, 10: 3}.__getitem__)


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
        "pms5003": SimpleNamespace(PMS5003=FakePMS5003),
    }
    for name, fake in fakes.items():
        monkeypatch.setitem(sys.modules, name, fake)

    cpu_file = tmp_path / "cpu_temp"
    cpu_file.write_text("45000\n")
    monkeypatch.setattr(sensors_module, "CPU_TEMP_PATH", str(cpu_file))
    monkeypatch.setattr(sensors_module, "BME280_SETTLE_SECONDS", 0)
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
