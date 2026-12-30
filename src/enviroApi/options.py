"""The options for the enviroapi command, which come from config.json and its arguments

This only uses the standard library, so setup.sh can check answers before the
package is installed: python3 -m enviroApi.options --network 192.168.1.0/24
"""

import argparse
import hashlib
import ipaddress
import json
import os
import re
import ssl
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

API_KEY_VARIABLE = "ENVIROAPI_API_KEY"
DEFAULT_NETWORK = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_SECONDS = 60
MAX_SECONDS = 3600  # 1 hour
DEFAULT_KEEP_DAYS = 365
BUILT_IN_CONFIG = Path(__file__).parent / "config" / "config.json"
CERTIFICATE_EXPIRED = 10  # OpenSSL's X509_V_ERR_CERT_HAS_EXPIRED
PARTIAL_CHAIN = 0x80000  # ssl.VERIFY_X509_PARTIAL_CHAIN, which needs Python 3.10


def hash_key(key: str) -> str:
    """Returns the fingerprint that's saved instead of an API key

    A fast hash is only enough because setup.sh's keys are long and random.
    """
    return hashlib.sha256(key.encode()).hexdigest()


def _api_key_hash() -> Optional[str]:
    key = os.environ.get(API_KEY_VARIABLE)
    return hash_key(key) if key else None


@dataclass(frozen=True)
class Options:
    """How the API runs. The defaults are used when it's started without enviroapi"""

    network: ipaddress.IPv4Network = ipaddress.IPv4Network(DEFAULT_NETWORK)
    port: int = DEFAULT_PORT
    config: Optional[str] = None  # None uses the built-in config.json
    altitude: Optional[float] = None  # None uses the value from config.json
    noise: bool = False  # True allows the microphone, whatever config.json says
    lcd: bool = False
    lcd_refresh: int = DEFAULT_SECONDS
    db: Optional[str] = None  # None doesn't save history
    log_interval: int = DEFAULT_SECONDS
    keep_days: int = DEFAULT_KEEP_DAYS
    https_certificate: Optional[str] = None  # None uses HTTP
    https_key: Optional[str] = None
    # Not a command line option, because other users can see those
    api_key_hash: Optional[str] = field(default_factory=_api_key_hash, repr=False)


def parse_network(value: str) -> ipaddress.IPv4Network:
    """Converts an address or range, such as 192.168.1.1/24, to a network

    0.0.0.0 means every address.
    """
    if value == "0.0.0.0":
        value = "0.0.0.0/0"
    try:
        return ipaddress.IPv4Network(value, strict=False)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{value}' is not an IPv4 address or range, such as 192.168.1.0/24"
        )


def _number(low: float, high: float, kind: type = int) -> Callable:
    def parse(value: str):
        try:
            number = kind(value)
        except ValueError:
            number = None
        if number is None or not low <= number <= high:
            raise argparse.ArgumentTypeError(
                f"'{value}' is not a number from {low} to {high}"
            )
        return number

    return parse


def _config_file(value: str) -> str:
    try:
        with open(value) as file:
            if not isinstance(json.load(file), dict):
                raise ValueError("it has to start with {")
    except OSError as error:
        raise argparse.ArgumentTypeError(f"can't read '{value}': {error.strerror}")
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"'{value}' is not valid JSON: {error}")
    return value


def _switch(value: Any) -> bool:
    if not isinstance(value, bool):
        raise argparse.ArgumentTypeError(f"'{value}' is not true or false")
    return value


