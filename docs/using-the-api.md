# Using the API

An API lets programs ask for information over the network. You ask by opening an address, and get back text in a format called JSON.

The examples use `http://enviropi1.local:8000`. Replace `enviropi1` with your Pi's name, or its address, such as `192.168.1.75`. If you turned on [HTTPS](options.md#https), use `https://` instead.

## Three ways to call it

**In a browser:** open `http://enviropi1.local:8000/docs`. Click an endpoint, then **Try it out**, then **Execute**. If you set an API key, click **Authorize** first. This works for every endpoint.

You can also open any `GET` endpoint directly, such as `http://enviropi1.local:8000/light`, unless you set an API key.

**In a terminal, with `curl`:**

```
curl http://enviropi1.local:8000/light
curl -H 'X-API-Key: your-key' http://enviropi1.local:8000/light
```

**In Python**, after `pip install requests`:

```python
import requests

PI = "http://enviropi1.local:8000"
HEADERS = {"X-API-Key": "your-key"}  # leave out if you didn't set a key

response = requests.get(f"{PI}/light", headers=HEADERS, timeout=30)
response.raise_for_status()  # stops here if there was an error
reading = response.json()
print(reading["value"], reading["unit"])
```

Allow up to 30 seconds. Requests take turns using the sensors, and a failing particle sensor is slow to respond.

## Endpoints

