"""Runs setup.sh with stand-in system commands, so the real system isn't changed"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).parent.parent
SENSORS = (
    '{"sensors": [{"device": "CPU", "available": true, "status": "ok", '
    '"variables": ["cpu"], "endpoints": ["/cpu"]}]}'
)
LOG = 'echo "$(basename "$0") $*" >>"$LOG"\n'
COMMANDS = {
    # Only runs commands on files, which are all in tmp_path
    "sudo": 'if [ "$1" = -n ]; then [ -z "$NO_SUDO" ]; exit; fi\n'
    + LOG
    + "case $1 in useradd|userdel|chown|systemctl|raspi-config) ;; "
    '*) exec "$@" ;; esac',
    "systemctl": '[ "$1" != --user ] || shift\ncase $1 in\n'
    'show-environment) [ -z "$NO_SESSION" ] ;;\n'
    'is-active) echo "${ACTIVE:-inactive}"; [ -n "$ACTIVE" ] ;;\n'
    "is-enabled) echo enabled ;;\n*) " + LOG + " ;; esac",
    "loginctl": LOG + 'case $1 in show-user) echo "${LINGER:-no}" ;; esac',
    "id": 'case $1 in -nG) echo "$GROUP_NAMES" ;; *) exec /usr/bin/id "$@" ;; esac',
    "getent": 'case $1 in passwd) [ -n "$ACCOUNT" ] ;; *) echo "$2:x:1:admin" ;; esac',
    "systemd-run": 'echo "${SERVICE_GROUPS:-$GROUP_NAMES}"',
    "ss": 'echo "$PORT_USER"',
    "curl": 'cat >"$LOG.key"; [ -z "$DOWN" ] || exit 7; echo \'' + SENSORS + "'",
    "ip": 'case "$*" in *route*) echo "default via 10.1.2.1 dev eth0" ;; '
    '*) echo "2: eth0 inet 10.1.2.3/24 brd 10.1.2.255" ;; esac',
    # Creates a stand-in environment, instead of a real one, which is slow
    "python": 'if [ "$1 $2" = "-m venv" ]; then\n'
    'mkdir -p "$3/bin"; touch "$3/pyvenv.cfg"\n'
    'cp "$FAKE_PIP" "$3/bin/python"; exit; fi\n'
    f'exec {sys.executable} "$@"',
}
# Network, port, altitude, save, interval, days, LCD, refresh, microphone, new API key
ANSWERS = ["192.168.7.9/24", "9000", "150", "y", "30", "90", "y", "5", "y", "y"]


def write_script(path, script):
    path.write_text(f"#!/bin/sh\n{script}\n")
    path.chmod(0o755)


class System:
    def __init__(self, path, kind):
        self.kind = kind
        self.home = path / "home"
        self.log = path / "log"
        self.log.touch()
        commands = path / "commands"
        for folder in (commands, self.home):
            folder.mkdir()
        for name, script in COMMANDS.items():
            write_script(commands / name, script)
        write_script(path / "pip", 'echo "pip $*" >>"$LOG"')
        root = path / "root"
        if kind == "system":
            self.app = root / "opt/enviroapi"
            self.command = root / "usr/local/bin/enviroapi"
            self.settings = root / "etc/default/enviroapi"
            self.config = root / "etc/enviroapi/config.json"
            self.unit = root / "etc/systemd/system/enviroapi.service"
            self.state = root / "var/lib/enviroapi"
        else:
            self.app = self.home / ".local/share/enviroapi"
            self.command = self.home / ".local/bin/enviroapi"
            self.settings = self.home / ".config/enviroapi/settings"
            self.config = self.home / ".config/enviroapi/config.json"
            self.unit = self.home / ".config/systemd/user/enviroapi.service"
            self.state = self.home / ".local/state/enviroapi"
        self.environment = {
            **os.environ,
            "HOME": str(self.home),
            "PATH": f"{commands}:{os.environ['PATH']}",
            "LOG": str(self.log),
            "FAKE_PIP": str(path / "pip"),
            "GROUP_NAMES": "me i2c gpio dialout",
            "NO_SUDO": "" if kind == "system" else "1",
            "ENVIROAPI_ROOT": str(root),
            "ENVIROAPI_PYTHON": str(commands / "python"),
            "ENVIROAPI_START_ATTEMPTS": "1",
        }

    def run(self, *arguments, answers=(), code=0, script=None, **environment):
        result = subprocess.run(
            script or [str(PROJECT / "setup.sh"), *arguments],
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

    def installed(self):
        paths = (self.app, self.command, self.settings, self.config, self.unit)
        return [path for path in paths if os.path.lexists(path)]


@pytest.fixture(params=["system", "user"])
def system(tmp_path, request):
    return System(tmp_path, request.param)


@pytest.fixture
def user(tmp_path):
    return System(tmp_path, "user")


def test_dry_run_changes_nothing(system):
    output = system.run("--dry-run", "--yes")
    assert "Would run:" in output and "restart enviroapi" in output
    assert "sudo " not in system.log.read_text().replace("sudo test", "")
    assert not system.installed()


def test_install_configure_and_uninstall(system):
    # The suggestion depends on whether sudo is allowed
    output = system.run(answers=["", *ANSWERS])
    assert len(system.installed()) == 5
    first = system.saved()
    assert first["ENVIROAPI_NETWORK"] == "192.168.7.9/24"
    assert first["ENVIROAPI_ALTITUDE"] == "150"
    history = f'"--db {system.state}/history.db --log-interval 30 --keep-days 90"'
    assert first["ENVIROAPI_HISTORY_OPTIONS"] == history
    assert first["ENVIROAPI_LCD_OPTIONS"] == '"--lcd --lcd-refresh 5"'
    assert first["ENVIROAPI_NOISE_OPTIONS"] == '"--noise"'
    assert system.settings.stat().st_mode & 0o777 == 0o600
    key = first["ENVIROAPI_API_KEY"]
    assert len(key) >= 20 and key in output
    assert key in Path(f"{system.log}.key").read_text()
    unit = system.unit.read_text()
    assert f"{system.app}/bin/enviroapi --config {system.config} --network" in unit
    assert f"EnvironmentFile={system.settings}" in unit
    assert "@" not in unit.split("[Unit]")[1]
    assert ("User=enviroapi" in unit) is (system.kind == "system")

    # Accepting everything keeps every setting
    system.run("configure", "--yes")
    assert system.saved() == first
    # Changes the port, turns off history, the LCD, the microphone and the key
    answers = ["", "9001", "", "n", "n", "n", "n", "n"]
    system.run("configure", answers=answers, ACTIVE="active", PORT_USER="itself")
    changed = system.saved()
    assert changed["ENVIROAPI_PORT"] == "9001"
    assert changed["ENVIROAPI_NETWORK"] == first["ENVIROAPI_NETWORK"]
    assert changed["ENVIROAPI_HISTORY_OPTIONS"] == '""'
    assert changed["ENVIROAPI_LCD_OPTIONS"] == '""'
    assert changed["ENVIROAPI_NOISE_OPTIONS"] == '""'
    assert changed["ENVIROAPI_API_KEY"] == ""

    assert "CPU" in system.run("status")
    assert "isn't answering" in system.run("status", code=1, DOWN="1")
    system.run("restart")

    system.state.mkdir(parents=True, exist_ok=True)
    assert "Nothing was changed" in system.run("uninstall", answers=["n"])
    assert len(system.installed()) == 5
    system.run("uninstall", answers=["y", ""], ACCOUNT="1")
    assert system.installed() == [] and not system.config.parent.exists()
    assert system.state.exists()

    log = system.log.read_text()
    if system.kind == "system":
        assert "sudo useradd --system" in log and "sudo userdel enviroapi" in log
        assert "loginctl enable" not in log
    else:
        assert "sudo" not in log
        assert "loginctl enable-linger" in log and "loginctl disable-linger" in log


def test_update_keeps_config_and_settings(system):
    system.run(f"--{system.kind}", "--yes")
    settings = system.settings.read_text()
    system.config.write_text(json.dumps({"mine": True}))
    system.run("--yes", ACCOUNT="1")
    assert json.loads(system.config.read_text()) == {"mine": True}
    assert system.settings.read_text() == settings
    assert system.log.read_text().count("pip -m pip install") == 2
    assert system.log.read_text().count("sudo useradd") == (system.kind == "system")


def test_deleting_history(system):
    system.run("--yes")
    system.state.mkdir(parents=True)
    system.run("uninstall", answers=["y", "y"])
    assert not system.state.exists()


def test_uninstall_leaves_an_unknown_folder(user):
    user.app.mkdir(parents=True)
    (user.app / "photo").touch()
    assert "isn't an enviroApi install" in user.run("uninstall", "--yes", code=1)
    assert "isn't an enviroApi install" in user.run("--user", "--yes", code=1)
    assert (user.app / "photo").exists()


def test_lingering_stays_on_if_it_already_was(user):
    user.run("--yes", LINGER="yes")
    user.run("uninstall", "--yes")
    assert "able-linger" not in user.log.read_text()


def test_works_in_a_folder_only_its_owner_can_open(system, tmp_path):
    private = tmp_path / "private"
    project = private / "project"
    shutil.copytree(
        PROJECT,
        project,
        ignore=shutil.ignore_patterns(".git", ".claude", "__pycache__", "_build"),
    )
    # Like using su after going to the folder
    script = f"cd '{project}' && chmod 000 .. && ./setup.sh"
    try:
        system.run(script=["bash", "-c", script], answers=["", *ANSWERS])
    finally:
        private.chmod(0o700)
    assert system.saved()["ENVIROAPI_PORT"] == "9000"
    # Root and the service couldn't use the private folder either
    assert str(private) not in system.log.read_text() + system.unit.read_text()


def test_active_virtualenv_is_ignored(system, tmp_path):
    active = tmp_path / "active"
    (active / "bin").mkdir(parents=True)
    write_script(active / "bin/python3", 'echo "used" >>"$LOG.active"')
    path = f"{active}/bin:{system.environment['PATH']}"
    system.run("--yes", VIRTUAL_ENV=str(active), PATH=path)
    assert not Path(f"{system.log}.active").exists()
    assert str(active) not in system.log.read_text() + system.unit.read_text()


def test_system_install_needs_sudo(user):
    output = user.run("--system", "--yes", code=1)
    assert "isn't allowed to use sudo" in output and "admin" in output
    assert user.log.read_text() == ""


def test_user_install_needs_a_session(user):
    assert "after su" in user.run("--user", "--yes", code=1, NO_SESSION="1")
    assert not user.installed()


def test_only_one_kind_can_be_installed(tmp_path):
    system = System(tmp_path, "system")
    system.run("--user", "--yes")
    output = system.run("--system", "--yes", code=1)
    assert "./setup.sh uninstall --user" in output


def test_missing_groups_are_explained(user):
    output = user.run("--yes")
    assert "usermod -aG spi " in output
    assert "usermod" not in user.run("--yes", GROUP_NAMES="i2c gpio dialout spi")
    groups = {
        "GROUP_NAMES": "i2c gpio dialout spi",
        "SERVICE_GROUPS": "i2c dialout spi",
    }
    output = user.run("status", **groups)
    assert "gpio" in output and "restart the Pi" in output and "usermod" not in output
    assert "stay dark" in user.run("configure", answers=[""] * 6 + ["y", "", "", "n"])


def test_microphone_needs(user, tmp_path):
    cards = tmp_path / "cards"
    cards.write_text("0 [Headphones]")
    answers = ["user"] + [""] * 7 + ["y", ""]
    output = user.run(answers=answers, ENVIROAPI_SOUND_CARDS=str(cards))
    assert "dtoverlay=adau7002-simple" in output
    assert "usermod -aG spi,audio " in output
    # Nothing is said about it unless it's allowed
    output = user.run("configure", answers=[""] * 7 + ["n", ""])
    assert "audio" not in output


def test_invalid_answers_are_asked_again(user):
    answers = ["home", "10.0.0.0/8", "web", "80", "8080", "", "", "0", "10"]
    answers += ["", "y", "3601", "3600", "", "n"]
    output = user.run("--user", answers=answers)
    assert "is not an IPv4 address" in output
    assert "Use 1024 or higher" in output
    settings = user.saved()
    assert settings["ENVIROAPI_NETWORK"] == "10.0.0.0/8"
    assert settings["ENVIROAPI_PORT"] == "8080"
    assert "--log-interval 10" in settings["ENVIROAPI_HISTORY_OPTIONS"]
    assert settings["ENVIROAPI_LCD_OPTIONS"] == '"--lcd --lcd-refresh 3600"'


def test_stops_when_port_is_used_or_answers_run_out(system):
    assert "using port 8000" in system.run("--yes", code=1, PORT_USER="other")
    assert "no answer given" in system.run(answers=["", "10.0.0.0/8"], code=1)
    assert not system.installed()


def test_says_when_the_service_does_not_start(system):
    assert "journalctl" in system.run("--yes", code=1, DOWN="1")


def test_not_installed(system):
    assert "isn't installed" in system.run("status")
    for action in ("configure", "restart", "uninstall"):
        assert "isn't installed" in system.run(action, code=1)


def test_unknown_option(user):
    assert "Unknown option" in user.run("--what", code=2)
