# Options

## How to change an option

**If you used `setup.sh`:** run `./setup.sh configure`. It asks about each option, checks your answers and restarts enviroApi.

**By hand:** edit [config.json](#configjson), then run `./setup.sh restart`. It checks the file first, so a typing mistake doesn't stop an enviroApi that's working.

**When running it yourself:** add the options to the command. They win over `config.json`. `enviroapi --help` lists them.

```
enviroapi --network 192.168.1.0/24 --port 9000 --lcd --lcd-refresh 30
```

## config.json

Every setting is in this one file:

| Install | File |
|---|---|
| System | `/etc/enviroapi/config.json`. Open it with `sudoedit` |
| User | `~/.config/enviroapi/config.json` |
| Not installed as a service | `src/enviroApi/config/config.json`, or the one given with `--config` |

Setup makes it private, and keeps the previous version as `config.json.bak`. Text needs `"quotes"`. Numbers, `true` and `false` don't.

### How it runs

| Setting | What it does | Normally | Allowed |
|---|---|---|---|
| `network` | [Who can connect](#network) | `"127.0.0.1"` | An IPv4 address or range |
| `port` | The number after the `:` in the web address | `8000` | 1 to 65535. Below 1024 only works for root |
| `api_key_hash` | The [API key](#api-key)'s fingerprint | `""`, no key | Only what setup puts here |
| `https_certificate`, `https_key` | Your files for [HTTPS](#https) | `""`, not used | Two full file paths, or neither |
| `enable_history` | [Saves readings](#saved-readings) | `false` | `true` or `false` |
| `history_file` | The file to save them in | `""` | A file path |
| `log_interval` | Seconds between saved readings | `60` | 1 to 3600 |
| `keep_days` | Days to keep saved readings | `365` | 1 to 36500 |
| `enable_display` | Turns on the Enviro+'s [screen](#screen) | `false` | `true` or `false` |
| `lcd_refresh` | Seconds between screen updates | `60` | 1 to 3600 (1 hour) |

"Normally" is the built-in file. `setup.sh` suggests your own network, and turns on saving readings.

### Sensors

| Setting | What it does |
|---|---|
| `enable_proxy_sensor` | Uses the light sensor |
| `enable_oxi_redux_nh3` | Uses the gas sensor |
| `enable_particle_sensor` | Uses the PMS5003 particle sensor |
| `enable_eco2_tvoc` | Uses an SGP30. This also needs [its driver](troubleshooting.md#the-sgp30-is-not-available) |
| `enable_noise` | Allows the [microphone](#microphone) |
| `noise_offset` | Added to every noise level, in dB, to [correct it](understanding-readings.md#noise) |
| `altitude` | Height above sea level in metres, -500 to 9000, for sea level pressure. The built-in file has 23, from the original project |

### Not used

These are left over from the original project and do nothing yet: `version`, `celsius_or_fahrenheit`, `temp_offset`, `enable_climate_and_gas_logging`, `has_weather_cover`, `gas_daily_r0_calibration_hour`, `reset_gas_sensor_calibration`, `city_name`, `time_zone` and `compensation_path`.

## Command options

Each one replaces a setting in `config.json`, for as long as the command runs:

| Option | Replaces |
|---|---|
| `--config` | The file itself |
| `--network` | `network` |
| `--port` | `port` |
| `--altitude` | `altitude` |
| `--noise` | `enable_noise` |
| `--lcd` | `enable_display` |
| `--lcd-refresh` | `lcd_refresh` |
| `--db` | `history_file`, and turns on `enable_history` |
| `--log-interval` | `log_interval` |
| `--keep-days` | `keep_days` |
| `--https-certificate` | `https_certificate` |
| `--https-key` | `https_key` |
| `ENVIROAPI_API_KEY` | `api_key_hash`. An environment variable, not a command option. It holds the key itself |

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

An API key is a password that every request must include, in an `X-API-Key` header. Without it, they get a `401` error. `/`, `/docs`, `/redoc` and `/openapi.json` stay open, but contain no readings.

```{warning}
**If you don't set a key, anyone on your allowed network can permanently delete your saved readings**, read every sensor, and turn the gas heater and the microphone (if allowed) on or off. See [Security](security.md).
```

To create one, run `./setup.sh configure`. **The key is shown only once**, so save it then. Only a fingerprint (hash) of it is kept, which can check a key but can't be turned back into one.

If you lose the key, run `./setup.sh configure` and create a new one. The old one stops working.

## HTTPS

HTTPS encrypts what's sent over the network, including your API key. It's off unless you turn it on with `./setup.sh configure`.

- **With it on, `http://` stops working.** Use `https://` in every address, on the same port.
- **You need your own certificate.** enviroApi doesn't create, install or renew one.
- It needs two files in PEM format: the certificate (with any intermediate certificates) and its private key, without a password.
- Devices have to trust the certificate, and use a name or address that's in it. Otherwise they show a warning or refuse to connect.
- **After renewing the certificate,** run `./setup.sh restart`. If it's missing, invalid or expired when enviroApi starts, enviroApi doesn't start. It never goes back to `http://` by itself.

For a system install, the files can't be in `/home` or `/root`, and the `enviroapi` account must be able to read them. For example:

```
sudo install -m 644 my-certificate.pem /etc/enviroapi/https.pem
sudo install -m 640 -g enviroapi my-key.pem /etc/enviroapi/https.key
```

The `enviroapi` account exists only after the first install, so install without HTTPS first, then run `./setup.sh configure`.

HTTPS doesn't decide who can use the API. You still need a [key](#api-key) for that.

## Microphone

The microphone measures how loud it is. **Sound is never saved, logged or sent.** It's held in memory for under a second to work out the level, and only that number is kept.

If you allow it, the microphone is on whenever enviroApi starts, and [can be turned off and on](using-the-api.md#delete-noise) by anyone who can use your API. If you don't, nobody can turn it on through the API.

## Screen

The screen shows the latest reading from every working sensor. Temperature is [corrected for the Pi's heat](understanding-readings.md#temperature). Gas and noise appear only while they're turned on, and `--` means a sensor couldn't be read.

The colours come from example limits in the original project: blue is very low, green is normal and red is very high. **They aren't health or safety limits.**

A short refresh makes other requests wait more often, because only one thing can use the sensors at a time.

## Saved readings

At the defaults, a year takes up a few hundred megabytes. Readings older than `keep_days` are deleted once a day. Saving every second takes about 60 times more space, and wears out an SD card sooner.

You can also [delete them all](using-the-api.md#delete-history).
