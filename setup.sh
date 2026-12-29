#!/usr/bin/env bash
# Installs, changes, checks or removes the enviroApi service. See docs/install.md
set -euo pipefail
# Otherwise the service might not be able to read the files it needs
umask 022

usage() {
    cat <<'TEXT'
Usage: ./setup.sh [install|configure|restart|status|uninstall] [options]

  install     Install enviroApi and start it, now and whenever the Pi starts (default)
  configure   Change the settings, and restart
  restart     Restart, such as after changing a file by hand
  status      Show whether it's running, and which sensors it found
  uninstall   Remove it

  --system    Install for the whole Pi. Needs sudo
  --user      Install for only you, in ~/.local. Doesn't need sudo
  --dry-run   Show what would be done, without changing anything
  --yes       Accept the suggested answers without asking
TEXT
}

SERVICE=enviroapi
MAX_KEEP_DAYS=36500
GROUPS_NEEDED="i2c gpio dialout spi audio"
# A virtual environment that happens to be active isn't used
PYTHON=${ENVIROAPI_PYTHON:-/usr/bin/python3}
# The tests set these, so they don't touch the real system
ROOT=${ENVIROAPI_ROOT:-}
SOUND_CARDS=${ENVIROAPI_SOUND_CARDS:-/proc/asound/cards}
SYSTEM_APP=$ROOT/opt/enviroapi
SYSTEM_UNIT=$ROOT/etc/systemd/system/enviroapi.service
USER_APP=$HOME/.local/share/enviroapi
USER_UNIT=$HOME/.config/systemd/user/enviroapi.service

action=install
kind=
dry_run=
yes=
for argument in "$@"; do
    case $argument in
        install | configure | restart | status | uninstall) action=$argument ;;
        --system) kind=system ;;
        --user) kind=user ;;
        --dry-run) dry_run=1 ;;
        --yes) yes=1 ;;
        -h | --help) usage; exit 0 ;;
        *) echo "Unknown option: $argument" >&2; usage >&2; exit 2 ;;
    esac
done

say() { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
fail() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }

# Runs a command that changes something, or only shows it in a dry run
run() {
    if [[ $dry_run ]]; then
        say "Would run: $*"
    else
        say "+ $*"
        "$@"
    fi
}

# Like run, but as root for a system install
run_privileged() {
    if [[ $kind == system && $EUID -ne 0 ]]; then
        run sudo "$@"
    else
        run "$@"
    fi
}

# Reads something without changing it, as root for a system install
privileged() {
    if [[ $kind == system && $EUID -ne 0 ]]; then
        sudo "$@"
    else
        "$@"
    fi
}

service() {
    if [[ $kind == user ]]; then
        run systemctl --user "$@"
    else
        run_privileged systemctl "$@"
    fi
}

service_is() {
    if [[ $kind == user ]]; then
        systemctl --user "is-$1" "$SERVICE" 2>/dev/null
    else
        systemctl "is-$1" "$SERVICE" 2>/dev/null
    fi
}

can_sudo() {
    [[ $EUID -eq 0 || " $(id -nG) " =~ \ (sudo|wheel)\  ]] || sudo -n true 2>/dev/null
}

set_locations() {
    if [[ $kind == system ]]; then
        APP=$SYSTEM_APP
        UNIT=$SYSTEM_UNIT
        COMMAND=$ROOT/usr/local/bin/enviroapi
        SETTINGS=$ROOT/etc/default/enviroapi
        CONFIG=$ROOT/etc/enviroapi/config.json
        STATE=$ROOT/var/lib/enviroapi
        TEMPLATE=deploy/enviroapi.service.in
        LOG_COMMAND="sudo journalctl -u $SERVICE -n 50"
    else
        APP=$USER_APP
        UNIT=$USER_UNIT
        COMMAND=$HOME/.local/bin/enviroapi
        SETTINGS=$HOME/.config/enviroapi/settings
        CONFIG=$HOME/.config/enviroapi/config.json
        STATE=$HOME/.local/state/enviroapi
        TEMPLATE=deploy/enviroapi-user.service.in
        LOG_COMMAND="journalctl --user -u $SERVICE -n 50"
    fi
}

