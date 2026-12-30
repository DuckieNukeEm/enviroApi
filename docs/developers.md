# For developers

## Set up

On a Raspberry Pi, in a virtual environment:

```
pip install -e '.[dev,docs]'
pytest
sphinx-build -W docs docs/_build
```

This is separate from an installed service, which has its own copy of the code. Run `./setup.sh` again to update the service with your changes. Stop the service before running `enviroapi` yourself.

The tests use stand-in drivers and system commands, so they don't touch the hardware or the installed service. On a Pi with little memory, run a few test files at a time.

The drivers only install on a Pi. To build the documentation elsewhere, install just what it needs: `pip install fastapi uvicorn sphinx myst-parser furo`.

Then open `docs/_build/index.html`. If `sphinx-build` says `unsupported locale setting`, put `LC_ALL=C.UTF-8` before the command.

## How it fits together

```
setup.sh ── systemd ── enviroapi command (server.py, options.py)
                            │
                       RestrictNetwork: refuses other networks
                            │
                       FastAPI app (api): checks the API key
                            │
     LCD and history ───────┼─── sensor_lock: one user at a time
      (background.py)       │
                       Sensors (hardware/sensors.py)
                            │
                        the drivers
```

| Module | Purpose |
|---|---|
| `enviroApi.options` | Settings from `config.json` and the command line. Uses only the standard library, so `setup.sh` can check answers before installing |
| `enviroApi.server` | The `enviroapi` command, and the network check |
| `enviroApi.api` | Endpoints, and starting and stopping everything (`lifespan`) |
| `enviroApi.background` | Runs a task repeatedly in a thread |
| `enviroApi.hardware` | Sensors, gas heater, microphone and LCD |
| `enviroApi.data` | Readings, recent ones in memory (`SensorData`) and saved ones in SQLite (`history`) |
| `enviroApi.math` | Corrections and derived values |
| `enviroApi.config` | `config.json`, the settings the sensors use, variable names and units |

`src/combined.py` and `src/Northcliff_AQI_Monitor_Gen.py` are the original scripts, kept for reference. The commented-out code in `math` isn't used.

## Rules to keep

- **Hold `sensor_lock` while reading a sensor.** Requests, the LCD and history run in different threads, and the drivers aren't thread-safe.
- **Run one server process.** Two can't share the hardware, so don't add `--workers`.
- **Import drivers inside a sensor's setup function**, so a missing driver disables only that sensor.
- **Put endpoints on `router`, not `app`**, so they need the API key.
- **Turn the gas heater off on shutdown.** `lifespan` does this.
- **Never log or save an API key**, only its hash. `setup.sh` shows a new key once.
- `uvicorn enviroApi.api:app` also works, but skips the network check, HTTPS and command line options.

## Add a setting

1. Add it to `config/config.json`, with its default. Updating an install adds it to people's own files.
2. If it's about how enviroApi runs, add it to `Options` and `FILE_SETTINGS` in `options.py`. If it's about sensors, add it to `Config` and `retrieve_config`.
3. If setup should ask about it, change `load_settings`, `ask_settings` and `write_settings` in `setup.sh`.
4. Explain it in `docs/options.md`.

## Add a sensor

1. In `config/__init__.py`, add its name and unit to `Variable_Units`, and a setting to `Config` if it can be turned off.
2. In `hardware/sensors.py`, write a setup function, and `scan_`, `read_` and `observe_` functions.
3. Add a `Device` to `_sensor_initialization`. This includes it in `/sensors`, `/readings`, the LCD and history.
4. In `api/__init__.py`, add an endpoint, and add its address to `ENDPOINTS`.
5. Add a stand-in driver to `tests/conftest.py`, and tests.
6. Document it. `tests/test_docs.py` fails if an endpoint, option, setting or reading is missing from these pages.

## Reference

### Options

```{eval-rst}
.. automodule:: enviroApi.options
   :members: Options, parse_network, parse_options, hash_key, check_certificate
```

### Server

```{eval-rst}
.. automodule:: enviroApi.server
   :members:
```

### Background tasks

```{eval-rst}
.. automodule:: enviroApi.background
   :members:
```

### Hardware

```{eval-rst}
.. automodule:: enviroApi.hardware.sensors
   :members: Device, Sensors

.. automodule:: enviroApi.hardware.gas_heater
   :members:

.. automodule:: enviroApi.hardware.mic
   :members:

.. automodule:: enviroApi.hardware.display
   :members:
```

### Data

```{eval-rst}
.. automodule:: enviroApi.data
   :members: Values, SensorData

.. automodule:: enviroApi.data.history
   :members:
```

### Calculations

```{eval-rst}
.. automodule:: enviroApi.math
   :members: sensor_calculation
```