| Endpoint | Returns |
|---|---|
| [`GET /`](#get) | A message showing that it's running |
| [`GET /sensors`](#get-sensors) | Which sensors are available |
| [`GET /readings`](#get-readings) | Every reading at once |
| [`GET /climate`](#get-climate) | Corrected temperature and humidity, dew point, sea level pressure |
| [`GET /temperature`](#get-temperature) | Temperature, as measured and corrected |
| [`GET /humidity`, `/pressure`, `/light`, `/cpu`](#single-readings) | One reading, as measured |
| [`GET /particles`](#get-particles) | Dust and smoke particles |
| [`GET /gas`](#get-gas) | Gas sensor state and readings |
| [`POST /gas`](#post-gas) | Turns the gas sensor on |
| [`DELETE /gas`](#delete-gas) | Turns the gas sensor off |
| [`GET /noise`](#get-noise) | Microphone state and noise level |
| [`POST /noise`](#post-noise) | Turns the microphone on |
| [`DELETE /noise`](#delete-noise) | Turns the microphone off |
| [`GET /air-quality`](#get-air-quality) | eCO2 and TVOC, with an SGP30 |
| [`GET /history`](#get-history) | Saved readings |
| [`DELETE /history`](#delete-history) | Deletes every saved reading, after you confirm |

Except for `/`, `/sensors` and `/history`, every `GET` takes a new measurement.

### A reading

Most responses are made of readings:

```json
{"name": "light", "value": 120.4, "unit": "Lux", "timestamp": "2026-12-29 10:15:00.123456"}
```

`timestamp` is when it was measured, in the Pi's local time. [Understanding the readings](understanding-readings.md) explains each `name`.

### `GET /`

```json
{"message": "What you want?"}
```

It never needs an API key, so it's a quick check that enviroApi is running.

### `GET /sensors`

Lists every sensor enviroApi knows about. This shows two of them:

```json
{
  "sensors": [
    {
      "device": "BME280",
      "available": true,
      "status": "ok",
      "variables": ["temperature", "pressure", "humidity"],
      "endpoints": ["/temperature", "/pressure", "/humidity"]
    },
    {
      "device": "SGP30",
      "available": false,
      "status": "disabled in config",
      "variables": ["co2", "voc"],
      "endpoints": ["/air-quality"]
    }
  ]
}
```

| `status` | Meaning |
|---|---|
| `ok` | It started. It could still fail later, or be unplugged |
| `disabled in config` | It's turned off in [config.json](options.md#configjson) |
| `failed to start` | It wasn't found, or its driver is missing. The [log](troubleshooting.md#read-the-log) says why |

This is decided when enviroApi starts, so restart it after plugging in a sensor.

### `GET /readings`

Returns a new reading from every working sensor. Gas and noise are included only while they're turned on.

```json
{
  "readings": [
    {"name": "cpu", "value": 45.1, "unit": "C", "timestamp": "2026-12-29 10:15:00.123456"},
    {"name": "light", "value": 120.4, "unit": "Lux", "timestamp": "2026-12-29 10:15:00.234567"}
  ],
  "failed": ["PMS5003"]
}
```

A sensor in `failed` couldn't be read this time. The others are still returned, so check `failed` rather than expecting an error. Values are as measured, not corrected.

### `GET /climate`

The best choice for room conditions. Each value is a [reading](#a-reading):

| Name | Meaning |
|---|---|
| `temperature`, `humidity` | Corrected for the Pi's heat |
| `dew_point` | The temperature at which water starts to condense |
| `sea_level_pressure` | Comparable with weather reports |
| `altitude` | A plain number: the altitude used, in metres. [Set yours](options.md#configjson) |

### `GET /temperature`

Returns three readings: `raw` (as measured), `cpu` (the Pi's processor) and `cpu_corrected` (adjusted for the Pi's heat). `cpu` and `cpu_corrected` are `null` if the processor's temperature can't be read.

### Single readings

These each return one [reading](#a-reading):

#### `GET /humidity`

Relative humidity in %. Not corrected for the Pi's heat, so it reads low. `/climate` corrects it.

#### `GET /pressure`

Air pressure in hPa where the Pi is. `/climate` adjusts it to sea level.

#### `GET /light`

Light level in lux.

#### `GET /cpu`

Temperature of the Pi's processor in °C.

### `GET /particles`

Returns `pm1`, `pm2.5` and `pm10` in a `readings` list. For the first 30 seconds after enviroApi starts, it returns a 503 while the sensor warms up.

### `POST /gas`

Turns on the gas sensor's heater, which it needs in order to measure. Readings aren't meaningful until it has warmed up for 6000 seconds (1 hour 40 minutes).

`duration` is how many seconds to stay on, including warming up. The default is 86400 (1 day), and the most is 31536000 (1 year).

```
curl -X POST http://enviropi1.local:8000/gas
curl -X POST 'http://enviropi1.local:8000/gas?duration=7200'
```

```json
{"on": true, "warm": false, "warm_up_remaining_seconds": 6000, "off_in_seconds": 7200}
```

Calling it again restarts the duration, without losing the warm-up. The heater turns off when enviroApi stops.

### `GET /gas`

Returns the same state, with `nh3`, `oxi` and `redux` in a `readings` list. The list is empty while the heater is off. **Ignore the readings until `warm` is `true`.**

### `DELETE /gas`

Turns the heater off now. It does no harm if it's already off. Despite its name, it doesn't delete any readings.

```
curl -X DELETE http://enviropi1.local:8000/gas
```

### `GET /noise`

Returns whether the microphone is on, and how loud it is now if so:

```json
{
  "on": true,
  "off_in_seconds": null,
  "readings": [
    {"name": "noise", "value": 42.3, "unit": "dBA", "timestamp": "2026-12-29 10:15:00.123456"}
  ]
}
```

It listens for less than a second, works out the [level](understanding-readings.md#noise), and discards the sound. `off_in_seconds` is `null` if it stays on until you turn it off. While it's off, `readings` is empty, and noise isn't saved or shown on the screen.

All three `/noise` calls return a 503 unless you [allowed the microphone](options.md#microphone).

### `POST /noise`

Turns the microphone on until you turn it off. To turn it on for a set time, give a `duration` in seconds, up to 31536000 (1 year).

```
curl -X POST http://enviropi1.local:8000/noise
curl -X POST 'http://enviropi1.local:8000/noise?duration=3600'
```

If you allowed it, it's already on whenever enviroApi starts.

### `DELETE /noise`

Turns the microphone off, until you turn it on or enviroApi restarts. To keep it off for good, run `./setup.sh configure` and don't allow it. This doesn't delete any readings.

```
curl -X DELETE http://enviropi1.local:8000/noise
```

### `GET /air-quality`

Returns `co2` and `voc` in a `readings` list. It needs an SGP30, which isn't part of the Enviro+.

### `GET /history`

Returns saved readings, oldest first. [Saving must be on](options.md#saved-readings).

| Parameter | Meaning |
|---|---|
| `sensor` | Required. A reading's name, such as `temperature`, `pm2.5` or `light` |
| `start` | Earliest time, such as `2026-12-29T10:00:00Z` |
| `end` | Latest time |
| `limit` | Most readings to return. Default 1000, maximum 10000 |

```
curl 'http://enviropi1.local:8000/history?sensor=temperature&limit=2'
curl 'http://enviropi1.local:8000/history?sensor=pm2.5&start=2026-12-28T00:00:00Z'
```

```json
{
  "sensor": "temperature",
  "unit": "C",
  "readings": [
    {"time": "2026-12-29T10:14:00.392356Z", "value": 22.73},
    {"time": "2026-12-29T10:15:00.392356Z", "value": 22.75}
  ]
}
```

- Without `start`, you get the most recent readings. With it, you get the first ones from then on. For more than `limit`, ask again from the last `time` you received. That reading is returned again.
- Times are in UTC, shown by the `Z`. If you leave out the `Z`, `start` and `end` are in the Pi's local time. Write a `+` in a time as `%2B`.
- Values are as measured, not corrected for the Pi's heat.
- Only scheduled readings are saved, not the ones you ask for.

### `DELETE /history`

**Permanently deletes every saved reading, from every sensor. This can't be undone.** To prevent accidents, it takes two calls.

1. Ask for a code. Nothing is deleted yet:

   ```
   curl -X DELETE http://enviropi1.local:8000/history
   ```

   ```json
   {"deleted": false, "confirm": "9f3a61c2", "expires_in_seconds": 60}
   ```

2. Within 60 seconds, send the code back:

   ```
   curl -X DELETE 'http://enviropi1.local:8000/history?confirm=9f3a61c2'
   ```

   ```json
   {"deleted": true, "confirm": null, "expires_in_seconds": null}
   ```

If you don't send the code, nothing is deleted. A code that's wrong, too late or already used returns a 400, and deletes nothing. Asking for a new code cancels the previous one.

Saving continues in a new, empty file. To stop saving, run `./setup.sh configure`.

```{warning}
The code prevents accidents, not misuse: anyone who asks gets one. **Without an API key, anyone on your allowed network can delete your readings.** See [Security](security.md).
```

## Errors

An error has a status code, and usually a `detail` that explains it:

```json
{"detail": "Air quality sensor (SGP30) is not available"}
```

| Code | Meaning | What to do |
|---|---|---|
| 400 | The code for deleting the history is wrong, used or too late | Ask for a new one. Nothing was deleted |
| 401 | The API key is missing or wrong | Send the right key in an `X-API-Key` header |
| 403 | Your device isn't in the allowed network | [Change the network](options.md#network) |
| 404 | There's no such address | Check the spelling |
| 405 | Wrong method, such as `POST` to `/light` | Use the method shown above |
| 422 | Something you sent isn't valid | `detail` says which part |
| 503 | The sensor is missing, disabled or couldn't be read, or readings aren't being saved | See [Troubleshooting](troubleshooting.md) |

## For programs and AI tools

- `/openapi.json` describes every endpoint in a standard format.
- `GET` never changes anything. `POST` and `DELETE` on `/gas` switch a physical heater, and on `/noise` a microphone, so call them only when asked to.
- **`DELETE /history` destroys data for good.** Don't send the code unless the user has clearly agreed to delete every saved reading.
- Asking once a minute is plenty for most uses.
- Don't present these readings as calibrated, or as proof that air is safe. Include the cautions in [Understanding the readings](understanding-readings.md).
