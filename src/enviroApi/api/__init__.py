import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime
from enum import Enum
from threading import Lock
from typing import Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict

from enviroApi.background import Repeater
from enviroApi.config import Logger, Variable_Units, retrieve_config
from enviroApi.data import SensorData, Values
from enviroApi.data.history import History
from enviroApi.hardware.sensors import READ_ERRORS, Sensors
from enviroApi.math import sensor_calculation
from enviroApi.options import Options, hash_key, parse_options

GAS_DEFAULT_SECONDS = 86400  # 1 day
MAX_ON_SECONDS = 31536000  # 1 year
HISTORY_MAX_ROWS = 10000
CONFIRM_SECONDS = 60
UNITS = Variable_Units()
ENDPOINTS = {
    "CPU": ["/cpu"],
    "BME280": ["/temperature", "/pressure", "/humidity"],
    "LTR559": ["/light"],
    "MICS6814": ["/gas"],
    "PMS5003": ["/particles"],
    "SGP30": ["/air-quality"],
    "Microphone": ["/noise"],
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Connects to the hardware when the server starts, rather than on import"""
    state = app.state
    options = getattr(state, "options", None) or parse_options([])
    config = retrieve_config(options.config)
    if options.altitude is not None:
        config = replace(config, altitude=options.altitude)
    if options.noise:
        config = replace(config, enable_noise=True)
    state.api_key_hash = options.api_key_hash
    state.sensors = Sensors(config)
    state.sensor_data = SensorData()
    state.calculation = sensor_calculation(config)
    # Requests run in threads, but the sensors share one I2C bus
    state.sensor_lock = Lock()
    state.history = _open_history(options)
    state.delete_code = DeleteCode()
    display = _open_display() if options.lcd else None

    repeaters = []
    if state.history:
        repeaters.append(
            Repeater("Saving history", options.log_interval, lambda: _log(state))
        )
    if display:
        repeaters.append(
            Repeater("LCD", options.lcd_refresh, lambda: _refresh(state, display))
        )
    for repeater in repeaters:
        repeater.start()
    try:
        yield
    finally:
        for repeater in repeaters:
            repeater.stop()
        if UNITS.nh3 in state.sensors.available:
            state.sensors.gas_heater.turn_off()
        if display:
            display.turn_off()
        if state.history:
            state.history.close()


class DeleteCode:
    """The code that confirms deleting the history. It works once, for a short time"""

    def __init__(self):
        self._lock = Lock()
        self._code = None
        self._expires = 0.0

    def create(self) -> str:
        """Returns a new code, which replaces the previous one"""
        with self._lock:
            self._code = secrets.token_hex(4)
            self._expires = time.monotonic() + CONFIRM_SECONDS
            return self._code

    def use(self, code: str) -> bool:
        """Returns whether code is right and in time. If so, it can't be used again"""
        with self._lock:
            if self._code is None or time.monotonic() > self._expires:
                return False
            code = code.strip().lower()
            if not secrets.compare_digest(code.encode(), self._code.encode()):
                return False
            self._code = None
            return True


def _open_history(options: Options) -> Optional[History]:
    if options.db is None:
        return None
    try:
        return History(options.db, options.keep_days)
    except (OSError, sqlite3.Error) as error:
        Logger.error("Not saving history, can't open %s: %s", options.db, error)
        return None


def _open_display():
    try:
        # Imported here, so the API doesn't need the LCD's drivers unless it's on
        from enviroApi.hardware.display import Display

        return Display()
    except (Exception, SystemExit) as error:
        # gpiodevice raises SystemExit when it can't get a pin
        Logger.error("LCD unavailable: %s", error)
        return None


def _observe_available(state) -> tuple:
    """Takes a reading from every working sensor. Returns them and the failed devices"""
    with state.sensor_lock:
        readings, failed = state.sensors.observe_available()
        for reading in readings:
            state.sensor_data.add(reading)
    return readings, failed


def _log(state) -> None:
    readings, _ = _observe_available(state)
    state.history.add(readings)


def _refresh(state, display) -> None:
    readings, failed = _observe_available(state)
    values = {reading.name: reading.value for reading in readings}
    if UNITS.temperature in values and UNITS.cpu in values:
        values[UNITS.temperature] = state.calculation.adjust_temperature(
            values[UNITS.temperature], values[UNITS.cpu]
        )
    values.update({name: None for device in failed for name in device.variables})
    display.show(
        [
            (name, values[name], unit)
            for name, unit in UNITS.Dict.items()
            if name in values
        ]
    )


def _check_api_key(
    request: Request,
    key: Optional[str] = Depends(
        APIKeyHeader(
            name="X-API-Key",
            auto_error=False,
            description="Only needed if the server was given a key",
        )
    ),
) -> None:
    expected = request.app.state.api_key_hash
    if expected and not secrets.compare_digest(hash_key(key or ""), expected):
        raise HTTPException(401, "Missing or wrong X-API-Key header")


app = FastAPI(
    title="enviroApi",
    description="Readings from the sensors on an Enviro+. **This is not a safety "
    "device**: don't use it in place of a smoke, gas or carbon monoxide alarm.",
    lifespan=lifespan,
)
router = APIRouter(
    dependencies=[Depends(_check_api_key)],
    responses={
        401: {"description": "The API key is missing or wrong"},
        503: {"description": "The sensor is missing, disabled or can't be read"},
    },
)


@app.get("/")
async def root():
    """Shows that the API is running. It never needs an API key"""
    return {"message": "What you want?"}


@router.get("/temperature")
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

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "pressure",
                "value": 1013.2,
                "unit": "hPa",
                "timestamp": "2026-12-29 10:15:00.123456",
            }
        }
    )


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
        except READ_ERRORS as error:
            Logger.error("Failed to read the %s: %s", label, error)
            raise HTTPException(503, f"Failed to read the {label}")
        for reading in readings:
            state.sensor_data.add(reading)
    return [reading.to_dict() for reading in readings]


