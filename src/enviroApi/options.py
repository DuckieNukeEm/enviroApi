"""The options for the enviroapi command

This only uses the standard library, so setup.sh can check answers before the
package is installed: python3 -m enviroApi.options --network 192.168.1.0/24
"""

import argparse
import ipaddress
import json
import os
from dataclasses import dataclass, field
from typing import Callable, Optional

API_KEY_VARIABLE = "ENVIROAPI_API_KEY"
DEFAULT_NETWORK = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_SECONDS = 60
MAX_SECONDS = 3600  # 1 hour
DEFAULT_KEEP_DAYS = 365


def _api_key() -> Optional[str]:
    return os.environ.get(API_KEY_VARIABLE) or None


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
    # Not a command line option, because other users can see those
    api_key: Optional[str] = field(default_factory=_api_key, repr=False)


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
            json.load(file)
    except OSError as error:
        raise argparse.ArgumentTypeError(f"can't read '{value}': {error.strerror}")
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"'{value}' is not valid JSON: {error}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="enviroapi",
        description="Serves readings from an Enviro+ over HTTP.",
        epilog=f"Set {API_KEY_VARIABLE} in the environment to require an API key.",
    )
    parser.add_argument(
        "--network",
        type=parse_network,
        default=DEFAULT_NETWORK,
        help="who can connect: an address, a range such as 192.168.1.0/24, or 0.0.0.0 "
        "for everyone. This Pi always can (default: %(default)s, only this Pi)",
    )
    parser.add_argument(
        "--port",
        type=_number(1, 65535),
        default=DEFAULT_PORT,
        help="port to listen on (default: %(default)s)",
    )
    parser.add_argument(
        "--config",
        type=_config_file,
        metavar="PATH",
        help="file that says which sensors to use (default: the built-in config.json)",
    )
    parser.add_argument(
        "--altitude",
        type=_number(-500, 9000, float),
        metavar="METRES",
        help="height above sea level, for sea level pressure (default: config.json's)",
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
        type=_number(1, MAX_SECONDS),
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
        type=_number(1, MAX_SECONDS),
        metavar="SECONDS",
        help=f"time between saved readings, 1 to {MAX_SECONDS}. Needs --db "
        f"(default: {DEFAULT_SECONDS})",
    )
    parser.add_argument(
        "--keep-days",
        type=_number(1, 36500),
        metavar="DAYS",
        help="how long to keep saved readings. Needs --db "
        f"(default: {DEFAULT_KEEP_DAYS})",
    )
    return parser


def parse_options(arguments: Optional[list] = None) -> Options:
    """Returns the Options for command line arguments, or exits if they're invalid"""
    parser = build_parser()
    values = vars(parser.parse_args(arguments))
    if values["lcd_refresh"] is not None and not values["lcd"]:
        parser.error("--lcd-refresh needs --lcd")
    for name in ("log_interval", "keep_days"):
        if values[name] is not None and not values["db"]:
            parser.error(f"--{name.replace('_', '-')} needs --db")
    return Options(**{k: v for k, v in values.items() if v is not None})


if __name__ == "__main__":
    parse_options()
