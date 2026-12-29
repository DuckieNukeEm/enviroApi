import logging
import time
from typing import Callable

from enviroApi.config import Config, Variable_Units, Logger
from enviroApi.data import Values
from enviroApi.hardware.gas_heater import GasHeater

# Readable by any user, unlike vcgencmd which needs the video group
CPU_TEMP_PATH = "/sys/class/thermal/thermal_zone0/temp"
# Time for the BME280 to finish its first measurement after being set up
BME280_SETTLE_SECONDS = 0.5


class Sensors:
    """Connects to the sensors enabled in the config.

    For each sensor:
        scan_*    takes a new reading and stores it
        read_*    returns the last stored reading(s) as a list
        observe_* does both

    A sensor that can't be set up is logged and left out of self.available,
    so the others keep working.
    """

    def __init__(
        self,
        config: Config,
        log: logging.Logger = Logger,
        variable_units: Variable_Units = Variable_Units(),
    ):
        log.debug("init Sensor Class")
        self.config = config
        self.logger = log
        self.var_unit = variable_units
        self.Data = {}
        self.available = set()
        self._sensor_initialization()

    def _sensor_initialization(self):
        units = self.var_unit
        self._enable(self._enable_cpu_temp, units.cpu)
        self._enable(
            self._enable_bme280, units.temperature, units.pressure, units.humidity
        )
        if self.config.enable_proxy_sensor:
            self._enable(self._enable_light_sensor, units.light)
        if self.config.enable_oxi_redux_nh3:
            self._enable(
                self._enable_gas_sensor, units.reducing, units.oxidising, units.nh3
            )
        if self.config.enable_particle_sensor:
            self._enable(
                self._enable_particle_sensor, units.pm01, units.pm025, units.pm10
            )
        if self.config.enable_eco2_tvoc:
            self._enable(self._enable_eco2_tvoc_sensor, units.co2, units.voc)
        # TO DO need to implement a class to connect noise sensors

    def _enable(self, setup: Callable[[], None], *names: str) -> None:
        """Runs a sensor's setup, and marks its readings available if it worked"""
        try:
            setup()
        except (Exception, SystemExit) as error:
            # gpiodevice raises SystemExit when it can't get a pin
            self.logger.warning("%s unavailable: %s", ", ".join(names), error)
        else:
            self.available.update(names)

    # Drivers are imported here, so a missing one only disables its own sensor

    def _enable_cpu_temp(self):
        # Get the temperature of the CPU for compensation
        self.scan_cpu_sensor()

    def _enable_bme280(self):
        from bme280 import BME280
        from smbus2 import SMBus

        self.bme280 = BME280(i2c_dev=SMBus(1))
        # The first reading after set up is not valid, so throw it away
        self.bme280.get_temperature()
        time.sleep(BME280_SETTLE_SECONDS)

    def _enable_light_sensor(self):
        from ltr559 import LTR559

        self.ltr559 = LTR559()

    def _enable_gas_sensor(self):
        from enviroplus import gas

        if not gas.available():
            raise RuntimeError("Gas sensor not connected")
        self.gas_sensor = gas
        self.gas_heater = GasHeater(self._switch_gas_heater)
        # The driver turns the heater on during set up. Keep it off until asked for
        self.gas_heater.turn_off()

    def _switch_gas_heater(self, on: bool) -> None:
        from gpiod.line import Value

        # The driver has no public way to turn the heater back on
        lines, offset = self.gas_sensor._heater
        lines.set_value(offset, Value.ACTIVE if on else Value.INACTIVE)

    def _is_active(self, name: str) -> bool:
        """Gas readings mean nothing while the heater is off, so they don't count"""
        units = self.var_unit
        if name not in self.available:
            return False
        if name in (units.reducing, units.oxidising, units.nh3):
            return self.gas_heater.is_on
        return True

    def _enable_particle_sensor(self):
        """Import sensor for use with the enviropi particle size sensor"""
        from pms5003 import PMS5003

        self.pms5003 = PMS5003()

    def _enable_eco2_tvoc_sensor(self):
        from sgp30 import SGP30

        self.sgp30 = SGP30()
        # Without this it never measures. It reports 400 ppm and 0 ppb for about 15s
        self.sgp30.command("init_air_quality")

    def _store(self, name: str, value: float) -> None:
        self.Data[name] = Values(value=value, unit=self.var_unit.Dict[name], name=name)

    def _read(self, *names: str) -> list:
        return [self.Data.get(name) for name in names]

    def scan_sensors(self) -> None:
        """Takes a new reading from every available sensor (gas only if it's on)"""
        units = self.var_unit
        scans = {
            units.cpu: self.scan_cpu_sensor,
            units.temperature: self.scan_temperature_sensor,
            units.pressure: self.scan_pressure_sensor,
            units.humidity: self.scan_humidity_sensor,
            units.light: self.scan_light_sensor,
            units.nh3: self.scan_gas_sensor,
            units.pm01: self.scan_particle_sensor,
            units.co2: self.scan_eco2_tvoc_sensor,
        }
        for name, scan in scans.items():
            if self._is_active(name):
                scan()

    def read_sensors(self) -> list:
        """Returns the last reading from every available sensor (gas only if it's on)"""
        return self._read(
            *(name for name in self.var_unit.variables if self._is_active(name))
        )

    def observe_sensors(self) -> list:
        self.scan_sensors()
        return self.read_sensors()

    def scan_cpu_sensor(self) -> None:
        with open(CPU_TEMP_PATH) as file:
            self._store(self.var_unit.cpu, int(file.read()) / 1000)

    def read_cpu_sensor(self) -> list:
        return self._read(self.var_unit.cpu)

    def observe_cpu_sensor(self) -> list:
        self.scan_cpu_sensor()
        return self.read_cpu_sensor()

    def scan_light_sensor(self) -> None:
        self._store(self.var_unit.light, self.ltr559.get_lux())

    def read_light_sensor(self) -> list:
        return self._read(self.var_unit.light)

    def observe_light_sensor(self) -> list:
        self.scan_light_sensor()
        return self.read_light_sensor()

    def scan_humidity_sensor(self) -> None:
        self._store(self.var_unit.humidity, self.bme280.get_humidity())

    def read_humidity_sensor(self) -> list:
        return self._read(self.var_unit.humidity)

    def observe_humidity_sensor(self) -> list:
        self.scan_humidity_sensor()
        return self.read_humidity_sensor()

    def scan_temperature_sensor(self) -> None:
        self._store(self.var_unit.temperature, self.bme280.get_temperature())

    def read_temperature_sensor(self) -> list:
        return self._read(self.var_unit.temperature)

    def observe_temperature_sensor(self) -> list:
        self.scan_temperature_sensor()
        return self.read_temperature_sensor()

    def scan_pressure_sensor(self) -> None:
        self._store(self.var_unit.pressure, self.bme280.get_pressure())

    def read_pressure_sensor(self) -> list:
        return self._read(self.var_unit.pressure)

    def observe_pressure_sensor(self) -> list:
        self.scan_pressure_sensor()
        return self.read_pressure_sensor()

    # The gas driver returns Ohms, but we store kOhms

    def scan_reducing_sensor(self) -> None:
        self._store(self.var_unit.reducing, self.gas_sensor.read_reducing() / 1000)

    def read_reducing_sensor(self) -> list:
        return self._read(self.var_unit.reducing)

    def observe_reducing_sensor(self) -> list:
        self.scan_reducing_sensor()
        return self.read_reducing_sensor()

    def scan_oxidising_sensor(self) -> None:
        self._store(self.var_unit.oxidising, self.gas_sensor.read_oxidising() / 1000)

    def read_oxidising_sensor(self) -> list:
        return self._read(self.var_unit.oxidising)

    def observe_oxidising_sensor(self) -> list:
        self.scan_oxidising_sensor()
        return self.read_oxidising_sensor()

    def scan_nh3_sensor(self) -> None:
        self._store(self.var_unit.nh3, self.gas_sensor.read_nh3() / 1000)

    def read_nh3_sensor(self) -> list:
        return self._read(self.var_unit.nh3)

    def observe_nh3_sensor(self) -> list:
        self.scan_nh3_sensor()
        return self.read_nh3_sensor()

    def scan_gas_sensor(self) -> None:
        gas_data = self.gas_sensor.read_all()
        self._store(self.var_unit.reducing, gas_data.reducing / 1000)
        self._store(self.var_unit.oxidising, gas_data.oxidising / 1000)
        self._store(self.var_unit.nh3, gas_data.nh3 / 1000)

    def read_gas_sensor(self) -> list:
        return self._read(
            self.var_unit.nh3, self.var_unit.oxidising, self.var_unit.reducing
        )

    def observe_gas_sensor(self) -> list:
        self.scan_gas_sensor()
        return self.read_gas_sensor()

    def scan_particle_sensor(self) -> None:
        try:
            pm_values = self.pms5003.read()
        except RuntimeError as error:
            # The driver's timeout and checksum errors are all RuntimeErrors
            self.logger.warning("Resetting PMS5003 after failed read: %s", error)
            self.pms5003.reset()
            pm_values = self.pms5003.read()

        self._store(self.var_unit.pm01, pm_values.pm_ug_per_m3(1))
        self._store(self.var_unit.pm025, pm_values.pm_ug_per_m3(2.5))
        self._store(self.var_unit.pm10, pm_values.pm_ug_per_m3(10))

    def read_particle_sensor(self) -> list:
        return self._read(self.var_unit.pm01, self.var_unit.pm025, self.var_unit.pm10)

    def observe_particle_sensor(self) -> list:
        self.scan_particle_sensor()
        return self.read_particle_sensor()

    def scan_eco2_tvoc_sensor(self) -> None:
        co2, voc = self.sgp30.command("measure_air_quality")
        self._store(self.var_unit.co2, co2)
        self._store(self.var_unit.voc, voc)

    def read_eco2_tvoc_sensor(self) -> list:
        return self._read(self.var_unit.co2, self.var_unit.voc)

    def observe_eco2_tvoc_sensor(self) -> list:
        self.scan_eco2_tvoc_sensor()
        return self.read_eco2_tvoc_sensor()

    def scan_sound_sensor(self):
        pass

    def read_sound_sensor(self) -> list:
        pass

    def observe_sound_sensor(self) -> list:
        pass
