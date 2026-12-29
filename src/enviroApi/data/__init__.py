from enviroApi.config import Variable_Units, Logger, DataLogger
from dataclasses import dataclass, field
from datetime import datetime
import json
from typing import Optional


def ts() -> datetime:
    """helper function that returns the current timestamp

    Returns: datetime
    """
    return datetime.now()


@dataclass(frozen=True)
class Values:
    """Dataclass to hold values of sensor readings

    Args:
        value (float): value of sensor reading
        unit (str): Unit for the value stored
        name (str): name of sensors
        timestamp (datetime): when the value was read. Defaults to now
    """

    value: float
    unit: str
    name: str
    timestamp: datetime = field(default_factory=ts)

    def __repr__(self):
        return f'|{self.timestamp.strftime("%Y-%m-%d %H:%M:%S")}| {self.name} : {self.value} {self.unit}'

    def __json__(self) -> str:
        """converst the elements of Values into a json formatted string"""
        return f'{{"name" : "{self.name}", "value" : {self.value}, "unit" : "{self.unit}", "timestamp" : "{self.timestamp.strftime("%Y-%m-%d %H:%M:%S.%f")}"}}'

    def to_dict(self) -> dict:
        """Returns a dictionary of data, with the keys as the elemets of dataclass, and values as the values of this dataclass.

        Returns:
            _type_: _description_
        """
        str_repr = self.__json__()
        return json.loads(str_repr)

    def to_json(self) -> str:
        """returns a json formated string of the data stored in Values

        Returns:
            str
        """
        return self.__json__()

    def extract(self) -> dict:
        """Core API to allow a way to extract data from class Values

        Returns:
            dict
        """
        return self.to_dict()


class SensorData:
    """Class to hold data from sensors as well as historical data

    This is kept in memory, so it's limited to recent readings. enviroApi.data.history
    saves readings for longer.
    """

    def __init__(
        self,
        limit_history: int = 1000,
        chunk: int = 100,
        var_untits: Variable_Units = Variable_Units(),
    ):
        Logger.debug("init Sensor Data")
        self.var_units = var_untits
        self.limit_history = limit_history
        self.chunk = chunk
        self.data = {}
        self.history = {}

    def set_attributes(self):
        for K in self.var_units.variables:
            # setattr(self, K, 0)
            # setattr(self, K + '_hist', [])
            self.data[K] = Values(
                value=0.00, timestamp=ts(), unit="XX", name="No data available"
            )
            self.history[K] = []

    def add_data(self, sensor, value, timestamp: Optional[datetime] = None) -> None:
        self.add(
            Values(
                value=value,
                unit=self.var_units.Dict[sensor],
                name=sensor,
                timestamp=timestamp or ts(),
            )
        )

    def add(self, reading: Values) -> None:
        """Stores a reading as the latest value for its sensor, and in its history"""
        self.data[reading.name] = reading
        self.history.setdefault(reading.name, []).append(reading)
        DataLogger.info(reading.to_json())
        self._check_history(reading.name)

    def _check_history(self, sensor: str):
        """Once past limit_history, drops the oldest chunk (always keeps the newest)"""
        history = self.history[sensor]
        if len(history) > self.limit_history:
            del history[: min(self.chunk, len(history) - 1)]

    # def add_data(self, data):
    #    self.add_data(getattr(self.var_units, ))

    def add_temperature_data(self, data) -> None:
        self.add_data(self.var_units.temperature, data)

    def add_pressure_data(self, data) -> None:
        self.add_data(self.var_units.pressure, data)

    def add_humidity_data(self, data) -> None:
        self.add_data(self.var_units.humidity, data)

    def add_light_data(self, data):
        self.add_data(self.var_units.light, data)

    def add_oxidised_data(self, data):
        self.add_data(self.var_units.oxidising, data)

    def add_reduced_data(self, data):
        self.add_data(self.var_units.reducing, data)

    def add_nh3_data(self, data):
        self.add_data(self.var_units.nh3, data)

    def add_pm1_data(self, data):
        self.add_data(self.var_units.pm1, data)

    def add_pm25_data(self, data):
        self.add_data(self.var_units.pm25, data)

    def add_pm10_data(self, data):
        self.add_data(self.var_units.pm10, data)

    def add_noise_data(self, data):
        self.add_data(self.var_units.noise, data)

    def get_log(self, sensor: str) -> Values:
        """returns the most recent results for the sensor data

        Args:
            sensor (str): name of sensor to get data from

        Returns:
            Values: dataclass of values stored
        """
        return self.data.get(
            sensor,
            Values(value=0.00, timestamp=ts(), unit="XX", name="No data available"),
        )

    def get_logs(
        self,
        sensor: str,
        history_length: int = 5,
        start_index: Optional[int] = None,
        end_index: Optional[int] = None,
    ) -> list:
        """returns past readings for a sensor

        Args:
            sensor (str): sensor
            history_length (int, optional): amount of data to return. Defaults to 5.
            start_index (int, optional): index to start history at.
            end_index (int, optional): index to end history at. -1 means the newest reading.

        Details:
            Readings are always returned oldest first.
                If start_index and end_index are both populated, returns the data between
                those indexes (inclusive), or as much of it as exists.
                Otherwise returns the most recent history_length readings.

        Return
            List of Values
        """
        history = self.history.get(sensor, [])
        if start_index is not None and end_index is not None:
            if end_index == -1:
                return history[start_index:]
            if start_index > end_index:
                start_index, end_index = end_index, start_index
            return history[start_index : end_index + 1]

        return history[max(len(history) - history_length, 0) :]
