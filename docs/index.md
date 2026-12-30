# enviroApi

enviroApi reads the sensors on a [Pimoroni Enviro+](https://shop.pimoroni.com/products/enviro) attached to a Raspberry Pi, and shares the readings with other devices and programs. You can open them in a web browser, save them over time, or show them on the Enviro+'s small screen.

```{warning}
**This is not a safety device.** Never use it in place of a smoke, gas or carbon monoxide alarm. The sensors are uncalibrated, can be wrong, and nothing alerts you if they fail.
```

## Where to start

| You are | Start with |
|---|---|
| New to this, or not very technical | [Getting started](getting-started.md), then [Understanding the readings](understanding-readings.md) |
| Setting it up on a Pi you know well | [Installing](install.md) and [Options](options.md) |
| Writing a program that uses the readings | [Using the API](using-the-api.md) |
| Changing enviroApi itself | [For developers](developers.md) |
| Sharing your network with others | [Security](security.md) |
| An AI tool | `llms.txt` in this folder lists every page. A running server describes itself at `/openapi.json` |

If something goes wrong, see [Troubleshooting](troubleshooting.md). Unfamiliar words are in the [Glossary](glossary.md).

```{toctree}
:hidden:

getting-started
install
options
using-the-api
understanding-readings
security
troubleshooting
glossary
developers
```
