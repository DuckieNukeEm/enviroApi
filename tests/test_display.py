import sys
import time

import pytest

from enviroApi.api import app
from enviroApi.config import Variable_Units
from enviroApi.hardware import display as display_module
from enviroApi.hardware.display import Display


class FakeLCD:
    width, height = 160, 80

    def __init__(self, **kwargs):
        self.images = []
        self.backlight = True

    def begin(self):
        pass

    def display(self, image):
        self.images.append(image)

    def set_backlight(self, value):
        self.backlight = value


@pytest.fixture
def lcd(monkeypatch):
    screen = FakeLCD()
    monkeypatch.setattr(display_module, "ST7735", lambda **kwargs: screen)
    return screen


@pytest.fixture
def shown(lcd, monkeypatch):
    shown = []
    show = Display.show

    def record(self, items):
        shown.append({name: value for name, value, _ in items})
        show(self, items)

    monkeypatch.setattr(Display, "show", record)
    return shown


def wait_for(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def test_text_fits_when_every_sensor_is_shown(lcd):
    display = Display()
    wide = {"light": 88888, "pressure": 1088.8, "oxi": 888.8, "co2": 60000}
    widths = {}
    for name, unit in Variable_Units().Dict.items():
        image = display.draw([(name, wide.get(name, 88.8), unit)])
        widths[name] = image.getbbox()[2]
    assert {n: w for n, w in widths.items() if w > 80} == {}


def test_colour_follows_the_limits(lcd):
    display = Display()
    colours = [display._colour("temperature", t) for t in (0, 10, 20, 30, 40)]
    assert colours == list(display.colours)


def test_lcd_refreshes_and_turns_off(make_client, lcd, shown):
    with make_client(lcd=True, lcd_refresh=0.2) as client:
        wait_for(lambda: len(shown) >= 2)
        assert shown[0]["temperature"] == pytest.approx(19.0)  # corrected
        assert "nh3" not in shown[0]
        assert client.get("/cpu").status_code == 200
    assert lcd.backlight is False
    assert lcd.images[-1].getbbox() is None  # black


def test_failed_sensor_shows_dashes(make_client, lcd, shown):
    def fail():
        raise OSError("i2c")

    with make_client(lcd=True, lcd_refresh=0.2):
        app.state.sensors.ltr559.get_lux = fail
        wait_for(lambda: shown and shown[-1]["light"] is None)
        assert shown[-1]["pm10"] == 3


@pytest.mark.parametrize("error", [SystemExit("pin"), PermissionError("spi")])
def test_api_runs_without_the_lcd(make_client, monkeypatch, error):
    def fail(**kwargs):
        raise error

    monkeypatch.setattr(display_module, "ST7735", fail)
    with make_client(lcd=True) as client:
        assert client.get("/light").status_code == 200


def test_drivers_are_only_loaded_when_needed(make_client, monkeypatch):
    monkeypatch.setitem(sys.modules, "enviroApi.hardware.display", None)
    with make_client() as client:
        assert client.get("/light").status_code == 200
