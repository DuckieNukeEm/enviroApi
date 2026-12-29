# enviroApi
an API that is built ontop of the enviropi envirment


THe bulk of the logic was already done via this repo: https://github.com/roscoe81/enviro-monitor/tree/master
However, becuase of the setup, it wasn't really friendly to easy modification, so parsing it into seperate files, and then building it ontop of it


## Install
On a Raspberry Pi with the Enviro+ set up, inside your virtualenv:

    pip install -e '.[dev]'

## Run

    uvicorn enviroApi.api:app --port 8000
    curl http://127.0.0.1:8000/temperature

Add `--host 0.0.0.0` to reach it from other devices. There is no authentication, so only do that on a network you trust.

`/temperature` returns the `raw` reading, the `cpu` temperature, and `cpu_corrected`: the raw reading adjusted for heat from the CPU.
The correction factor (2.25) is a starting point, so check it against a real thermometer.

### Other sensors
Each request takes a fresh reading. A sensor that is missing, disabled or fails to read returns a 503.

| Endpoint | Returns |
|---|---|
| `/cpu` | CPU temperature |
| `/pressure` | Air pressure, not adjusted for altitude |
| `/humidity` | Relative humidity, not corrected for heat from the CPU |
| `/light` | Light level |
| `/particles` | PM1, PM2.5 and PM10, as a list in `readings` |
| `/air-quality` | eCO2 and TVOC, as a list in `readings` |

`/air-quality` needs an SGP30, its driver, and `enable_eco2_tvoc` set to `true` in `config.json`.
It reads 400 ppm and 0 ppb for about 15 seconds after the server starts.

### Gas sensor
The gas sensor has a heater, which stays off until you turn it on:

    curl -X POST http://127.0.0.1:8000/gas                 # on for a day (86400 seconds)
    curl -X POST 'http://127.0.0.1:8000/gas?duration=7200' # on for 2 hours
    curl http://127.0.0.1:8000/gas                         # state and readings

`duration` includes the warm up, which takes 6000 seconds. Don't rely on readings until `warm` is true.
Posting again restarts the duration without losing the warm up. The sensor also turns off when the server stops.

Sensors that can't be opened are logged as a warning and skipped. Your user needs these groups:

| Sensor | Groups |
|---|---|
| Temperature, pressure, humidity, light | `i2c` |
| Gas | `i2c`, `gpio` |
| Particles | `gpio`, `dialout` |

## Test
The tests use fake drivers, so they run without the hardware.

    pytest
