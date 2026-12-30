# Getting started

This page takes you from a Raspberry Pi with an Enviro+ to seeing your first reading. You don't need to know how to program.

## What you need

- A Raspberry Pi running Raspberry Pi OS, connected to your network.
- An Enviro+ pushed firmly onto the Pi's pins. **Turn the Pi off and unplug it before attaching anything.**
- Your password for the Pi. An account that can use `sudo` (run commands as the administrator) is best, but not required.
- Optional: a PMS5003 particle sensor, plugged into the Enviro+.
- The enviroApi folder on the Pi. This guide assumes it's in `Code/enviroApi` in your home folder.

## 1. Open a terminal

The terminal is a window where you type commands. On the Pi's desktop, click the black icon with `>_` at the top of the screen.

Type each command below exactly as shown, then press Enter. If you're asked for a password, nothing appears as you type it. That's normal.

## 2. Go to the enviroApi folder

```
cd enviroApi
```

Nothing is shown if it works. If it says `No such file or directory`, the folder is somewhere else.

## 3. Run the setup script

```
./setup.sh
```

It explains each question and suggests an answer in `[brackets]`. **Press Enter to accept a suggestion.** Accepting them all gives you a working setup.

The first question is who to install it for. The suggestion depends on your account, so accept it unless you have a reason not to. [Installing](install.md#choose-who-to-install-it-for) explains the difference.

The answer worth changing is your altitude (height above sea level, in metres). A web search for your town's name and "elevation" will find it.

Setup also asks whether to create an API key, which is a password for your readings. Without one, anyone on your network can see your readings, and delete the saved ones. If you create one, **save it when it's shown, because it's shown only once**. [Security](security.md) explains more.

Installing takes a few minutes. At the end you should see something like this:

```
It's running.
Sensors:
  CPU         ok                    cpu
  BME280      ok                    temperature, pressure, humidity
  LTR559      ok                    light
  MICS6814    ok                    nh3, oxi, redux
  PMS5003     ok                    pm1, pm2.5, pm10
  SGP30       disabled in config    co2, voc
  Microphone  disabled in config    noise

Open this on a device in 192.168.1.0/24: http://raspberry.pi:8000/docs or http://localhost:8000/docs for local.

Note: raspberry.pi is the ip address of your raspberry pi. 

```

It's normal for the last two sensors not to be `ok`. The SGP30 is a separate add-on, and the microphone is only used if you allow it.

## 4. See your first reading

On a phone or computer on the same network, open the address you were shown. Yours may have a different name from `raspberrypi.ip`.

If you created an API key, click **Authorize** first and enter it.

1. Click **GET /climate**.
2. Click **Try it out**, then **Execute**.
3. Look under **Response body**.

You'll see something like this:

```json
{
  "temperature": {
    "name": "temperature",
    "value": 21.4,
    "unit": "C",
    "timestamp": "2026-12-29 10:15:00.123456"
  }
}
```

This says the temperature was 21.4°C at 10:15. The full answer also has the humidity, dew point and air pressure.

You can also open a reading directly, such as `http://raspberry.pi:8000/light`.

## What next

- [Understanding the readings](understanding-readings.md) explains what each number means, and when to be concerned.
- [Using the API](using-the-api.md) lists everything you can ask for.
- [Options](options.md) explains how to turn on the screen, and other settings.

You don't need to start enviroApi again. It starts by itself whenever the Pi does.
