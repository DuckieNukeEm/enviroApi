"""The enviroapi command, which serves the API to the networks it's told to"""

import ipaddress
import logging
from typing import Optional

import uvicorn
from starlette.responses import JSONResponse

from enviroApi.api import app
from enviroApi.config import DataLogger, Logger
from enviroApi.options import parse_options


class RestrictNetwork:
    """Refuses requests from outside network. This Pi itself is always allowed"""

    def __init__(self, app, network: ipaddress.IPv4Network):
        self.app = app
        self.network = network

    def _is_allowed(self, client) -> bool:
        try:
            address = ipaddress.ip_address(client[0])
        except (TypeError, ValueError):
            return False
        return address.is_loopback or address in self.network

    async def __call__(self, scope, receive, send) -> None:
        # lifespan is the server starting and stopping, not a request
        if scope["type"] == "lifespan" or self._is_allowed(scope.get("client")):
            await self.app(scope, receive, send)
        elif scope["type"] == "http":
            response = JSONResponse(
                {"detail": "Your address is not in the allowed network"}, 403
            )
            await response(scope, receive, send)
        else:
            await send({"type": "websocket.close", "code": 1008})


def bind_address(network: ipaddress.IPv4Network) -> str:
    """A server can't listen on a range, so RestrictNetwork checks who connects"""
    return "127.0.0.1" if network.is_loopback else "0.0.0.0"


def main(arguments: Optional[list] = None) -> None:
    options = parse_options(arguments)
    # Otherwise every reading is logged, which adds up when they're scheduled
    logging.getLogger().setLevel(logging.INFO)
    DataLogger.setLevel(logging.WARNING)
    Logger.info("Allowing connections from this Pi and %s", options.network)
    app.state.options = options
    uvicorn.run(
        RestrictNetwork(app, options.network),
        host=bind_address(options.network),
        port=options.port,
        # Otherwise a request could claim to be from another address
        proxy_headers=False,
        ssl_certfile=options.https_certificate,
        ssl_keyfile=options.https_key,
    )


if __name__ == "__main__":
    main()
