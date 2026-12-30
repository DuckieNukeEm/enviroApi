"""Runs setup.sh with stand-in system commands, so the real system isn't changed"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from enviroApi.options import BUILT_IN_CONFIG, hash_key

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
    # runuser -u NAME -- COMMAND
    "runuser": '[ -z "$SERVICE_BLOCKED" ] || exit 1; shift 3; exec "$@"',
    "systemd-run": 'echo "${SERVICE_GROUPS:-$GROUP_NAMES}"',
    "ss": 'echo "$PORT_USER"',
    "curl": 'cat >"$LOG.key"; echo "$*" >>"$LOG.calls"; [ -z "$DOWN" ] || exit 7; echo \''
    + SENSORS
    + "'",
    "ip": 'case "$*" in *route*) echo "default via 10.1.2.1 dev eth0" ;; '
    '*) echo "2: eth0 inet 10.1.2.3/24 brd 10.1.2.255" ;; esac',
    # Creates a stand-in environment, instead of a real one, which is slow
    "python": 'if [ "$1 $2" = "-m venv" ]; then\n'
    'mkdir -p "$3/bin"; touch "$3/pyvenv.cfg"\n'
    'cp "$FAKE_PIP" "$3/bin/python"; exit; fi\n'
    f'exec {sys.executable} "$@"',
}
# Network, port, altitude, save, interval, days, LCD, refresh, microphone, new API key,
# HTTPS, and Enter after saving the key
ANSWERS = ["192.168.7.9/24", "9000", "150", "y", "30", "90", "y", "5", "y", "y"]
ANSWERS += ["n", ""]
OLD_SETTINGS = """# Settings
ENVIROAPI_NETWORK=192.168.7.0/24
ENVIROAPI_PORT=9000
ENVIROAPI_ALTITUDE=150
ENVIROAPI_HISTORY_OPTIONS="--db /my/history.db --log-interval 30 --keep-days 90"
ENVIROAPI_LCD_OPTIONS="--lcd --lcd-refresh 5"
ENVIROAPI_NOISE_OPTIONS="--noise"
ENVIROAPI_API_KEY=old-s3cret
"""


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
            timeout=180,  # a busy Pi is slow
        )
        output = result.stdout + result.stderr
        assert result.returncode == code, output
        return output

    def saved(self):
        return json.loads(self.config.read_text())

    def make_old(self):
        """Changes an install to how it was before the settings were in config.json"""
        self.config.write_text(
            json.dumps({"altitude": 23, "enable_display": False, "city_name": "Oslo"})
        )
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(OLD_SETTINGS)
        Path(f"{self.settings}.bak").write_text(OLD_SETTINGS)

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
    # Looking for files and checking the settings change nothing
    log = system.log.read_text().replace("sudo test", "").replace("sudo env", "")
    assert "sudo " not in log
    assert not system.installed()


def test_install_configure_and_uninstall(system):
    # The suggestion depends on whether sudo is allowed
    output = system.run(answers=["", *ANSWERS])
    assert len(system.installed()) == 4
    first = system.saved()
    assert set(first) == set(json.loads(BUILT_IN_CONFIG.read_text()))
    expected = {
        "network": "192.168.7.9/24",
        "port": 9000,
        "altitude": 150,
        "enable_history": True,
        "history_file": f"{system.state}/history.db",
        "log_interval": 30,
        "keep_days": 90,
        "enable_display": True,
        "lcd_refresh": 5,
        "enable_noise": True,
        "https_certificate": "",
        "https_key": "",
    }
    assert {name: first[name] for name in expected} == expected
    mode = 0o600 if system.kind == "user" else 0o640
    assert system.config.stat().st_mode & 0o777 == mode
    (key,) = re.findall(r"Your API key: (\S+)", output)
    assert len(key) >= 20 and output.count(key) == 1
    assert first["api_key_hash"] == hash_key(key)
    assert first["api_key_hash"] not in output
    assert key not in system.config.read_text() + system.log.read_text()
    assert key in Path(f"{system.log}.key").read_text()
    unit = system.unit.read_text()
    assert f"{system.app}/bin/enviroapi --config {system.config}\n" in unit
    assert "@" not in unit.split("[Unit]")[1]
    assert ("User=enviroapi" in unit) is (system.kind == "system")

    # Accepting everything keeps every setting
    system.run("configure", "--yes")
    assert system.saved() == first
    # Changes the port, turns off history, the LCD, the microphone and the key
    answers = ["", "9001", "", "n", "n", "n", "n", "n", "n"]
    system.run("configure", answers=answers, ACTIVE="active", PORT_USER="itself")
    changed = system.saved()
    turned_off = {
        "port": 9001,
        "enable_history": False,
        "enable_display": False,
        "enable_noise": False,
        "api_key_hash": "",
    }
    assert changed == {**first, **turned_off}
    assert json.loads(Path(f"{system.config}.bak").read_text()) == first

    assert "CPU" in system.run("status")
    assert "isn't answering" in system.run("status", code=1, DOWN="1")
    system.run("restart")

    system.state.mkdir(parents=True, exist_ok=True)
    assert "Nothing was changed" in system.run("uninstall", answers=["n"])
    assert len(system.installed()) == 4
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


def test_update_keeps_every_setting(system):
    system.run(f"--{system.kind}", "--yes")
    config = {**system.saved(), "city_name": "Oslo", "mine": [1, "é"]}
    del config["noise_offset"]
    system.config.write_text(json.dumps(config))
    system.run("--yes", ACCOUNT="1")
    assert system.saved() == {**config, "noise_offset": 0}
    assert system.log.read_text().count("pip -m pip install") == 2
    assert system.log.read_text().count("sudo useradd") == (system.kind == "system")


def test_old_settings_are_moved(system):
    system.run("--yes")
    system.make_old()
    # The old version keeps working until it's updated
    assert "CPU" in system.run("status")
    system.run("restart")
    assert "run ./setup.sh" in system.run("configure", "--yes", code=1)
    assert system.settings.exists()

    output = system.run("--yes", ACCOUNT="1")
    built_in = json.loads(BUILT_IN_CONFIG.read_text())
    assert system.saved() == {
        **built_in,
        "city_name": "Oslo",
        "network": "192.168.7.0/24",
        "port": 9000,
        "altitude": 150,
        "enable_history": True,
        "history_file": "/my/history.db",
        "log_interval": 30,
        "keep_days": 90,
        "enable_display": True,
        "lcd_refresh": 5,
        "enable_noise": True,
        "api_key_hash": hash_key("old-s3cret"),
    }
    assert "old-s3cret" not in output
    assert not system.settings.exists()
    assert not Path(f"{system.settings}.bak").exists()


def test_new_key_is_shown_even_if_it_does_not_start(user):
    output = user.run("--user", answers=ANSWERS, code=1, DOWN="1")
    (key,) = re.findall(r"Your API key: (\S+)", output)
    assert user.saved()["api_key_hash"] == hash_key(key)


def test_status_asks_for_the_key(user):
    output = user.run("--user", answers=ANSWERS)
    (key,) = re.findall(r"Your API key: (\S+)", output)
    output = user.run("status", answers=[key])
    assert "CPU" in output and key not in output
    assert "WARNING" not in output
    for arguments, answers, message in (
        (["status"], [""], "aren't listed without"),
        (["status"], ["wrong"], "isn't its API key"),
        (["status", "--yes"], [], "aren't listed without"),
        (["restart"], [""], "aren't listed without"),
    ):
        output = user.run(*arguments, answers=answers)
        assert "It's running" in output and message in output
        assert "CPU" not in output


def test_warns_what_is_possible_without_a_key(user):
    output = user.run("--user", answers=["10.0.0.0/8", *[""] * 6, "y", "n", "n"])
    assert "without an API key, any device in 10.0.0.0/8 can:" in output
    assert "permanently delete all of your saved readings" in output
    assert "gas heater and the microphone" in output
    assert "there's no API key, so any device in 10.0.0.0/8" in output
    assert "there's no API key" in user.run("status")

    answers = ["127.0.0.1", "", "", "n", "n", "n", "n", "n"]
    output = user.run("configure", answers=answers)
    assert "any program or user on this Pi can:" in output
    assert "delete" not in output and "microphone on or off" not in output


def test_https(system, certificates):
    system.run("--yes")
    before = system.saved()
    answers = [""] * 8 + ["n", "n", "y"]
    # Without the LCD there's one question less
    answers.pop(0)
    answers += ["cert.pem", "key.pem"]
    for kind in ("missing", "mismatched", "locked", "expired"):
        answers += ["y", *getattr(certificates, kind)]
    output = system.run("configure", answers=answers, code=1)
    for message in (
        "starting with /",
        "No such file",
        "doesn't belong",
        "needs a password",
        "has expired",
    ):
        assert message in output
    assert system.saved() == before

    good = [*answers[:10], *certificates.good]
    output = system.run("configure", answers=good, ACCOUNT="1")
    saved = system.saved()
    assert (saved["https_certificate"], saved["https_key"]) == certificates.good
    assert "https://" in output and "in your certificate" in output
    assert "http://127" not in output
    last = Path(f"{system.log}.calls").read_text().splitlines()[-1]
    assert "--insecure" in last and "https://127.0.0.1" in last
    system.run("configure", "--yes")
    assert system.saved() == saved
    system.run("uninstall", "--yes")
    assert all(Path(path).exists() for path in certificates.good)


def test_https_files_the_service_can_not_use(tmp_path, certificates):
    system = System(tmp_path, "system")
    system.run("--yes")
    before = system.saved()
    answers = [""] * 7 + ["n", "n", "y"]
    output = system.run(
        "configure", answers=[*answers, "/home/x/a", "/home/x/b"], code=1
    )
    assert "can't open files in /home" in output
    answers += certificates.good
    output = system.run("configure", answers=answers, code=1, SERVICE_BLOCKED="1")
    assert "chgrp enviroapi" in output
    assert system.saved() == before


def test_restart_refuses_a_broken_config(system):
    system.run("--yes")
    good = system.config.read_text()
    restarts = system.log.read_text().count("restart enviroapi")
    for bad, message in (
        (good.replace("8000", "80000"), "port in"),
        (good + "}", "isn't valid JSON"),
    ):
        system.config.write_text(bad)
        assert message in system.run("restart", code=1)
    assert system.log.read_text().count("restart enviroapi") == restarts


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
    assert system.saved()["port"] == 9000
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
    assert "stay dark" in user.run(
        "configure", answers=[""] * 6 + ["y", "", "", "n", "n"]
    )


def test_microphone_needs(user, tmp_path):
    cards = tmp_path / "cards"
    cards.write_text("0 [Headphones]")
    answers = ["user"] + [""] * 7 + ["y", "", ""]
    output = user.run(answers=answers, ENVIROAPI_SOUND_CARDS=str(cards))
    assert "dtoverlay=adau7002-simple" in output
    assert "usermod -aG spi,audio " in output
    # Nothing is said about it unless it's allowed
    output = user.run("configure", answers=[""] * 7 + ["n", "", ""])
    assert "audio" not in output


def test_invalid_answers_are_asked_again(user):
    answers = ["home", "10.0.0.0/8", "web", "80", "8080", "", "", "0", "10"]
    answers += ["", "y", "3601", "3600", "", "n", "n"]
    output = user.run("--user", answers=answers)
    assert "is not an IPv4 address" in output
    assert "Use 1024 or higher" in output
    settings = user.saved()
    assert settings["network"] == "10.0.0.0/8"
    assert settings["port"] == 8080
    assert settings["log_interval"] == 10
    assert (settings["enable_display"], settings["lcd_refresh"]) == (True, 3600)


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
