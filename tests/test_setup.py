"""Runs setup.sh with stand-in system commands, so the real system isn't changed"""

import os
import subprocess
from pathlib import Path

import pytest

SETUP = Path(__file__).parent.parent / "setup.sh"
SENSORS = (
    '{"sensors": [{"device": "CPU", "available": true, "status": "ok", '
    '"variables": ["cpu"], "endpoints": ["/cpu"]}]}'
)
COMMANDS = {
    # Only runs commands on files, which are all in tmp_path
    "sudo": 'echo "sudo $*" >>"$LOG"\n'
    'case $1 in install|cp|rm|cat|test) exec "$@" ;; esac',
    "systemctl": '[ "$1" = is-active ] || exit 0; [ -n "$ACTIVE" ]',
    "ss": 'echo "$PORT_USER"',
    "curl": 'cat >"$LOG.key"; [ -z "$DOWN" ] || exit 7; echo \'' + SENSORS + "'",
    "ip": 'case "$*" in *route*) echo "default via 10.1.2.1 dev eth0" ;; '
    '*) echo "2: eth0 inet 10.1.2.3/24 brd 10.1.2.255" ;; esac',
    "raspi-config": "exit 1",
}
# Network, port, altitude, save, interval, days, LCD, refresh, new API key
ANSWERS = ["192.168.7.9/24", "9000", "150", "y", "30", "90", "y", "5", "y"]


class System:
    def __init__(self, path):
        self.settings = path / "settings"
        self.unit = path / "unit"
        self.state = path / "state"
        self.log = path / "log"
        self.log.touch()
        commands = path / "commands"
        python = path / "venv" / "bin" / "python"
        for folder in (commands, python.parent):
            folder.mkdir(parents=True)
        for name, script in COMMANDS.items():
            self._write(commands / name, script)
        self._write(python, 'echo "python $*" >>"$LOG"')
        self.environment = {
            **os.environ,
            "PATH": f"{commands}:{os.environ['PATH']}",
            "VIRTUAL_ENV": str(path / "venv"),
            "LOG": str(self.log),
            "ENVIROAPI_SETTINGS": str(self.settings),
            "ENVIROAPI_UNIT": str(self.unit),
            "ENVIROAPI_STATE": str(self.state),
            "ENVIROAPI_START_ATTEMPTS": "1",
        }

    @staticmethod
    def _write(path, script):
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)

    def run(self, *arguments, answers=(), code=0, **environment):
        result = subprocess.run(
            [str(SETUP), *arguments],
            input="".join(f"{answer}\n" for answer in answers),
            env={**self.environment, **environment},
            capture_output=True,
            text=True,
            timeout=60,
        )
        output = result.stdout + result.stderr
        assert result.returncode == code, output
        return output

    def saved(self):
        lines = self.settings.read_text().splitlines()
        return dict(line.split("=", 1) for line in lines if line.startswith("ENV"))


@pytest.fixture
def system(tmp_path):
    return System(tmp_path)


def test_dry_run_changes_nothing(system):
    output = system.run("--dry-run", "--yes")
    assert "Would run: sudo systemctl restart enviroapi" in output
    assert system.log.read_text() == ""
    assert not system.settings.exists() and not system.unit.exists()


def test_install_with_defaults(system):
    output = system.run("--yes")
    settings = system.saved()
    assert settings["ENVIROAPI_NETWORK"] == "10.1.2.0/24"
    assert settings["ENVIROAPI_PORT"] == "8000"
    assert settings["ENVIROAPI_LCD_OPTIONS"] == '""'
    assert f"--db {system.state}/history.db" in settings["ENVIROAPI_HISTORY_OPTIONS"]
    assert settings["ENVIROAPI_API_KEY"] == ""
    assert system.settings.stat().st_mode & 0o777 == 0o600
    unit = system.unit.read_text()
    assert f"{system.environment['VIRTUAL_ENV']}/bin/enviroapi --network" in unit
    assert "@USER@" not in unit and "@BIN@" not in unit
    log = system.log.read_text()
    assert "python -m pip install" in log
    assert "sudo systemctl enable enviroapi" in log
    assert "sudo systemctl restart enviroapi" in log
    assert "It's running" in output and "http://" in output


