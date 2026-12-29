#!/usr/bin/env bash
# Installs, changes, checks or removes the enviroApi service. See docs/install.md
set -euo pipefail

usage() {
    cat <<'TEXT'
Usage: ./setup.sh [install|configure|status|uninstall] [--dry-run] [--yes]

  install     Install enviroApi and start it, now and whenever the Pi starts (default)
  configure   Change the settings, and restart
  status      Show whether it's running, and which sensors it found
  uninstall   Remove it

  --dry-run   Show what would be done, without changing anything
  --yes       Accept the suggested answers without asking
TEXT
}

cd "$(dirname "${BASH_SOURCE[0]}")"
PROJECT=$PWD
SERVICE=enviroapi
# The tests change these, so they don't touch the real system
SETTINGS=${ENVIROAPI_SETTINGS:-/etc/default/enviroapi}
UNIT=${ENVIROAPI_UNIT:-/etc/systemd/system/enviroapi.service}
STATE=${ENVIROAPI_STATE:-/var/lib/enviroapi}
MAX_KEEP_DAYS=36500

action=install
dry_run=
yes=
for argument in "$@"; do
    case $argument in
        install | configure | status | uninstall) action=$argument ;;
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
    if message=$(PYTHONPATH="$PROJECT/src" PYTHONDONTWRITEBYTECODE=1 \
        python3 -m enviroApi.options "$@" 2>&1); then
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

find_virtualenv() {
    if [[ -n ${VIRTUAL_ENV:-} ]]; then
        VENV=$VIRTUAL_ENV
    elif [[ -x $HOME/.virtualenvs/pimoroni/bin/python ]]; then
        VENV=$HOME/.virtualenvs/pimoroni
    else
        VENV=$HOME/.virtualenvs/enviroapi
    fi
}

suggest_network() {
    local device address
    device=$(ip -4 route show default 2>/dev/null | awk '{print $5; exit}') || true
    [[ -n $device ]] || return 0
    address=$(ip -4 -o addr show dev "$device" 2>/dev/null | awk '{print $4; exit}') || true
    [[ -n $address ]] || return 0
    python3 -c 'import ipaddress, sys; print(ipaddress.IPv4Network(sys.argv[1], False))' \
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
    lcd=n lcd_refresh=60
    settings_exist=
    if [[ ! -e $SETTINGS ]]; then
        local suggested
        suggested=$(suggest_network)
        network=${suggested:-$network}
        return
    fi
    settings_exist=1
    say "Reading your current settings from $SETTINGS (needs sudo, as only root can read it)"
    local contents name value
    contents=$(sudo cat "$SETTINGS") || fail "could not read $SETTINGS"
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
        ask_option lcd_refresh "Seconds between screen updates (1 to 3600)" --lcd --lcd-refresh
    else
        lcd=n
    fi

    say ""
    say "An API key is a password that every request has to include."
    if [[ -n $api_key ]]; then
        confirm "Keep your current API key?" y || api_key=
    fi
    if [[ -z $api_key ]] && confirm "Create a new API key?" n; then
        api_key=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
        new_key=1
    fi
}

write_settings() {
    local history_options= lcd_options=
    [[ $history == n ]] || history_options="--db $db --log-interval $log_interval --keep-days $keep_days"
    [[ $lcd == n ]] || lcd_options="--lcd --lcd-refresh $lcd_refresh"
    # Keeps the comments from the example file
    while IFS= read -r line; do
        case $line in
            ENVIROAPI_NETWORK=*) line="ENVIROAPI_NETWORK=$network" ;;
            ENVIROAPI_PORT=*) line="ENVIROAPI_PORT=$port" ;;
            ENVIROAPI_ALTITUDE=*) line="ENVIROAPI_ALTITUDE=$altitude" ;;
            ENVIROAPI_HISTORY_OPTIONS=*) line="ENVIROAPI_HISTORY_OPTIONS=\"$history_options\"" ;;
            ENVIROAPI_LCD_OPTIONS=*) line="ENVIROAPI_LCD_OPTIONS=\"$lcd_options\"" ;;
            ENVIROAPI_API_KEY=*) line="ENVIROAPI_API_KEY=$api_key" ;;
        esac
        printf '%s\n' "$line"
    done <deploy/enviroapi.env >"$work/settings"

    step "Saving the settings in $SETTINGS"
    grep -E '^ENVIROAPI_' "$work/settings" | sed -E 's/(API_KEY=).+/\1(hidden)/'
    [[ ! $settings_exist ]] || run sudo cp -p "$SETTINGS" "$SETTINGS.bak"
    run sudo install -m 600 "$work/settings" "$SETTINGS"
}

