from sgp30 import SGP30
from smbus2 import SMBus
from ltr559 import LTR559
from enviroplus import gas
from bme280 import BME280
from pms5003 import PMS5003, ReadTimeoutError, ChecksumMismatchError
from enviroApi.config import Config, Variable_Units, Logger
from enviroApi.data import SensorData
import logging
from subprocess import PIPE, Popen


class Sensors:
    def __init__(
        self,
        config: Config,
        log: logging,
        variable_units: Variable_Units = Variable_Units(),
        SensorData: SensorData = SensorData(),
    ):
        # Create a BME280 instance
        Logger.debug("init Sensor Class")
        self.config = config
        self.logger = log
        self._sensor_intilization()
        self.var_unit = variable_units
        self.Data = SensorData

    def _sensor_intilization(self):
        self._inable_cpu_temp()
        self._enable_bme280()
        self._enable_particle_sensor()
        self._enable_light_sensor()
        self._enable_ec02_vox_sensor()
        self._enable_gas_sensor()

    def _enable_cpu_temp(self):
        # Get the temperature of the CPU for compensation
        self.Data.add_data(sensor=self.var_unit.cpu, value=0.00)

    def _enable_bm280(self):
        self.bme280 = BME280(i2c_dev=SMBus(1))
        self.Data.add_data(sensor=self.var_unit.temprature, value=0.00)
        self.Data.add_data(sensor=self.var_unit.humidiity, value=0.00)
        self.Data.add_data(sensor=self.var_unit.pressure, value=0.00)

    def _enable_particle_sensor(self):
        """Import sensor for use with the enviropi particle size seneor"""
        if self.config.enable_particle_sensor:
            self.pms5003 = PMS5003()
            self.Data.add_data(sensor=self.var_unit.pm1, value=0.00)
            self.Data.add_data(sensor=self.var_unit.pm25, value=0.00)
            self.Data.add_data(sensor=self.var_unit.pm10, value=0.00)

    def _enable_ec02_vox_sensor(self):
        if self.config.enable_eco2_tvoc:
            self.spg30 = SGP30()
            self.Data.add_data(sensor=self.var_unit.co2, value=0.00)
            self.Data.add_data(sensor=self.var_unit.voc, value=0.00)

    def _enable_gas_sensor(self):
        if self.config.enable_oxi_redux_nh3:
            self.gas_sensor = gas
            self.Data.add_data(sensor=self.var_unit.reducing, value=0.00)
            self.Data.add_data(sensor=self.var_unit.oxidising, value=0.00)
            self.Data.add_data(sensor=self.var_unit.nh3, value=0.00)

    def _enable_light_sensor(self):
        self.ltr559 = LTR559()
        self.Data.add_data(sensor=self.var_unit.light, value=0.00)

    def _enable_sound_sensor(self):
        pass

    def scan_sensors(self):
        self.scan_cpu_sensor()
        self.scan_temperature_sensor()
        self.scan_pressure_sensor()
        self.scan_humidity_sensor()
        if self.config.enable_proxy_sensory:
            self.scan_light_sensor()
        if self.config.enable_oxi_redux_nh3:
            self.scan_gas_sensor()
        if self.config.enable_particle_sensor:
            self.scan_particle_sensor
        if self.config.enable_eco2_tvoc:
            self.scan_eco2_tvoc_sensor()
        if self.config.enable_noise:
            # TO DO need to implement a class to connect noise sensors
            pass

    def read_sensors(self) -> list:
        return_list = (
            self.read_cpu_sensor()
            + self.read_temperature_sensor()
            + self.read_pressure_sensor()
            + self.read_humiditiy_sensor()
        )
        if self.config.enable_proxy_sensory:
            return_list += [self.read_light_sensor()]
        if self.config.enable_oxi_redux_nh3:
            return_list += [*self.read_gas_sensor()]
        if self.config.enable_particle_sensor:
            return_list += [*self.read_particle_sensor()]
        if self.config.enable_eco2_tvoc:
            return_list += [*self.read_eco2_tvoc_sensor()]
        if self.config.enable_noise:
            pass
        return return_list

    def observe_sensors(self) -> list:
        self.scan_sensors()
        return self.read_sensors()

    def scan_cpu_sensor(self) -> None:
        process = Popen(
            ["vcgencmd", "measure_temp"], stdout=PIPE, universal_newlines=True
        )
        output, _error = process.communicate()
        start_ind = output.index("=") + 1
        end_ind = output.rindex("'")
        self.Data.add_data(
            sensor=self.var_unit.cpu, value=float(output[start_ind:end_ind])
        )

    def read_cpu_sensor(self) -> list:
        return [self.Data.get_log(self.var_unit.cpu)]

    def observe_cpu_sensor(self) -> list:
        self.scan_cpu_sensor()
        return self.read_cpu_sensor()

    def scan_light_sensor(self):
        self.Data.add_data(sensor=self.var_unit.light, value=self.ltr559.get_lux())

    def read_light_senor(self) -> list:
        return [self.Data.get_log(self.var_unit.light)]

    def observe_light_sensor(self) -> list:
        self.scan_light_sensor()
        return self.read_light_sensor()

    def scan_humidity_sensor(self):
        self.Data.add_data(
            sensor=self.var_unit.humidity, value=self.bme280.get_humidity()
        )

    def read_humiditiy_sensor(self) -> list:
        return [self.Data.get_log(self.var_unit.humidity)]

    def observe_humidity_sensor(self) -> list:
        self.scan_humidity_sensor()
        return self.read_humiditiy_sensor()

    def scan_temperature_sensor(self):
        self.Data.add_data(
            sensor=self.var_unit.temperature, value=self.bme280.get_temperature()
        )

    def read_temperature_sensor(self) -> list:
        return [self.Data.get_log(self.var_unit.temperature)]

    def observe_temperature_sensor(self) -> list:
        self.scan_temperature_sensor()
        return self.read_temperature_sensor()

    def scan_pressure_sensor(self):
        self.Data.add_data(
            sensor=self.var_unit.pressure, value=self.bme280.get_pressure()
        )

    def read_pressure_sensor(self) -> list:
        return [self.Data.get_log(self.var_unit.pressure)]

    def observe_pressure_sensor(self) -> list:
        self.scan_pressure_sensor()
        return self.read_pressure_sensor()

    def scan_reducing_sensor(self):
        self.Data.add_data(
            sensor=self.var_unit.reducing, value=round(self.gas_sensor().reducing, 0)
        )

    def read_reducing_sensor(self) -> list:
        return [self.Data.get_log(self.var_unit.reducing)]

    def observe_reducing_sensor(self) -> list:
        self.scan_reducing_sensor()
        return self.read_reducing_sensor()

    def scan_oxidising_sensor(self):
        self.Data.add_data(
            sensor=self.var_unit.oxidising, value=round(self.gas_sensor().oxidising, 0)
        )

    def read_oxidising_sensor(self) -> list:
        return [self.Data.get_log(self.var_unit.oxidising)]

    def observe_oxidising_sensor(self) -> list:
        self.scan_oxidising_sensor()
        return self.read_oxidising_sensor()

    def scan_nh3_sensor(self):
        self.Data.add_data(
            sensor=self.var_unit.nh3, value=round(self.gas_sensor().nh3, 0)
        )

    def read_nh3_sensor(self) -> list:
        return [self.Data.get_log(self.var_unit.nh3)]

    def observe_nh3_sensor(self) -> list:
        self.scan_nh3_sensor()
        return self.read_nh3_sensor()

    def scan_gas_sensor(self):
        gas_data = self.gas_sensor.read_all()
        self.Data.add_data(
            sensor=self.var_unit.reducing, value=round(gas_data.reducing, 0)
        )
        self.Data.add_data(
            sensor=self.var_unit.oxidising, value=round(gas_data.oxidising, 0)
        )
        self.Data.add_data(sensor=self.var_unit.nh3, value=round(gas_data.nh3, 0))

    def read_gas_sensor(self) -> list:
        return [
            self.Data.get_log(self.var_unit.nh3),
            self.Data.get_log(self.var_unit.oxidising),
            self.Data.get_log(self.var_unit.reducing),
        ]

    def observe_gas_sensor(self) -> list:
        self.scan_gas_sensor()
        return self.read_gas_sensor()

    def scan_particle_sensor(self):
        try:
            pm_values = self.pms5003.read()
        except (ReadTimeoutError, ChecksumMismatchError):
            # logging.info("Failed to read PMS5003")
            # display_error("Particle Sensor Error")
            self.pms5003.reset()
            pm_values = self.pms5003.read()

        self.Data.add_data(sensor=self.var_unit.pm1, value=pm_values.pm_ug_per_m3(1))
        self.Data.add_data(sensor=self.var_unit.pm25, value=pm_values.pm_ug_per_m3(2.5))
        self.Data.add_data(sensor=self.var_unit.pm10, value=pm_values.pm_ug_per_m3(10))

    def read_particle_sensor(self) -> list:
        return [
            self.Data.get_log(self.var_unit.pm1),
            self.Data.get_log(self.var_unit.pm25),
            self.Data.get_log(self.var_unit.pm10),
        ]

    def observe_particle_sensor(self) -> list:
        self.scan_particle_sensor()
        return self.read_particle_sensor()

    def scan_eco2_tvoc_sensor(self):
        co2, voc = self.sgp30.command("measure_air_quality")
        self.Data.add_data(sensor=self.var_unit.co2, value=co2)
        self.Data.add_data(sensor=self.var_unit.voc, value=voc)

    def read_eco2_tvoc_sensor(self) -> list:
        return [
            self.Data.get_log(self.var_unit.co2),
            self.Data.get_log(self.var_unit.voc),
        ]

    def observe_eco2_tvoc_sensor(self) -> list:
        self.scan_eco2_tvoc_sensor()
        return self.read_eco2_tvoc_sensor()

    def scan_sound_sensor(self):
        pass

    def read_sound_sensor(self) -> list:
        pass

    def observe_sound_sensor(self) -> list:
        pass