is_installed() {
    if [[ $1 == system ]]; then
        [[ -e $SYSTEM_UNIT || -e $SYSTEM_APP ]]
    else
        [[ -e $USER_UNIT || -e $USER_APP ]]
    fi
}

# Uses the kind that's installed, unless --system or --user was given
find_kind() {
    if [[ -z $kind ]]; then
        if is_installed system; then kind=system; elif is_installed user; then kind=user; fi
    fi
    [[ $kind ]] && is_installed "$kind"
}

choose_kind() {
    if [[ -z $kind ]] && ! find_kind; then
        kind=user
        ! can_sudo || kind=system
        step "Who to install it for"
        say "  system   The whole Pi. Recommended if you can use sudo"
        say "  user     Only you, in your .local folder. Doesn't need sudo"
        while true; do
            ask kind "Install for system or user?"
            [[ $kind != system && $kind != user ]] || break
            say "  Enter system or user"
            kind=user
        done
    fi
    local other=user
    [[ $kind == system ]] || other=system
    if is_installed "$other"; then
        fail "a $other install already exists, and only one can use the sensors.
Remove it first, with: ./setup.sh uninstall --$other"
    fi
}

check_access() {
    if [[ $kind == system ]]; then
        can_sudo || fail "$(id -un) isn't allowed to use sudo, which a system install needs.
Use an account that is ($(getent group sudo | cut -d: -f4)), or install for only you: ./setup.sh --user"
        return
    fi
    [[ $EUID -ne 0 ]] || fail "run a user install without sudo, or it's installed for root"
    systemctl --user show-environment >/dev/null 2>&1 ||
        fail "$(id -un) doesn't have a login session, which a user install needs.
This happens after su. Log in as $(id -un) directly, or with SSH, then try again"
}