check_port() {
    # When it's already running, it's this service that uses the port
    if ! systemctl is-active --quiet "$SERVICE" &&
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

enable_interface() {
    if ! command -v raspi-config >/dev/null; then
        say "Turn it on in your system's settings."
    elif confirm "Turn on $1?" y; then
        run sudo raspi-config nonint "$2" 0
        say "If the sensors aren't found, restart the Pi."
    fi
}

install_package() {
    step "Installing enviroApi in $VENV"
    [[ -x $VENV/bin/python ]] || run python3 -m venv "$VENV"
    run "$VENV/bin/python" -m pip install --quiet -e "$PROJECT"
}

install_service() {
    step "Setting up the service"
    local groups= group
    for group in i2c spi gpio dialout; do
        ! getent group "$group" >/dev/null || groups+="$group "
    done
    local text
    text=$(<deploy/enviroapi.service.in)
    text=${text//@USER@/$(id -un)}
    text=${text//@GROUPS@/${groups% }}
    text=${text//@SETTINGS@/$SETTINGS}
    text=${text//@BIN@/$VENV/bin}
    printf '%s\n' "$text" >"$work/service"
    if [[ $dry_run ]]; then
        cat "$work/service"
    fi
    run sudo install -m 644 "$work/service" "$UNIT"
    run sudo systemctl daemon-reload
    run sudo systemctl enable "$SERVICE"
}

# Calls the API from this Pi. The key goes through stdin, so other users can't see it
call_api() {
    printf 'X-API-Key: %s\n' "$api_key" |
        curl --silent --fail --max-time 10 -H @- "http://127.0.0.1:$port$1"
}

show_sensors() {
    local sensors
    if ! sensors=$(call_api /sensors); then
        say "It isn't answering. To see why, run: journalctl -u $SERVICE -n 50"
        return 1
    fi
    python3 -c '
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
    run sudo systemctl restart "$SERVICE"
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
    fail "it didn't start. To see why, run: journalctl -u $SERVICE -n 50"
}

do_install() {
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || fail "this needs Python 3.9 or newer"
    check_hardware
    load_settings
    ask_settings
    check_port
    install_package
    write_settings
    install_service
    start_service
}

do_configure() {
    [[ -e $UNIT ]] || fail "enviroApi isn't installed. Run ./setup.sh first"
    load_settings
    ask_settings
    check_port
    write_settings
    start_service
}

do_status() {
    if [[ ! -e $UNIT ]]; then
        say "enviroApi isn't installed. To install it, run ./setup.sh"
        return
    fi
    load_settings
    say "Service: $(systemctl is-active "$SERVICE" || true)"
    say "Starts with the Pi: $(systemctl is-enabled "$SERVICE" 2>/dev/null || true)"
    show_sensors || return 1
    show_address
}

do_uninstall() {
    say "This removes the enviroApi service, its settings and its Python package."
    if [[ ! $yes ]] && ! confirm "Continue?" n; then
        say "Nothing was changed."
        return
    fi
    step "Removing the service"
    if [[ -e $UNIT ]]; then
        run sudo systemctl disable --now "$SERVICE"
        run sudo rm -f -- "$UNIT"
        run sudo systemctl daemon-reload
    else
        say "It isn't installed"
    fi
    run sudo rm -f -- "$SETTINGS" "$SETTINGS.bak"
    if [[ -x $VENV/bin/python ]]; then
        run "$VENV/bin/python" -m pip uninstall --quiet --yes enviroApi
    fi
    if sudo test -e "$STATE"; then
        step "Saved history"
        if confirm "Also delete your saved readings in $STATE? This can't be undone" n; then
            run sudo rm -rf -- "$STATE"
        else
            say "Kept your saved readings in $STATE"
        fi
    fi
    say ""
    say "Not removed: this folder, the Python environment in $VENV (other projects may"
    say "use it), and the Pi's I2C and SPI settings."
}

[[ $EUID -ne 0 ]] || fail "run this as your normal user, without sudo. It asks for sudo when it needs it"
[[ ! $dry_run ]] || say "Dry run: nothing will be changed."
find_virtualenv
"do_$action"
