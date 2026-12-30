import http.client
import json
import socket
import ssl
import threading
import time
import urllib.request

import pytest
import uvicorn
from fastapi.testclient import TestClient

from enviroApi import server
from enviroApi.api import app
from enviroApi.config import retrieve_config
from enviroApi.options import (
    BUILT_IN_CONFIG,
    Options,
    hash_key,
    parse_network,
    parse_options,
)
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
        "--https-key x",
        "--https-certificate x",
    ],
)
def test_invalid_options(arguments):
    with pytest.raises(SystemExit) as error:
        parse_options(arguments.split())
    assert error.value.code == 2


def test_config_option(make_client, tmp_path, capsys):
    config = json.loads(BUILT_IN_CONFIG.read_text())
    path = tmp_path / "config.json"
    path.write_text(json.dumps({**config, "enable_proxy_sensor": False}))
    assert parse_options(["--config", str(path)]).config == str(path)
    with make_client(config=str(path)) as client:
        assert client.get("/light").status_code == 503
        assert client.get("/cpu").status_code == 200

    path.write_text("{oops")
    listing = tmp_path / "list.json"
    listing.write_text("[]")
    for bad, message in (
        (path, "not valid JSON"),
        (listing, "not valid JSON"),
        (tmp_path / "no", "No such file"),
    ):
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
    assert settings == {
        "host": "0.0.0.0",
        "port": 9000,
        "proxy_headers": False,
        "ssl_certfile": None,
        "ssl_keyfile": None,
    }
    assert app.state.options.lcd_refresh == 3600


@pytest.fixture
def config_file(tmp_path):
    def write(**settings):
        config = json.loads(BUILT_IN_CONFIG.read_text())
        path = tmp_path / "config.json"
        path.write_text(json.dumps({**config, **settings}))
        return str(path)

    return write


def test_settings_come_from_the_file(config_file, monkeypatch):
    path = config_file(
        network="10.0.0.0/8",
        port=9000,
        enable_display=True,
        lcd_refresh=5,
        enable_history=True,
        history_file="/x/history.db",
        log_interval=10,
        keep_days=30,
        api_key_hash=hash_key("one"),
    )
    options = parse_options(["--config", path])
    assert options == Options(
        network=parse_network("10.0.0.0/8"),
        port=9000,
        config=path,
        lcd=True,
        lcd_refresh=5,
        db="/x/history.db",
        log_interval=10,
        keep_days=30,
        api_key_hash=hash_key("one"),
    )
    # The command line and the environment win
    monkeypatch.setenv("ENVIROAPI_API_KEY", "two")
    arguments = ["--config", path, "--port", "9001", "--lcd-refresh", "6", "--db", "y"]
    options = parse_options(arguments)
    assert (options.port, options.lcd_refresh, options.db) == (9001, 6, "y")
    assert options.api_key_hash == hash_key("two")
    assert options.log_interval == 10


def test_history_file_is_ignored_when_history_is_off(config_file):
    assert parse_options(["--config", config_file(history_file="/x")]).db is None


@pytest.mark.parametrize(
    "setting, value",
    [
        ("network", "home"),
        ("port", 0),
        ("port", True),
        ("altitude", "high"),
        ("enable_noise", "false"),
        ("enable_display", 1),
        ("lcd_refresh", 3601),
        ("enable_history", True),  # without a history_file
        ("history_file", 5),
        ("keep_days", None),
        ("https_key", "/only/one"),
    ],
)
def test_invalid_settings_in_the_file(config_file, capsys, setting, value):
    with pytest.raises(SystemExit) as error:
        parse_options(["--config", config_file(**{setting: value})])
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert setting in message or "HTTPS needs both" in message


def test_a_plain_key_in_the_file_is_refused(config_file, capsys):
    with pytest.raises(SystemExit):
        parse_options(["--config", config_file(api_key_hash="my-s3cret")])
    message = capsys.readouterr().err
    assert "not a key's fingerprint" in message and "s3cret" not in message


def test_the_fingerprint_is_not_logged(config_file, caplog):
    fingerprint = hash_key("s3cret")
    path = config_file(api_key_hash=fingerprint)
    with caplog.at_level("INFO"):
        retrieve_config(path)
    assert "Retrieved Config" in caplog.text and fingerprint not in caplog.text
    assert fingerprint not in repr(parse_options(["--config", path]))


@pytest.mark.parametrize(
    "kind, message",
    [
        ("missing", "No such file"),
        ("mismatched", "doesn't belong"),
        ("locked", "needs a password"),
        ("expired", "has expired"),
        ("not_pem", "PEM format"),
    ],
)
def test_unusable_https_files(certificates, config_file, capsys, kind, message):
    certificate, key = getattr(certificates, kind)
    path = config_file(https_certificate=certificate, https_key=key)
    with pytest.raises(SystemExit):
        parse_options(["--config", path])
    assert message in capsys.readouterr().err


def test_https_only(drivers, certificates, config_file, monkeypatch):
    certificate, key = certificates.good
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    path = config_file(https_certificate=certificate, https_key=key, port=port)
    servers = []

    def run(application, **settings):
        servers.append(uvicorn.Server(uvicorn.Config(application, **settings)))
        servers[0].run()

    monkeypatch.setattr(server.uvicorn, "run", run)
    monkeypatch.setattr(app.state, "options", None, raising=False)
    levels = server.logging.getLogger().level, server.DataLogger.level
    thread = threading.Thread(target=server.main, args=(["--config", path],))
    thread.start()
    try:
        deadline = time.monotonic() + 30
        while not (servers and servers[0].started):
            assert time.monotonic() < deadline and thread.is_alive()
            time.sleep(0.05)
        context = ssl.create_default_context(cafile=certificate)
        context.check_hostname = False
        url = f"://127.0.0.1:{port}/"
        with urllib.request.urlopen("https" + url, context=context, timeout=10) as page:
            assert json.load(page) == {"message": "What you want?"}
        with pytest.raises((OSError, http.client.HTTPException)):
            urllib.request.urlopen("http" + url, timeout=10)
    finally:
        if servers:
            servers[0].should_exit = True
        thread.join(30)
        server.logging.getLogger().setLevel(levels[0])
        server.DataLogger.setLevel(levels[1])
