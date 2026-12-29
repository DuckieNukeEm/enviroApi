import time
from threading import Lock, Timer
from typing import Callable, Optional

from enviroApi.config import Logger

# How long the original Northcliff monitor waits before trusting gas readings
GAS_WARM_UP_SECONDS = 6000


class GasHeater:
    """Switches the gas sensor's heater on for a set time, and tracks its warm up

    Args:
        switch: turns the physical heater on (True) or off (False)
    """

    def __init__(self, switch: Callable[[bool], None]):
        self._switch = switch
        self._lock = Lock()
        self._timer: Optional[Timer] = None
        self._on_since = 0.0
        self._off_at = 0.0

    def turn_on(self, duration: float) -> None:
        """Turns the heater on, and off again after duration seconds.

        If it's already on, it stays warm and the duration restarts from now.
        """
        with self._lock:
            self._switch(True)
            now = time.monotonic()
            if self._timer is None:
                self._on_since = now
            else:
                self._timer.cancel()
            self._off_at = now + duration
            self._timer = Timer(duration, self._expire)
            self._timer.args = (self._timer,)
            self._timer.daemon = True
            self._timer.start()
        Logger.info("Gas heater on for %s seconds", duration)

    def turn_off(self) -> None:
        with self._lock:
            self._stop()

    def _expire(self, timer: Timer) -> None:
        with self._lock:
            # turn_on may have replaced this timer just as it went off
            if self._timer is timer:
                self._stop()

    def _stop(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._switch(False)
        Logger.info("Gas heater off")

    def status(self) -> dict:
        with self._lock:
            if self._timer is None:
                return {
                    "on": False,
                    "warm": False,
                    "warm_up_remaining_seconds": None,
                    "off_in_seconds": None,
                }
            now = time.monotonic()
            remaining = max(self._on_since + GAS_WARM_UP_SECONDS - now, 0)
            return {
                "on": True,
                "warm": remaining == 0,
                "warm_up_remaining_seconds": round(remaining),
                "off_in_seconds": round(max(self._off_at - now, 0)),
            }

    @property
    def is_on(self) -> bool:
        return self.status()["on"]
