# Troubleshooting

Start with `./setup.sh status`. It shows whether enviroApi is running and which sensors it found.

## Read the log

```
journalctl -u enviroapi -n 50
```

This shows the last 50 lines. Look for `WARNING` and `ERROR`. Press `q` to leave.

## The page doesn't open

| Check | How |
|---|---|
| Is it running? | `./setup.sh status`. To start it, run `sudo systemctl start enviroapi` |
| Does it work on the Pi? | Open `http://127.0.0.1:8000/` on the Pi. If so, the problem is the network or address |
| Is the address right? | Include `http://` and `:8000`. Some networks don't support `.local` names, so try the Pi's address, from `hostname -I` |
| Same network? | Guest Wi-Fi often can't reach other devices |
| Is it only for the Pi? | If the network is `127.0.0.1`, other devices can't connect. Run `./setup.sh configure` |

## I get an error code

**401:** you set an API key, and the request didn't include it. In `/docs`, click **Authorize**. To see or replace the key, run `sudoedit /etc/default/enviroapi`.

**403:** your device isn't in the allowed network. Run `./setup.sh configure`.

**503:** a sensor isn't working. Open `/sensors` and look at its `status`, then see below.

## A sensor is not available

`disabled in config` means it's turned off in [config.json](options.md#configjson).

For `failed to start`, or if every reading fails:

1. Turn off the Pi, unplug it, and push the Enviro+ firmly onto the pins.
2. Make sure nothing else is using the sensors, such as a second copy of enviroApi or a Pimoroni example.
3. Check that I2C is on: run `sudo raspi-config`, then choose Interface Options.
4. Restart with `sudo systemctl restart enviroapi`, and read the log.

### The particle sensor doesn't work

It isn't detected when enviroApi starts, so `/sensors` can say `ok` while `/particles` returns a 503.

1. Check the cable at both ends. You should be able to hear or feel its fan.
2. Run `sudo raspi-config`, then Interface Options, then Serial Port. Answer **No** to a login shell, and **Yes** to the serial port hardware.
3. On a Pi with Bluetooth, the serial port may also need `dtoverlay=pi3-miniuart-bt` in `/boot/firmware/config.txt`.
4. Restart the Pi.

If you don't have one, set `enable_particle_sensor` to `false` in [config.json](options.md#configjson). Otherwise every full reading waits for it to time out.

### The SGP30 is not available

It's a separate add-on, and off by default:

1. In the same Python environment as enviroApi, run `pip install pimoroni-sgp30`.
2. Set `enable_eco2_tvoc` to `true` in `src/enviroApi/config/config.json`.
3. Restart with `sudo systemctl restart enviroapi`.

## The screen stays dark

1. Check that it's on: run `./setup.sh configure`.
2. Check that SPI is on: run `sudo raspi-config`, then choose Interface Options.
3. Look for `LCD unavailable` in the log. If you run `enviroapi` yourself, `Permission denied` means your user [isn't in the `spi` group](install.md#run-it-without-installing-the-service).

enviroApi keeps working without the screen.

## The temperature is wrong

This is common, because the Pi heats the sensor. See [Temperature](understanding-readings.md#temperature).

## The gas readings are empty or strange

- Empty: the heater is off. [Turn it on](using-the-api.md#post-gas). It's also off after every restart.
- Strange: wait until `warm` is `true`, which takes 1 hour 40 minutes.

## There's no history

- A 503 from `/history` means [saving is off](options.md#saved-readings), or the file couldn't be opened. The log says which.
- An empty list means nothing was saved for that sensor and time. Check your time zone: `Z` at the end of a time means UTC.
- Gas is saved only while its heater is on.

## Setup says another program is using the port

Run `./setup.sh` again and choose another port, such as 8001. To see what's using it, run `sudo ss -ltnp`.
