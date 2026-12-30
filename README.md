# enviroApi

An API for the sensors on a Pimoroni Enviro+ and Raspberry Pi: temperature, humidity, pressure, light, particles, gas and noise. It can also save readings over time, and show them on the Enviro+'s LCD.

**This is not a safety device.** Don't use it in place of a smoke, gas or carbon monoxide alarm.

## Quick start

On a Raspberry Pi with the Enviro+ attached, in this folder:

    ./setup.sh

It asks whether to install for the whole Pi (needs `sudo`) or only you, and a few other questions. It installs enviroApi, and starts it now and whenever the Pi starts. Then open the address it shows, such as `http://enviropi1.local:8000/docs`, or run:

    curl http://127.0.0.1:8000/readings

**Create an API key when setup offers one.** Without it, anyone on your allowed network can read the sensors, and permanently delete your saved readings. The key is shown only once. See [Security](docs/security.md).

| To | Run |
|---|---|
| Change settings | `./setup.sh configure` |
| Check it | `./setup.sh status` |
| Remove it | `./setup.sh uninstall` |

## Documentation

- [Getting started](docs/getting-started.md), for beginners
- [Installing, updating and removing](docs/install.md)
- [Options](docs/options.md): network, port, LCD, microphone, saved readings, API key and HTTPS
- [Using the API](docs/using-the-api.md): every endpoint, with examples
- [Understanding the readings](docs/understanding-readings.md): what they mean, and when to be concerned
- [Security](docs/security.md): the risks with and without an API key
- [Troubleshooting](docs/troubleshooting.md)
- [For developers](docs/developers.md): structure, tests, and building these pages as a website

## Credits

Most of the original logic comes from [roscoe81/enviro-monitor](https://github.com/roscoe81/enviro-monitor). It's split into separate files here, so it's easier to change.