# Works from a copy. The project can be in a folder that only its owner can open, and
# then neither root's files nor another user's Python can use its full path
prepare_source() {
    local folder
    folder=$(dirname "${BASH_SOURCE[0]}")
    [[ $folder == . ]] || cd "$folder" || fail "$(id -un) can't open $folder"
    mkdir "$work/source"
    cp -r src deploy pyproject.toml README.md LICENSE "$work/source/" ||
        fail "$(id -un) can't read all of the files in $PWD"
    cd "$work/source"
    rm -rf src/*.egg-info
}

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

# ask VARIABLE "Question": the variable's current value is the default answer
ask() {
    local reply=
    if [[ ! $yes ]]; then
        read -r -p "$2 [${!1}]: " reply || fail "no answer given. Use --yes to accept the defaults"
    fi
    printf -v "$1" '%s' "${reply:-${!1}}"
}

# confirm "Question" y|n: the second argument is the default answer
confirm() {
    local answer=$2
    ask answer "$1 (y or n)"
    [[ $answer == [yY]* ]]
}

# Checks options with the same rules as the enviroapi command
check() {
    local message
    if message=$(PYTHONPATH="$PWD/src" PYTHONDONTWRITEBYTECODE=1 \
        "$PYTHON" -m enviroApi.options "$@" 2>&1); then
        return 0
    fi
    say "  ${message##*error: }"
    [[ ! $yes ]] || fail "a setting is not valid"
    return 1
}

# ask_option VARIABLE "Question" [options before the value...]
ask_option() {
    local name=$1 question=$2 previous=${!1}
    shift 2
    while true; do
        ask "$name" "$question"
        check "$@" "${!name}" && return
        printf -v "$name" '%s' "$previous"
    done
}

suggest_network() {
    local device address
    device=$(ip -4 route show default 2>/dev/null | awk '{print $5; exit}') || true
    [[ -n $device ]] || return 0
    address=$(ip -4 -o addr show dev "$device" 2>/dev/null | awk '{print $4; exit}') || true
    [[ -n $address ]] || return 0
    "$PYTHON" -c 'import ipaddress, sys; print(ipaddress.IPv4Network(sys.argv[1], False))' \
        "$address" 2>/dev/null || true
}

# word_after OPTION "words": the word that follows OPTION
word_after() {
    local previous= word
    for word in $2; do
        [[ $previous == "$1" ]] && { say "$word"; return; }
        previous=$word
    done
}

# Fills in the settings from the settings file, or the defaults if there isn't one
load_settings() {
    network=127.0.0.1 port=8000 altitude=0 api_key=
    history=y db=$STATE/history.db log_interval=60 keep_days=365
    lcd=n lcd_refresh=60 noise=n
    settings_exist=
    if ! privileged test -e "$SETTINGS"; then
        local suggested
        suggested=$(suggest_network)
        network=${suggested:-$network}
        return
    fi
    settings_exist=1
    local contents name value
    contents=$(privileged cat "$SETTINGS") || fail "could not read $SETTINGS"
    while IFS='=' read -r name value; do
        value=${value#\"}
        value=${value%\"}
        case $name in
            ENVIROAPI_NETWORK) network=$value ;;
            ENVIROAPI_PORT) port=$value ;;
            ENVIROAPI_ALTITUDE) altitude=$value ;;
            ENVIROAPI_API_KEY) api_key=$value ;;
            ENVIROAPI_HISTORY_OPTIONS)
                [[ -n $value ]] && history=y || history=n
                value_or db "$(word_after --db "$value")"
                value_or log_interval "$(word_after --log-interval "$value")"
                value_or keep_days "$(word_after --keep-days "$value")"
                ;;
            ENVIROAPI_NOISE_OPTIONS)
                [[ " $value " == *" --noise "* ]] && noise=y || noise=n
                ;;
            ENVIROAPI_LCD_OPTIONS)
                [[ " $value " == *" --lcd "* ]] && lcd=y || lcd=n
                value_or lcd_refresh "$(word_after --lcd-refresh "$value")"
                ;;
        esac
    done <<<"$contents"
}

# value_or VARIABLE "value": sets the variable, unless value is empty
value_or() { [[ -z $2 ]] || printf -v "$1" '%s' "$2"; }

ask_settings() {
    step "Settings"
    say "Press Enter to accept the answer in [brackets]."

    say ""
    say "Who can use the API? This Pi always can. Otherwise enter:"
    say "  127.0.0.1        only this Pi"
    say "  192.168.1.50     one other device"
    say "  192.168.1.0/24   every device whose address starts with 192.168.1"
    say "  0.0.0.0          every device that can reach this Pi"
    ask_option network "Network" --network

    say ""
    say "The port is the number after the : in the API's web address."
    while true; do
        ask_option port "Port" --port
        ((10#$port >= 1024)) && break
        say "  Use 1024 or higher. Lower ports are reserved for root."
        [[ ! $yes ]] || fail "the port is reserved"
        port=8000
    done

    say ""
    say "Your height above sea level is used to compare pressure with weather reports."
    ask_option altitude "Altitude in metres" --altitude

    say ""
    say "Readings can be saved regularly, so you can look back at them."
    if confirm "Save readings?" "$history"; then
        history=y
        ask_option log_interval "Seconds between saved readings (1 to 3600)" --db x --log-interval
        ask_option keep_days "Days to keep them (1 to $MAX_KEEP_DAYS)" --db x --keep-days
    else
        history=n
    fi

    say ""
    if confirm "Show readings on the Enviro+'s small LCD screen?" "$lcd"; then
        lcd=y
        if [[ $kind == user && " $(service_groups) " != *" spi "* ]]; then
            say "  It will stay dark until $(id -un) can use the spi group. See below"
        fi
        ask_option lcd_refresh "Seconds between screen updates (1 to 3600)" --lcd --lcd-refresh
    else
        lcd=n
    fi

    say ""
    say "The Enviro+'s microphone can measure how loud it is. Sound is never recorded or"
    say "sent, only the level. If you say no, nobody can turn the microphone on."
    if confirm "Allow the microphone?" "$noise"; then
        noise=y
        check_microphone
    else
        noise=n
    fi

    say ""
    say "An API key is a password that every request has to include."
    if [[ -n $api_key ]]; then
        confirm "Keep your current API key?" y || api_key=
    fi
    if [[ -z $api_key ]] && confirm "Create a new API key?" n; then
        api_key=$("$PYTHON" -c 'import secrets; print(secrets.token_urlsafe(24))')
        new_key=1
    fi
}

write_settings() {
    local history_options= lcd_options= noise_options=
    [[ $history == n ]] || history_options="--db $db --log-interval $log_interval --keep-days $keep_days"
    [[ $lcd == n ]] || lcd_options="--lcd --lcd-refresh $lcd_refresh"
    [[ $noise == n ]] || noise_options=--noise
    # Keeps the comments from the example file
    while IFS= read -r line; do
        case $line in
            ENVIROAPI_NETWORK=*) line="ENVIROAPI_NETWORK=$network" ;;
            ENVIROAPI_PORT=*) line="ENVIROAPI_PORT=$port" ;;
            ENVIROAPI_ALTITUDE=*) line="ENVIROAPI_ALTITUDE=$altitude" ;;
            ENVIROAPI_HISTORY_OPTIONS=*) line="ENVIROAPI_HISTORY_OPTIONS=\"$history_options\"" ;;
            ENVIROAPI_LCD_OPTIONS=*) line="ENVIROAPI_LCD_OPTIONS=\"$lcd_options\"" ;;
            ENVIROAPI_NOISE_OPTIONS=*) line="ENVIROAPI_NOISE_OPTIONS=\"$noise_options\"" ;;
            ENVIROAPI_API_KEY=*) line="ENVIROAPI_API_KEY=$api_key" ;;
        esac
        printf '%s\n' "$line"
    done <deploy/enviroapi.env >"$work/settings"

    step "Saving the settings in $SETTINGS"
    grep -E '^ENVIROAPI_' "$work/settings" | sed -E 's/(API_KEY=).+/\1(hidden)/'
    [[ ! $settings_exist ]] || run_privileged cp -p "$SETTINGS" "$SETTINGS.bak"
    run_privileged install -D -m 600 "$work/settings" "$SETTINGS"
}

check_port() {
    # When it's already running, it's this service that uses the port
    if [[ $(service_is active) != active ]] &&
        [[ -n $(ss -ltnH "sport = :$port" 2>/dev/null) ]]; then
        fail "another program is using port $port. Run this again and choose another"
    fi
}

check_hardware() {
    step "Checking the Enviro+'s connections"
    if [[ ! -e /dev/i2c-1 ]]; then
        say "I2C is off. Most of the sensors need it."
        enable_interface I2C do_i2c
    fi
    if [[ ! -e /dev/spidev0.1 ]]; then
        say "SPI is off. The LCD screen needs it."
        enable_interface SPI do_spi
    fi
    if [[ ! -e /dev/serial0 && ! -e /dev/ttyAMA0 ]]; then
        say "The serial port is off. Only the particle sensor needs it. See docs/troubleshooting.md"
    fi
    say "Done"
}

check_microphone() {
    if ! grep -q adau7002 "$SOUND_CARDS" 2>/dev/null; then
        say "  The microphone isn't turned on. Someone who can use sudo should add this line to"
        say "  /boot/firmware/config.txt, then restart the Pi: dtoverlay=adau7002-simple"
    fi
    if ! /sbin/ldconfig -p | grep -q libportaudio; then
        say "  A part it needs is missing. To add it, run: sudo apt install libportaudio2"
    fi
}

enable_interface() {
    if ! command -v raspi-config >/dev/null; then
        say "Turn it on in your system's settings."
    elif ! can_sudo; then
        say "Ask someone who can use sudo to turn on $1, with: sudo raspi-config"
    elif confirm "Turn on $1?" y; then
        run sudo raspi-config nonint "$2" 0
        say "If the sensors aren't found, restart the Pi."
    fi
}

# The groups that a user's services get. They can be out of date, if the account was
# added to a group after its first login since the Pi started
service_groups() {
    systemd-run --user --pipe --quiet --wait id -nG 2>/dev/null </dev/null || id -nG
}

check_groups() {
    [[ $kind == user ]] || return 0
    local group current member missing= stale=
    current=" $(service_groups) "
    member=" $(id -nG "$(id -un)") "
    for group in $GROUPS_NEEDED; do
        # Only needed if you allowed the microphone
        [[ $group != audio || $noise == y ]] || continue
        if [[ $member != *" $group "* ]]; then
            missing+=",$group"
        elif [[ $current != *" $group "* ]]; then
            stale+=" $group"
        fi
    done
    [[ $missing || $stale ]] || return 0
    say ""
    say "Some hardware won't work yet, because enviroApi doesn't have access to it:"
    [[ $missing$stale != *i2c* ]] || say "  i2c       most of the sensors"
    [[ $missing$stale != *gpio* ]] || say "  gpio      gas, particles and the LCD"
    [[ $missing$stale != *dialout* ]] || say "  dialout   particles"
    [[ $missing$stale != *spi* ]] || say "  spi       the LCD"
    [[ $missing$stale != *audio* ]] || say "  audio     the microphone"
    if [[ $missing ]]; then
        say "To fix this, someone who can use sudo should run the following, then restart the Pi:"
        say "  sudo usermod -aG ${missing#,} $(id -un)"
    else
        say "$(id -un) is already in the right groups. To make them take effect, restart the Pi."
    fi
}

install_package() {
    step "Installing enviroApi in $APP"
    if [[ -e $APP && ! -e $APP/pyvenv.cfg ]]; then
        fail "$APP already exists, and isn't an enviroApi install"
    fi
    if [[ -e $COMMAND && ! -L $COMMAND ]]; then
        fail "$COMMAND already exists, and isn't an enviroApi install"
    fi
    say "This can take a few minutes."
    [[ -x $APP/bin/python ]] || run_privileged "$PYTHON" -m venv "$APP"
    run_privileged "$APP/bin/python" -m pip install --quiet --disable-pip-version-check "$PWD"
    run_privileged mkdir -p "$(dirname "$COMMAND")"
    run_privileged ln -sfn "$APP/bin/enviroapi" "$COMMAND"
    # Kept when updating, as it can have your changes
    if [[ ! -e $CONFIG ]]; then
        run_privileged install -D -m 644 src/enviroApi/config/config.json "$CONFIG"
    fi
}

install_service() {
    step "Setting up the service"
    local group groups= text
    if [[ $kind == system ]]; then
        for group in $GROUPS_NEEDED; do
            ! getent group "$group" >/dev/null || groups+="$group "
        done
        getent passwd "$SERVICE" >/dev/null ||
            run_privileged useradd --system --user-group --no-create-home \
                --home-dir /nonexistent --shell /usr/sbin/nologin "$SERVICE"
    fi
    text=$(<"$TEMPLATE")
    text=${text//@GROUPS@/${groups% }}
    text=${text//@SETTINGS@/$SETTINGS}
    text=${text//@CONFIG@/$CONFIG}
    text=${text//@APP@/$APP}
    printf '%s\n' "$text" >"$work/service"
    if [[ $dry_run ]]; then
        cat "$work/service"
    fi
    run_privileged install -D -m 644 "$work/service" "$UNIT"
    service daemon-reload
    service enable "$SERVICE"
    # A user's services normally only run while they're logged in
    if [[ $kind == user && $(loginctl show-user "$(id -un)" -p Linger --value) != yes ]]; then
        run loginctl enable-linger
        run touch "$APP/enabled-linger"
    fi
}

# Calls the API from this Pi. The key goes through stdin, so other users can't see it
call_api() {
    printf 'X-API-Key: %s\n' "$api_key" |
        curl --silent --fail --max-time 10 -H @- "http://127.0.0.1:$port$1"
}

show_sensors() {
    local sensors
    if ! sensors=$(call_api /sensors); then
        say "It isn't answering. To see why, run: $LOG_COMMAND"
        return 1
    fi
    "$PYTHON" -c '
import json, sys
for sensor in json.load(sys.stdin)["sensors"]:
    print("  {device:<12}{status:<22}{0}".format(", ".join(sensor["variables"]), **sensor))
' <<<"$sensors"
}

show_address() {
    say ""
    if [[ $network == 127.* ]]; then
        say "Open this on the Pi: http://127.0.0.1:$port/docs"
    else
        say "Open this on a device in $network: http://$(hostname).local:$port/docs"
        say "If that doesn't work, use the Pi's address: http://$(hostname -I | awk '{print $1}'):$port/docs"
    fi
}

start_service() {
    step "Starting enviroApi"
    service restart "$SERVICE"
    if [[ $dry_run ]]; then
        return
    fi
    # Starting up the sensors takes a few seconds
    local attempt
    for ((attempt = 0; attempt < ${ENVIROAPI_START_ATTEMPTS:-60}; attempt++)); do
        if call_api / >/dev/null; then
            say "It's running. Sensors:"
            show_sensors || true
            show_address
            if [[ ${new_key:-} ]]; then
                say ""
                say "Your API key, which requests need in an X-API-Key header: $api_key"
            fi
            return
        fi
        sleep 1
    done
    fail "it didn't start. To see why, run: $LOG_COMMAND"
}

do_install() {
    "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 9))' || fail "this needs Python 3.9 or newer"
    "$PYTHON" -c 'import ensurepip, venv' 2>/dev/null ||
        fail "a part of Python is missing. To add it, run: sudo apt install python3-venv"
    choose_kind
    set_locations
    check_access
    prepare_source
    check_hardware
    load_settings
    ask_settings
    check_port
    install_package
    write_settings
    install_service
    start_service
    check_groups
}

need_install() {
    find_kind || fail "enviroApi isn't installed. Run ./setup.sh first"
    set_locations
    check_access
}

do_configure() {
    need_install
    prepare_source
    load_settings
    ask_settings
    check_port
    write_settings
    start_service
    check_groups
}

do_restart() {
    need_install
    load_settings
    start_service
}

do_status() {
    if ! find_kind; then
        say "enviroApi isn't installed. To install it, run ./setup.sh"
        return
    fi
    set_locations
    check_access
    load_settings
    say "Installed for: $kind"
    say "Service: $(service_is active || true)"
    say "Starts with the Pi: $(service_is enabled || true)"
    show_sensors || return 1
    show_address
    check_groups
}

do_uninstall() {
    need_install
    say "This removes the $kind install of enviroApi: its program, service and settings."
    if [[ ! $yes ]] && ! confirm "Continue?" n; then
        say "Nothing was changed."
        return
    fi
    if [[ -e $APP && ! -e $APP/pyvenv.cfg ]]; then
        fail "$APP isn't an enviroApi install, so it wasn't deleted"
    fi
    step "Removing enviroApi"
    if [[ -e $UNIT ]]; then
        service disable --now "$SERVICE"
        run_privileged rm -f -- "$UNIT"
        service daemon-reload
    fi
    [[ ! -e $APP/enabled-linger ]] || run loginctl disable-linger
    [[ ! -L $COMMAND ]] || run_privileged rm -f -- "$COMMAND"
    run_privileged rm -rf -- "$APP"
    run_privileged rm -f -- "$SETTINGS" "$SETTINGS.bak" "$CONFIG"
    # Only deletes the folder if it's empty
    [[ ! -d $(dirname "$CONFIG") ]] ||
        run_privileged rmdir --ignore-fail-on-non-empty -- "$(dirname "$CONFIG")"
    local account=
    if [[ $kind == system ]] && getent passwd "$SERVICE" >/dev/null; then
        account=1
    fi
    if [[ -e $STATE ]]; then
        step "Saved history"
        if confirm "Also delete your saved readings in $STATE? This can't be undone" n; then
            run_privileged rm -rf -- "$STATE"
        else
            say "Kept your saved readings in $STATE"
            # Installing again gives them back to the service
            [[ ! $account ]] || run_privileged chown -R root:root "$STATE"
        fi
    fi
    [[ ! $account ]] || run_privileged userdel "$SERVICE"
    say ""
    say "Removed. This folder, and the Pi's I2C and SPI settings, weren't changed."
}

[[ ! $dry_run ]] || say "Dry run: nothing will be changed."
"do_$action"
