import time
from threading import Event, Thread
from typing import Callable

from enviroApi.config import Logger

# Always leaves other threads a chance to use the sensors
MIN_PAUSE_SECONDS = 0.1
STOP_TIMEOUT_SECONDS = 15


class Repeater:
    """Runs action now, and then every interval seconds, in a background thread

    An error is logged, and doesn't stop later runs. If a run takes longer than
    interval, the ones it overlaps are skipped.
    """

    def __init__(self, name: str, interval: float, action: Callable[[], None]):
        self._name = name
        self._interval = interval
        self._action = action
        self._stopping = Event()
        self._thread = Thread(target=self._run, name=name, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        """Stops, after waiting for a run in progress to finish"""
        self._stopping.set()
        self._thread.join(STOP_TIMEOUT_SECONDS)

    def _run(self) -> None:
        due = time.monotonic()
        while not self._stopping.is_set():
            try:
                self._action()
            except Exception:
                Logger.exception("%s failed", self._name)
            now = time.monotonic()
            due = max(due + self._interval, now + MIN_PAUSE_SECONDS)
            self._stopping.wait(due - now)