@router.get("/cpu", response_model=Reading)
def cpu_temperature(request: Request) -> dict:
    """Returns the temperature of the Raspberry Pi's CPU"""
    return _observe(request, "CPU temperature", "cpu", UNITS.cpu)[0]


@router.get("/pressure", response_model=Reading)
def pressure(request: Request) -> dict:
    """Returns the air pressure, not adjusted for altitude"""
    return _observe(request, "Pressure sensor (BME280)", "pressure", UNITS.pressure)[0]


@router.get("/humidity", response_model=Reading)
def humidity(request: Request) -> dict:
    """Returns the relative humidity, not corrected for the CPU's heat"""
    return _observe(request, "Humidity sensor (BME280)", "humidity", UNITS.humidity)[0]


@router.get("/light", response_model=Reading)
def light(request: Request) -> dict:
    """Returns the light level"""
    return _observe(request, "Light sensor (LTR559)", "light", UNITS.light)[0]


@router.get("/particles", response_model=Readings)
def particles(request: Request) -> dict:
    """Returns the PM1, PM2.5 and PM10 particle levels"""
    names = (UNITS.pm01, UNITS.pm025, UNITS.pm10)
    return {
        "readings": _observe(request, "Particle sensor (PMS5003)", "particle", *names)
    }


@router.get("/air-quality", response_model=Readings)
def air_quality(request: Request) -> dict:
    """Returns the equivalent CO2 and volatile organic compound levels"""
    names = (UNITS.co2, UNITS.voc)
    return {
        "readings": _observe(request, "Air quality sensor (SGP30)", "eco2_tvoc", *names)
    }


class AllReadings(Readings):
    failed: list[str]


@router.get("/readings", response_model=AllReadings)
def all_readings(request: Request) -> dict:
    """Returns a fresh reading from every working sensor that's on

    One that can't be read is listed in failed, and doesn't stop the others.
    """
    readings, failed = _observe_available(request.app.state)
    return {
        "readings": [reading.to_dict() for reading in readings],
        "failed": [device.name for device in failed],
    }


class SensorInfo(BaseModel):
    device: str
    available: bool
    status: str
    variables: list[str]
    endpoints: list[str]