def _path(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        raise argparse.ArgumentTypeError(f"'{value}' is not a file path")
    return value or None


def _key_hash(value: Any) -> Optional[str]:
    # The message leaves out the value, as it could be a key
    if value != "" and not re.fullmatch("[0-9a-f]{64}", str(value)):
        raise argparse.ArgumentTypeError(
            "this is not a key's fingerprint. To create a key, run ./setup.sh configure"
        )
    return value or None


def _from_text(parse: Callable) -> Callable:
    return lambda value: parse(str(value))


# The settings in config.json that this module checks, and the option each one sets.
# None is for those that Config reads
_port = _number(1, 65535)
_altitude = _number(-500, 9000, float)
_seconds = _number(1, MAX_SECONDS)
_days = _number(1, 36500)
FILE_SETTINGS = {
    "network": ("network", _from_text(parse_network)),
    "port": ("port", _from_text(_port)),
    "altitude": (None, _from_text(_altitude)),
    "enable_noise": (None, _switch),
    "enable_display": ("lcd", _switch),
    "lcd_refresh": ("lcd_refresh", _from_text(_seconds)),
    "enable_history": ("history", _switch),
    "history_file": ("db", _path),
    "log_interval": ("log_interval", _from_text(_seconds)),
    "keep_days": ("keep_days", _from_text(_days)),
    "api_key_hash": ("api_key_hash", _key_hash),
    "https_certificate": ("https_certificate", _path),
    "https_key": ("https_key", _path),
}


def _read_config(path: Optional[str]) -> dict:
    """Returns the options that are set in a config.json. Raises ArgumentTypeError"""
    with open(path or BUILT_IN_CONFIG) as file:
        config = json.load(file)
    values = {}
    for setting, (name, parse) in FILE_SETTINGS.items():
        if setting not in config:
            continue
        try:
            value = parse(config[setting])
        except argparse.ArgumentTypeError as error:
            raise argparse.ArgumentTypeError(
                f"{setting} in {path or BUILT_IN_CONFIG}: {error}"
            )
        if name and value is not None:
            values[name] = value
    if not values.pop("history", False):
        values.pop("db", None)
    elif "db" not in values:
        raise argparse.ArgumentTypeError("enable_history needs a history_file")
    return values


def _has_expired(certificate: str, server: ssl.SSLContext) -> bool:
    """Connects to itself in memory, as ssl has no public way to read the dates"""
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.check_hostname = False
    client.verify_flags |= PARTIAL_CHAIN
    client.load_verify_locations(certificate)
    to_server, to_client = ssl.MemoryBIO(), ssl.MemoryBIO()
    ends = (
        client.wrap_bio(to_client, to_server),
        server.wrap_bio(to_server, to_client, server_side=True),
    )
    for _ in range(3):
        for end in ends:
            try:
                end.do_handshake()
            except ssl.SSLWantReadError:
                pass
            except ssl.SSLCertVerificationError as error:
                return error.verify_code == CERTIFICATE_EXPIRED
            except ssl.SSLError:
                return False
    return False


def check_certificate(certificate: str, key: str) -> None:
    """Raises ArgumentTypeError if HTTPS can't use these files"""
    for path in (certificate, key):
        try:
            with open(path, "rb"):
                pass
        except OSError as error:
            raise argparse.ArgumentTypeError(f"can't read '{path}': {error.strerror}")
    asked = []

    def password() -> str:
        # Without this, OpenSSL waits for someone to type it
        asked.append(True)
        return "none"

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    try:
        context.load_cert_chain(certificate, key, password)
    except (ssl.SSLError, ValueError) as error:
        if asked:
            reason = "the private key needs a password, which isn't supported"
        elif getattr(error, "reason", None) == "KEY_VALUES_MISMATCH":
            reason = "the private key doesn't belong to the certificate"
        else:
            detail = getattr(error, "reason", None) or error
            reason = f"check that both are in PEM format ({detail})"
        raise argparse.ArgumentTypeError(f"can't use the HTTPS files: {reason}")
    if _has_expired(certificate, context):
        raise argparse.ArgumentTypeError(f"the certificate '{certificate}' has expired")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="enviroapi",
        description="Serves readings from an Enviro+ over HTTP.",
        epilog="Options that aren't given come from config.json. "
        f"Set {API_KEY_VARIABLE} in the environment to require an API key.",
    )
    parser.add_argument(
        "--network",
        type=parse_network,
        help="who can connect: an address, a range such as 192.168.1.0/24, or 0.0.0.0 "
        f"for everyone. This Pi always can (default: {DEFAULT_NETWORK}, only this Pi)",
    )
    parser.add_argument(
        "--port",
        type=_port,
        help=f"port to listen on (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--config",
        type=_config_file,
        metavar="PATH",
        help="file with the settings (default: the built-in config.json)",
    )
    parser.add_argument(
        "--altitude",
        type=_altitude,
        metavar="METRES",
        help="height above sea level, for sea level pressure",
    )
    parser.add_argument(
        "--noise",
        action="store_true",
        help="allow the microphone, to measure how loud it is. Sound isn't recorded",
    )
    parser.add_argument(
        "--lcd", action="store_true", help="show readings on the LCD screen"
    )
    parser.add_argument(
        "--lcd-refresh",
        type=_seconds,
        metavar="SECONDS",
        help=f"time between LCD updates, 1 to {MAX_SECONDS}. Needs --lcd "
        f"(default: {DEFAULT_SECONDS})",
    )
    parser.add_argument(
        "--db",
        metavar="PATH",
        help="file to save history in (default: history isn't saved)",
    )
    parser.add_argument(
        "--log-interval",
        type=_seconds,
        metavar="SECONDS",
        help=f"time between saved readings, 1 to {MAX_SECONDS}. Needs --db "
        f"(default: {DEFAULT_SECONDS})",
    )
    parser.add_argument(
        "--keep-days",
        type=_days,
        metavar="DAYS",
        help="how long to keep saved readings. Needs --db "
        f"(default: {DEFAULT_KEEP_DAYS})",
    )
    parser.add_argument(
        "--https-certificate",
        metavar="PATH",
        help="your certificate (PEM), to use HTTPS only. Needs --https-key",
    )
    parser.add_argument(
        "--https-key",
        metavar="PATH",
        help="the certificate's private key (PEM), without a password",
    )
    return parser


def parse_options(arguments: Optional[list] = None) -> Options:
    """Returns the Options for command line arguments, or exits if they're invalid"""
    parser = build_parser()
    given = {
        name: value
        for name, value in vars(parser.parse_args(arguments)).items()
        if value is not None and value is not False
    }
    environment = _api_key_hash()
    if environment:
        given["api_key_hash"] = environment
    try:
        values = {**_read_config(given.get("config")), **given}
        if ("https_certificate" in values) != ("https_key" in values):
            raise argparse.ArgumentTypeError(
                "HTTPS needs both the certificate and its private key"
            )
        if "https_key" in values:
            check_certificate(values["https_certificate"], values["https_key"])
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))
    needed = {"lcd_refresh": "lcd", "log_interval": "db", "keep_days": "db"}
    for name, needs in needed.items():
        if name in given and not values.get(needs):
            parser.error(f"--{name.replace('_', '-')} needs --{needs}")
    return Options(**values)


if __name__ == "__main__":
    parse_options()