def test_install_with_answers_then_configure(system):
    output = system.run(answers=ANSWERS)
    first = system.saved()
    assert first["ENVIROAPI_NETWORK"] == "192.168.7.9/24"
    assert first["ENVIROAPI_ALTITUDE"] == "150"
    assert "--log-interval 30 --keep-days 90" in first["ENVIROAPI_HISTORY_OPTIONS"]
    assert first["ENVIROAPI_LCD_OPTIONS"] == '"--lcd --lcd-refresh 5"'
    key = first["ENVIROAPI_API_KEY"]
    assert len(key) >= 20 and key in output
    assert key in Path(f"{system.log}.key").read_text()

    # Accepting everything keeps every setting
    system.run("configure", "--yes")
    assert system.saved() == first
    assert Path(f"{system.settings}.bak").exists()

    # Changes the port, turns off history, the LCD and the key
    answers = ["", "9001", "", "n", "n", "n", "n"]
    system.run("configure", answers=answers, ACTIVE="1", PORT_USER="itself")
    changed = system.saved()
    assert changed["ENVIROAPI_PORT"] == "9001"
    assert changed["ENVIROAPI_NETWORK"] == first["ENVIROAPI_NETWORK"]
    assert changed["ENVIROAPI_HISTORY_OPTIONS"] == '""'
    assert changed["ENVIROAPI_LCD_OPTIONS"] == '""'
    assert changed["ENVIROAPI_API_KEY"] == ""


def test_invalid_answers_are_asked_again(system):
    answers = ["home", "10.0.0.0/8", "web", "80", "8080", "", "", "0", "10"]
    answers += ["", "y", "3601", "3600", "n"]
    output = system.run(answers=answers)
    assert "is not an IPv4 address" in output
    assert "Use 1024 or higher" in output
    settings = system.saved()
    assert settings["ENVIROAPI_NETWORK"] == "10.0.0.0/8"
    assert settings["ENVIROAPI_PORT"] == "8080"
    assert "--log-interval 10" in settings["ENVIROAPI_HISTORY_OPTIONS"]
    assert settings["ENVIROAPI_LCD_OPTIONS"] == '"--lcd --lcd-refresh 3600"'


def test_stops_when_port_is_used_or_answers_run_out(system):
    assert "using port 8000" in system.run("--yes", code=1, PORT_USER="other")
    assert "no answer given" in system.run(answers=["10.0.0.0/8"], code=1)
    assert not system.settings.exists() and not system.unit.exists()


def test_says_when_the_service_does_not_start(system):
    assert "journalctl" in system.run("--yes", code=1, DOWN="1")


def test_status(system):
    assert "isn't installed" in system.run("status")
    assert "isn't installed" in system.run("configure", code=1)
    system.run("--yes")
    assert "CPU" in system.run("status")
    assert "isn't answering" in system.run("status", code=1, DOWN="1")


@pytest.mark.parametrize("delete", [False, True])
def test_uninstall(system, delete):
    system.run("--yes")
    system.state.mkdir()
    assert "Nothing was changed" in system.run("uninstall", answers=["n"])
    assert system.unit.exists()
    system.run("uninstall", answers=["y", "y" if delete else ""])
    assert not system.unit.exists() and not system.settings.exists()
    assert system.state.exists() is not delete
    log = system.log.read_text()
    assert "sudo systemctl disable --now enviroapi" in log
    assert "pip uninstall" in log


def test_uninstall_without_asking_keeps_history(system):
    system.state.mkdir()
    system.run("uninstall", "--yes")
    assert system.state.exists()


def test_unknown_option(system):
    assert "Unknown option" in system.run("--what", code=2)
