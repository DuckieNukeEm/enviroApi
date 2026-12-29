import importlib.resources as ilr
import json

import pytest
from fastapi.testclient import TestClient

from enviroApi import server
from enviroApi.api import app
from enviroApi.options import Options, parse_network, parse_options
from enviroApi.server import RestrictNetwork, bind_address


@pytest.mark.parametrize(
    "value, expected",
    [
        ("0.0.0.0", "0.0.0.0/0"),
        ("192.168.1.1/24", "192.168.1.0/24"),
        ("192.168.1.50", "192.168.1.50/32"),
        ("127.0.0.1", "127.0.0.1/32"),
    ],
)
def test_parse_network(value, expected):
    assert str(parse_network(value)) == expected


@pytest.mark.parametrize(
    "network, address, status",
    [
        ("192.168.1.0/24", "192.168.1.200", 200),
        ("192.168.1.0/24", "192.168.2.200", 403),
        ("192.168.1.0/24", "127.0.0.1", 200),
        ("192.168.1.50", "192.168.1.51", 403),
        ("127.0.0.1", "192.168.1.50", 403),
        ("0.0.0.0", "8.8.8.8", 200),
        ("0.0.0.0", "unknown", 403),
    ],
)
def test_who_can_connect(drivers, network, address, status):
    restricted = RestrictNetwork(app, parse_network(network))
    with TestClient(restricted, client=(address, 1234)) as client:
        # A client can't get in by claiming to be another address
        response = client.get("/light", headers={"X-Forwarded-For": "127.0.0.1"})
        assert response.status_code == status
        assert app.state.sensors.available  # lifespan ran
    assert drivers.heater[-1] is False


def test_bind_address():
    assert bind_address(parse_network("127.0.0.1")) == "127.0.0.1"
    assert bind_address(parse_network("192.168.1.0/24")) == "0.0.0.0"
    assert bind_address(parse_network("0.0.0.0")) == "0.0.0.0"


@pytest.mark.parametrize(
    "arguments",
    [
        "--network 192.168.1.0/99",
        "--network home",
        "--port 0",
        "--port 65536",
        "--port web",
        "--lcd --lcd-refresh 0",
        "--lcd --lcd-refresh 3601",
        "--lcd-refresh 60",
        "--log-interval 60",
        "--keep-days 5",
        "--db x --log-interval 3601",
        "--altitude high",
        "--altitude nan",
    ],
)
def test_invalid_options(arguments):
    with pytest.raises(SystemExit) as error:
        parse_options(arguments.split())
    assert error.value.code == 2


def test_config_option(make_client, tmp_path, capsys):
    config = json.loads(
        ilr.files("enviroApi.config").joinpath("config.json").read_text()
    )
    path = tmp_path / "config.json"
    path.write_text(json.dumps({**config, "enable_proxy_sensor": False}))
    assert parse_options(["--config", str(path)]).config == str(path)
    with make_client(config=str(path)) as client:
        assert client.get("/light").status_code == 503
        assert client.get("/cpu").status_code == 200

    path.write_text("{oops")
    for bad, message in ((path, "not valid JSON"), (tmp_path / "no", "No such file")):
        with pytest.raises(SystemExit):
            parse_options(["--config", str(bad)])
        assert message in capsys.readouterr().err


def test_defaults():
    options = parse_options([])
    assert options == Options()
    assert (options.lcd_refresh, options.log_interval) == (60, 60)
    assert options.lcd is False and options.db is None
    assert parse_options(["--altitude", "-5"]).altitude == -5


def test_main(monkeypatch):
    calls = []
    monkeypatch.setattr(server.uvicorn, "run", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setattr(app.state, "options", None, raising=False)
    levels = server.logging.getLogger().level, server.DataLogger.level
    try:
        server.main("--network 10.0.0.1/8 --port 9000 --lcd --lcd-refresh 3600".split())
    finally:
        server.logging.getLogger().setLevel(levels[0])
        server.DataLogger.setLevel(levels[1])
    (wrapped,), settings = calls[0]
    assert str(wrapped.network) == "10.0.0.0/8"
    assert settings == {"host": "0.0.0.0", "port": 9000, "proxy_headers": False}
    assert app.state.options.lcd_refresh == 3600
