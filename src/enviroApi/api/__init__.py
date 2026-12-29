from contextlib import asynccontextmanager
from threading import Lock
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel

from enviroApi.config import Logger, Variable_Units, retrieve_config
from enviroApi.data import SensorData, Values
from enviroApi.hardware.sensors import Sensors
from enviroApi.math import sensor_calculation

GAS_DEFAULT_SECONDS = 86400  # 1 day
GAS_MAX_SECONDS = 31536000  # 1 year
UNITS = Variable_Units()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Connects to the hardware when the server starts, rather than on import"""
    config = retrieve_config()
    app.state.sensors = Sensors(config)
    app.state.sensor_data = SensorData()
    app.state.calculation = sensor_calculation(config)
    # Requests run in threads, but the sensors share one I2C bus
    app.state.sensor_lock = Lock()
    yield
    if app.state.sensors.var_unit.nh3 in app.state.sensors.available:
        app.state.sensors.gas_heater.turn_off()


app = FastAPI(title="enviroApi", lifespan=lifespan)


@app.get("/")
async def root():
    return {"message": "Hello World"}


@app.get("/temperature")
def temperature(request: Request) -> dict:
    """Takes a fresh reading, and returns it raw and corrected for the CPU's heat"""
    state = request.app.state
    sensors = state.sensors

    with state.sensor_lock:
        if sensors.var_unit.temperature not in sensors.available:
            raise HTTPException(503, "Temperature sensor (BME280) is not available")
        try:
            raw = sensors.observe_temperature_sensor()[0]
        except (OSError, RuntimeError) as error:
            Logger.error("Failed to read the BME280: %s", error)
            raise HTTPException(503, "Failed to read the temperature sensor (BME280)")
        state.sensor_data.add(raw)

        try:
            cpu = sensors.observe_cpu_sensor()[0]
        except (OSError, ValueError) as error:
            Logger.warning("Failed to read the CPU temperature: %s", error)
            cpu = None
        else:
            state.sensor_data.add(cpu)

    corrected = None
    if cpu is not None:
        corrected = Values(
            value=state.calculation.adjust_temperature(raw.value, cpu.value),
            unit=raw.unit,
            name=raw.name,
            timestamp=raw.timestamp,
        )

    return {
        "raw": raw.to_dict(),
        "cpu_corrected": corrected.to_dict() if corrected else None,
        "cpu": cpu.to_dict() if cpu else None,
    }


class Reading(BaseModel):
    name: str
    value: float
    unit: str
    timestamp: str


class Readings(BaseModel):
    readings: list[Reading]


def _observe(request: Request, label: str, sensor: str, *names: str) -> list[dict]:
    """Takes fresh readings with Sensors.observe_<sensor>_sensor, and stores them

    names are the variables the sensor provides. Responds 503 if they're unavailable.
    """
    state = request.app.state
    if not state.sensors.available.issuperset(names):
        raise HTTPException(503, f"{label} is not available")
    with state.sensor_lock:
        try:
            readings = getattr(state.sensors, f"observe_{sensor}_sensor")()
        except (OSError, RuntimeError, ValueError) as error:
            Logger.error("Failed to read the %s: %s", label, error)
            raise HTTPException(503, f"Failed to read the {label}")
        for reading in readings:
            state.sensor_data.add(reading)
    return [reading.to_dict() for reading in readings]


@app.get("/cpu", response_model=Reading)
def cpu_temperature(request: Request) -> dict:
    """Returns the temperature of the Raspberry Pi's CPU"""
    return _observe(request, "CPU temperature", "cpu", UNITS.cpu)[0]


@app.get("/pressure", response_model=Reading)
def pressure(request: Request) -> dict:
    """Returns the air pressure, not adjusted for altitude"""
    return _observe(request, "Pressure sensor (BME280)", "pressure", UNITS.pressure)[0]


@app.get("/humidity", response_model=Reading)
def humidity(request: Request) -> dict:
    """Returns the relative humidity, not corrected for the CPU's heat"""
    return _observe(request, "Humidity sensor (BME280)", "humidity", UNITS.humidity)[0]


@app.get("/light", response_model=Reading)
def light(request: Request) -> dict:
    """Returns the light level"""
    return _observe(request, "Light sensor (LTR559)", "light", UNITS.light)[0]


@app.get("/particles", response_model=Readings)
def particles(request: Request) -> dict:
    """Returns the PM1, PM2.5 and PM10 particle levels"""
    names = (UNITS.pm01, UNITS.pm025, UNITS.pm10)
    return {
        "readings": _observe(request, "Particle sensor (PMS5003)", "particle", *names)
    }


@app.get("/air-quality", response_model=Readings)
def air_quality(request: Request) -> dict:
    """Returns the equivalent CO2 and volatile organic compound levels"""
    names = (UNITS.co2, UNITS.voc)
    return {
        "readings": _observe(request, "Air quality sensor (SGP30)", "eco2_tvoc", *names)
    }


class GasStatus(BaseModel):
    on: bool
    warm: bool
    warm_up_remaining_seconds: Optional[int]
    off_in_seconds: Optional[int]


class GasReadings(GasStatus):
    readings: list[Reading]


def _gas_sensors(request: Request) -> Sensors:
    sensors = request.app.state.sensors
    if sensors.var_unit.nh3 not in sensors.available:
        raise HTTPException(503, "Gas sensor is not available")
    return sensors


@app.post("/gas", response_model=GasStatus)
def turn_on_gas(
    request: Request,
    duration: int = Query(
        GAS_DEFAULT_SECONDS,
        gt=0,
        le=GAS_MAX_SECONDS,
        description="Seconds to keep the gas sensor on, including its warm up",
    ),
) -> dict:
    """Turns on the gas sensor, which then warms up. It turns off after duration.

    Calling this while it's on restarts the duration, but not the warm up.
    """
    heater = _gas_sensors(request).gas_heater
    try:
        heater.turn_on(duration)
    except (OSError, RuntimeError) as error:
        Logger.error("Failed to turn on the gas heater: %s", error)
        raise HTTPException(503, "Failed to turn on the gas sensor")
    return heater.status()


@app.get("/gas", response_model=GasReadings)
def gas(request: Request) -> dict:
    """Returns the gas sensor's state, with fresh readings if it's on"""
    sensors = _gas_sensors(request)
    status = sensors.gas_heater.status()
    readings = []
    if status["on"]:
        with request.app.state.sensor_lock:
            try:
                readings = sensors.observe_gas_sensor()
            except (OSError, RuntimeError) as error:
                Logger.error("Failed to read the gas sensor: %s", error)
                raise HTTPException(503, "Failed to read the gas sensor")
            for reading in readings:
                request.app.state.sensor_data.add(reading)
    return {**status, "readings": [reading.to_dict() for reading in readings]}
