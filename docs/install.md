# Installing, updating and removing

New to this? [Getting started](getting-started.md) goes through it more slowly.

## Choose who to install it for

| | System (`--system`) | User (`--user`) |
|---|---|---|
| Best for | Most people | Accounts that can't use `sudo` |
| Needs `sudo` | Yes | No |
| Runs as | `enviroapi`, an account just for this | You |
| Access to the sensors and screen | Set up for you | Your account must be in the [right groups](troubleshooting.md#permission-denied) |
| Starts with the Pi | Yes | Yes, even before you log in |

Only one can be installed at a time, because they can't share the sensors.

## Install

```
cd enviroApi
./setup.sh
```

It asks which kind you want. To answer in advance, use `./setup.sh --system` or `./setup.sh --user`. Don't put `sudo` in front: the script asks for your password when a step needs it.

The script:

1. Checks the connections the Enviro+ uses (I2C, SPI and serial), and offers to turn on I2C and SPI.
2. Asks for your [settings](options.md). It warns you what others can do without an [API key](security.md#without-an-api-key), and offers to create one.
3. Installs enviroApi and the Python packages it needs in a folder of its own. A virtual environment that you have active isn't used or changed.
4. Creates a service that starts enviroApi with the Pi, and restarts it if it crashes.
5. Starts it, and shows which sensors were found.

To see what it would do without changing anything, add `--dry-run`. To accept every suggested answer, add `--yes`. This doesn't create an API key.

```{warning}
**Without an API key, anyone on your allowed network can permanently delete your saved readings.** If you create one, **it's shown only once**, so save it then. See [Security](security.md).
```

Afterwards, enviroApi doesn't use the folder you installed it from.

## Where things are

| | System | User |
|---|---|---|
| Program | `/opt/enviroapi` | `~/.local/share/enviroapi` |
| `enviroapi` command | `/usr/local/bin` | `~/.local/bin` |
| [Settings](options.md#configjson) | `/etc/enviroapi/config.json` | `~/.config/enviroapi/config.json` |
| Saved readings | `/var/lib/enviroapi` | `~/.local/state/enviroapi` |
| Service | `/etc/systemd/system/enviroapi.service` | `~/.config/systemd/user/enviroapi.service` |

Only root and enviroApi can read the system settings, and only you can read a user install's. The previous version is beside it, as `config.json.bak`.

## Check, change, stop and start

These work for both kinds:

| To | Run |
|---|---|
| Check whether it's running | `./setup.sh status` |
| Change settings | `./setup.sh configure` |
| Restart it | `./setup.sh restart` |

These depend on the kind:

| To | System | User |
|---|---|---|
| Stop it until the Pi restarts | `sudo systemctl stop enviroapi` | `systemctl --user stop enviroapi` |
| Start it again | `sudo systemctl start enviroapi` | `systemctl --user start enviroapi` |
| Stop it from starting with the Pi | `sudo systemctl disable enviroapi` | `systemctl --user disable enviroapi` |
| Read its log | `sudo journalctl -u enviroapi -n 50` | `journalctl --user -u enviroapi -n 50` |

The gas sensor's heater is always off after a start or restart. [Turn it on again](using-the-api.md#post-gas) if you use it.

## Update

Get the new version of the folder (with `git pull`, if you used Git), then run `./setup.sh` again. Your current settings are the suggested answers, so you can press Enter throughout. Anything else you changed in `config.json` is kept.

Older versions had some settings in a second file (`/etc/default/enviroapi` or `~/.config/enviroapi/settings`). Updating moves them into `config.json` and deletes that file. If you had an API key, it keeps working, but can't be looked up afterwards.

## Uninstall

```
./setup.sh uninstall
```

This removes everything under [Where things are](#where-things-are), and the `enviroapi` account. It asks separately about your saved readings, and keeps them unless you answer `y`.

It leaves these alone:

- Your HTTPS certificate and its private key, if you used them.
- The `enviroApi` folder. Delete it yourself if you don't need it.
- The Pi's I2C and SPI settings. Turn them off with `sudo raspi-config`, under Interface Options, if nothing else needs them.
- Any groups your account was added to. For example, `sudo gpasswd -d "$USER" spi` undoes adding yourself to `spi`.

## Back up your saved readings

Stop the service first, so the copy is complete. For a system install:

```
sudo systemctl stop enviroapi
sudo cp /var/lib/enviroapi/history.db ~/enviroapi-history-backup.db
sudo systemctl start enviroapi
```

For a user install:

```
systemctl --user stop enviroapi
cp ~/.local/state/enviroapi/history.db ~/enviroapi-history-backup.db
systemctl --user start enviroapi
```

## Install by hand

This does the same as `./setup.sh --system`. Run it in the `enviroApi` folder:

```
sudo python3 -m venv /opt/enviroapi
sudo /opt/enviroapi/bin/pip install .
sudo ln -s /opt/enviroapi/bin/enviroapi /usr/local/bin/enviroapi
sudo useradd --system --user-group --no-create-home \
    --home-dir /nonexistent --shell /usr/sbin/nologin enviroapi
sudo install -D -m 640 -g enviroapi src/enviroApi/config/config.json /etc/enviroapi/config.json
sed -e "s|@GROUPS@|i2c gpio dialout spi audio|" -e "s|@APP@|/opt/enviroapi|" \
    -e "s|@CONFIG@|/etc/enviroapi/config.json|" \
    deploy/enviroapi.service.in | sudo tee /etc/systemd/system/enviroapi.service
sudoedit /etc/enviroapi/config.json
sudo systemctl daemon-reload
sudo systemctl enable --now enviroapi
```

In `config.json`, set at least `network` and `altitude`. To save readings, set `enable_history` to `true` and `history_file` to `"/var/lib/enviroapi/history.db"`. To add an API key, run `./setup.sh configure` afterwards.

## Run it without installing the service

This is useful for trying things out. In a virtual environment, in the `enviroApi` folder, run this. It stops when you press Ctrl+C:

```
pip install -e .
enviroapi
```

Your user needs access to the hardware, through these groups:

| For | Groups |
|---|---|
| Temperature, pressure, humidity, light | `i2c` |
| Gas | `i2c`, `gpio` |
| Particles | `gpio`, `dialout` |
| LCD screen | `spi`, `gpio` |
| Microphone | `audio` |

To add yourself to one, see [Permission denied](troubleshooting.md#permission-denied).

Only run one copy at a time, as they can't share the sensors. Stop the service first.