class SensorList(BaseModel):
    sensors: list[SensorInfo]


@router.get("/sensors", response_model=SensorList)
def list_sensors(request: Request) -> dict:
    """Lists every sensor this project knows, and whether it started with the server

    It takes no readings. Gas and noise count as available while they're turned off.
    """
    return {
        "sensors": [
            {**device, "endpoints": ENDPOINTS.get(device["device"], [])}
            for device in request.app.state.sensors.list_devices()
        ]
    }


class Climate(BaseModel):
    temperature: Reading
    humidity: Reading
    dew_point: Reading
    sea_level_pressure: Reading
    altitude: float


@router.get("/climate", response_model=Climate)
def climate(request: Request) -> dict:
    """Returns temperature and humidity corrected for the CPU's heat, the dew point,
    and the pressure adjusted from the configured altitude (in metres) to sea level
    """
    state = request.app.state
    sensors = state.sensors
    if not sensors.available.issuperset((UNITS.temperature, UNITS.cpu)):
        raise HTTPException(503, "Climate needs the BME280 and the CPU temperature")
    calculation = state.calculation
    with state.sensor_lock:
        try:
            raw = [
                sensors.observe_temperature_sensor()[0],
                sensors.observe_humidity_sensor()[0],
                sensors.observe_pressure_sensor()[0],
                sensors.observe_cpu_sensor()[0],
            ]
            raw_temp, raw_humidity, raw_pressure, cpu = [r.value for r in raw]
            temp = calculation.adjust_temperature(raw_temp, cpu)
            humidity = calculation.adjust_humidity(raw_temp, raw_humidity, temp)
            # Fails if the humidity is 0, which only a faulty sensor reports
            dew_point = calculation.dew_point(temp, humidity)
        except READ_ERRORS as error:
            Logger.error("Failed to read the climate: %s", error)
            raise HTTPException(503, "Failed to read the climate sensors")
        for reading in raw:
            state.sensor_data.add(reading)

    def result(name: str, value: float, unit: str) -> dict:
        return Values(value, unit, name, raw[0].timestamp).to_dict()

    return {
        "temperature": result("temperature", temp, UNITS.temperature_unit),
        "humidity": result("humidity", humidity, UNITS.humidity_unit),
        "dew_point": result("dew_point", dew_point, UNITS.temperature_unit),
        "sea_level_pressure": result(
            "sea_level_pressure",
            calculation.sea_level_pressure(raw_pressure, temp),
            UNITS.pressure_unit,
        ),
        "altitude": calculation.config.altitude,
    }


SensorName = Enum("SensorName", {name: name for name in UNITS.variables}, type=str)


class SavedReading(BaseModel):
    time: datetime
    value: float


class SavedReadings(BaseModel):
    sensor: str
    unit: str
    readings: list[SavedReading]


@router.get("/history", response_model=SavedReadings)
def history(
    request: Request,
    sensor: SensorName,
    start: Optional[datetime] = Query(
        None, description="Earliest time, such as 2026-12-29T10:00:00Z"
    ),
    end: Optional[datetime] = Query(None, description="Latest time"),
    limit: int = Query(1000, gt=0, le=HISTORY_MAX_ROWS),
) -> dict:
    """Returns saved readings, oldest first, with times in UTC

    With start, they're the first ones from then on. Otherwise they're the most recent.
    A start or end without a time zone is in the Pi's local time. Values are as
    measured, not corrected for the CPU's heat.
    """
    saved = request.app.state.history
    if saved is None:
        raise HTTPException(503, "History is not being saved")
    try:
        rows = saved.query(sensor.value, start, end, limit)
    except sqlite3.Error as error:
        Logger.error("Failed to read the history: %s", error)
        raise HTTPException(503, "Failed to read the history")
    except (OverflowError, ValueError, OSError):
        raise HTTPException(422, "start or end is out of range")
    return {
        "sensor": sensor.value,
        "unit": UNITS.Dict[sensor.value],
        "readings": [{"time": when, "value": value} for when, value in rows],
    }


