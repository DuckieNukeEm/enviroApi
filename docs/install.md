# Installing, updating and removing

New to this? [Getting started](getting-started.md) goes through it more slowly.

## Install

```
cd ~/Code/enviroApi
./setup.sh
```

Run it as your normal user, not with `sudo`. It asks for your password when a step needs it.

The script:

1. Checks the connections the Enviro+ uses (I2C, SPI and serial), and offers to turn on I2C and SPI.
2. Asks for your [settings](options.md).
3. Installs enviroApi in a Python virtual environment: the active one, otherwise `~/.virtualenvs/pimoroni`, otherwise a new `~/.virtualenvs/enviroapi`.
4. Saves your settings in `/etc/default/enviroapi`. Only root can read this file, because it can hold your API key.
5. Creates a service that starts enviroApi with the Pi, and restarts it if it crashes.
6. Starts it, and shows which sensors were found.

To see what it would do without changing anything, add `--dry-run`. To accept every suggested answer, add `--yes`.

## Check, change, stop and start

| To | Run |
|---|---|
| Check whether it's running | `./setup.sh status` |
| Change settings | `./setup.sh configure` |
| Stop it until the Pi restarts | `sudo systemctl stop enviroapi` |
| Start it again | `sudo systemctl start enviroapi` |
| Stop it from starting with the Pi | `sudo systemctl disable enviroapi` |
| Read its log | `journalctl -u enviroapi -n 50` |

The gas sensor's heater is always off after a start or restart. [Turn it on again](using-the-api.md#post-gas) if you use it.

## Update

Get the new version of the folder (with `git pull`, if you used Git), then run `./setup.sh` again. Your current settings are the suggested answers, so you can press Enter throughout.

## Uninstall

```
./setup.sh uninstall
```

This removes the service, the settings file and the Python package. It asks separately about your saved readings, and keeps them unless you answer `y`.

It leaves these alone:

- The `enviroApi` folder. Delete it yourself if you don't need it.
- The Python environment, because other projects may use it.
- The Pi's I2C and SPI settings. Turn them off with `sudo raspi-config`, under Interface Options, if nothing else needs them.
- Any groups you added yourself. For example, `sudo gpasswd -d "$USER" spi` undoes adding yourself to `spi`.

## Back up your saved readings

Stop the service first, so the copy is complete:

```
sudo systemctl stop enviroapi
sudo cp /var/lib/enviroapi/history.db ~/enviroapi-history-backup.db
sudo systemctl start enviroapi
```

## Install by hand

This does the same as `setup.sh`. Run it in the `enviroApi` folder, with your virtual environment active:

```
pip install -e .
sudo install -m 600 deploy/enviroapi.env /etc/default/enviroapi
sed -e "s|@USER@|$USER|" -e "s|@GROUPS@|i2c spi gpio dialout|" \
    -e "s|@SETTINGS@|/etc/default/enviroapi|" -e "s|@BIN@|$VIRTUAL_ENV/bin|" \
    deploy/enviroapi.service.in | sudo tee /etc/systemd/system/enviroapi.service
sudoedit /etc/default/enviroapi
sudo systemctl daemon-reload
sudo systemctl enable --now enviroapi
```

## Run it without installing the service

This is useful for trying things out. It stops when you press Ctrl+C:

```
pip install -e .
enviroapi
```

Your user needs access to the hardware. The service gets this by itself, but here you need to be in these groups:

| For | Groups |
|---|---|
| Temperature, pressure, humidity, light | `i2c` |
| Gas | `i2c`, `gpio` |
| Particles | `gpio`, `dialout` |
| LCD screen | `spi`, `gpio` |

To add yourself to one, run `sudo usermod -aG spi "$USER"`, then log out and back in.

Only run one copy at a time, as they can't share the sensors. Stop the service first.
