# Options

## How to change an option

**If you used `setup.sh`:** run `./setup.sh configure`. It asks about each option, checks your answers and restarts enviroApi.

**By hand:** edit the settings file, then run `./setup.sh restart`. It's `/etc/default/enviroapi` for a system install (open it with `sudoedit`), or `~/.config/enviroapi/settings` for a user install.

**When running it yourself:** add the options to the command. `enviroapi --help` lists them.

```
enviroapi --network 192.168.1.0/24 --port 9000 --lcd --lcd-refresh 30
```

## All options

| Option | What it does | Default | Allowed |
|---|---|---|---|
| `--network` | Who can connect | `127.0.0.1` | An IPv4 address or range |
| `--port` | The number after the `:` in the web address | `8000` | 1 to 65535. Below 1024 only works for root |
| `--config` | The file that says [which sensors to use](#configjson) | The built-in one | A JSON file |
| `--altitude` | Height above sea level in metres, for sea level pressure | `altitude` in `config.json` | -500 to 9000 |
| `--noise` | [Allows the microphone](#microphone) | Not allowed | |
| `--lcd` | Turns on the Enviro+'s screen | Off | |
| `--lcd-refresh` | Seconds between screen updates. Needs `--lcd` | `60` | 1 to 3600 (1 hour) |
| `--db` | File to save readings in | Not saved | A file path |
| `--log-interval` | Seconds between saved readings. Needs `--db` | `60` | 1 to 3600 |
| `--keep-days` | Days to keep saved readings. Needs `--db` | `365` | 1 to 36500 |
| `ENVIROAPI_API_KEY` | A password that requests must include. An environment variable, not a command option | None | Any text |

These are the defaults for the command. `setup.sh` suggests your own network, and turns on saving readings.

In the settings file they're set like this:

| Line | Options |
|---|---|
| `ENVIROAPI_NETWORK=192.168.1.0/24` | `--network` |
| `ENVIROAPI_PORT=8000` | `--port` |
| `ENVIROAPI_ALTITUDE=50` | `--altitude` |
| `ENVIROAPI_HISTORY_OPTIONS="--db /var/lib/enviroapi/history.db --log-interval 60 --keep-days 365"` | Saved readings. Leave empty to turn off |
| `ENVIROAPI_LCD_OPTIONS="--lcd --lcd-refresh 60"` | Screen. Leave empty to turn off |
| `ENVIROAPI_NOISE_OPTIONS="--noise"` | Microphone. Leave empty to not allow it |
| `ENVIROAPI_API_KEY=your-key` | API key. Leave empty to turn off |

## Network

| Value | Who can connect |
|---|---|
| `127.0.0.1` | Only the Pi itself |
| `192.168.1.50` | That one device |
| `192.168.1.0/24` | Every device whose address starts with `192.168.1.` |
| `0.0.0.0` | Every device that can reach the Pi |

The Pi itself can always connect. Other devices get a `403` error. `192.168.1.1/24` means the same as `192.168.1.0/24`.

```{warning}
Don't make enviroApi reachable from the internet, such as by forwarding a port on your router. Its traffic isn't encrypted.
```

## API key

Without a key, anyone on your allowed network can read the sensors and turn on the gas heater. With one, requests must include it in an `X-API-Key` header, or they get a `401` error. `/`, `/docs`, `/redoc` and `/openapi.json` stay open, but contain no readings.

The key isn't encrypted on its way to the Pi, so don't reuse a password from elsewhere.

## Microphone

The microphone measures how loud it is. **Sound is never saved, logged or sent.** It's held in memory for under a second to work out the level, and only that number is kept.

If you allow it, the microphone is on whenever enviroApi starts, and [can be turned off and on](using-the-api.md#delete-noise) by anyone who can use your API. If you don't, nobody can turn it on through the API.

## Screen

The screen shows the latest reading from every working sensor. Temperature is [corrected for the Pi's heat](understanding-readings.md#temperature). Gas and noise appear only while they're turned on, and `--` means a sensor couldn't be read.

The colours come from example limits in the original project: blue is very low, green is normal and red is very high. **They aren't health or safety limits.**

A short refresh makes other requests wait more often, because only one thing can use the sensors at a time.

## Saved readings

At the defaults, a year takes up a few hundred megabytes. Readings older than `--keep-days` are deleted once a day. Saving every second takes about 60 times more space, and wears out an SD card sooner.

## config.json

This file says which sensors to use:

| Install | File |
|---|---|
| System | `/etc/enviroapi/config.json` |
| User | `~/.config/enviroapi/config.json` |
| Not installed as a service | `src/enviroApi/config/config.json`, or the one given with `--config` |

Run `./setup.sh restart` after changing it.

| Setting | Effect |
|---|---|
| `enable_proxy_sensor` | Uses the light sensor |
| `enable_oxi_redux_nh3` | Uses the gas sensor |
| `enable_particle_sensor` | Uses the PMS5003 particle sensor |
| `enable_eco2_tvoc` | Uses an SGP30. This also needs [its driver](troubleshooting.md#the-sgp30-is-not-available) |
| `enable_noise` | `true` allows the microphone, the same as `--noise` |
| `noise_offset` | Added to every noise level, in dB, to [correct it](understanding-readings.md#noise) |
| `altitude` | Used when `--altitude` isn't given. It starts as 23, from the original project |

The other settings are left over from the original project and do nothing yet. That includes `enable_display` (use `--lcd`), `temp_offset`, `celsius_or_fahrenheit`, `city_name` and `time_zone`.
