import math
import time
from threading import Event, Lock
from typing import Optional

import numpy as np
import sounddevice

DEVICE = "adau7002"
SAMPLE_RATE = 48000
MEASURE_SECONDS = 0.5
# The microphone's output jumps when it's opened, so the start isn't used
SETTLE_SECONDS = 0.3
TIMEOUT_SECONDS = 3
# The quietest level, 0 dB. The original Northcliff monitor uses this too. It makes the
# loudest possible signal 120 dB, like a typical microphone of this kind
REFERENCE = 0.000001


def a_weighting(frequencies: np.ndarray) -> np.ndarray:
    """Returns how much each frequency (in Hz) counts, to match human hearing

    Source:
        https://en.wikipedia.org/wiki/A-weighting
    """
    f2 = np.square(frequencies)
    response = (12194**2 * f2**2) / (
        (f2 + 20.6**2)
        * np.sqrt((f2 + 107.7**2) * (f2 + 737.9**2))
        * (f2 + 12194**2)
    )
    return response * 10 ** (2.0 / 20)  # so 1000 Hz counts as 1


def sound_level(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> float:
    """Returns the loudness of samples (from -1 to 1), in dBA"""
    if np.ptp(samples) == 0:
        # Even a silent room has some noise
        raise RuntimeError("The microphone only returned silence")
    window = np.hanning(len(samples))
    spectrum = np.fft.rfft((samples - np.mean(samples)) * window)
    weights = a_weighting(np.fft.rfftfreq(len(samples), 1 / sample_rate))
    power = np.sum(np.square(np.abs(spectrum) * weights))
    # Undoes the scaling of the FFT and the window
    mean_square = 2 * power / (len(samples) * np.sum(np.square(window)))
    return 10 * math.log10(mean_square / REFERENCE**2)


class Microphone:
    """Measures how loud it is. It starts on, and can be turned off

    It only listens during measure(). Sound is kept in memory until its level has been
    calculated, and never saved.

    Args:
        offset: added to every level, to correct it (in dB)
    """

    def __init__(self, offset: float = 0.0):
        self._offset = offset
        self._lock = Lock()
        self._on = True
        self._off_at: Optional[float] = None
        # Raises an error if there's no microphone. This doesn't listen
        sounddevice.check_input_settings(
            device=DEVICE, channels=1, dtype="float32", samplerate=SAMPLE_RATE
        )

    def turn_on(self, duration: Optional[float] = None) -> None:
        """Turns on for duration seconds, or until it's turned off"""
        with self._lock:
            self._on = True
            self._off_at = None if duration is None else time.monotonic() + duration

    def turn_off(self) -> None:
        with self._lock:
            self._on = False

    def status(self) -> dict:
        with self._lock:
            remaining = None
            if self._on and self._off_at is not None:
                remaining = self._off_at - time.monotonic()
                self._on = remaining > 0
            return {
                "on": self._on,
                "off_in_seconds": (
                    round(remaining) if self._on and remaining is not None else None
                ),
            }

    @property
    def is_on(self) -> bool:
        return self.status()["on"]

    def measure(self) -> float:
        """Listens briefly, and returns the loudness in dBA"""
        if not self.is_on:
            raise RuntimeError("The microphone is off")
        return sound_level(self._listen()) + self._offset

    def _listen(self) -> np.ndarray:
        settle = int(SETTLE_SECONDS * SAMPLE_RATE)
        needed = settle + int(MEASURE_SECONDS * SAMPLE_RATE)
        chunks = []
        done = Event()

        def receive(data, frames, stream_time, status):
            if not done.is_set():
                chunks.append(data[:, 0].copy())
                if sum(map(len, chunks)) >= needed:
                    done.set()

        try:
            stream = sounddevice.InputStream(
                device=DEVICE,
                channels=1,
                dtype="float32",
                samplerate=SAMPLE_RATE,
                callback=receive,
            )
            try:
                stream.start()
                # Without a timeout, a fault would block the other sensors
                finished = done.wait(TIMEOUT_SECONDS)
            finally:
                stream.abort()
                stream.close()
        except sounddevice.PortAudioError as error:
            raise RuntimeError(f"Microphone error: {error}")
        if not finished:
            raise RuntimeError("The microphone didn't respond")
        return np.concatenate(chunks)[settle:needed].astype("float64")
