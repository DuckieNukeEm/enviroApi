# Troubleshooting

Start with `./setup.sh status`. It shows whether enviroApi is running and which sensors it found.

## Read the log

```
sudo journalctl -u enviroapi -n 50
```

For a user install, use `journalctl --user -u enviroapi -n 50` instead.

This shows the last 50 lines. Look for `WARNING` and `ERROR`. Press `q` to leave.

## The page doesn't open

| Check | How |
|---|---|
| Is it running? | `./setup.sh status`. To start it, run `./setup.sh restart` |
| Does it work on the Pi? | Open `http://127.0.0.1:8000/` on the Pi. If so, the problem is the network or address |
| Is the address right? | Include `http://` and `:8000`, or `https://` if you turned on [HTTPS](options.md#https). Some networks don't support `.local` names, so try the Pi's address, from `hostname -I` |
| Same network? | Guest Wi-Fi often can't reach other devices |
| Is it only for the Pi? | If the network is `127.0.0.1`, other devices can't connect. Run `./setup.sh configure` |

## I get an error code

**401:** you set an API key, and the request didn't include it. In `/docs`, click **Authorize**. The key can't be looked up. If you lost it, run `./setup.sh configure` and create a new one.

**400:** the code for [deleting the history](using-the-api.md#delete-history) was wrong, used or too late. Nothing was deleted.

**403:** your device isn't in the allowed network. Run `./setup.sh configure`.

**503:** a sensor isn't working. Open `/sensors` and look at its `status`, then see below.

## HTTPS doesn't work

- **`http://` doesn't answer:** with HTTPS on, only `https://` works.
- **The browser shows a warning, or `curl` reports a certificate problem:** the device doesn't trust your certificate, or you used a name or address that isn't in it. Add the certificate to the device, and use the name it was made for.
- **`has expired`, in the log or from setup:** renew the certificate, then run `./setup.sh restart`.
- **`can't read`:** the file isn't there, or enviroApi's account can't open it. [HTTPS](options.md#https) shows how to install the files.
- **`the private key doesn't belong to the certificate`:** the two files are from different certificates.
- **`the private key needs a password`:** make a copy without one, with `openssl pkey -in old.key -out new.key`, and keep it private.

To go back to `http://`, run `./setup.sh configure`.

## A sensor is not available

`disabled in config` means it's turned off in [config.json](options.md#configjson).

For `failed to start`, or if every reading fails:

1. Turn off the Pi, unplug it, and push the Enviro+ firmly onto the pins.
2. Make sure nothing else is using the sensors, such as a second copy of enviroApi or a Pimoroni example.
3. Check that I2C is on: run `sudo raspi-config`, then choose Interface Options.
4. Restart with `./setup.sh restart`, and read the log.

### The particle sensor doesn't work

It always returns a 503 for the first 30 seconds after enviroApi starts, while it warms up.

It isn't detected when enviroApi starts, so `/sensors` can say `ok` while `/particles` returns a 503.

1. Check the cable at both ends. You should be able to hear or feel its fan.
2. Run `sudo raspi-config`, then Interface Options, then Serial Port. Answer **No** to a login shell, and **Yes** to the serial port hardware.
3. On a Pi with Bluetooth, the serial port may also need `dtoverlay=pi3-miniuart-bt` in `/boot/firmware/config.txt`.
4. Restart the Pi.

If you don't have one, set `enable_particle_sensor` to `false` in [config.json](options.md#configjson). Otherwise every full reading waits for it to time out.

### The SGP30 is not available

It's a separate add-on, and off by default:

1. Install its driver. For a system install, run `sudo /opt/enviroapi/bin/pip install pimoroni-sgp30`. For a user install, run `~/.local/share/enviroapi/bin/pip install pimoroni-sgp30`.
2. Set `enable_eco2_tvoc` to `true` in [config.json](options.md#configjson).
3. Restart with `./setup.sh restart`.

### The microphone doesn't work

- `disabled in config` in `/sensors` means it isn't allowed. Run `./setup.sh configure` to allow it.
- `failed to start` usually means your account isn't in the `audio` group. See [Permission denied](#permission-denied).
- If the log says `No input device matching 'adau7002'` and the group is right, the microphone isn't turned on. Add `dtoverlay=adau7002-simple` to the end of `/boot/firmware/config.txt`, then restart the Pi.
- `PortAudio library not found` in the log means a part is missing. Run `sudo apt install libportaudio2`.
- If `/noise` works but `readings` is empty, it's turned off. [Turn it on](using-the-api.md#post-noise).

## The screen stays dark

1. Check that it's on: run `./setup.sh configure`.
2. Check that SPI is on: run `sudo raspi-config`, then choose Interface Options.
3. Look for `LCD unavailable` in the log. If it also says `Permission denied`, see [below](#permission-denied).

enviroApi keeps working without the screen.

## Permission denied

If the log says this (or `Permission error`) about a sensor or the screen, the account running enviroApi doesn't have the right groups. This doesn't happen with a system install.

Run `./setup.sh status`, which lists what's missing. New groups only take effect after restarting the Pi, so try that first.

If it still says a group is missing, someone who can use `sudo` can add your account to every group it needs. Replace `your-name`, then restart the Pi:

```
sudo usermod -aG i2c,gpio,dialout,spi your-name
```

For the microphone, add `audio` to the list too.

## Problems running setup.sh

**`No module named 'enviroApi'`:** an older `setup.sh` couldn't open the project when it was in another person's private folder. Get the current version.

**`cd` or `./setup.sh` says `Permission denied`:** the folder belongs to another account. Copy the project somewhere your account can open, or go to the folder as its owner, switch with `su`, then run `./setup.sh`.

**`isn't allowed to use sudo`:** use one of the accounts it lists, or choose a user install.

**`doesn't have a login session`:** a user install doesn't work after `su`. Log in as that user directly, or with SSH.

**Another program is using the port:** run `./setup.sh` again and choose another port, such as 8001. To see what's using it, run `sudo ss -ltnp`. It could be enviroApi, installed by another user of this Pi. Remove that one first, as two can't share the sensors.

**`isn't valid JSON`, or a message naming a setting:** there's a mistake in [config.json](options.md#configjson), often a missing comma or quote. The previous version is `config.json.bak`.

## The temperature is wrong

This is common, because the Pi heats the sensor. See [Temperature](understanding-readings.md#temperature).

## The gas readings are empty or strange

- Empty: the heater is off. [Turn it on](using-the-api.md#post-gas). It's also off after every restart.
- Strange: wait until `warm` is `true`, which takes 1 hour 40 minutes.

## There's no history

- A 503 from `/history` means [saving is off](options.md#saved-readings), or the file couldn't be opened. The log says which.
- An empty list means nothing was saved for that sensor and time. Check your time zone: `Z` at the end of a time means UTC.
- Someone may have [deleted it](using-the-api.md#delete-history). The log then says `Deleted the saved history`.
- Gas is saved only while its heater is on.