class HistoryDeletion(BaseModel):
    deleted: bool
    confirm: Optional[str] = None
    expires_in_seconds: Optional[int] = None


@router.delete(
    "/history",
    response_model=HistoryDeletion,
    responses={
        202: {"description": "Nothing is deleted yet. Repeat with the confirm code"},
        400: {"description": "The confirm code is wrong, used or expired"},
    },
)
def delete_history(
    request: Request,
    response: Response,
    confirm: Optional[str] = Query(
        None, description="The code from calling this without one, within 60 seconds"
    ),
) -> dict:
    """Permanently deletes every saved reading, after you confirm it

    The first call deletes nothing, and returns a code. Call it again within 60 seconds
    with confirm set to that code. Saving then continues in a new, empty database.
    """
    state = request.app.state
    if state.history is None:
        raise HTTPException(503, "History is not being saved")
    if confirm is None:
        response.status_code = 202
        return {
            "deleted": False,
            "confirm": state.delete_code.create(),
            "expires_in_seconds": CONFIRM_SECONDS,
        }
    if not state.delete_code.use(confirm):
        raise HTTPException(
            400, "Nothing was deleted: the confirm code is wrong, used or expired"
        )
    try:
        state.history.delete()
    except (OSError, sqlite3.Error) as error:
        Logger.error("Failed to delete the history: %s", error)
        raise HTTPException(503, "Failed to delete the history")
    return {"deleted": True}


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


@router.post("/gas", response_model=GasStatus)
def turn_on_gas(
    request: Request,
    duration: int = Query(
        GAS_DEFAULT_SECONDS,
        gt=0,
        le=MAX_ON_SECONDS,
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


@router.delete("/gas", response_model=GasStatus)
def turn_off_gas(request: Request) -> dict:
    """Turns off the gas sensor now. It has to warm up again next time"""
    heater = _gas_sensors(request).gas_heater
    try:
        heater.turn_off()
    except (OSError, RuntimeError) as error:
        Logger.error("Failed to turn off the gas heater: %s", error)
        raise HTTPException(503, "Failed to turn off the gas sensor")
    return heater.status()


@router.get("/gas", response_model=GasReadings)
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


class NoiseStatus(BaseModel):
    on: bool
    off_in_seconds: Optional[int]


class NoiseReadings(NoiseStatus):
    readings: list[Reading]


def _microphone(request: Request):
    sensors = request.app.state.sensors
    if UNITS.noise not in sensors.available:
        raise HTTPException(503, "Microphone is not available")
    return sensors.microphone


@router.post("/noise", response_model=NoiseStatus)
def turn_on_noise(
    request: Request,
    duration: Optional[int] = Query(
        None,
        gt=0,
        le=MAX_ON_SECONDS,
        description="Seconds to stay on. Without it, stays on until it's turned off",
    ),
) -> dict:
    """Turns on the microphone. This only works if it was allowed during setup"""
    microphone = _microphone(request)
    microphone.turn_on(duration)
    return microphone.status()


@router.delete("/noise", response_model=NoiseStatus)
def turn_off_noise(request: Request) -> dict:
    """Turns off the microphone, until it's turned on or the server restarts"""
    microphone = _microphone(request)
    # Waits for a reading in progress, so nothing is listening after this
    with request.app.state.sensor_lock:
        microphone.turn_off()
    return microphone.status()


@router.get("/noise", response_model=NoiseReadings)
def noise(request: Request) -> dict:
    """Returns the microphone's state, and how loud it is now (in dBA) if it's on

    The level is an estimate, over half a second. Sound isn't recorded.
    """
    state = request.app.state
    microphone = _microphone(request)
    readings = []
    with state.sensor_lock:
        status = microphone.status()
        if status["on"]:
            try:
                readings = state.sensors.observe_noise_sensor()
            except READ_ERRORS as error:
                Logger.error("Failed to read the microphone: %s", error)
                raise HTTPException(503, "Failed to read the microphone")
            for reading in readings:
                state.sensor_data.add(reading)
    return {**status, "readings": [reading.to_dict() for reading in readings]}


app.include_router(router)
